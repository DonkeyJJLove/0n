"""One fresh, fail-closed component qualification per Studio boot or operator retest."""
from __future__ import annotations

from contextlib import suppress
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timezone
from heapq import nlargest
from itertools import islice
import json
import math
import os
from pathlib import Path, PureWindowsPath
import re
from threading import Event, RLock, Thread, current_thread
from time import monotonic
from uuid import uuid4

CURRENT_RUN_ID = ContextVar('studio_supervision_run_id', default=None)
SCHEMA = 'lion.studio-supervision/v1'
RUN_ID = re.compile(r'[0-9]{8}T[0-9]{12}Z-[0-9a-f]{32}')
COMPONENT_ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}')
RESULTS = {'PASS', 'FAIL', 'UNKNOWN'}
MAX_RESULT_BYTES = 32768


def reported_model_name(value):
    """Expose the reported model ID, stripping private absolute paths from local GGUF names."""
    if not isinstance(value, str) or not 1 <= len(value) <= 512:
        return None
    if PureWindowsPath(value).is_absolute() or value.startswith('/'):
        value = PureWindowsPath(value).name
    return value if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/+-]{0,159}', value) else None


def now():
    return datetime.now(timezone.utc).isoformat()


def outcome(status, summary, **evidence):
    return {'status': status, 'summary': summary, 'evidence': evidence}


def checked(value):
    """The probe owns evidence selection. Only a bounded JSON result crosses threads."""
    if (not isinstance(value, dict) or value.get('status') not in RESULTS
            or not isinstance(value.get('summary'), str) or not value['summary'].strip()
            or len(value['summary']) > 1200 or not isinstance(value.get('evidence'), dict)):
        raise ValueError('SUPERVISION_INVALID_RESULT')
    result = {key: value[key] for key in ('status', 'summary', 'evidence')}
    raw = json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf-8')
    if len(raw) > MAX_RESULT_BYTES:
        raise ValueError('SUPERVISION_RESULT_TOO_LARGE')
    return json.loads(raw)


class Supervisor:
    def __init__(self, root, workspace, probes, analyze=None, *, probe_timeout=45, analysis_timeout=45, probe_timeouts=None):
        self.directory = Path(workspace) / 'logs' / 'supervision'
        self.probes = dict(probes)
        if len(self.probes) > 128 or any(not COMPONENT_ID.fullmatch(key) or not callable(fn)
                                         for key, fn in self.probes.items()):
            raise ValueError('SUPERVISION_INVALID_COMPONENTS')
        self.probe_timeouts = dict(probe_timeouts or {})
        if self.probe_timeouts.keys() - self.probes.keys():
            raise ValueError('SUPERVISION_UNKNOWN_TIMEOUT_COMPONENT')
        if any(not math.isfinite(t) or t <= 0 for t in (probe_timeout, analysis_timeout, *self.probe_timeouts.values())):
            raise ValueError('SUPERVISION_INVALID_DEADLINE')
        self.analyze = analyze
        self.probe_timeout = probe_timeout
        self.analysis_timeout = analysis_timeout
        self.lock = RLock()
        self._workers = {}
        self._active = False
        self._closing = Event()
        self._engine = None
        self._report = self._new_report(None)

    def _new_report(self, run_id):
        return {'schema': SCHEMA, 'run_id': run_id, 'state': 'TESTING' if run_id else 'BLOCKED',
                'started_at': now() if run_id else None, 'finished_at': None,
                'log_file': str(self.directory / (run_id + '.jsonl')) if run_id else None,
                'error_code': None if run_id else 'SUPERVISION_NOT_STARTED',
                'components': [{'id': key, 'duration_ms': None, **outcome('PENDING', 'Oczekuje na test.')}
                               for key in self.probes],
                'analysis': outcome('PENDING', 'Oczekuje na wyniki testów.') if self.analyze
                            else outcome('DISABLED', 'Brak lokalnego analizatora.')}

    def snapshot(self):
        with self.lock:
            return deepcopy(self._report)

    def start(self, armer=None):
        '''A coalesced request never arms this run or a future run.'''
        if armer is not None and not callable(armer):
            raise ValueError('SUPERVISION_INVALID_CONSENT_HANDLER')
        with self.lock:
            if not self._active and not self._closing.is_set():
                run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ-') + uuid4().hex
                self._report = self._new_report(run_id)
                self._active = True
                try:
                    self._engine = Thread(target=self._run, args=(armer,), name='studio-supervision', daemon=True)
                    self._engine.start()
                except RuntimeError:
                    self._engine = None
                    self._report.update(state='BLOCKED', error_code='SUPERVISION_THREAD_UNAVAILABLE', finished_at=now())
                    self._active = False
            return self.snapshot()

    def close(self):
        with self.lock:
            self._closing.set()
            engine = self._engine
            if self._report['state'] == 'READY' or not self._report['run_id']:
                self._report.update(state='BLOCKED', error_code='SUPERVISION_CLOSED')
        if engine is not None and engine is not current_thread():
            engine.join()
        with self.lock:
            if self._report['state'] == 'READY':
                self._report.update(state='BLOCKED', error_code='SUPERVISION_CLOSED')

    def _call(self, key, fn, timeout):
        # A timed-out Python call cannot be killed safely. It cannot alter the gate or
        # start a second call for the same component until the first worker has exited.
        result = []

        run_id = self._report['run_id']

        def invoke():
            token = CURRENT_RUN_ID.set(run_id)
            try:
                result.append(checked(fn()))
            except Exception as exc:
                result.append(outcome('UNKNOWN', 'Test nie zwrócił prawidłowego wyniku.',
                                      error_code='SUPERVISION_PROBE_ERROR', error_type=type(exc).__name__))
            finally:
                CURRENT_RUN_ID.reset(token)

        previous = self._workers.get(key)
        if previous is not None and previous.is_alive():
            return outcome('UNKNOWN', 'Poprzednia próba nadal trwa.', error_code='SUPERVISION_PREVIOUS_CALL_RUNNING')
        worker = Thread(target=invoke, name='studio-probe-' + key, daemon=True)
        self._workers[key] = worker
        with self.lock:
            if self._closing.is_set():
                return outcome('UNKNOWN', 'Studio kończy pracę.', error_code='SUPERVISION_CLOSED')
            worker.start()
        deadline = monotonic() + timeout
        while worker.is_alive() and monotonic() < deadline:
            if self._closing.is_set():
                return outcome('UNKNOWN', 'Studio kończy pracę.', error_code='SUPERVISION_CLOSED')
            worker.join(min(.1, max(0, deadline - monotonic())))
        if worker.is_alive():
            return outcome('UNKNOWN', 'Upłynął czas oczekiwania na wynik.', error_code='SUPERVISION_TIMEOUT')
        self._workers.pop(key)
        return result[0] if result else outcome('UNKNOWN', 'Test został przerwany.', error_code='SUPERVISION_CALL_ABORTED')

    def _run(self, armer):
        report = self._report
        terminal = {}
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open(report['log_file'], 'x', encoding='utf-8', newline='\n') as stream:
                seq = 0

                def record(event, **fields):
                    nonlocal seq
                    seq += 1
                    item = dict(schema=SCHEMA, run_id=report['run_id'], seq=seq, at=now(), event=event, **fields)
                    offset = stream.tell()
                    try:
                        stream.write(json.dumps(item, ensure_ascii=False, allow_nan=False) + '\n')
                        stream.flush()
                        os.fsync(stream.fileno())
                    except OSError:
                        # An unconfirmed terminal READY may already be visible in the
                        # page cache. Remove it before the offline reader can reuse it.
                        with suppress(OSError):
                            stream.seek(offset)
                            stream.truncate()
                            stream.flush()
                            os.fsync(stream.fileno())
                        raise

                record('RUN_STARTED', started_at=report['started_at'], components=list(self.probes))
                consent_error = False
                if armer is not None and not self._closing.is_set():
                    try:
                        armer(report['run_id'])
                    except Exception:
                        consent_error = True
                    record('SAAS_CHALLENGE_CONSENT', accepted=not consent_error)
                for component in report['components']:
                    if self._closing.is_set():
                        break
                    key = component['id']
                    record('COMPONENT_STARTED', id=key)
                    with self.lock:
                        component.update(outcome('RUNNING', 'Test trwa.'))
                    begin = monotonic()
                    result = self._call(key, self.probes[key], self.probe_timeouts.get(key, self.probe_timeout))
                    result['duration_ms'] = round((monotonic() - begin) * 1000)
                    record('COMPONENT_FINISHED', component={'id': key, **result})
                    with self.lock:
                        component.update(result)
                if self.analyze is not None and not self._closing.is_set():
                    record('ANALYSIS_STARTED')
                    with self.lock:
                        report['analysis'] = outcome('RUNNING', 'Model lokalny analizuje wyniki.')
                    snapshot = self.snapshot()
                    begin = monotonic()
                    analysis = self._call(':analysis', lambda: self.analyze(snapshot), self.analysis_timeout)
                    analysis['duration_ms'] = round((monotonic() - begin) * 1000)
                    record('ANALYSIS_FINISHED', analysis=analysis)
                    with self.lock:
                        report['analysis'] = analysis
                passed = bool(self.probes) and all(c['status'] == 'PASS' for c in report['components'])
                terminal = dict(state='READY' if passed else 'BLOCKED', finished_at=now(),
                                error_code=None if passed else 'SUPERVISION_REQUIRED_COMPONENTS')
                if consent_error:
                    terminal.update(state='BLOCKED', error_code='SUPERVISION_CONSENT_BINDING_FAILED')
                if self._closing.is_set():
                    terminal.update(state='BLOCKED', error_code='SUPERVISION_INTERRUPTED')
                record('RUN_FINISHED', **terminal)
        except OSError as exc:
            terminal = dict(state='BLOCKED', error_code='SUPERVISION_LOG_UNAVAILABLE',
                            error_type=type(exc).__name__, finished_at=now())
        except Exception as exc:
            terminal = dict(state='BLOCKED', error_code='SUPERVISION_ENGINE_ERROR',
                            error_type=type(exc).__name__, finished_at=now())
        finally:
            with self.lock:
                report.update(terminal or dict(state='BLOCKED', error_code='SUPERVISION_INTERRUPTED', finished_at=now()))
                self._active = False

    def _records(self, run_id):
        if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
            raise ValueError('SUPERVISION_INVALID_RUN_ID')
        path = self.directory / (run_id + '.jsonl')
        if path.is_symlink() or not path.is_file():
            raise KeyError(run_id)
        with path.open('rb') as stream:
            for seq in range(1, 265):  # up to 128 components, two records each, plus run and analysis
                line = stream.readline(MAX_RESULT_BYTES * 2)
                if not line.endswith(b'\n'):
                    break
                try:
                    record = json.loads(line)
                    if (not isinstance(record, dict) or record.get('schema') != SCHEMA
                            or record.get('run_id') != run_id or record.get('seq') != seq):
                        break
                except (ValueError, UnicodeError):
                    break
                yield record

    def events(self, run_id, limit=500):
        if type(limit) is not int or not 1 <= limit <= 500:
            raise ValueError('SUPERVISION_INVALID_LIMIT')
        return list(islice(self._records(run_id), limit))

    def history(self, limit=20):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('SUPERVISION_INVALID_LIMIT')
        if not self.directory.is_dir():
            return []
        rows = []
        current = self.snapshot()
        for run_id in nlargest(limit, (p.stem for p in self.directory.glob('*.jsonl') if RUN_ID.fullmatch(p.stem))):
            if run_id == current['run_id']:
                rows.append({k: current[k] for k in ('run_id', 'state', 'started_at', 'finished_at', 'error_code')})
                continue
            row = dict(run_id=run_id, state='BLOCKED', started_at=None, finished_at=None,
                       error_code='SUPERVISION_INTERRUPTED')
            try:
                for record in self._records(run_id):
                    if record['event'] == 'RUN_STARTED':
                        row['started_at'] = record['at']
                    elif record['event'] == 'RUN_FINISHED':
                        row.update({k: record[k] for k in ('state', 'finished_at', 'error_code')})
            except (KeyError, OSError):
                pass
            rows.append(row)
        return rows
