"""Operator admission and resource readback for source changes in Studio."""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import time
import uuid
from datetime import datetime, timezone

from .workspace_db import connect_workspace

SCHEMA = 'lion.meta-sbom.source-mandate/v1'
_DIGEST = re.compile('[a-f0-9]{64}')
_TABLES = (
    """CREATE TABLE IF NOT EXISTS meta_sbom_scopes (
        scope TEXT PRIMARY KEY, identity TEXT NOT NULL UNIQUE, paused INTEGER NOT NULL,
        generation INTEGER NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS meta_sbom_requests (
        scope TEXT NOT NULL, digest TEXT NOT NULL, plan_id TEXT NOT NULL, kind TEXT NOT NULL,
        path TEXT NOT NULL, manifest TEXT NOT NULL, state TEXT NOT NULL, reason TEXT NOT NULL,
        run_id TEXT UNIQUE, receipt_id TEXT, readback TEXT NOT NULL,
        PRIMARY KEY(scope,digest))""",
    """CREATE TABLE IF NOT EXISTS meta_sbom_events (
        seq INTEGER PRIMARY KEY, scope TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL,
        digest TEXT, run_id TEXT, reason TEXT NOT NULL, receipt_id TEXT, readback TEXT NOT NULL)""",
    'CREATE INDEX IF NOT EXISTS meta_sbom_events_scope ON meta_sbom_events(scope,seq)',
)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _hash(value):
    return hashlib.sha256(_json(value).encode('utf-8')).hexdigest()


def source_root_bindings(source_root):
    """Match both the resolved path and the configured spelling used by the mission registry."""
    path = Path(source_root)
    return _hash(str(path.resolve())), _hash(str(path))


def _relative(value):
    if (not isinstance(value, str) or not value or '\\' in value or ':' in value
            or PurePosixPath(value).is_absolute() or any(x in ('', '.', '..') for x in value.split('/'))):
        raise ValueError('META_SBOM_INVALID_PATH')
    return value


def _image(image, anchor):
    if type(image) is not dict or set(image) != {'exists', 'kind', 'entries', 'contents'}:
        raise ValueError('META_SBOM_IMAGE_INVALID')
    exists, kind, entries, contents = (image[k] for k in ('exists', 'kind', 'entries', 'contents'))
    if (type(exists) is not bool or type(entries) is not list or type(contents) is not dict or
            (not exists and (kind is not None or entries or contents)) or
            (exists and kind not in ('file','directory'))):
        raise ValueError('META_SBOM_IMAGE_INVALID')
    rows, files = {}, set()
    for item in entries:
        path = _relative(item['path'])
        if (path in rows or (path != anchor and not path.startswith(anchor + '/'))
                or type(item.get('mode')) is not int or not 0 <= item['mode'] <= 0o7777):
            raise ValueError('META_SBOM_IMAGE_TARGET_INVALID')
        if item['kind'] == 'file' and set(item) == {'path','mode','kind','bytes','sha256'}:
            raw = base64.b64decode(contents[path], validate=True)
            if (type(item['bytes']) is not int or len(raw) != item['bytes']
                    or hashlib.sha256(raw).hexdigest() != item['sha256']):
                raise ValueError('META_SBOM_IMAGE_BYTES_CHANGED')
            files.add(path)
        elif item['kind'] != 'directory' or set(item) != {'path','mode','kind'}:
            raise ValueError('META_SBOM_IMAGE_ENTRY_INVALID')
        rows[path] = dict(item)
    if (set(contents) != files or (exists and rows.get(anchor, {}).get('kind') != kind)
            or any(path != anchor and rows.get(path.rpartition('/')[0], {}).get('kind') != 'directory'
                   for path in rows)):
        raise ValueError('META_SBOM_IMAGE_MAP_CHANGED')
    return {'exists': exists, 'kind': kind, 'entries': [rows[p] for p in sorted(rows)]}


def _plain(st):
    return not stat.S_ISLNK(st.st_mode) and not getattr(st, 'st_file_attributes', 0) & 0x400


def _readback(root, manifest, image):
    """Fresh observation of the scoped filesystem; no executor result is an input."""
    anchor = manifest['path']
    try:
        origin = root.lstat()
    except OSError:
        return 'UNKNOWN'
    try:
        if (not _plain(origin) or _hash({'path': str(root), 'device': origin.st_dev, 'inode': origin.st_ino})
                != manifest['source_stamp_digest']):
            return 'UNKNOWN'
        path = root
        for part in anchor.split('/')[:-1]:
            path /= part
            try:
                parent = path.lstat()
            except OSError:
                return 'UNKNOWN'
            if not _plain(parent) or not stat.S_ISDIR(parent.st_mode):
                return 'UNKNOWN'
        if not image['exists']:
            try:
                (root / anchor).lstat()
            except FileNotFoundError:
                return 'CONFIRMED'
            return 'VIOLATION'
        children = {}
        for row in image['entries']:
            parent, _, name = row['path'].rpartition('/')
            children.setdefault(parent, set()).add(name)
        for row in image['entries']:
            path = root / row['path']
            st = path.lstat()
            if not _plain(st):
                return 'VIOLATION'
            if stat.S_IMODE(st.st_mode) != row['mode']:
                return 'VIOLATION'
            if row['kind'] == 'directory':
                if not stat.S_ISDIR(st.st_mode) or set(os.listdir(path)) != children.get(row['path'], set()):
                    return 'VIOLATION'
                continue
            if not stat.S_ISREG(st.st_mode) or st.st_size != row['bytes']:
                return 'VIOLATION'
            flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0)
            with os.fdopen(os.open(path, flags), 'rb') as stream:
                if not os.path.samestat(st, os.fstat(stream.fileno())):
                    return 'UNKNOWN'
                raw = stream.read(row['bytes'] + 1)
            if hashlib.sha256(raw).hexdigest() != row['sha256']:
                return 'VIOLATION'
    except FileNotFoundError:
        return 'VIOLATION' if image['exists'] else 'UNKNOWN'
    except (OSError, ValueError):
        return 'UNKNOWN'
    return 'CONFIRMED'


def pending_project_requests(workspace, source_root, project_id):
    """Match a current operator mandate to its waiting mission and explicit project identity."""
    workspace, root = Path(workspace).resolve(), Path(source_root).resolve()
    scope = _hash([os.path.normcase(str(workspace)), os.path.normcase(str(root))])
    result = {"project_id": project_id, "requests": []}
    with connect_workspace(workspace) as db:
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"meta_sbom_requests", "artifact_registry_artifacts"}.issubset(tables):
            return result
        rows = db.execute("""
            SELECT r.digest, r.manifest, a.id AS mission_id, json_extract(a.document,'$.payload.goal') AS goal,
                   json_extract(a.document,'$.payload.reference.project_id') AS ref_project,
                   json_extract(a.document,'$.payload.bound_subject.ref.project_id') AS selected_project,
                   json_extract(a.document,'$.payload.context.operator_context.project_id') AS context_project,
                   json_extract(c.document,'$.payload.value.operator_context.project_id') AS archived_project
            FROM meta_sbom_requests r
            JOIN artifact_registry_artifacts a
                ON a.id=json_extract(r.manifest,'$.origin.run_id') AND a.kind='PROBLEM_SOLVING_REQUEST'
            LEFT JOIN artifact_registry_artifacts c
                ON c.id=json_extract(a.document,'$.payload.history_carriers.fields.context.value.id')
                AND c.digest=json_extract(a.document,'$.payload.history_carriers.fields.context.value.record_digest')
                AND c.kind='PROBLEM_HISTORY_CHUNK' AND json_extract(c.document,'$.payload.field')='context'
                AND json_extract(c.document,'$.payload.problem_id')=a.id
                AND json_extract(c.document,'$.payload.source_root_binding')=json_extract(a.document,'$.payload.source_root_binding')
            WHERE r.scope=? AND r.kind='EXECUTE' AND r.state='PENDING'
              AND json_extract(r.manifest,'$.origin.kind')='PROBLEM_PUBLICATION'
              AND json_extract(a.document,'$.payload.source_root_binding') IN (?,?)
              AND json_extract(a.document,'$.payload.state')='WAITING_META_SBOM'
              AND json_extract(a.document,'$.payload.deadline_unix')>CAST(strftime('%s','now') AS INTEGER)
              AND json_extract(r.manifest,'$.origin.candidate_digest')=json_extract(a.document,'$.payload.source_publication_wait.candidate_digest')
              AND json_extract(r.manifest,'$.origin.candidate_digest')=json_extract(a.document,'$.payload.publication_candidate.artifact_digest')
              AND EXISTS(SELECT 1 FROM json_each(a.document,'$.payload.source_publication_wait.plans') p
                         WHERE json_extract(p.value,'$.digest')=r.digest AND json_extract(p.value,'$.plan_id')=r.plan_id)
            ORDER BY a.id, r.path, r.digest""", (scope, *source_root_bindings(source_root)))
        for row in rows:
            projects = {row[key] for key in ("ref_project", "selected_project", "context_project", "archived_project") if row[key]}
            if projects != {project_id}:
                continue
            manifest = json.loads(row["manifest"])
            if _hash(manifest) != row["digest"]:
                raise ValueError('META_SBOM_STORED_MANDATE_CHANGED')
            result["requests"].append({"digest": row["digest"], "path": manifest["path"],
                                       "mission_id": row["mission_id"], "goal": (row["goal"] or "")[:160]})
    return result


class MetaSbom:
    def __init__(self, workspace, source_root):
        self.workspace = Path(workspace).resolve()
        self.root = Path(source_root).resolve()
        self._root_bindings = source_root_bindings(source_root)
        self.scope = _hash([os.path.normcase(str(self.workspace)), os.path.normcase(str(self.root))])
        package = Path(__file__).resolve().parent
        self._program_root = package.parents[1] if package.parent.name == 'src' else package
        self._automatic = (self.root == self._program_root or
                           ((self.root / 'run_studio.py').is_file() and
                            (self.root / 'src/lion_studio/server.py').is_file()))
        with connect_workspace(self.workspace) as db:
            db.execute('BEGIN IMMEDIATE')
            for statement in _TABLES:
                db.execute(statement)
            if self._automatic:
                self._enroll(db)
            self._known = self._policy(db) is not None

    def _policy(self, db):
        row = db.execute('SELECT * FROM meta_sbom_scopes WHERE scope=?', (self.scope,)).fetchone()
        if row is None and getattr(self, '_known', False):
            raise ValueError('META_SBOM_PROTECTED_SCOPE_MISSING')
        return row

    def _event(self, db, kind, reason, digest=None, run_id=None, receipt_id=None, readback='NOT_OBSERVED'):
        db.execute("""INSERT INTO meta_sbom_events(scope,at,kind,digest,run_id,reason,receipt_id,readback)
                      VALUES(?,?,?,?,?,?,?,?)""", (self.scope, datetime.now(timezone.utc).isoformat(),
                      kind, digest, run_id, reason, receipt_id, readback))

    def _enroll(self, db):
        inserted = db.execute('INSERT OR IGNORE INTO meta_sbom_scopes VALUES(?,?,0,1)',
                              (self.scope, uuid.uuid4().hex)).rowcount
        if inserted:
            self._event(db, 'ENROLL', 'SOURCE_ROOT_ENROLLED')

    def _alias(self, db, paths):
        """An alternative source root cannot write into a known Studio or enrolled root."""
        enrolled = {row[0] for row in db.execute('SELECT scope FROM meta_sbom_scopes')}
        own_scope = self.scope in enrolled
        enrolled.discard(self.scope)
        if self.root == self._program_root and not enrolled:
            return False
        if (not enrolled and not self.root.is_relative_to(self._program_root)
                and not self._program_root.is_relative_to(self.root)):
            return False
        checked = set()
        for relative in paths:
            target = self.root if relative is None else self.root / _relative(relative)
            if self.root != self._program_root and target.is_relative_to(self._program_root):
                return True
            if not enrolled:
                continue
            for ancestor in (target, *target.parents):
                if ancestor == self.root and own_scope:
                    break
                if ancestor in checked:
                    break
                checked.add(ancestor)
                if ancestor != self.root and _hash([os.path.normcase(str(self.workspace)),
                                                     os.path.normcase(str(ancestor))]) in enrolled:
                    return True
        return False

    def prepare(self, plan, plan_digest, kind, before, after, restored_receipt=None):
        paths = {plan['path']}
        for image in (before, after):
            paths.update(e['path'] for e in image['entries'])
        with connect_workspace(self.workspace) as db:
            policy = self._policy(db)
            alias = self._alias(db, paths)
            if alias:
                self._event(db, 'DENIED', 'META_SBOM_USE_ENROLLED_SOURCE_ROOT')
        if alias:
            raise ValueError('META_SBOM_USE_ENROLLED_SOURCE_ROOT')
        if policy is None:
            return {'protected': False, 'kind': kind, 'digest': None, 'manifest': None, 'paths': sorted(paths)}
        try:
            if (kind not in ('EXECUTE','RESTORE') or _hash(plan) != plan_digest or
                    plan['scope'] != 'SOURCE_ROOT' or plan['source_root'] != str(self.root) or
                    plan['source_stamp']['path'] != str(self.root)):
                raise ValueError('META_SBOM_PLAN_BINDING_CHANGED')
            lhs, rhs = ('before','after') if kind == 'EXECUTE' else ('after','before')
            if before != plan[lhs] or after != plan[rhs] or (
                    (kind == 'EXECUTE' and restored_receipt is not None) or
                    (kind == 'RESTORE' and not (isinstance(restored_receipt, str) and restored_receipt))):
                raise ValueError('META_SBOM_DIRECTION_OR_RECEIPT_CHANGED')
            path = _relative(plan['path'])
            pre, post = _image(before, path), _image(after, path)
            dependencies = sorted(plan.get('dependencies', []), key=lambda d: d['path'])
            if any(set(d) != {'path','sha256'} or not _relative(d['path'])
                   or not _DIGEST.fullmatch(d['sha256']) for d in dependencies):
                raise ValueError('META_SBOM_DEPENDENCY_INVALID')
            prev = {e['path']:e for e in pre['entries'] if e['kind']=='file'}
            next_ = {e['path']:e for e in post['entries'] if e['kind']=='file'}
            changed = sorted(p for p in prev.keys() | next_.keys() if prev.get(p) != next_.get(p))
            manifest = {'schema': SCHEMA, 'scope': policy['identity'], 'kind': kind, 'operation': plan['kind'],
                        'plan_id': plan['plan_id'], 'plan_digest': plan_digest, 'path': path,
                        'source_stamp_digest': _hash(plan['source_stamp']), 'before': pre, 'after': post,
                        'dependencies': dependencies, 'dependency_check': 'CURRENT' if kind == 'EXECUTE' else 'HISTORICAL',
                        'restored_receipt': restored_receipt,
                        'cost': {'changed_files':len(changed),
                                 'before_bytes':sum(e['bytes'] for e in prev.values()),
                                 'after_bytes':sum(e['bytes'] for e in next_.values()),
                                 'write_bytes':sum(next_[p]['bytes'] for p in changed if p in next_)}}
            origin = plan.get('origin', {'kind':'SOURCE_WORKSPACE_MANUAL'})
            if not isinstance(origin, dict) or not isinstance(origin.get('kind'), str):
                raise ValueError('META_SBOM_ORIGIN_INVALID')
            manifest['origin'] = json.loads(_json(origin))
            document = _json(manifest)
            digest = _hash(manifest)
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) and str(exc).startswith('META_SBOM_') else 'META_SBOM_INVALID_IMAGE'
            with connect_workspace(self.workspace) as db:
                self._event(db, 'DENIED', reason)
            raise ValueError(reason) from exc
        with connect_workspace(self.workspace) as db:
            db.execute('BEGIN IMMEDIATE')
            if self._policy(db)['identity'] != policy['identity']:
                raise ValueError('META_SBOM_SCOPE_CHANGED')
            inserted = db.execute("""INSERT OR IGNORE INTO meta_sbom_requests
                (scope,digest,plan_id,kind,path,manifest,state,reason,readback)
                VALUES(?,?,?,?,?,?,'PENDING','OPERATOR_APPROVAL_REQUIRED','NOT_OBSERVED')""",
                (self.scope,digest,plan['plan_id'],kind,path,document)).rowcount
            if inserted:
                self._event(db, 'PENDING', 'OPERATOR_APPROVAL_REQUIRED', digest)
        return {'protected': True, 'kind': kind, 'digest': digest, 'manifest': manifest}

    def _publication_origin(self, db, manifest, *, claiming):
        """Resolve the producer's current mission record before a protected source write."""
        origin = manifest['origin']
        if manifest['kind'] != 'EXECUTE' or origin.get('kind') != 'PROBLEM_PUBLICATION':
            return None
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='artifact_registry_artifacts' AND type='table'").fetchone():
            return 'META_SBOM_ORIGIN_UNKNOWN'
        row = db.execute("""
            SELECT json_extract(document,'$.payload.source_root_binding') AS root,
                   json_extract(document,'$.payload.publication_candidate.artifact_digest') AS candidate,
                   json_extract(document,'$.payload.publication_candidate.artifact_id') AS artifact,
                   json_extract(document,'$.payload.context_digest') AS context,
                   json_extract(document,'$.payload.program.mission_id') AS mission,
                   json_extract(document,'$.payload.program.epoch') AS epoch,
                   json_extract(document,'$.payload.state') AS state,
                   json_extract(document,'$.payload.deadline_unix') AS deadline,
                   json_type(document,'$.payload.source_publication_plans') AS plans_type,
                   EXISTS(SELECT 1 FROM json_each(document,'$.payload.source_publication_plans') p
                          WHERE json_extract(p.value,'$.plan_id')=? AND json_extract(p.value,'$.plan_digest')=?) AS owns_plan
            FROM artifact_registry_artifacts WHERE id=? AND kind='PROBLEM_SOLVING_REQUEST'""",
            (manifest['plan_id'], manifest['plan_digest'], origin.get('run_id'))).fetchone()
        if (row is None or any(row[k] is None for k in ('root','candidate','artifact','context','mission','epoch','state'))
                or not isinstance(row['deadline'], (int, float)) or row['plans_type'] != 'array'):
            return 'META_SBOM_ORIGIN_UNKNOWN'
        if (row['root'] not in self._root_bindings or row['candidate'] != origin.get('candidate_digest')
                or row['artifact'] != origin.get('candidate_artifact_id') or row['mission'] != origin.get('mission_id')
                or row['context'] != origin.get('context_digest')
                or row['epoch'] != origin.get('binding_epoch') or not row['owns_plan']
                or row['deadline'] <= time.time()):
            return 'META_SBOM_ORIGIN_CHANGED'
        if claiming and row['state'] != 'FINISHING':
            return 'META_SBOM_MISSION_NOT_FINISHING'
        return None

    def preflight(self, db, item, *, claiming=False):
        """Check this complete case against current admission state without consuming it."""
        policy = self._policy(db)
        digest = item.get('digest')
        manifest = item.get('manifest')
        paths = item.get('paths', ())
        if manifest:
            paths = [manifest['path'], *(e['path'] for side in ('before','after') for e in manifest[side]['entries'])]
        if self._alias(db, paths):
            return {'allowed': False, 'reason': 'META_SBOM_USE_ENROLLED_SOURCE_ROOT', 'digest': digest}
        if policy is None and not item.get('protected'):
            return {'allowed': True, 'reason': 'UNENROLLED', 'digest': None}
        row = db.execute('SELECT * FROM meta_sbom_requests WHERE scope=? AND digest=?',
                         (self.scope, digest)).fetchone()
        if (policy is None or row is None or not item.get('protected') or
                _hash(item['manifest']) != digest or _json(item['manifest']) != row['manifest'] or
                item['kind'] != row['kind'] or item['manifest']['scope'] != policy['identity']):
            reason = 'META_SBOM_MANDATE_MISMATCH'
        elif policy['paused']:
            reason = 'META_SBOM_PAUSED'
        elif row['state'] == 'APPROVED':
            reason = self._publication_origin(db, manifest, claiming=claiming)
            if reason is None:
                return {'allowed': True, 'reason': 'APPROVED', 'digest': digest}
        else:
            reason = 'META_SBOM_APPROVAL_REQUIRED' if row['state'] == 'PENDING' else 'META_SBOM_' + row['state']
        return {'allowed': False, 'reason': reason, 'digest': digest}

    def claim(self, db, item, run_id):
        """Caller owns a write transaction and commits a refused attempt before returning."""
        if not db.in_transaction:
            raise ValueError('META_SBOM_TRANSACTION_REQUIRED')
        result = self.preflight(db, item, claiming=True)
        digest = result['digest']
        if not result['allowed']:
            self._event(db, 'DENIED', result['reason'], digest, run_id)
            return result
        if digest is None:
            return result
        if not isinstance(run_id, str) or not run_id:
            raise ValueError('META_SBOM_RUN_ID_REQUIRED')
        claimed = db.execute("""UPDATE meta_sbom_requests SET state='CLAIMED',reason='APPROVAL_CONSUMED',run_id=?
                                WHERE scope=? AND digest=? AND state='APPROVED'""",
                             (run_id, self.scope, digest)).rowcount
        if claimed != 1:
            raise ValueError('META_SBOM_CLAIM_CHANGED')
        self._event(db, 'CLAIMED', 'APPROVAL_CONSUMED', digest, run_id)
        return {'allowed': True, 'reason': 'APPROVAL_CONSUMED', 'digest': digest}

    def reject_precondition(self, item, reason):
        """A changed preimage or dependency closes the old mandate without consuming it."""
        if not item.get('protected'):
            return
        if reason not in ('TARGET_PREIMAGE_CHANGED', 'DEPENDENCY_CHANGED', 'SOURCE_INPUT_UNREADABLE'):
            raise ValueError('META_SBOM_PRECONDITION_REASON_INVALID')
        digest = item['digest']
        with connect_workspace(self.workspace) as db:
            db.execute('BEGIN IMMEDIATE')
            if self._policy(db) is None or _hash(item['manifest']) != digest:
                raise ValueError('META_SBOM_MANDATE_MISMATCH')
            db.execute("""UPDATE meta_sbom_requests SET state='STALE',reason=?
                          WHERE scope=? AND digest=? AND state IN ('PENDING','APPROVED')""",
                       (reason, self.scope, digest))
            self._event(db, 'DENIED', reason, digest)

    def finish(self, db, run_id, state, receipt_id=None):
        row = db.execute('SELECT * FROM meta_sbom_requests WHERE scope=? AND run_id=?',
                         (self.scope,run_id)).fetchone()
        if not row:
            return None
        if row['state'] != 'CLAIMED':
            return row['readback'] if row['state'] == state and row['receipt_id'] == receipt_id else 'UNKNOWN'
        manifest = json.loads(row['manifest'])
        if _hash(manifest) != row['digest']:
            raise ValueError('META_SBOM_STORED_MANDATE_CHANGED')
        verdict = 'UNKNOWN'
        if state in ('APPLIED','RESTORED','COMPENSATED'):
            verdict = _readback(self.root,manifest,manifest['before' if state=='COMPENSATED' else 'after'])
        db.execute('UPDATE meta_sbom_requests SET state=?,reason=?,receipt_id=?,readback=? WHERE scope=? AND digest=?',
                   (state,'SOURCE_OWNER_RESULT',receipt_id,verdict,self.scope,row['digest']))
        self._event(db,state,'SOURCE_OWNER_RESULT',row['digest'],run_id,receipt_id,verdict)
        return verdict

    def _status(self, db, request_offset=0, event_offset=0):
        if any(type(offset) is not int or not 0 <= offset <= 2**63 - 1
               for offset in (request_offset, event_offset)):
            raise ValueError('META_SBOM_OFFSET_INVALID')
        policy = self._policy(db)
        request_total = db.execute('SELECT count(*) FROM meta_sbom_requests WHERE scope=?',
                                   (self.scope,)).fetchone()[0]
        event_total = db.execute('SELECT count(*) FROM meta_sbom_events WHERE scope=?',
                                 (self.scope,)).fetchone()[0]
        rows = db.execute("""SELECT digest,plan_id,kind,path,manifest,state,reason,run_id,receipt_id,readback
            FROM meta_sbom_requests WHERE scope=? ORDER BY rowid DESC LIMIT 32 OFFSET ?""",
                          (self.scope, request_offset))
        requests = []
        for row in rows:
            item = dict(row)
            item['manifest'] = json.loads(item['manifest'])
            if _hash(item['manifest']) != item['digest']:
                raise ValueError('META_SBOM_STORED_MANDATE_CHANGED')
            requests.append(item)
        events = db.execute("""SELECT seq,at,kind,digest,run_id,reason,receipt_id,readback
            FROM meta_sbom_events WHERE scope=? ORDER BY seq DESC LIMIT 100 OFFSET ?""",
                            (self.scope, event_offset))
        return {'protected':policy is not None,'paused':bool(policy and policy['paused']),
                'generation':policy['generation'] if policy else 0,'requests':requests,
                'events':[dict(e) for e in events], 'observation':'LOCAL_UNSIGNED_FILESYSTEM_READBACK',
                'request_offset':request_offset,'event_offset':event_offset,
                'request_total':request_total,'event_total':event_total}

    def status(self, request_offset=0, event_offset=0):
        with connect_workspace(self.workspace) as db:
            db.execute('BEGIN')
            return self._status(db, request_offset, event_offset)

    def control(self, action, digest=None, expected_generation=None):
        if action not in ('enroll','approve','revoke','pause','resume'):
            raise ValueError('META_SBOM_CONTROL_ACTION_INVALID')
        with connect_workspace(self.workspace) as db:
            db.execute('BEGIN IMMEDIATE')
            policy = self._policy(db)
            if type(expected_generation) is not int or expected_generation != (policy['generation'] if policy else 0):
                raise ValueError('META_SBOM_STALE_GENERATION')
            if action in ('approve','revoke'):
                if not isinstance(digest,str) or not _DIGEST.fullmatch(digest):
                    raise ValueError('META_SBOM_REQUEST_DIGEST_REQUIRED')
            elif digest is not None:
                raise ValueError('META_SBOM_UNEXPECTED_DIGEST')
            if action == 'enroll':
                if policy is None and self._alias(db, (None,)):
                    raise ValueError('META_SBOM_USE_ENROLLED_SOURCE_ROOT')
                self._enroll(db)
            elif policy is None:
                raise ValueError('META_SBOM_SCOPE_NOT_ENROLLED')
            elif action in ('pause','resume'):
                paused = int(action=='pause')
                if policy['paused'] != paused:
                    db.execute('UPDATE meta_sbom_scopes SET paused=?,generation=generation+1 WHERE scope=?',
                               (paused,self.scope))
                    if paused:
                        db.execute("""UPDATE meta_sbom_requests SET state='PENDING',reason='PAUSE_INVALIDATED_APPROVAL'
                                      WHERE scope=? AND state='APPROVED'""",(self.scope,))
                    self._event(db,action.upper(),'OPERATOR_CONTROL')
            else:
                row = db.execute('SELECT state,manifest FROM meta_sbom_requests WHERE scope=? AND digest=?',
                                 (self.scope,digest)).fetchone()
                if not row or _hash(json.loads(row['manifest'])) != digest:
                    raise ValueError('META_SBOM_REQUEST_NOT_FOUND_OR_CHANGED')
                if action=='approve' and policy['paused']:
                    raise ValueError('META_SBOM_PAUSED')
                legal = ('PENDING',) if action=='approve' else ('PENDING','APPROVED')
                if row['state'] not in legal:
                    raise ValueError('META_SBOM_REQUEST_STATE_'+row['state'])
                state = 'APPROVED' if action=='approve' else 'REVOKED'
                db.execute('UPDATE meta_sbom_requests SET state=?,reason=? WHERE scope=? AND digest=?',
                           (state,'OPERATOR_CONTROL',self.scope,digest))
                db.execute('UPDATE meta_sbom_scopes SET generation=generation+1 WHERE scope=?',(self.scope,))
                self._event(db,state,'OPERATOR_CONTROL',digest)
            result = self._status(db)
        self._known = result['protected']
        return result
