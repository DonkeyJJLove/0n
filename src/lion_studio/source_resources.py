"""Immutable mission views of the existing SourceWorkspace owner.

The owner remains the only reader of the working tree. This module retains
its exact UTF-8 bytes in the same workspace database, then serves bounded
read-only projections. Materialization, compiled delivery and model knowledge
are deliberately different facts. There is no shell or filesystem endpoint.
"""
from contextlib import nullcontext
from copy import deepcopy
import base64
from hashlib import sha256
import json

from .source_workspace import (MAX_FILES, MAX_BYTES, MAX_FILE_BYTES, PROTECTED,
                               SourceError, SourceConflict, _relative_parts,
                               _secret, _syntax)
from .workspace_db import connect_workspace

SCHEMA = 'lion.mission-source-resources/v1'
BLOCKED = 'tests/fixtures/automatic_context_r16_7_5.html'


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def _sha(value):
    return sha256(value).hexdigest()


def _digest(value):
    return _sha(_json(value).encode('utf-8'))


def _name(value, label):
    if (type(value) is not str or not 1 <= len(value) <= 200
            or any(ord(c) < 32 for c in value)):
        raise SourceError('RESOURCE_' + label.upper())
    return value


def _path(value):
    # Check the quarantine spelling BEFORE owner calls or database access.
    if type(value) is str and value.replace('\\', '/').casefold() == BLOCKED:
        raise SourceError('QUARANTINED_SOURCE_NOT_ACCESSED')
    parts = _relative_parts(value)
    if any(part.casefold() in PROTECTED or _secret(part) for part in parts):
        raise SourceError('PROTECTED_RESOURCE_PATH')
    return value


def _integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise SourceError('RESOURCE_' + label.upper())
    return value


class MissionSourceResources:
    """Byte-backed snapshots; optional JSON state backend for owner stubs.

    Production uses SourceWorkspace.workspace and its existing SQLite owner.
    A supplied ``state`` stores the identical immutable records as base64, so
    tests and in-memory problem adapters do not require a fabricated root.
    """

    def __init__(self, source_owner, state=None):
        self.source = source_owner
        self.state = state
        if self.state is None and not hasattr(source_owner, 'workspace'):
            self.state = {}
        self.owner_digest = _digest({'owner': 'SourceWorkspace',
            'root': str(getattr(source_owner, 'root', 'IN_MEMORY_SOURCE_OWNER'))})

    def _memory(self):
        return self.state.setdefault('mission_source_resources', {
            'blobs': {}, 'snapshots': {}, 'receipts': {}, 'deliveries': {}})

    def _connect(self):
        return connect_workspace(self.source.workspace)

    @staticmethod
    def _schema(db):
        # Additive tables only; the existing owner and migration tables stay intact.
        db.executescript('''
            CREATE TABLE IF NOT EXISTS source_resource_blobs (
                sha256 TEXT PRIMARY KEY, data BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS source_resource_snapshots (
                id TEXT PRIMARY KEY, document TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS source_resource_reads (
                id TEXT PRIMARY KEY, document TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS source_resource_deliveries (
                id TEXT PRIMARY KEY, document TEXT NOT NULL);
        ''')

    def _put(self, table, identifier, document, blobs=None):
        document = deepcopy(document)
        if self.state is not None:
            memory = self._memory()
            old = memory[table].get(identifier)
            if old is not None and old != document:
                raise SourceConflict('RESOURCE_IDENTITY_CONFLICT')
            for key, data in (blobs or {}).items():
                encoded = base64.b64encode(data).decode('ascii')
                if key in memory['blobs'] and memory['blobs'][key] != encoded:
                    raise SourceConflict('RESOURCE_BLOB_CONFLICT')
                memory['blobs'][key] = encoded
            memory[table][identifier] = document
            return
        tables = {'snapshots': 'source_resource_snapshots',
                  'receipts': 'source_resource_reads',
                  'deliveries': 'source_resource_deliveries'}
        with self._connect() as db:
            self._schema(db)
            for key, data in (blobs or {}).items():
                old = db.execute('SELECT data FROM source_resource_blobs WHERE sha256=?', (key,)).fetchone()
                if old is not None and bytes(old[0]) != data:
                    raise SourceConflict('RESOURCE_BLOB_CONFLICT')
                db.execute('INSERT OR IGNORE INTO source_resource_blobs VALUES (?,?)', (key, data))
            table_name = tables[table]
            old = db.execute('SELECT document FROM ' + table_name + ' WHERE id=?', (identifier,)).fetchone()
            encoded = _json(document)
            if old is not None and old[0] != encoded:
                raise SourceConflict('RESOURCE_IDENTITY_CONFLICT')
            db.execute('INSERT OR IGNORE INTO ' + table_name + ' VALUES (?,?)', (identifier, encoded))

    def _get(self, table, identifier):
        if self.state is not None:
            result = self._memory()[table].get(identifier)
        else:
            tables = {'snapshots': 'source_resource_snapshots',
                      'receipts': 'source_resource_reads',
                      'deliveries': 'source_resource_deliveries'}
            with self._connect() as db:
                self._schema(db)
                row = db.execute('SELECT document FROM ' + tables[table] + ' WHERE id=?', (identifier,)).fetchone()
                result = json.loads(row[0]) if row else None
        if result is None:
            raise SourceError('RESOURCE_NOT_FOUND')
        return deepcopy(result)

    def _blob(self, digest):
        if self.state is not None:
            encoded = self._memory()['blobs'].get(digest)
            data = base64.b64decode(encoded, validate=True) if encoded is not None else None
        else:
            with self._connect() as db:
                self._schema(db)
                row = db.execute('SELECT data FROM source_resource_blobs WHERE sha256=?', (digest,)).fetchone()
                data = bytes(row[0]) if row else None
        if data is None or _sha(data) != digest:
            raise SourceConflict('RESOURCE_BYTES_UNAVAILABLE_OR_CHANGED')
        return data

    def capture(self, mission_id, paths, *, expected_sha256=None, allow_missing=(), subject=None):
        _name(mission_id, 'mission')
        if type(paths) is not list or not 1 <= len(paths) <= MAX_FILES:
            raise SourceError('RESOURCE_PATH_COUNT')
        # Validate every input before the first filesystem or database action.
        selected = [_path(value) for value in paths]
        missing = {_path(value) for value in allow_missing}
        if len({value.casefold() for value in selected}) != len(selected) or not missing <= set(selected):
            raise SourceError('RESOURCE_PATH_SCOPE')
        pins = expected_sha256 or {}
        if type(pins) is not dict or any(_path(value) not in selected for value in pins):
            raise SourceError('RESOURCE_PIN_SCOPE')
        entries = []; blobs = {}; size = 0
        lock = getattr(self.source, '_lock', None)
        with lock() if lock is not None else nullcontext():
            for path in selected:
                absent = False
                if path in missing and hasattr(self.source, '_path'):
                    # SourceWorkspace deliberately wraps some missing-file
                    # errors. Ask its existing nonrecursive path owner instead
                    # of interpreting arbitrary SourceError text as absence.
                    from .problem_tools import file_exists
                    absent = not file_exists(self.source, path)
                try:
                    reading = None if absent else self.source.read(path)
                except FileNotFoundError:
                    if path not in missing:
                        raise
                    reading = None
                if reading is None:
                    if pins.get(path) is not None:
                        raise SourceConflict('RESOURCE_PIN_MISMATCH: ' + path)
                    entries.append({'path': path, 'exists': False, 'sha256': None, 'bytes': 0})
                    continue
                if reading.get('kind', 'file') != 'file' or reading.get('readonly'):
                    raise SourceError('RESOURCE_READABLE_FILE_REQUIRED')
                text = reading.get('text')
                if type(text) is not str:
                    raise SourceError('RESOURCE_OWNER_TEXT_REQUIRED')
                data = text.encode('utf-8')
                actual = _sha(data)
                # SourceWorkspace.read decodes UTF-8 without newline normalization.
                # Refuse owners whose text is not the bytes covered by their SHA.
                if actual != reading.get('sha256') or len(data) > MAX_FILE_BYTES:
                    raise SourceConflict('RESOURCE_OWNER_BYTES_MISMATCH: ' + path)
                if path in pins and pins[path] != actual:
                    raise SourceConflict('RESOURCE_PIN_MISMATCH: ' + path)
                size += len(data)
                if size > MAX_BYTES:
                    raise SourceError('RESOURCE_SNAPSHOT_BYTE_BUDGET')
                blobs[actual] = data
                entries.append({'path': path, 'exists': True, 'sha256': actual,
                                'bytes': len(data), 'encoding': 'UTF-8'})
        doc = {'schema': SCHEMA, 'mission_id': mission_id, 'owner_digest': self.owner_digest,
               'kind': 'BASE', 'resources': sorted(entries, key=lambda row: row['path']),
               'subject': deepcopy(subject),
               'qualification': 'IMMUTABLE_OWNER_CAPTURE;NOT_ATOMIC_WHOLE_TREE_OR_MODEL_KNOWLEDGE'}
        return self._snapshot(doc, blobs)

    def _snapshot(self, document, blobs):
        identifier = 'source-snapshot-' + _digest(document)
        result = {'id': identifier, **document}
        self._put('snapshots', identifier, result, blobs)
        return deepcopy(result)

    def capture_input(self, mission_id, content, *, call_id, recipient_id, provider, name='input.lpcl'):
        """Retain an already compiled owner input, not a public upload port.

        This extends the same immutable carrier to fixed policy/task data.
        It grants no source write or reading capability to the input itself.
        """
        _path(name); _name(mission_id, 'mission'); _name(call_id, 'call'); _name(recipient_id, 'recipient')
        if provider not in {'LOCAL', 'SAAS'} or type(content) is not str:
            raise SourceError('RESOURCE_INPUT_BINDING')
        data = content.encode('utf-8')
        if len(data) > MAX_FILE_BYTES:
            raise SourceError('RESOURCE_INPUT_BYTE_BUDGET')
        digest = _sha(data)
        doc = {'schema': SCHEMA, 'mission_id': mission_id, 'owner_digest': self.owner_digest,
            'kind': 'COGNITIVE_INPUT', 'recipient_binding': {'call_id': call_id,
                'recipient_id': recipient_id, 'provider': provider},
            'resources': [{'path': name, 'exists': True, 'sha256': digest,
                'bytes': len(data), 'encoding': 'UTF-8', 'origin': 'OWNER_COMPILED_INPUT'}],
            'qualification': 'IMMUTABLE_OWNER_INPUT;NOT_FILE_UPLOAD_ADMISSION_OR_MODEL_READ'}
        return self._snapshot(doc, {digest: data})

    def capture_materialized(self, mission_id, windows, *, artifact_id,
                             candidate_digest, binding_digest):
        """Retain exact existing worker windows without another source read.

        ``sha256`` in a worker capture is the owner's full-file SHA, not the
        SHA of its selected text. Both identities remain explicit here.
        A partial window can never attest or stand in for the entire file.
        """
        _name(mission_id, 'mission'); _name(artifact_id, 'artifact')
        if type(windows) is not list or not 1 <= len(windows) <= MAX_FILES:
            raise SourceError('RESOURCE_MATERIALIZED_WINDOWS')
        for row in windows:
            if type(row) is not dict:
                raise SourceError('RESOURCE_MATERIALIZED_WINDOW')
            _path(row.get('path'))  # all locators before storage access
        entries = []; blobs = {}; size = 0
        for row in windows:
            content = row.get('content'); full_sha = row.get('sha256')
            lo = row.get('start_offset'); hi = row.get('end_offset')
            if (type(content) is not str or type(lo) is not int or type(hi) is not int
                    or not 0 <= lo <= hi or hi - lo != len(content)
                    or type(full_sha) is not str or len(full_sha) != 64):
                raise SourceError('RESOURCE_MATERIALIZED_COORDINATES_OR_PIN')
            data = content.encode('utf-8'); digest = _sha(data)
            complete = row.get('file_characters') == len(content) and lo == 0
            complete = complete or row.get('whole_file') is True
            if complete and digest != full_sha:
                raise SourceConflict('RESOURCE_COMPLETE_WINDOW_PIN_MISMATCH')
            if len(data) > MAX_FILE_BYTES:
                raise SourceError('RESOURCE_MATERIALIZED_BYTE_BUDGET')
            size += len(data)
            if size > MAX_BYTES:
                raise SourceError('RESOURCE_SNAPSHOT_BYTE_BUDGET')
            entry = {'path': row['path'], 'exists': True, 'sha256': digest,
                'bytes': len(data), 'encoding': 'UTF-8', 'source_sha256': full_sha,
                'original_sha256': row.get('original_sha256'),
                'source_start_offset': lo, 'source_end_offset': hi,
                'source_start_line': row.get('start_line'), 'source_end_line': row.get('end_line'),
                'whole_source_file': complete,
                'basis': 'CANDIDATE' if row.get('original_sha256') != full_sha else 'BASE',
                'qualification': 'EXACT_OWNER_CAPTURE_WINDOW;FULL_SOURCE_PIN_NOT_REHASHED_FROM_PARTIAL_WINDOW'}
            for key in ('source_observation_id', 'source_fact_digest', 'context_ref'):
                if row.get(key) is not None:
                    entry[key] = row[key]
            entry['resource_id'] = 'source-window-' + _digest(entry)
            if not any(previous['resource_id'] == entry['resource_id'] for previous in entries):
                entries.append(entry)
            blobs[digest] = data
        doc = {'schema': SCHEMA, 'mission_id': mission_id, 'owner_digest': self.owner_digest,
            'kind': 'WORKER_INPUT', 'artifact_id': artifact_id,
            'candidate_digest': candidate_digest, 'binding_digest': binding_digest,
            'resources': entries,
            'qualification': 'IMMUTABLE_CAPTURED_INPUT_WINDOWS;NOT_WHOLE_PROJECT_OR_PROVIDER_DELIVERY'}
        return self._snapshot(doc, blobs)

    def manifest(self, mission_id, snapshot_id):
        _name(mission_id, 'mission'); _name(snapshot_id, 'snapshot')
        result = self._get('snapshots', snapshot_id)
        if result['mission_id'] != mission_id or result['owner_digest'] != self.owner_digest:
            raise SourceError('RESOURCE_SNAPSHOT_SCOPE')
        body = {key: value for key, value in result.items() if key != 'id'}
        if 'source-snapshot-' + _digest(body) != snapshot_id:
            raise SourceConflict('RESOURCE_MANIFEST_CHANGED')
        for entry in result['resources']:
            _path(entry['path'])
        return result

    def candidate(self, mission_id, base_snapshot_id, changes, *, artifact_id, candidate_digest=None):
        if type(changes) is not list or not changes or len(changes) > MAX_FILES:
            raise SourceError('RESOURCE_CANDIDATE_CHANGES')
        selected = [_path(row['path']) for row in changes]
        if len(set(selected)) != len(selected):
            raise SourceError('RESOURCE_CANDIDATE_DUPLICATE')
        _name(artifact_id, 'artifact')
        base = self.manifest(mission_id, base_snapshot_id)
        entries = {row['path']: deepcopy(row) for row in base['resources']}
        if not set(selected) <= set(entries):
            raise SourceError('RESOURCE_CANDIDATE_OUTSIDE_BASE_SCOPE')
        blobs = {}
        for row in changes:
            if type(row.get('content')) is not str:
                raise SourceError('RESOURCE_CANDIDATE_TEXT_REQUIRED')
            data = row['content'].encode('utf-8')
            if len(data) > MAX_FILE_BYTES:
                raise SourceError('RESOURCE_CANDIDATE_BYTE_BUDGET')
            digest = _sha(data); blobs[digest] = data
            entries[row['path']] = {'path': row['path'], 'exists': True,
                'sha256': digest, 'bytes': len(data), 'encoding': 'UTF-8'}
        if sum(row['bytes'] for row in entries.values()) > MAX_BYTES:
            raise SourceError('RESOURCE_SNAPSHOT_BYTE_BUDGET')
        doc = {'schema': SCHEMA, 'mission_id': mission_id, 'owner_digest': self.owner_digest,
               'kind': 'CANDIDATE', 'base_snapshot_id': base_snapshot_id,
               'artifact_id': artifact_id, 'candidate_digest': candidate_digest or _digest(changes),
               'resources': sorted(entries.values(), key=lambda row: row['path']),
               'subject': deepcopy(base.get('subject')),
               'qualification': 'IMMUTABLE_CANDIDATE_VIEW;NOT_SOURCE_PUBLICATION_OR_GOAL_EVIDENCE'}
        return self._snapshot(doc, blobs)

    def _resource(self, mission_id, snapshot_id, path, recipient_id, call_id, provider):
        _path(path)  # before manifest/database access
        _name(recipient_id, 'recipient'); _name(call_id, 'call')
        if provider not in {'LOCAL', 'SAAS'}:
            raise SourceError('RESOURCE_PROVIDER')
        manifest = self.manifest(mission_id, snapshot_id)
        binding = manifest.get('recipient_binding')
        if binding is not None and binding != {'recipient_id': recipient_id, 'call_id': call_id, 'provider': provider}:
            raise SourceError('RESOURCE_INPUT_RECIPIENT_SCOPE')
        entries = [row for row in manifest['resources']
                   if row['path'] == path or row.get('resource_id') == path]
        if not entries:
            raise SourceError('RESOURCE_PATH_OUTSIDE_SNAPSHOT')
        if len(entries) != 1:
            raise SourceError('RESOURCE_AMBIGUOUS_WINDOWS_USE_RESOURCE_ID')
        entry = entries[0]
        if not entry['exists']:
            raise SourceError('RESOURCE_ABSENT_AT_BASE')
        data = self._blob(entry['sha256'])
        if len(data) != entry['bytes']:
            raise SourceConflict('RESOURCE_BYTE_COUNT_CHANGED')
        return manifest, entry, data.decode('utf-8')

    def _materialize(self, mission_id, snapshot_id, path, operation, result, recipient_id, call_id, provider):
        _name(recipient_id, 'recipient'); _name(call_id, 'call')
        if provider not in {'LOCAL', 'SAAS'}:
            raise SourceError('RESOURCE_PROVIDER')
        receipt = {'schema': 'lion.source-resource-materialization/v1',
            'mission_id': mission_id, 'snapshot_id': snapshot_id, 'path': path,
            'recipient_id': recipient_id, 'call_id': call_id, 'provider': provider,
            'operation': operation, 'result_digest': _digest(result),
            'qualification': 'HOST_MATERIALIZED;NOT_PROVIDER_DELIVERY_OR_MODEL_READ',
            'source_effect': 'NONE'}
        identifier = 'resource-read-' + _digest(receipt)
        projection = {**result, 'receipt': {'id': identifier, **receipt}}
        self._put('receipts', identifier, {'id': identifier, **receipt,
            'projection_digest': _digest(projection), 'projection': projection})
        return projection

    def read(self, mission_id, snapshot_id, path, *, recipient_id, call_id, provider,
             start_line=1, end_line=None, offset=0, limit=1500):
        _path(path)
        _integer(limit, 1, 8000, 'read_limit')
        _, entry, text = self._resource(mission_id, snapshot_id, path, recipient_id, call_id, provider)
        from .problem_ranges import select
        arguments = {'start_line': start_line, 'offset': offset, 'limit': limit}
        if end_line is not None:
            arguments['end_line'] = end_line
        page = select(text, arguments)
        if page['next_read'] is not None:
            page['next_read'].update(path=path, snapshot_id=snapshot_id)
        result = {'schema': SCHEMA, 'snapshot_id': snapshot_id, 'path': path,
            'sha256': entry['sha256'], 'content_sha256': _sha(page['content'].encode('utf-8')),
            'encoding': 'UTF-8', 'coordinate_units': 'PYTHON_TEXT_CHARACTERS;LINES_1_BASED', **page}
        if entry.get('resource_id'):
            result['source_window'] = {key: deepcopy(entry[key]) for key in
                ('resource_id', 'path', 'source_sha256', 'original_sha256', 'source_start_offset',
                 'source_end_offset', 'source_start_line', 'source_end_line', 'whole_source_file', 'basis')}
            result['coordinate_units'] = 'WINDOW_TEXT_CHARACTERS_AND_LINES;ORIGINAL_SOURCE_COORDINATES_IN_source_window'
        return self._materialize(mission_id, snapshot_id, path, 'read', result, recipient_id, call_id, provider)

    def search(self, mission_id, snapshot_id, path, needle, *, recipient_id, call_id, provider, offset=0):
        _path(path)
        _, entry, text = self._resource(mission_id, snapshot_id, path, recipient_id, call_id, provider)
        from .problem_ranges import search
        result = search(text, {'path': path, 'needle': needle, 'offset': offset})
        for match in result['matches']:
            match['read']['snapshot_id'] = snapshot_id
        result.update(schema=SCHEMA, snapshot_id=snapshot_id, path=path, sha256=entry['sha256'])
        if entry.get('resource_id'):
            result['source_window'] = {key: deepcopy(entry[key]) for key in
                ('resource_id', 'path', 'source_sha256', 'source_start_offset', 'source_end_offset', 'whole_source_file')}
            result['coordinate_units'] = 'WINDOW_TEXT_CHARACTERS;ORIGINAL_SOURCE_COORDINATES_IN_source_window'
        return self._materialize(mission_id, snapshot_id, path, 'search', result, recipient_id, call_id, provider)

    def structure(self, mission_id, snapshot_id, path, *, recipient_id, call_id, provider, offset=0, limit=20):
        _path(path)
        _integer(offset, 0, 100000, 'structure_offset'); _integer(limit, 1, 40, 'structure_limit')
        _, entry, text = self._resource(mission_id, snapshot_id, path, recipient_id, call_id, provider)
        syntax = _syntax(text, entry['path'])
        # Navigation only: never execute source imports or claim a runtime DOM.
        rows = [{key: row[key] for key in ('name', 'qualified_name', 'kind', 'start_line', 'end_line')
                 if key in row} for row in syntax['symbols']]
        selected = []; size = 0
        for row in rows[offset:offset + limit]:
            if size + len(_json(row)) > 4000:
                if not selected:
                    selected.append({'start_line': row.get('start_line'), 'end_line': row.get('end_line'),
                        'delivery': 'OVERSIZED_STATIC_NAME;READ_SOURCE_RANGE'})
                break
            selected.append(row); size += len(_json(row))
        next_offset = offset + len(selected) if offset + len(selected) < len(rows) else None
        result = {'schema': SCHEMA, 'snapshot_id': snapshot_id, 'path': path, 'sha256': entry['sha256'],
            'parser': 'SOURCE_WORKSPACE_STATIC_V1', 'symbols': selected, 'next_offset': next_offset,
            'diagnostics': syntax['diagnostics'], 'qualification': 'STATIC_NAVIGATION;NOT_RUNTIME_RELATIONS_OR_COMPLETE_SOURCE_READ'}
        if entry.get('resource_id'):
            result['source_window'] = {key: deepcopy(entry[key]) for key in
                ('resource_id', 'path', 'source_sha256', 'source_start_line', 'source_end_line', 'whole_source_file')}
            result['coordinate_units'] = 'WINDOW_LINES;ORIGINAL_SOURCE_COORDINATES_IN_source_window'
        return self._materialize(mission_id, snapshot_id, path, 'structure', result, recipient_id, call_id, provider)

    def record_delivery(self, mission_id, receipt_id, *, recipient_id, call_id, provider, compiled_payload):
        """Attest exact inclusion in a compiled payload, never a remote read.

        The actual provider dispatch/readback remains owned by its invocation
        journal. A caller cannot turn preparation into an inference receipt.
        """
        receipt = self._get('receipts', _name(receipt_id, 'receipt'))
        original = {key: value for key, value in receipt.items()
                    if key not in {'id', 'projection_digest', 'projection'}}
        projection = receipt.get('projection')
        if (receipt.get('id') != receipt_id or 'resource-read-' + _digest(original) != receipt_id
                or type(projection) is not dict
                or projection.get('receipt') != {'id': receipt_id, **original}
                or _digest(projection) != receipt.get('projection_digest')
                or _digest({key: value for key, value in projection.items() if key != 'receipt'}) != original.get('result_digest')):
            raise SourceConflict('RESOURCE_MATERIALIZATION_RECEIPT_CHANGED')
        if any(receipt[key] != value for key, value in
               (('mission_id', mission_id), ('recipient_id', recipient_id), ('call_id', call_id), ('provider', provider))):
            raise SourceError('RESOURCE_DELIVERY_RECIPIENT_SCOPE')
        if type(compiled_payload) is not str or _json(projection) not in compiled_payload:
            raise SourceError('RESOURCE_PROJECTION_NOT_IN_COMPILED_PAYLOAD')
        result = {'schema': 'lion.source-resource-delivery/v1', 'materialization_id': receipt_id,
            'mission_id': mission_id, 'snapshot_id': receipt['snapshot_id'], 'recipient_id': recipient_id,
            'call_id': call_id, 'provider': provider, 'projection_digest': receipt['projection_digest'],
            'compiled_payload_sha256': _sha(compiled_payload.encode('utf-8')),
            'qualification': 'EXACT_COMPILED_PAYLOAD_INCLUSION;NOT_SUBMISSION_MODEL_READ_OR_COMPLETION',
            'source_effect': 'NONE', 'external_send_count': 0}
        identifier = 'resource-delivery-' + _digest(result)
        self._put('deliveries', identifier, {'id': identifier, **result})
        return {'id': identifier, **result}
