"""Exact local HTTP attempt evidence, beneath the routing-run owner.

This journal closes the provider-response/routing-commit gap. It never invokes a
provider, retries, scans for work, or grants mission/file authority. Raw provider
bytes stay private in SQLite; public results expose final text and measurements.
"""
from copy import deepcopy
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
import sqlite3
import time

from .workspace_db import connect_workspace
from .workspace_db import database_path

SCHEMA = 'lion.local-model-invocation/v1'
FIELDS = {'invocation_id', 'invocation_context_digest', 'runtime_binding_digest'}
FINAL = {'COMPLETED', 'TRUNCATED', 'INVALID_FINAL', 'NO_FINAL_TEXT', 'REJECTED', 'OUTCOME_UNKNOWN'}


def canonical(value):
    # Provider JSON may contain escaped lone surrogates. Retain those exact
    # semantic values privately until final-text UTF-8 validation rejects them.
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return sha256(canonical(value).encode('utf-8')).hexdigest()


def identity(value):
    if (type(value) is not dict or set(value) != FIELDS
            or not isinstance(value['invocation_id'], str)
            or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,191}', value['invocation_id'])
            or any(not isinstance(value[key], str) or not re.fullmatch(r'[a-f0-9]{64}', value[key])
                   for key in FIELDS - {'invocation_id'})):
        raise ValueError('RUNTIME_LOCAL_INVOCATION_IDENTITY')
    return deepcopy(value)


class LocalModelInvocations:
    @staticmethod
    def legacy_terminal(workspace, payload_sha256, arguments_digest, runtime_binding_digest):
        """Resolve one legacy terminal receipt without reading private bytes.

        The caller must reconstruct the exact old arguments and pin the runtime.
        A payload hash alone is not a lookup authority. This path never creates
        a table, recovers a projection, dispatches, or returns provider reasoning.
        """
        for value in (payload_sha256, arguments_digest, runtime_binding_digest):
            if not isinstance(value, str) or not re.fullmatch(r'[a-f0-9]{64}', value):
                raise ValueError('RUNTIME_LOCAL_LEGACY_LOOKUP_BINDING')
        path = database_path(workspace)
        if not path.is_file(): return None
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=10)) as db:
            db.execute('PRAGMA query_only=ON')
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='runtime_local_model_invocations'").fetchone():
                return None
            # Extract only public-result and identity fields. The document can
            # also retain a private projection, so do not select it wholesale.
            rows = db.execute("""SELECT json_extract(document,'$.result'),
                json_extract(document,'$.invocation_id'),json_extract(document,'$.invocation_context_digest'),
                json_extract(document,'$.request_digest'),json_extract(document,'$.status'),
                json_extract(document,'$.provider_response_observed'),json_extract(document,'$.response_complete'),
                json_extract(document,'$.http_status'),json_extract(document,'$.inference_attempt_count')
                FROM runtime_local_model_invocations
                WHERE json_extract(document,'$.metadata.receipt.request_payload_sha256')=?
                  AND json_extract(document,'$.arguments_digest')=?
                  AND json_extract(document,'$.runtime_binding_digest')=? LIMIT 2""",
                (payload_sha256, arguments_digest, runtime_binding_digest)).fetchall()
        if len(rows) != 1:
            if len(rows) > 1: raise ValueError('RUNTIME_LOCAL_LEGACY_LOOKUP_AMBIGUOUS')
            return None
        result, identifier, context, request, status, observed, complete, http, attempts = rows[0]
        if not result or status not in {'TRUNCATED', 'NO_FINAL_TEXT', 'INVALID_FINAL', 'COMPLETED'}:
            return None
        value = json.loads(result)
        receipt = value.get('runtime_model_receipt') or {}
        if (not observed or not complete or http != 200 or attempts != 1
                or value.get('status') != status or value.get('provider') != 'local_model'
                or receipt.get('request_payload_sha256') != payload_sha256
                or receipt.get('model_inference_observed') is not True):
            return None
        selected = identity({'invocation_id':identifier, 'invocation_context_digest':context,
            'runtime_binding_digest':runtime_binding_digest})
        value['local_invocation'] = {'schema':SCHEMA, **selected, 'request_digest':request,
            'status':status, 'inference_attempt_count':attempts, 'provider_response_observed':True,
            'response_complete':True, 'http_status':http, 'automatic_retry':False,
            'authority_effect':'NONE', 'qualification':'EXACT_LEGACY_ARGUMENTS_AND_PAYLOAD_READ_ONLY'}
        return value

    def __init__(self, workspace):
        self.workspace = workspace
        with connect_workspace(workspace) as db:
            db.execute('CREATE TABLE IF NOT EXISTS runtime_local_model_invocations '
                       '(id TEXT PRIMARY KEY, document TEXT NOT NULL, response_bytes BLOB, response_public_bytes BLOB)')
            if 'response_public_bytes' not in {r[1] for r in db.execute('PRAGMA table_info(runtime_local_model_invocations)')}:
                db.execute('ALTER TABLE runtime_local_model_invocations ADD COLUMN response_public_bytes BLOB')

    def _load(self, selected):
        selected = identity(selected)
        with connect_workspace(self.workspace) as db:
            row = db.execute('SELECT document FROM runtime_local_model_invocations WHERE id=?',
                             (selected['invocation_id'],)).fetchone()
        if row is None:
            return None
        doc = json.loads(row[0])
        if any(doc.get(key) != value for key, value in selected.items()):
            raise ValueError('RUNTIME_LOCAL_INVOCATION_IDENTITY_MISMATCH')
        return doc

    def existing(self, selected, arguments):
        doc = self._load(selected)
        if doc is not None and doc['arguments_digest'] != digest(arguments):
            raise ValueError('RUNTIME_LOCAL_INVOCATION_REQUEST_REUSED')
        return doc

    def admit(self, selected, arguments, metadata):
        selected = identity(selected)
        now = datetime.now(timezone.utc).isoformat()
        doc = {'schema': SCHEMA, **selected, 'arguments_digest': digest(arguments),
               'request_digest': digest({'identity': selected, 'arguments': arguments}),
               'created_at': now, 'started_epoch': time.time(), 'status': 'IN_PROGRESS',
               'metadata': deepcopy(metadata), 'inference_attempt_count': 1,
               'provider_response_observed': False, 'result': None}
        with connect_workspace(self.workspace) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT document FROM runtime_local_model_invocations WHERE id=?',
                             (selected['invocation_id'],)).fetchone()
            if row is not None:
                old = json.loads(row[0])
                if (any(old.get(key) != value for key, value in selected.items())
                        or old['arguments_digest'] != doc['arguments_digest']):
                    raise ValueError('RUNTIME_LOCAL_INVOCATION_REQUEST_REUSED')
                return False, old
            db.execute('INSERT INTO runtime_local_model_invocations(id,document) VALUES(?,?)',
                       (selected['invocation_id'], canonical(doc)))
        return True, doc

    def observe(self, selected, raw, http_status, projection=None, complete=True, *, parsed=False, parse_error=False, public_raw=None):
        """Commit bounded exact bytes before JSON/model validation can reject."""
        identity(selected)
        if not isinstance(raw, bytes) or len(raw) > 8 * 1024 * 1024 + 1:
            raise ValueError('RUNTIME_LOCAL_INVOCATION_RESPONSE_SIZE')
        with connect_workspace(self.workspace) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT document FROM runtime_local_model_invocations WHERE id=?',
                             (selected['invocation_id'],)).fetchone()
            if row is None:
                raise ValueError('RUNTIME_LOCAL_INVOCATION_NOT_ADMITTED')
            doc = json.loads(row[0])
            if any(doc.get(key) != value for key, value in selected.items()):
                raise ValueError('RUNTIME_LOCAL_INVOCATION_IDENTITY_MISMATCH')
            raw_digest = sha256(raw).hexdigest()
            if doc.get('response_bytes_sha256') not in (None, raw_digest):
                raise ValueError('RUNTIME_LOCAL_INVOCATION_RESPONSE_CHANGED')
            doc.update(provider_response_observed=True, response_bytes_sha256=raw_digest,
                       response_bytes_count=len(raw), response_complete=complete,
                       http_status=http_status, response_observed_at=doc.get('response_observed_at') or datetime.now(timezone.utc).isoformat())
            if parsed:
                doc['provider_projection'] = deepcopy(projection)
                doc['response_parse_state'] = 'PARSED'
            elif parse_error:
                doc['response_parse_state'] = 'INVALID_JSON'
            db.execute('UPDATE runtime_local_model_invocations SET document=?,response_bytes=?,response_public_bytes=? WHERE id=?',
                       (canonical(doc), raw, raw if public_raw is None else public_raw, selected['invocation_id']))

    def recover_projection(self, selected, parse):
        """Complete interrupted local decoding from retained redacted bytes."""
        identity(selected)
        with connect_workspace(self.workspace) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT document,response_public_bytes FROM runtime_local_model_invocations WHERE id=?',
                             (selected['invocation_id'],)).fetchone()
            if row is None: return None
            doc = json.loads(row[0])
            if any(doc.get(key) != value for key, value in selected.items()):
                raise ValueError('RUNTIME_LOCAL_INVOCATION_IDENTITY_MISMATCH')
            if (doc.get('result') is not None or doc.get('response_parse_state') in {'PARSED', 'INVALID_JSON'}
                    or not doc.get('response_complete') or not isinstance(row[1], bytes)):
                return doc
            try:
                doc['provider_projection'] = parse(row[1])
                doc['response_parse_state'] = 'PARSED'
            except (ValueError, UnicodeError, RecursionError):
                doc['response_parse_state'] = 'INVALID_JSON'
            db.execute('UPDATE runtime_local_model_invocations SET document=? WHERE id=?',
                       (canonical(doc), selected['invocation_id']))
        return doc

    def finish(self, selected, result):
        """Save the same typed result subsequently owned by routing_runs."""
        with connect_workspace(self.workspace) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT document FROM runtime_local_model_invocations WHERE id=?',
                             (selected['invocation_id'],)).fetchone()
            if row is None:
                raise ValueError('RUNTIME_LOCAL_INVOCATION_NOT_ADMITTED')
            doc = json.loads(row[0])
            if any(doc.get(key) != value for key, value in identity(selected).items()):
                raise ValueError('RUNTIME_LOCAL_INVOCATION_IDENTITY_MISMATCH')
            if doc.get('result') is not None:
                return doc
            if result.get('status') not in FINAL:
                raise ValueError('RUNTIME_LOCAL_INVOCATION_FINAL_STATUS')
            doc.update(status=result['status'], result=deepcopy(result), completed_at=datetime.now(timezone.utc).isoformat())
            db.execute('UPDATE runtime_local_model_invocations SET document=? WHERE id=?',
                       (canonical(doc), selected['invocation_id']))
        return doc

    def read(self, selected):
        return self._load(selected)

    @staticmethod
    def public(doc, selected=None):
        if doc is None:
            return {'schema': 'lion.studio-runtime-model-result/v1', 'status': 'NOT_FOUND',
                    'provider': 'local_model', 'answer': '', 'authority_effect': 'NONE',
                    'model_inference_observed': False, 'proposal_only': True,
                    'local_invocation': {'schema': SCHEMA, **identity(selected),
                        'status': 'NOT_FOUND', 'inference_attempt_count': 0,
                        'provider_response_observed': False, 'qualification': 'EXACT_LOCAL_JOURNAL_READ_ONLY'}}
        public = deepcopy(doc.get('result'))
        status = doc['status']
        if public is None:
            timeout = doc['metadata'].get('timeout_seconds', 120)
            status = 'IN_PROGRESS' if time.time() - doc['started_epoch'] <= timeout + 5 else 'OUTCOME_UNKNOWN'
            public = {'schema': 'lion.studio-runtime-model-result/v1', 'status': status,
                      'provider': 'local_model', 'answer': '', 'authority_effect': 'NONE',
                      'model_inference_observed': False, 'proposal_only': True,
                      'reason': 'RUNTIME_LOCAL_RESULT_NOT_YET_DURABLE;NO_REINFERENCE'}
        public['local_invocation'] = {'schema': SCHEMA,
            **{key: doc[key] for key in FIELDS}, 'request_digest': doc['request_digest'],
            'status': status, 'inference_attempt_count': doc['inference_attempt_count'],
            'provider_response_observed': doc['provider_response_observed'],
            **{key: doc[key] for key in ('created_at', 'response_observed_at', 'response_bytes_sha256',
                 'response_bytes_count', 'response_complete', 'http_status', 'completed_at') if key in doc},
            'automatic_retry': False, 'authority_effect': 'NONE',
            'qualification': 'EXACT_LOCAL_HTTP_ATTEMPT_EVIDENCE;NOT_MISSION_OR_WRITE_AUTHORITY'}
        return public
