"""Read-only incident projection of Studio's existing bounded flight recorder."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import json
import re
import sqlite3

LIMIT = 12
TOKEN = re.compile(r'[A-Za-z0-9_.:-]{1,160}')
FAILURES = ('FAILED', 'FAIL', 'BLOCKED', 'DEFERRED', 'START_FAILED', 'UNAVAILABLE', 'ERROR')
COMPONENTS = {'studio': 'studio', 'http': 'studio', 'ui': 'studio',
              'mission': 'missions', 'worker': 'missions', 'local_model': 'local',
              'gateway': 'gateway', 'ingress': 'ingress', 'broker': 'broker',
              'transport': 'saas_e2e', 'browser': 'saas_bridge',
              'browser_bridge': 'saas_bridge', 'mission_control': 'missions', 'debug': 'journal'}


def _token(value):
    return value if isinstance(value, str) and TOKEN.fullmatch(value) else ''


def _event(row):
    fields = json.loads(row['document'])
    code = next((_token(fields.get(k)) for k in ('error_code', 'reason', 'state', 'status')
                 if _token(fields.get(k))), '')
    owner = fields.get('stage') if row['component'] == 'service' else row['component']
    route = fields.get('provider_route')
    component = COMPONENTS.get(owner, 'studio')
    if owner == 'transport':
        component = {'LOCAL': 'local', 'WORKER': 'missions', 'SAAS': 'saas_e2e'}.get(route, component)
    return {'at': datetime.fromtimestamp(row['created'], timezone.utc).isoformat(),
            'request_id': _token(fields.get('request_id')),
            'provider_route': route if route in ('SAAS', 'LOCAL', 'WORKER') else None,
            'component': _token(row['component']), 'component_id': component,
            'event': _token(row['event']), 'operation': _token(fields.get('operation') or fields.get('stage')),
            'code': code or _token(row['event'])}


def recent_activity(recorder):
    """Report observed incidents from this process. A failure is an observation, not a gate verdict."""
    result = {'status': 'UNAVAILABLE', 'since': None, 'incidents': [], 'limit': LIMIT}
    path = getattr(recorder, 'path', None)
    if not path or not getattr(recorder, 'session_id', None):
        return result
    try:
        db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=.25)
        db.row_factory = sqlite3.Row
        try:
            db.execute('BEGIN')
            enabled = db.execute("SELECT value FROM settings WHERE key='enabled'").fetchone()
            if not enabled or enabled[0] != 'true':
                return {**result, 'status': 'PAUSED'}
            boot = db.execute("SELECT seq, created FROM events WHERE trace=? AND component='studio' "
                              "AND event='STARTUP' ORDER BY seq DESC LIMIT 1", (recorder.session_id,)).fetchone()
            # Retention can remove the boot record while a long-lived process is still up.
            cutoff = boot['created'] if boot else getattr(recorder, 'started_at', None)
            if cutoff is None:
                return result
            since_seq = boot['seq'] if boot else 0
            since = datetime.fromtimestamp(cutoff, timezone.utc).isoformat()
            rows = db.execute("""SELECT * FROM events WHERE seq >= ? AND created >= ?
                AND (level='ERROR' OR json_extract(document,'$.state') IN ({states})
                     OR json_extract(document,'$.status') IN ({states}))
                ORDER BY seq DESC LIMIT 120""".format(states=','.join('?' for _ in FAILURES)),
                              (since_seq, cutoff, *FAILURES, *FAILURES))
            incidents = []
            seen = set()
            for row in rows:
                trace = row['trace']
                scoped_trace = trace != recorder.session_id
                sample = _event(row)
                key = (trace, sample['request_id']) if scoped_trace else row['seq']
                if key in seen:
                    continue
                seen.add(key)
                related = [row]
                if scoped_trace:
                    related = list(reversed(db.execute(
                        "SELECT * FROM events WHERE seq >= ? AND created >= ? AND trace=? ORDER BY seq DESC LIMIT 16",
                        (since_seq, cutoff, trace)).fetchall()))
                events = [_event(item) for item in related]
                if sample['component_id'] == 'studio':
                    owner = next((e for e in reversed(events) if e['component_id'] != 'studio'), None)
                    if owner:
                        sample['component_id'] = owner['component_id']
                        # An encompassing HTTP trace can span more than one exchange.
                        request_ids = {e['request_id'] for e in events if e['request_id']}
                        if not sample['request_id'] and len(request_ids) == 1:
                            sample['request_id'] = request_ids.pop()
                incidents.append({**sample, 'trace_id': _token(trace), 'events': events})
                if len(incidents) == LIMIT:
                    break
            return {'status': 'OBSERVED', 'since': since, 'incidents': incidents, 'limit': LIMIT}
        finally:
            db.close()
    except (OSError, sqlite3.Error, ValueError, TypeError, OverflowError):
        return result
