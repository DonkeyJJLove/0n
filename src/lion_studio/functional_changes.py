"""Coordinate existing source plans for one pinned functional snapshot.

SourceWorkspace remains the effect, lock, receipt and recovery owner. Bundles
are ordinary versioned registry artifacts, with explicit partial outcomes.
There is no cross-file/repository atomicity or new execution scheduler here.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from uuid import uuid4

from .artifact_registry import ArtifactRegistry
from .source_workspace import SourceWorkspace, SourceConflict, SourceMandateRequired
from .store import ConflictError, digest, now

SCHEMA = 'lion.functional-change-bundle/v1'
KIND = 'FUNCTIONAL_CHANGE_BUNDLE'
MAX_CHANGES = 16


class FunctionalChanges:
    def __init__(self, workspace, source_root):
        if source_root is None:
            raise ValueError('FUNCTIONAL_SOURCE_ROOT_REQUIRED')
        self.workspace = Path(workspace).resolve()
        self.root = Path(source_root).resolve()
        self.registry = ArtifactRegistry(workspace)
        self.source = SourceWorkspace(workspace, source_root)

    def dispatch(self, operation, args=None):
        args = {} if args is None else args
        allowed = {
            'changes.plan': {'snapshot_id', 'changes', 'title'},
            'changes.get': {'id'}, 'changes.list': {'snapshot_id'},
            'changes.execute': {'id', 'expected_revision'},
            'changes.restore': {'id', 'expected_revision'},
            'changes.reconcile': {'id', 'expected_revision'},
        }
        if operation not in allowed or type(args) is not dict or set(args) - allowed[operation]:
            raise ValueError('FUNCTIONAL_CHANGE_ARGUMENTS')
        result = getattr(self, operation.split('.')[1])(**args)
        if operation in {'changes.execute', 'changes.restore', 'changes.reconcile'}:
            from .functional_operations import observe_source_change
            bundle = result.get('bundle', {})
            observation = {'paths': [step['path'] for step in bundle.get('steps', [])],
                           'bundle_id': bundle.get('id'), 'kind': operation,
                           'status': bundle.get('status')}
            result = {**result, 'compatibility': observe_source_change(self.workspace, self.root, observation)}
        return result

    def _get(self, id):
        artifact = self.registry.get(id)['artifact']
        if artifact['kind'] != KIND or artifact.get('payload', {}).get('schema') != SCHEMA:
            raise ValueError('FUNCTIONAL_CHANGE_BUNDLE_REQUIRED')
        if artifact['payload'].get('source_root_binding') != digest(str(self.root)):
            raise ConflictError('FUNCTIONAL_CHANGE_SOURCE_ROOT_CHANGED')
        return artifact

    @staticmethod
    def _result(artifact):
        return {'schema': SCHEMA, 'bundle': {**deepcopy(artifact['payload']),
                'id': artifact['id'], 'revision': artifact['revision'],
                'artifact_digest': artifact['digest']}, 'runtime_effect': 'NONE'}

    def get(self, id):
        return self._result(self._get(id))

    def list(self, snapshot_id=None):
        page = self.registry.query(kind=KIND, limit=500)
        rows = page['items']
        items = [self._result(self._get(row['id']))['bundle'] for row in rows]
        if snapshot_id:
            items = [item for item in items if item['snapshot_ref']['id'] == snapshot_id]
        return {'schema': SCHEMA, 'items': items, 'total': len(items),
                'truncated': page.get('total', len(rows)) > len(rows),
                'qualification': 'MAX500_RECENT_REGISTRY_BUNDLES_FILTERED_BY_SNAPSHOT', 'runtime_effect': 'NONE'}

    def _write(self, artifact, payload):
        return self.registry.put({'id': artifact['id'], 'payload': payload}, artifact['revision'])['artifact']

    def plan(self, snapshot_id, changes, title='Zmiana funkcjonalności'):
        from .operational_spaces import OperationalSpaces
        if not isinstance(title, str) or not title.strip() or len(title) > 250:
            raise ValueError('FUNCTIONAL_CHANGE_TITLE')
        if type(changes) is not list or not 1 <= len(changes) <= MAX_CHANGES:
            raise ValueError('FUNCTIONAL_CHANGE_MAX16')
        spaces = OperationalSpaces(self.workspace, self.root)
        snapshot = spaces.dispatch('snapshot', {'snapshot_id': snapshot_id})['snapshot']
        steps, paths, prepared = [], set(), []
        # Validate the full input before creating any owner plans.
        identity = 'functional-change-bundle:' + uuid4().hex
        origin = {'kind': 'FUNCTIONAL_CHANGE_BUNDLE', 'bundle_ref': identity,
                  'snapshot_id': snapshot_id, 'snapshot_digest': snapshot['digest']}
        for change in changes:
            if type(change) is not dict or set(change) != {'artifact_id', 'content'} or not isinstance(change['content'], str):
                raise ValueError('FUNCTIONAL_CHANGE_SHAPE')
            reading = spaces.dispatch('snapshot-source', {'snapshot_id': snapshot_id, 'artifact_id': change['artifact_id']})['read']
            if not reading.get('source_root') or Path(reading['source_root']).resolve() != self.root:
                raise SourceConflict('FUNCTIONAL_CHANGE_FOREIGN_SOURCE_ROOT')
            path = reading['path']
            if path in paths:
                raise ValueError('FUNCTIONAL_CHANGE_DUPLICATE_TARGET')
            paths.add(path)
            current = self.source.read(path)
            if current.get('sha256') != reading['sha256']:
                raise SourceConflict('FUNCTIONAL_CHANGE_BASELINE_STALE: ' + path)
            prepared.append((change, reading))
        for change, reading in prepared:
            owner = self.source.plan('replace_text', reading['path'], reading['sha256'], content=change['content'], origin=origin)
            steps.append({'artifact_id': change['artifact_id'], 'path': reading['path'],
                          'expected_sha256': reading['sha256'], 'plan_id': owner['plan_id'],
                          'plan_digest': owner['plan_digest'], 'preview': owner['preview']})
        payload = {'schema': SCHEMA, 'title': title, 'created_at': now(), 'status': 'PLANNED',
                   'snapshot_ref': {'id': snapshot['id'], 'digest': snapshot['digest']},
                   'source_root_binding': digest(str(self.root)), 'steps': steps,
                   'receipts': [], 'restore_receipts': [], 'errors': [],
                   'atomicity': 'SEQUENTIAL_OWNER_PLANS_NOT_GLOBAL_ATOMIC',
                   'authority': 'EXISTING_SOURCE_WORKSPACE', 'execution_requested': False}
        artifact = self.registry.put({'identity_ref': identity,
                    'name': title, 'kind': KIND, 'scope': 'CANDIDATE', 'description':
                    'Pakiet istniejących planów źródłowych; wykonanie i restore wymagają osobnej operacji.',
                    'metadata': {'functional_snapshot_id': snapshot['id'],
                                 'functionality_id': snapshot.get('functionality_id')}, 'payload': payload}, 0)['artifact']
        return self._result(artifact)

    def _preflight(self, bundle, restoring=False):
        receipts = {r['plan_id']: r for r in bundle['receipts']}
        restored = {r.get('restored_receipt') for r in bundle['restore_receipts']}
        for step in bundle['steps']:
            plan, _ = self.source._load_plan(step['plan_id'], step['plan_digest'])
            if restoring or step['plan_id'] in receipts:
                if step['plan_id'] in receipts:
                    image = plan['before'] if restoring and receipts[step['plan_id']]['receipt_id'] in restored else plan['after']
                    self.source._assert_state(plan, image)
            else:
                self.source._assert_state(plan, plan['before'])
                self.source._assert_dependencies(plan)

    @staticmethod
    def _expected(artifact, expected_revision):
        if type(expected_revision) is not int or artifact['revision'] != expected_revision:
            raise ConflictError('FUNCTIONAL_CHANGE_STALE_REVISION')

    def _waiting(self, artifact, body, restoring=False, force=False):
        if restoring:
            completed = {r['restored_receipt'] for r in body['restore_receipts']}
            pending = [r for r in reversed(body['receipts']) if r['receipt_id'] not in completed]
        else:
            completed = {r['plan_id'] for r in body['receipts']}
            pending = [step for step in body['steps'] if step['plan_id'] not in completed]
        decisions = self.source.publication_preflight(pending, restoring=restoring)
        if not force and all(row['allowed'] for row in decisions):
            return None
        operation = 'RESTORE' if restoring else 'EXECUTE'
        if restoring:
            status = 'RESTORE_PARTIAL' if completed else ('APPLIED' if len(body['steps']) == len(body['receipts']) else 'PARTIAL')
        else:
            status = 'PARTIAL' if completed else 'PLANNED'
        body.update(status=status, errors=[], meta_sbom_wait={
            'operation': operation, 'reason': 'META_SBOM_OPERATOR_REVIEW', 'plans': decisions})
        return self._result(self._write(artifact, body))

    def execute(self, id, expected_revision):
        artifact = self._get(id)
        self._expected(artifact, expected_revision)
        body = deepcopy(artifact['payload'])
        if body['status'] == 'APPLIED':
            self._preflight(body)
            return {**self._result(artifact), 'idempotent': True}
        if body['status'] not in {'PLANNED', 'PARTIAL'}:
            raise ConflictError('FUNCTIONAL_CHANGE_RECONCILE_OR_REPLAN_REQUIRED')
        wait = self._waiting(artifact, body)
        if wait is not None: return wait
        self._preflight(body)
        body.pop('meta_sbom_wait', None)
        body.update(status='RUNNING', execution_requested=True, errors=[])
        artifact = self._write(artifact, body)  # compare-and-swap claims this run
        done = {r['plan_id'] for r in body['receipts']}
        for step in body['steps']:
            if step['plan_id'] in done:
                continue
            try:
                receipt = self.source.execute(step['plan_id'], step['plan_digest'])
                if receipt.get('current_matches_recorded_postimage') is False:
                    raise SourceConflict('FUNCTIONAL_CHANGE_FOREIGN_POSTIMAGE')
                body['receipts'].append(receipt)
                artifact = self._write(artifact, body)
            except SourceMandateRequired:
                return self._waiting(artifact, body, force=True)
            except Exception as exc:
                body.update(status='INTERRUPTED',
                            errors=[{'path': step['path'], 'error': str(exc)}])
                artifact = self._write(artifact, body)
                return {**self._result(artifact), 'runtime_effect': 'UNKNOWN_RECONCILE_REQUIRED'}
        body['status'] = 'APPLIED'
        artifact = self._write(artifact, body)
        return {**self._result(artifact), 'runtime_effect': 'SOURCE_CHANGED'}

    def reconcile(self, id, expected_revision):
        artifact = self._get(id)
        self._expected(artifact, expected_revision)
        body = deepcopy(artifact['payload'])
        # Read all receipts using the owner's paginated API, never infer success
        # merely from matching file contents.
        receipts, offset = [], 0
        while True:
            page = self.source.receipts(offset=offset, limit=500)
            receipts.extend(page['items'])
            if len(page['items']) < 500:
                break
            offset += 500
        by_plan = {r['plan_id']: r for r in receipts if r.get('kind') == 'EXECUTE'}
        restored = {r.get('restored_receipt'): r for r in receipts if r.get('kind') == 'RESTORE'}
        body['receipts'], body['restore_receipts'], body['errors'] = [], [], []
        for step in body['steps']:
            receipt = by_plan.get(step['plan_id'])
            if receipt and receipt['plan_digest'] != step['plan_digest']:
                raise ConflictError('FUNCTIONAL_CHANGE_RECEIPT_PIN_MISMATCH')
            if receipt:
                if receipt.get('meta_sbom_digest') and receipt.get('meta_readback') != 'CONFIRMED':
                    body['errors'].append({'path': step['path'], 'error': 'FUNCTIONAL_CHANGE_META_READBACK_UNCONFIRMED'})
                body['receipts'].append(receipt)
                if receipt['receipt_id'] in restored:
                    restore = restored[receipt['receipt_id']]
                    if restore.get('meta_sbom_digest') and restore.get('meta_readback') != 'CONFIRMED':
                        body['errors'].append({'path': step['path'], 'error': 'FUNCTIONAL_CHANGE_META_RESTORE_UNCONFIRMED'})
                    body['restore_receipts'].append(restore)
            plan, _ = self.source._load_plan(step['plan_id'], step['plan_digest'])
            expected = plan['before'] if not receipt or receipt['receipt_id'] in restored else plan['after']
            try:
                self.source._assert_state(plan, expected)
            except SourceConflict as exc:
                body['errors'].append({'path': step['path'], 'error': str(exc)})
        if body['errors']:
            body['status'] = 'NEEDS_REVIEW'
        elif body['restore_receipts']:
            body['status'] = 'RESTORED' if len(body['restore_receipts']) == len(body['receipts']) else 'RESTORE_PARTIAL'
        elif len(body['receipts']) == len(body['steps']):
            body['status'] = 'APPLIED'
        else:
            body['status'] = 'PARTIAL' if body['receipts'] else 'PLANNED'
        artifact = self._write(artifact, body)
        return self._result(artifact)

    def restore(self, id, expected_revision):
        artifact = self._get(id)
        self._expected(artifact, expected_revision)
        body = deepcopy(artifact['payload'])
        if body['status'] == 'RESTORED':
            for step in body['steps']:
                plan, _ = self.source._load_plan(step['plan_id'], step['plan_digest'])
                self.source._assert_state(plan, plan['before'])
            return {**self._result(artifact), 'idempotent': True}
        if body['status'] not in {'APPLIED', 'PARTIAL', 'RESTORE_PARTIAL'}:
            raise ConflictError('FUNCTIONAL_CHANGE_RECONCILE_REQUIRED')
        if not body['receipts']:
            raise ValueError('FUNCTIONAL_CHANGE_NO_EFFECT_TO_RESTORE')
        wait = self._waiting(artifact, body, restoring=True)
        if wait is not None: return wait
        self._preflight(body, restoring=True)
        body.pop('meta_sbom_wait', None)
        body.update(status='RESTORING', errors=[])
        artifact = self._write(artifact, body)
        restored = {r.get('restored_receipt') for r in body['restore_receipts']}
        for receipt in reversed(body['receipts']):
            if receipt['receipt_id'] in restored:
                continue
            try:
                result = self.source.restore(receipt['receipt_id'], receipt['receipt_digest'])
                if result.get('current_matches_recorded_postimage') is False:
                    raise SourceConflict('FUNCTIONAL_CHANGE_FOREIGN_RESTORED_POSTIMAGE')
                body['restore_receipts'].append(result)
                artifact = self._write(artifact, body)
            except SourceMandateRequired:
                return self._waiting(artifact, body, restoring=True, force=True)
            except Exception as exc:
                body.update(status='RESTORE_PARTIAL', errors=[{'path': receipt['path'], 'error': str(exc)}])
                artifact = self._write(artifact, body)
                return {**self._result(artifact), 'runtime_effect': 'PARTIAL_RESTORE'}
        body['status'] = 'RESTORED'
        artifact = self._write(artifact, body)
        return {**self._result(artifact), 'runtime_effect': 'SOURCE_RESTORED'}
