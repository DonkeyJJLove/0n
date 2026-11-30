"""Explicit compatibility rules and evidence-qualified tasks in ArtifactRegistry.

Evaluation observes pinned files and declared graph records. It never launches a
command or infers a test result from a file. SourceWorkspace remains the source
read/effect/receipt owner; this module is neither a watcher nor a scheduler.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from .artifact_core.safety import canonical as safe_json
from .artifact_registry import ArtifactRegistry
from .source_workspace import SourceWorkspace, SourceError
from .store import ConflictError, digest, now
from .workspace_db import connect_workspace

SCHEMA = 'lion.compatibility-tasks/v1'
RULE_KIND, TASK_KIND = 'COMPATIBILITY_RULE', 'COMPATIBILITY_TASK'
EVENTS = {'SOURCE_CHANGED', 'ARTIFACT_CHANGED', 'RELATION_CHANGED'}
TASK_KINDS = {'TEST', 'DOCUMENTATION', 'CONTRACT', 'REVIEW', 'GENERATION'}
TASK_STATUSES = {'OPEN', 'IN_PROGRESS', 'DONE', 'WAIVED'}
MAX_RULES, MAX_TASKS, MAX_EVENTS = 500, 500, 2000


def _copy(value):
    return json.loads(safe_json(value, max_bytes=2 * 1024 * 1024, max_nodes=50000))


def _text(value, field, maximum=4096, empty=False):
    if type(value) is not str or len(value) > maximum or '\0' in value or (not empty and not value.strip()):
        raise ValueError('COMPATIBILITY_TEXT: ' + field)
    return value


def _integer(value, field, low=0, high=10000000):
    if type(value) is not int or not low <= value <= high:
        raise ValueError('COMPATIBILITY_INTEGER: ' + field)
    return value


def _result(**fields):
    return {'schema': SCHEMA, **fields, 'runtime_effect': 'NONE', 'authority_effect': 'NONE',
            'execution': 'EXISTING_EXECUTION_OWNERS_ONLY_NO_COMMANDS_STARTED'}


class CompatibilityTasks:
    def __init__(self, workspace, source_root):
        if source_root is None:
            raise ValueError('COMPATIBILITY_SOURCE_ROOT_REQUIRED')
        self.workspace = Path(workspace).resolve()
        self.source = SourceWorkspace(workspace, source_root)
        self.root = self.source.root
        self.binding = digest(str(self.root))
        self.registry = ArtifactRegistry(workspace)

    def dispatch(self, operation, args=None):
        args = _copy({} if args is None else args)
        allowed = {
            'compatibility.save-rule': {'rule', 'expected_revision'},
            'compatibility.rules': {'artifact_id'},
            'compatibility.evaluate': {'snapshot_id', 'artifact_id', 'intent', 'generation', 'proposed_changes', 'persist'},
            'compatibility.observe': {'paths', 'receipt'},
            'compatibility.tasks': {'artifact_id', 'snapshot_id', 'status'},
            'compatibility.update-task': {'id', 'expected_revision', 'status', 'evidence'},
        }
        if operation not in allowed or type(args) is not dict or set(args) - allowed[operation]:
            raise ValueError('COMPATIBILITY_ARGUMENTS')
        return getattr(self, operation.split('.')[1].replace('-', '_'))(**args)

    def _artifact(self, identifier):
        record = self.registry.get(_text(identifier, 'artifact_id'))
        if 'artifact' not in record:
            raise ValueError('COMPATIBILITY_ARTIFACT_REQUIRED')
        return record['artifact']

    def _path(self, value):
        value = _text(value, 'path', 2048)
        self.source._path(value)  # the existing fixed-root path/symlink policy
        return value

    @staticmethod
    def _view(record):
        return {**deepcopy(record['payload']), 'id': record['id'], 'revision': record['revision'],
                'digest': record['digest'], 'name': record['name']}

    def _owned(self, identifier, kind):
        record = self._artifact(identifier)
        if record['kind'] != kind or record.get('payload', {}).get('schema') != SCHEMA:
            raise ValueError('COMPATIBILITY_KIND_REQUIRED')
        if record['payload'].get('source_root_binding') != self.binding:
            raise ConflictError('COMPATIBILITY_FOREIGN_SOURCE_ROOT')
        return record

    def _rows(self, kind, maximum):
        with connect_workspace(self.workspace) as db:
            rows = db.execute("SELECT * FROM artifact_registry_artifacts WHERE kind=? AND status='ACTIVE' ORDER BY updated_at DESC,id LIMIT ?", (kind, maximum + 1)).fetchall()
            result = [{**self.registry._decode(row), 'digest': row['digest']} for row in rows[:maximum]]
        return [r for r in result if r.get('payload', {}).get('source_root_binding') == self.binding], len(rows) > maximum

    def save_rule(self, rule, expected_revision=0):
        raw = _copy(rule)
        if type(raw) is not dict or set(raw) - {'id', 'name', 'description', 'enabled', 'artifact_ids', 'paths', 'relation_kinds', 'events', 'tasks'}:
            raise ValueError('COMPATIBILITY_RULE_FIELDS')
        _integer(expected_revision, 'expected_revision')
        name = _text(raw.get('name'), 'name', 250)
        description = _text(raw.get('description', ''), 'description', 10000, True)
        enabled = raw.get('enabled', True)
        if type(enabled) is not bool:
            raise ValueError('COMPATIBILITY_RULE_ENABLED')
        selectors = {}
        for key in ('artifact_ids', 'paths', 'relation_kinds'):
            values = raw.get(key, [])
            if type(values) is not list or len(values) > 100:
                raise ValueError('COMPATIBILITY_RULE_SELECTOR')
            if key == 'artifact_ids':
                selectors[key] = sorted({self._artifact(value)['id'] for value in values})
            elif key == 'paths':
                selectors[key] = sorted({self._path(value) for value in values})
            else:
                selectors[key] = sorted({_text(value, key, 250) for value in values})
        if not any(selectors.values()):
            raise ValueError('COMPATIBILITY_RULE_EXPLICIT_SELECTOR_REQUIRED')
        events = raw.get('events', ['SOURCE_CHANGED', 'ARTIFACT_CHANGED', 'RELATION_CHANGED'])
        if type(events) is not list or not events or any(type(v) is not str or v not in EVENTS for v in events):
            raise ValueError('COMPATIBILITY_RULE_EVENTS')
        templates = raw.get('tasks')
        if type(templates) is not list or not 1 <= len(templates) <= 16:
            raise ValueError('COMPATIBILITY_RULE_TASKS_1_TO_16')
        tasks, keys = [], set()
        for task in templates:
            if type(task) is not dict or set(task) - {'key', 'title', 'kind', 'description', 'target_artifact_id', 'target_path'}:
                raise ValueError('COMPATIBILITY_TASK_TEMPLATE_FIELDS')
            key = _text(task.get('key'), 'task.key', 100)
            if key in keys or task.get('kind') not in TASK_KINDS:
                raise ValueError('COMPATIBILITY_TASK_TEMPLATE_KIND_OR_KEY')
            keys.add(key)
            item = {'key': key, 'title': _text(task.get('title'), 'task.title', 500), 'kind': task['kind'],
                    'description': _text(task.get('description', ''), 'task.description', 10000, True)}
            if task.get('target_artifact_id') is not None:
                item['target_artifact_id'] = self._artifact(task['target_artifact_id'])['id']
            if task.get('target_path') is not None:
                item['target_path'] = self._path(task['target_path'])
            tasks.append(item)
        previous = self._owned(raw['id'], RULE_KIND) if raw.get('id') else None
        if previous and previous['revision'] != expected_revision:
            raise ConflictError('COMPATIBILITY_RULE_STALE_REVISION')
        if not previous and expected_revision:
            raise ConflictError('COMPATIBILITY_RULE_STALE_REVISION')
        identifier = previous['id'] if previous else 'compatibility-rule:' + uuid4().hex
        payload = {'schema': SCHEMA, 'source_root_binding': self.binding, 'description': description,
                   'enabled': enabled, **selectors, 'events': sorted(set(events)), 'tasks': tasks,
                   'selector_policy': 'ANY_EXPLICIT_ARTIFACT_OR_EXACT_PATH_OR_RELATION_KIND',
                   'evidence_policy': 'TASK_PRESENCE_IS_NOT_A_TEST_RESULT'}
        record = self.registry.put({'id': identifier, 'identity_ref': identifier, 'name': name,
                    'kind': RULE_KIND, 'scope': 'CANDIDATE', 'description': description, 'payload': payload}, expected_revision)['artifact']
        return _result(rule=self._view(record))

    def _source_descriptor(self, artifact):
        metadata = artifact.get('metadata', {})
        descriptor = metadata.get('source_workspace', {}) if type(metadata) is dict else {}
        if not descriptor:
            payload = artifact.get('payload', {})
            if type(payload) is dict:
                studio = payload.get('studio_artifact', {})
                nested = studio.get('metadata', {}) if type(studio) is dict else {}
                descriptor = nested.get('source_workspace', {}) if type(nested) is dict else {}
        return descriptor if type(descriptor) is dict else {}

    def rules(self, artifact_id=None):
        selected = self._artifact(artifact_id) if artifact_id is not None else None
        rows, truncated = self._rows(RULE_KIND, MAX_RULES)
        items = [self._view(row) for row in rows]
        if selected:
            path = self._source_descriptor(selected).get('path')
            related = {r['kind'] for r in self.registry.neighbors(selected['id'], depth=1, limit=300)['items']}
            items = [r for r in items if selected['id'] in r['artifact_ids'] or (path and path in r['paths']) or related.intersection(r['relation_kinds'])]
        return _result(items=items, total=len(items), truncated=truncated,
                       qualification='FIXED_ROOT_RULES_MAX500_MOST_RECENT')

    def _source_state(self, source):
        root = source.get('source_root')
        if not root or Path(root).resolve() != self.root:
            return {'status': 'FOREIGN_OR_UNRESOLVED_ROOT', 'sha256': None}
        path = self._path(source.get('path'))
        try:
            if not self.source._path(path).exists():
                return {'status': 'MISSING', 'sha256': None}
            data = self.source._file(path)
            return {'status': 'OBSERVED', 'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)}
        except FileNotFoundError:
            return {'status': 'MISSING', 'sha256': None}
        except (OSError, SourceError) as exc:
            return {'status': 'UNAVAILABLE', 'sha256': None, 'reason': str(exc)[:500]}

    def _relation_state(self, identifier):
        try:
            relation = self.registry.get_relation(identifier)['relation']
        except KeyError:
            return None
        return {key: relation.get(key, True if key == 'present' else None)
                for key in ('revision', 'digest', 'status', 'present')}

    @staticmethod
    def _event(kind, artifact_id, before, after, **fields):
        body = {'change_kind': kind, 'artifact_id': artifact_id, 'before': before, 'after': after, **fields}
        return {**body, 'id': 'compatibility-event:' + digest(body)}

    def _observe(self, snapshot, artifact_id=None, paths=None):
        members = snapshot['members']
        canonical_id = self._artifact(artifact_id)['id'] if artifact_id is not None else None
        member_ids = {m['artifact_id'] for m in members}
        if canonical_id and canonical_id not in member_ids:
            raise ValueError('COMPATIBILITY_ARTIFACT_NOT_IN_SNAPSHOT')
        selected = {canonical_id} if canonical_id else member_ids
        if paths is not None:
            selected = selected.intersection(m['artifact_id'] for m in members
                if m.get('source', {}).get('path') in paths)
        events, gaps = [], []
        for member in members:
            aid = member['artifact_id']
            if aid not in selected:
                continue
            current = self._artifact(aid)
            before = {'revision': member['revision'], 'digest': member['digest'], 'status': member['artifact'].get('status', 'ACTIVE')}
            after = {key: current[key] for key in ('revision', 'digest', 'status')}
            if before != after:
                events.append(self._event('ARTIFACT_CHANGED', aid, before, after, basis='REGISTRY_REVISION_OBSERVATION'))
            source = member.get('source')
            if not source:
                continue
            current_source = self._source_state(source)
            if current_source['status'] not in {'OBSERVED', 'MISSING'} or not source.get('sha256'):
                gaps.append({'artifact_id': aid, 'path': source.get('path'), **current_source})
                continue
            before_source = {'sha256': source['sha256'], 'status': 'OBSERVED'}
            after_source = {key: current_source[key] for key in ('sha256', 'status')}
            if before_source != after_source:
                events.append(self._event('SOURCE_CHANGED', aid, before_source, after_source,
                    path=source['path'], source_root=source['source_root'], artifact_pin=after,
                    basis='OBSERVED_SOURCE_BYTES'))
        # Compare the same bounded declaration classes as the immutable baseline.
        # Candidates/proposals remain candidates/proposals, never runtime events.
        from .operational_spaces import OperationalSpaces
        profile = snapshot['profile']
        baseline = {r['id']: r for r in snapshot['relations']}
        with connect_workspace(self.workspace) as db:
            rows = db.execute("SELECT * FROM artifact_registry_relations WHERE status='ACTIVE' AND present=1 ORDER BY id LIMIT 20001").fetchall()
            current_relations = [{**self.registry._decode(r), 'digest': r['digest']} for r in rows[:20000]]
        if len(rows) > 20000:
            gaps.append({'status': 'RELATION_INDEX_LIMIT', 'limit': 20000})
        current_edges = {r['id']: r for r in current_relations if r['source'] in member_ids and r['target'] in member_ids
                         and OperationalSpaces._edge_class(r) == 'ACCEPTED_DECLARATION'
                         and (not profile['relation_kinds'] or r['kind'] in profile['relation_kinds'])}
        for rid in sorted(set(baseline) | set(current_edges)):
            old, new = baseline.get(rid), current_edges.get(rid)
            edge = new or old
            affected = sorted({edge['source'], edge['target']})
            if not selected.intersection(affected):
                continue
            before = {key: old[key] for key in ('revision', 'digest')} if old else None
            after = {key: new[key] for key in ('revision', 'digest')} if new else None
            if before != after:
                aid = canonical_id or edge['source']
                events.append(self._event('RELATION_CHANGED', aid, before, after, relation_id=rid,
                    relation_kind=edge['kind'], affected_artifact_ids=affected,
                    observed_relation_state=self._relation_state(rid), basis='DECLARED_RELATION_REVISION'))
        if snapshot['coverage'].get('truncated'):
            gaps.append({'status': 'BASELINE_SCOPE_TRUNCATED'})
        return sorted(events, key=lambda event: event['id']), gaps, member_ids

    @staticmethod
    def _matches(rule, event):
        affected = set(event.get('affected_artifact_ids', [])) | {event['artifact_id']}
        return event['change_kind'] in rule['events'] and bool(
            affected.intersection(rule['artifact_ids']) or event.get('path') in rule['paths'] or
            event.get('relation_kind') in rule['relation_kinds'])

    def evaluate(self, snapshot_id, artifact_id=None, intent='AS_IS', generation=0, proposed_changes=None, persist=True, *, _paths=None):
        from .operational_spaces import OperationalSpaces
        if intent not in {'AS_IS', 'TARGET', 'GENERATION'} or type(persist) is not bool:
            raise ValueError('COMPATIBILITY_EVALUATION_STATE')
        _integer(generation, 'generation', 0, 100000)
        if intent == 'AS_IS' and generation:
            raise ValueError('COMPATIBILITY_GENERATION_REQUIRES_PLANNED_INTENT')
        snapshot = OperationalSpaces(self.workspace, self.root).snapshot(snapshot_id)['snapshot']
        events, gaps, members = self._observe(snapshot, artifact_id, _paths)
        proposed_changes = [] if proposed_changes is None else _copy(proposed_changes)
        if type(proposed_changes) is not list or len(proposed_changes) > 100 or (proposed_changes and intent == 'AS_IS'):
            raise ValueError('COMPATIBILITY_PROPOSED_CHANGES_REQUIRE_PLANNED_INTENT')
        selected_id = self._artifact(artifact_id)['id'] if artifact_id else None
        for proposed in proposed_changes:
            if type(proposed) is not dict or set(proposed) != {'artifact_id', 'change_kind', 'description'} or proposed.get('change_kind') not in EVENTS:
                raise ValueError('COMPATIBILITY_PROPOSED_CHANGE_SHAPE')
            aid = self._artifact(proposed['artifact_id'])['id']
            if aid not in members or (selected_id and aid != selected_id):
                raise ValueError('COMPATIBILITY_PROPOSED_ARTIFACT_NOT_IN_SELECTION')
            description = _text(proposed['description'], 'proposed.description', 10000)
            member = next(m for m in snapshot['members'] if m['artifact_id'] == aid)
            fields = {'basis': 'PROPOSED_CHANGE_NOT_OBSERVED', 'proposal': description}
            if proposed['change_kind'] == 'SOURCE_CHANGED' and member.get('source'):
                fields['path'] = member['source']['path']
            events.append(self._event(proposed['change_kind'], aid, None, None, **fields))
        events = sorted({event['id']: event for event in events}.values(), key=lambda event: event['id'])
        omitted_events = max(0, len(events) - MAX_EVENTS)
        events = events[:MAX_EVENTS]
        rules_page = self.rules()
        rules = [r for r in rules_page['items'] if r['enabled']]
        items, matched, omitted_tasks = [], set(), 0
        for event in events:
            for rule in rules:
                if not self._matches(rule, event):
                    continue
                matched.add(event['id'])
                for template in rule['tasks']:
                    if len(items) >= MAX_TASKS:
                        omitted_tasks += 1
                        continue
                    identifier = 'compatibility-task:' + digest([snapshot['id'], rule['id'], rule['revision'], event['id'], template['key'], intent, generation])
                    payload = {'schema': SCHEMA, 'source_root_binding': self.binding,
                        'title': template['title'], 'kind': template['kind'], 'description': template['description'],
                        'template_key': template['key'], 'artifact_id': event['artifact_id'],
                        'affected_artifact_ids': event.get('affected_artifact_ids', [event['artifact_id']]),
                        'rule_ref': {'id': rule['id'], 'revision': rule['revision'], 'digest': rule['digest'], 'name': rule['name']},
                        'snapshot_ref': {'id': snapshot['id'], 'digest': snapshot['digest']}, 'event': event,
                        'intent': intent, 'generation': generation, 'status': 'OPEN', 'evidence': [],
                        'evidence_qualification': 'NOT_RUN_NO_RESULT', 'created_at': now()}
                    for key in ('target_artifact_id', 'target_path'):
                        if key in template:
                            payload[key] = template[key]
                    try:
                        record = self._owned(identifier, TASK_KIND)
                    except KeyError:
                        if persist:
                            try:
                                record = self.registry.put({'id': identifier, 'identity_ref': identifier, 'name': template['title'],
                                    'kind': TASK_KIND, 'scope': 'AS_IS' if intent == 'AS_IS' else 'TARGET', 'payload': payload}, 0)['artifact']
                            except ConflictError:
                                record = self._owned(identifier, TASK_KIND)  # concurrent idempotent admission
                        else:
                            record = {'id': identifier, 'name': template['title'], 'revision': 0, 'digest': digest(payload), 'payload': payload}
                    items.append(self._task_view(record))
        return _result(events=events, items=items, uncovered_events=[e for e in events if e['id'] not in matched],
            observations=gaps, persisted=persist,
            summary={'events': len(events), 'required_tasks': len(items), 'open_tasks': sum(t['status'] in {'OPEN', 'IN_PROGRESS'} for t in items),
                     'uncovered_events': sum(e['id'] not in matched for e in events), 'omitted_tasks': omitted_tasks, 'omitted_events': omitted_events,
                     'rules_truncated': rules_page['truncated'], 'complete_within_baseline': not(gaps or omitted_tasks or omitted_events or rules_page['truncated']),
                     'runtime_compatibility': 'NOT_VERIFIED_BY_RULE_EVALUATION', 'observation_atomic': False})

    def _task_currentness(self, task):
        try:
            rule = self._owned(task['rule_ref']['id'], RULE_KIND)
            if rule['revision'] != task['rule_ref']['revision'] or rule['digest'] != task['rule_ref']['digest'] or not rule['payload']['enabled']:
                return 'RULE_CHANGED'
            event = task['event']
            if event['basis'] == 'PROPOSED_CHANGE_NOT_OBSERVED':
                return 'PLANNED_NOT_OBSERVED'
            if event['change_kind'] == 'SOURCE_CHANGED':
                state = self._source_state(event)
                if {key: state[key] for key in ('sha256', 'status')} != event['after']:
                    return 'SOURCE_CHANGED_AGAIN'
                artifact = self._artifact(event['artifact_id'])
                if {key: artifact[key] for key in ('revision', 'digest', 'status')} != event['artifact_pin']:
                    return 'ARTIFACT_CHANGED_AGAIN'
            elif event['change_kind'] == 'ARTIFACT_CHANGED':
                record = self._artifact(event['artifact_id'])
                if {key: record[key] for key in ('revision', 'digest', 'status')} != event['after']:
                    return 'ARTIFACT_CHANGED_AGAIN'
            else:
                if self._relation_state(event['relation_id']) != event['observed_relation_state']:
                    return 'RELATION_CHANGED_AGAIN'
            return 'CURRENT_OBSERVATION'
        except (KeyError, ValueError, ConflictError):
            return 'UNAVAILABLE'

    def observe(self, paths=None, receipt=None):
        """Post-commit advisory observation, using an explicit baseline per scope.

        This sidecar cannot undo, relabel or execute the owner's committed
        effect. Callers attach its explicit failures beside the owner receipt.
        """
        from .operational_spaces import OperationalSpaces
        if paths is not None and (type(paths) is not list or len(paths) > 128):
            raise ValueError('COMPATIBILITY_OBSERVE_PATHS')
        paths = None if paths is None else {self._path(value) for value in paths}
        receipt_ref = None
        if receipt is not None:
            receipt = _copy(receipt)
            if type(receipt) is not dict:
                raise ValueError('COMPATIBILITY_OBSERVE_RECEIPT')
            receipt_ref = {key: receipt[key] for key in ('receipt_id', 'receipt_digest', 'plan_id', 'plan_digest', 'kind') if key in receipt}
            if any(type(value) is not str or len(value) > 2000 for value in receipt_ref.values()):
                raise ValueError('COMPATIBILITY_OBSERVE_RECEIPT_REF')
        spaces = OperationalSpaces(self.workspace, self.root)
        snapshots = spaces.snapshots()['items']
        latest, evaluations, items, failures, omitted = {}, [], {}, [], 0
        for reference in snapshots:
            # Future/generation views cannot silently replace the current base.
            # A checkpoint records history; an explicit BASELINE survives it.
            if reference['intent'] != 'AS_IS' or reference['snapshot_role'] in {'CANDIDATE', 'TARGET'}:
                continue
            previous = latest.get(reference['scope_id'])
            if previous is None or (reference['snapshot_role'] == 'BASELINE' and previous['snapshot_role'] != 'BASELINE'):
                latest[reference['scope_id']] = reference
        for reference in latest.values():
            try:
                snapshot = spaces.snapshot(reference['id'])['snapshot']
                fixed_sources = [member['source'] for member in snapshot['members'] if member.get('source')
                                 and member['source'].get('source_root')
                                 and Path(member['source']['source_root']).resolve() == self.root]
                if not fixed_sources or (paths is not None and not any(source['path'] in paths for source in fixed_sources)):
                    continue
                if len(evaluations) + len(failures) >= 100:
                    omitted += 1
                    continue
                evaluated = self.evaluate(snapshot['id'], _paths=paths)
                evaluations.append({'snapshot_id': snapshot['id'], 'scope_id': snapshot['scope_id'], **evaluated['summary']})
                items.update({task['id']: task for task in evaluated['items']})
            except (ValueError, KeyError, ConflictError, OSError) as exc:
                failures.append({'snapshot_id': reference['id'], 'scope_id': reference['scope_id'], 'error': str(exc)[:500]})
        return _result(items=list(items.values()), evaluations=evaluations, failures=failures,
            source_receipt_ref=receipt_ref, source_effect='OWNED_BY_ORIGINAL_SOURCE_RECEIPT',
            summary={'evaluated_scopes': len(evaluations), 'required_tasks': len(items), 'failed_scopes': len(failures),
                     'omitted_scopes': omitted, 'complete_within_baselines': not(failures or omitted)
                        and all(item['complete_within_baseline'] for item in evaluations),
                     'baseline_policy': 'LATEST_EXPLICIT_AS_IS_BASELINE_ELSE_LATEST_AS_IS_CHECKPOINT',
                     'trigger_mode': 'EXPLICIT_OBSERVATION_OR_POSTCOMMIT_SOURCE_EVENT_NO_BACKGROUND_WATCHER'})

    def _task_view(self, record):
        task = self._view(record)
        task['currentness'] = self._task_currentness(task)
        task['completion_means'] = 'OPERATOR_REPORTED_DISPOSITION_WITH_EVIDENCE_NOT_AUTOMATIC_EXECUTION'
        return task

    def tasks(self, artifact_id=None, snapshot_id=None, status=None):
        aid = self._artifact(artifact_id)['id'] if artifact_id is not None else None
        if status is not None and status not in TASK_STATUSES:
            raise ValueError('COMPATIBILITY_TASK_STATUS')
        if snapshot_id is not None:
            _text(snapshot_id, 'snapshot_id')
        rows, truncated = self._rows(TASK_KIND, MAX_TASKS)
        tasks = [self._task_view(row) for row in rows]
        items = [task for task in tasks if (aid is None or aid in task['affected_artifact_ids'] or task.get('target_artifact_id') == aid)
                 and (snapshot_id is None or task['snapshot_ref']['id'] == snapshot_id) and (status is None or task['status'] == status)]
        return _result(items=items, total=len(items), truncated=truncated,
            qualification='FIXED_ROOT_TASKS_MAX500_MOST_RECENT_FILTERED_BY_CONTEXT',
            summary={'open': sum(t['status'] in {'OPEN', 'IN_PROGRESS'} for t in items),
                     'done_reported': sum(t['status'] == 'DONE' for t in items),
                     'stale': sum(t['currentness'] not in {'CURRENT_OBSERVATION', 'PLANNED_NOT_OBSERVED'} for t in items)})

    def update_task(self, id, expected_revision, status, evidence=None):
        _integer(expected_revision, 'expected_revision', 1)
        if status not in TASK_STATUSES:
            raise ValueError('COMPATIBILITY_TASK_STATUS')
        record = self._owned(id, TASK_KIND)
        if record['revision'] != expected_revision:
            raise ConflictError('COMPATIBILITY_TASK_STALE_REVISION')
        payload = deepcopy(record['payload'])
        currentness = self._task_currentness(payload)
        if status != 'WAIVED' and currentness not in {'CURRENT_OBSERVATION', 'PLANNED_NOT_OBSERVED'}:
            raise ConflictError('COMPATIBILITY_TASK_STALE_CONTEXT: ' + currentness)
        evidence = [] if evidence is None else _copy(evidence)
        if type(evidence) is not list or len(evidence) > 16:
            raise ValueError('COMPATIBILITY_EVIDENCE_LIST')
        if status in {'DONE', 'WAIVED'} and not evidence:
            raise ValueError('COMPATIBILITY_TASK_EVIDENCE_REQUIRED')
        for item in evidence:
            if type(item) is not dict or set(item) - {'kind', 'ref', 'description', 'result'} or item.get('kind') not in {'MANUAL_REVIEW', 'TEST_RESULT', 'DOCUMENT_REVISION', 'OWNER_RECEIPT'}:
                raise ValueError('COMPATIBILITY_EVIDENCE_FIELDS')
            _text(item.get('ref'), 'evidence.ref', 2000)
            _text(item.get('description'), 'evidence.description', 10000)
            if 'result' in item:
                _text(item['result'], 'evidence.result', 250)
            if item['kind'] == 'TEST_RESULT' and item.get('result') not in {'PASS', 'FAIL', 'BLOCKED'}:
                raise ValueError('COMPATIBILITY_TEST_RESULT_PASS_FAIL_BLOCKED_REQUIRED')
        if status == 'DONE' and payload['kind'] == 'TEST' and not any(item['kind'] == 'TEST_RESULT' and item['result'] == 'PASS' for item in evidence):
            raise ValueError('COMPATIBILITY_TEST_PASS_EVIDENCE_REQUIRED')
        if status == 'DONE' and currentness == 'PLANNED_NOT_OBSERVED':
            raise ConflictError('COMPATIBILITY_PLANNED_TASK_CANNOT_ATTEST_COMPLETION')
        payload.update(status=status, evidence=evidence, updated_at=now(),
                       evidence_context=currentness,
                       evidence_qualification='OPERATOR_REPORTED_NOT_INDEPENDENTLY_VERIFIED' if evidence else 'NOT_RUN_NO_RESULT')
        changed = self.registry.put({'id': record['id'], 'payload': payload}, expected_revision)['artifact']
        return _result(task=self._task_view(changed))
