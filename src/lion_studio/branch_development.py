"""A finite source-bound development question over the existing SaaS broker.

The canonical driver owns phase progress, CommunicationDevices owns contracts
and bindings, and SourceWorkspace owns all eventual source effects. This adapter
stores requests and model proposals in ArtifactRegistry; it has no scheduler,
provider credentials, generated shell execution or automatic source apply.
"""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from threading import RLock, Thread
import time
from uuid import uuid4

from .communication_contracts import validate
from .communication_devices import TEXT_INPUT, ref as communication_ref
from .help_mission import HelpMission, HelpMissionError, HelpPhase, _compile_program
from .source_workspace import SourceWorkspace
from .store import ConflictError, canonical, digest, now

SCHEMA = 'lion.branch-development-run/v1'
PLAN_SCHEMA = 'lion.branch-development-plan/v1'
REQUEST_KIND = 'BRANCH_DEVELOPMENT_REQUEST'
PLAN_KIND = 'BRANCH_DEVELOPMENT_PLAN'
FUNCTION_ID = 'function-branch-development'
TERMINAL = {'OUTLINE_BLOCKED', 'OUTLINE_OUTCOME_UNKNOWN', 'NEEDS_CAPABILITY', 'NEEDS_VERIFICATION', 'NEEDS_DECISION', 'DEFERRED', 'NEEDS_SOURCE', 'PLAN_READY', 'CHANGES_PREPARED', 'CANCELLED', 'REJECTED', 'TIMED_OUT', 'CHANGES_APPLIED', 'WORKER_FAILED'}
PENDING = {'LOCAL_OUTLINE_RUNNING', 'ADMITTED', 'SUBMITTED', 'OUTCOME_UNKNOWN', 'WORKER_QUEUED', 'WORKER_RUNNING', 'REVIEW_PENDING', 'APPLY_QUEUED', 'APPLY_RUNNING'}
UNCERTAIN = {'SEND_UNKNOWN', 'RECOVERY_REQUIRED', 'RECOVERY_QUEUED', 'SUBMIT_INTENT'}
MAX_CANONICAL_INPUT_BYTES = 6000
CANONICAL_TRANSPORT_FIELDS = (
    'response_transport',
    'canonical_adapter', 'canonical_hub_request_id', 'canonical_hub_plan_digest',
    'canonical_conversation_id', 'canonical_binding_epoch', 'canonical_lane_id',
    'canonical_request_message_id', 'canonical_response_message_id',
    'canonical_correlation_id', 'canonical_causation_id', 'canonical_context_digest',
    'canonical_shared_context_digest', 'canonical_projection_digest',
    'canonical_request_id', 'canonical_mission_id', 'canonical_thread_ref',
    'canonical_mission_binding', 'canonical_status', 'canonical_can_dispatch',
    'canonical_plan_runtime_binding', 'canonical_compiled_message_digest',
    'canonical_sent_message_sha256',
    'canonical_actual_payload_bytes_digest', 'canonical_response_digest', 'canonical_receipt_digest',
)
PHASES = (
    HelpPhase('BIND_CONTEXT', 'Bind selected branch and source pins', 'OBSERVE', 'STUDIO_MODEL_READ', 'NONE', 'DEVELOPMENT_CONTEXT_BOUND=PASS', 'OBSERVER'),
    HelpPhase('SAAS_PLAN', 'Obtain one native SaaS development proposal', 'COGNITIVE', 'SAAS_DELEGATION', 'NONE', 'DEVELOPMENT_PLAN_OBSERVED=PASS', 'AUTHOR'),
    HelpPhase('VALIDATE_PLAN', 'Validate bounded proposal and source references', 'VERIFY', 'STUDIO_CANDIDATE_VERIFY', 'NONE', 'DEVELOPMENT_PLAN_VALIDATED=PASS', 'VERIFIER'),
    HelpPhase('ARCHIVE_PLAN', 'Archive proposal with exact provenance', 'MUTATE', 'STUDIO_HELP_KNOWLEDGE_WRITE', 'BOUNDED_LOCAL', 'DEVELOPMENT_PLAN_ARCHIVED=PASS', 'PUBLISHER'),
)
_STR = {'type': 'string', 'maxLength': 12000}
_REFS = {'type': 'array', 'maxItems': 64, 'items': {'type': 'string', 'minLength': 1, 'maxLength': 1000}}
OUTPUT_SCHEMA = {'type': 'object', 'properties': {
    'schema': {'type': 'string', 'enum': [PLAN_SCHEMA]},
    'title': {'type': 'string', 'minLength': 1, 'maxLength': 250},
    'summary': {**_STR, 'minLength': 1},
    'steps': {'type': 'array', 'maxItems': 32, 'items': {'type': 'object', 'properties': {
        'id': {'type': 'string', 'minLength': 1, 'maxLength': 100},
        'title': {'type': 'string', 'minLength': 1, 'maxLength': 250},
        'description': {**_STR, 'minLength': 1}, 'target_refs': _REFS, 'source_refs': _REFS,
        'depends_on': _REFS, 'verification': {'type': 'array', 'maxItems': 20, 'items': _STR}},
        'required': ['id', 'title', 'description', 'target_refs', 'source_refs', 'depends_on', 'verification'], 'additionalProperties': False}},
    'unknowns': {'type': 'array', 'maxItems': 32, 'items': _STR},
    'changes': {'type': 'array', 'maxItems': 16, 'items': {'type': 'object', 'properties': {
        'path': {'type': 'string', 'minLength': 1, 'maxLength': 1000},
        'expected_sha256': {'type': 'string', 'minLength': 64, 'maxLength': 64},
        'content': {'type': 'string', 'maxLength': 100000}},
        'required': ['path', 'expected_sha256', 'content'], 'additionalProperties': False}}},
    'required': ['schema', 'title', 'summary', 'steps', 'unknowns', 'changes'], 'additionalProperties': False}
from .development_worker import (WORKER_PHASES, compile_worker_program, order_schema,
    intent_digest, validate_order, capture_sources, invoke_worker, verify_edits)
from .development_review import (CONTRACT as REVIEW_CONTRACT, REVIEWED_PHASES, ROLES,
    REVIEW_SCHEMA, compile_reviewed_program, package_review, review_prompt, validate_review)
IMPLEMENT_OUTPUT_SCHEMA = deepcopy(OUTPUT_SCHEMA)
IMPLEMENT_OUTPUT_SCHEMA['properties']['worker_task'] = order_schema()
IMPLEMENT_OUTPUT_SCHEMA['required'] = [*OUTPUT_SCHEMA['required'], 'worker_task']
IMPLEMENT_FUNCTION = 'function-branch-implementation'

_LOCK_GUARD = RLock()
_LOCKS = {}


def compile_development_program(generation):
    result = _compile_program(generation, PHASES, 'BRANCH_DEVELOPMENT_PLAN', program_options={
        'title': '0n branch development', 'goal': 'Produce one bounded development proposal for the selected branch',
        'description': 'Explicit finite Studio development question; no remote activation or source apply.',
        'domain': 'STUDIO_BRANCH_DEVELOPMENT', 'resource_prefix': 'development:', 'write_prefix': 'development-plan:',
        'operator_event': 'EXPLICIT_DEVELOPMENT_START',
        'currentness': ('DEVELOPMENT_BRANCH_DIGEST', 'DEVELOPMENT_SOURCE_PINS', 'DEVELOPMENT_BINDING_EPOCH'),
        'evidence': ('DEVELOPMENT_REQUEST_DIGEST', 'DEVELOPMENT_NATIVE_RESPONSE_DIGEST')})
    result['schema'] = 'lion.branch-development-mission/v1'
    return result


def _text(value, field, maximum):
    if type(value) is not str or not value.strip() or '\0' in value or len(value) > maximum:
        raise ValueError('DEVELOPMENT_INVALID_' + field.upper())
    return value


def same_project_snapshot(left, right):
    """Compare JSON values across the browser's single numeric type.

    This is only an admission comparison. Persisted digests and history remain
    byte-exact; boolean, string, missing-key and actual value changes differ.
    """
    if type(left) in (int, float) and type(right) in (int, float):
        return (not isinstance(left, float) or math.isfinite(left)) and (
            not isinstance(right, float) or math.isfinite(right)) and left == right
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(same_project_snapshot(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(same_project_snapshot(a, b) for a, b in zip(left, right))
    return left == right


from .diagnostics import recorder, traced


def first_snapshot_difference(left, right, path='project'):
    """Name one differing structural field, never its value or a dynamic ID."""
    import re
    if same_project_snapshot(left, right): return None
    if type(left) is dict and type(right) is dict:
        for key in sorted(set(left) | set(right)):
            label = key if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,39}', key) else 'field'
            field = (path + '.' + label)[:170]
            if key not in left or key not in right: return field
            found = first_snapshot_difference(left[key], right[key], field)
            if found: return found
    elif type(left) is list and type(right) is list:
        if len(left) != len(right): return (path + '.length')[:170]
        for index, (a,b) in enumerate(zip(left,right)):
            found = first_snapshot_difference(a,b,(path + '.' + str(index))[:170])
            if found: return found
    return path[:170]


class BranchDevelopment:
    def __init__(self, workspace, self_model, devices, registry, source_root=None, ensure_provider=None, invoke=None,
                 ensure_local_provider=None, live_workspace=None):
        self.workspace = Path(workspace).resolve()
        self.model, self.devices, self.registry = self_model, devices, registry
        self.root = Path(source_root or self_model.source_root).resolve()
        self.source = SourceWorkspace(workspace, self.root)
        self.ensure_provider = ensure_provider
        self.ensure_local_provider = ensure_local_provider
        self.live_workspace = live_workspace
        self.invoke = invoke
        from .development_observations import DevelopmentObservations
        self.observations = DevelopmentObservations(self.workspace)
        self._worker_jobs = set()
        self._observation_cursor = 0
        self._observation_page = 0
        self._page_cursors = {}
        with _LOCK_GUARD:
            self.lock = _LOCKS.setdefault(str(self.workspace), RLock())
        self.mission = HelpMission(workspace, phases=PHASES, compiler=compile_development_program,
            operator_event='EXPLICIT_DEVELOPMENT_START', owner_prefix='studio-development')
        self.worker_mission = HelpMission(workspace, phases=(*PHASES, *WORKER_PHASES), compiler=compile_worker_program,
            operator_event='EXPLICIT_DEVELOPMENT_START', owner_prefix='studio-development-worker')
        self.reviewed_mission = HelpMission(workspace, phases=(*PHASES, *REVIEWED_PHASES), compiler=compile_reviewed_program,
            operator_event='EXPLICIT_DEVELOPMENT_START', owner_prefix='studio-reviewed-worker')
        self._ensure_function()
        self._ensure_function(implement=True)
        from .development_fleet import FleetWorkflow
        self.fleet = FleetWorkflow(self)
        self._problem_service = None
        self.observations.import_broker_history()

    @property
    def problems(self):
        with self.lock:
            if self._problem_service is None:
                from .problem_solving import ProblemSolving
                self._problem_service = ProblemSolving(self)
            return self._problem_service

    def _mission(self, run):
        if run.get('workflow') == 'lion.fleet-development/v1': return self.fleet.mission_for(run)
        if run.get('verification_contract') == REVIEW_CONTRACT: return self.reviewed_mission
        return self.worker_mission if run.get('execution_mode') == 'IMPLEMENT' else self.mission

    def _ensure_function(self, implement=False):
        def seed(kind, key, name, data):
            try: return self.devices.get(kind, key)
            except KeyError: return self.devices.save(kind, key, name, data)
        suffix = 'branch-implementation' if implement else 'branch-development'
        output_schema = IMPLEMENT_OUTPUT_SCHEMA if implement else OUTPUT_SCHEMA
        device = self.devices.get('DEVICE', 'device-saas')
        contract = seed('CONTRACT', 'contract-' + suffix, 'Rozwój gałęzi · worker LOCAL' if implement else 'Rozwój gałęzi · plan',
            {'input_schema': TEXT_INPUT, 'output_schema': output_schema, 'description': 'Bounded development proposal; source effects require existing owner plans.'})
        binding = seed('BINDING', 'bind-' + suffix, 'Rozwój gałęzi · SaaS', {
            'device': communication_ref(device), 'contract': communication_ref(contract),
            'scope': {'kind': 'PROJECT', 'source': 'NONE'}, 'prompt_template': '{{input.message}}',
            'description': 'Each explicit development start binds one finite mission and frozen source context.'})
        seed('FUNCTION', IMPLEMENT_FUNCTION if implement else FUNCTION_ID, 'Wykonanie przez SaaS i worker LOCAL' if implement else 'Rozwój wybranej gałęzi', {'binding': communication_ref(binding), 'defaults': {}, 'deck': not implement,
            'description': 'BranchDevelopment composes SaaS delegation with the existing local model and source owner.' if implement else 'Short description to a source-bound development proposal in a background SaaS thread.'})

    def _route(self, mode='PLAN'):
        if mode == 'FLEET': return self.fleet.route()
        output_schema = IMPLEMENT_OUTPUT_SCHEMA if mode == 'IMPLEMENT' else OUTPUT_SCHEMA
        f = self.devices.get('FUNCTION', IMPLEMENT_FUNCTION if mode == 'IMPLEMENT' else FUNCTION_ID)
        b = self.devices.get('BINDING', f['data']['binding']['id'], f['data']['binding']['revision'])
        d = self.devices.get('DEVICE', b['data']['device']['id'], b['data']['device']['revision'])
        c = self.devices.get('CONTRACT', b['data']['contract']['id'], b['data']['contract']['revision'])
        rows = {'function': f, 'binding': b, 'device': d, 'contract': c}
        for kind, row in rows.items():
            head = self.devices.get(kind.upper(), row['id'])
            if communication_ref(head) != communication_ref(row) or head['status'] != 'ACTIVE':
                raise ConflictError('DEVELOPMENT_ROUTE_CHANGED: ' + kind)
        if d['data']['driver'] != 'SAAS' or c['data']['output_schema'] != output_schema or b['data']['prompt_template'] != '{{input.message}}':
            raise ValueError('DEVELOPMENT_NATIVE_ROUTE_CONTRACT_REQUIRED')
        return rows

    @staticmethod
    def _budget(value):
        value = {} if value is None else value
        allowed = {'max_seconds', 'max_input_bytes', 'max_output_bytes', 'max_attempts'}
        if type(value) is not dict or set(value) - allowed:
            raise ValueError('DEVELOPMENT_BUDGET_FIELDS')
        result = {'max_seconds': 600, 'max_input_bytes': MAX_CANONICAL_INPUT_BYTES, 'max_output_bytes': 160000, 'max_attempts': 1}
        result.update(value)
        for key, low, high in [('max_seconds', 10, 600), ('max_input_bytes', 2000, MAX_CANONICAL_INPUT_BYTES), ('max_output_bytes', 1000, 180000)]:
            if type(result[key]) is not int or not low <= result[key] <= high:
                raise ValueError('DEVELOPMENT_BUDGET_' + key.upper())
        if result['max_attempts'] != 1 or type(result['max_attempts']) is not int:
            raise ValueError('DEVELOPMENT_ONE_SEND_ATTEMPT_REQUIRED')
        return result

    def _source_model_selection(self, reference, context):
        """Regenerate a transient source lens; never trust its client geometry or pin."""
        from .source_model import project_source_reading, SCHEMA as SOURCE_MODEL_SCHEMA
        from .structural_geometry import analyze_layout
        from .model import normalize_workspace
        from .navigation import scope_view

        candidate = context['project']
        meta = candidate['metadata']['source_model']
        if (type(meta) is not dict or meta.get('schema') != SOURCE_MODEL_SCHEMA
                or not isinstance(meta.get('source_root'), str)
                or Path(meta['source_root']).resolve() != self.root
                or reference.get('project_id') != candidate.get('project_id')
                or context.get('project_id', candidate.get('project_id')) != candidate.get('project_id')
                or context.get('project_revision', candidate.get('revision')) != candidate.get('revision')):
            raise ConflictError('DEVELOPMENT_SOURCE_MODEL_SELECTION_CHANGED')
        reading = self.source.analyze(meta.get('path'), meta.get('symbol'))
        if reading.get('sha256') != meta.get('sha256'):
            raise ConflictError('DEVELOPMENT_CATALOG_SOURCE_CHANGED')
        projected = project_source_reading(reading, reading.get('source_root', self.root), meta.get('symbol'))
        expected = analyze_layout(projected['project'], {'apply': True, 'relation_kinds': ['*']})['project']
        parent = meta.get('live_parent')
        live = None
        if parent is not None:
            fields = {'project_id','project_revision','scope','generation','catalog_id','catalog_revision'}
            if type(parent) is not dict or set(parent) != fields or self.live_workspace is None:
                raise ConflictError('DEVELOPMENT_LIVE_SELECTION_PIN_REQUIRED')
            live = self.live_workspace.selection_view(**parent)
            expected['metadata']['source_model']['live_parent'] = deepcopy(parent)
        # Timestamps of newly generated, non-persisted source views are not
        # identity fields. All nodes, relations, source pins and metadata are.
        supplied = normalize_workspace(candidate)
        expected = normalize_workspace(expected)
        for key in ('created_at', 'updated_at'):
            supplied.pop(key, None)
            expected.pop(key, None)
        if not same_project_snapshot(supplied, expected):
            raise ConflictError('DEVELOPMENT_SOURCE_MODEL_SELECTION_CHANGED: ' +
                first_snapshot_difference(supplied, expected))
        selected = next((n for n in expected['artifacts'] if n['id'] == reference.get('id')), None)
        if selected is None or selected.get('revision', 1) != reference.get('revision', 1):
            raise ConflictError('DEVELOPMENT_SELECTION_REVISION_CHANGED')
        loc = selected.get('metadata', {}).get('self_source', {})
        if loc.get('path') != meta['path'] or loc.get('sha256') != meta['sha256']:
            raise ConflictError('DEVELOPMENT_SOURCE_MODEL_NODE_UNRESOLVED')
        source_pin = {'path': meta['path'], 'sha256': meta['sha256']}
        projection = {'project_id': candidate['project_id'], 'path': meta['path'],
                      'sha256': meta['sha256'], 'display_id': selected['id'], 'kind': selected['kind']}
        if live:
            # The live catalogue has canonical file/declaration nodes. Resolve
            # exact source coordinates, not a similarly named symbol.
            catalog = self.devices.catalogs().get(live['catalog_id'], live['catalog_revision'])
            matches = []
            for node in catalog['nodes']:
                pin = node.get('source') or {}
                if (pin.get('path') != meta['path'] or pin.get('sha256') != meta['sha256']
                        or node.get('kind') != selected['kind']):
                    continue
                if selected['kind'] == 'file' or (
                        loc.get('qualified_name') and loc.get('qualified_name') ==
                        node.get('metadata', {}).get('qualified_name') and loc.get('line') == pin.get('line_start')):
                    matches.append(node)
            if selected['kind'] in {'file','function','method','class','section'}:
                if len(matches) != 1:
                    raise ConflictError('DEVELOPMENT_SOURCE_MODEL_NODE_UNRESOLVED')
                base = live['project']
                lens = scope_view(catalog, matches[0]['id'], limit=1, context_limit=1)
                for key in ('project_id','revision','name','created_at','updated_at','frame'):
                    if key in base: lens[key] = deepcopy(base[key])
                lens['metadata'] = {**deepcopy(base['metadata']), **lens['metadata']}
                target = next(n for n in lens['artifacts'] if n['id'] == matches[0]['id'])
                ref = {'kind':'ARTIFACT','id':target['id'],'revision':target.get('revision',1),
                       'project_id':base['project_id']}
                bound = {**deepcopy(context),'project_id':base['project_id'],
                         'project_revision':base['revision'],'project':normalize_workspace(lens)}
                if 'record_ref' in bound:
                    bound['record_ref'] = {k:ref[k] for k in ('kind','id','revision')}
                resolved, resolved_context, proof = self._catalog_selection(ref, bound, _verified=(live, catalog))
                proof.update(display_ref=deepcopy(reference), source_model_projection=projection)
                return resolved, resolved_context, proof
            # A call-site/contract/fragment is its own source-derived object,
            # not a declaration with the same name. Keep its exact file pin.
            observed = self.live_workspace.read(parent['project_id'], parent['generation'], meta['path'])
            if observed.get('sha256') != meta['sha256']:
                raise ConflictError('DEVELOPMENT_CATALOG_SOURCE_CHANGED')

        proof = {'schema':'lion.catalog-selection-resolution/v1','basis':'SERVER_REGENERATED_SOURCE_MODEL',
                 'display_ref':deepcopy(reference),'canonical_ref':deepcopy(reference),
                 'source_model_projection':projection,'source_pin':source_pin}
        if live:
            proof.update(live_scope=live['scope'],live_generation=live['generation'],
                live_project_revision=live['project_revision'],catalog_id=live['catalog_id'],
                revision=live['catalog_revision'],coverage_status=live['coverage_status'],
                historical=live['historical'] or context.get('live_history') is True)
        return reference, {**deepcopy(context),'project':normalize_workspace(expected)}, proof

    def _catalog_selection(self, reference, context, *, _verified=None):
        """Resolve a checked navigation lens to its actual pinned catalog node."""
        if type(reference) is not dict or reference.get('kind') != 'ARTIFACT' or context.get('functional_space'):
            return reference, context, None
        candidate = context.get('project')
        if type(candidate) is not dict:
            return reference, context, None
        candidate_meta = candidate.get('metadata', {})
        if candidate_meta.get('source_model'):
            return self._source_model_selection(reference, context)
        if not candidate_meta.get('catalog_view'):
            if 'live_generation' in candidate_meta or 'live_scope' in candidate_meta:
                raise ConflictError('DEVELOPMENT_LIVE_SELECTION_PIN_REQUIRED')
            try:
                existing = self.devices.store.get(reference.get('project_id') or context.get('project_id'))
            except KeyError:
                existing = {}
            if existing.get('metadata', {}).get('catalog_view'):
                raise ConflictError('DEVELOPMENT_CATALOG_SELECTION_PIN_REQUIRED')
            return reference, context, None
        pid = reference.get('project_id') or context.get('project_id')
        saved = self.devices.store.get(pid)
        meta = candidate['metadata']
        origin = saved.get('metadata', {}).get('catalog_view', {})
        view = meta['catalog_view']
        if (candidate.get('project_id') != pid or context.get('project_id', pid) != pid
                or context.get('project_revision', candidate.get('revision')) != candidate.get('revision')
                or not isinstance(view, dict)):
            raise ConflictError('DEVELOPMENT_CATALOG_SELECTION_CHANGED')
        live = None
        base = saved
        if ('live_generation' in meta or 'live_scope' in meta
                or str(view.get('catalog_id', '')).startswith('live-catalog:')):
            if self.live_workspace is None:
                raise ConflictError('DEVELOPMENT_LIVE_SELECTION_OWNER_UNAVAILABLE')
            if _verified is None:
                live = self.live_workspace.selection_view(pid, meta.get('live_generation'), meta.get('live_scope'),
                    view.get('catalog_id'), view.get('revision'), candidate.get('revision'))
            else:
                # This is an internal handoff of the owner-verified source lens.
                live = deepcopy(_verified[0])
                if (live['project']['project_id'] != pid or live['generation'] != meta.get('live_generation')
                        or live['scope'] != meta.get('live_scope') or live['catalog_id'] != view.get('catalog_id')
                        or live['catalog_revision'] != view.get('revision')
                        or live['project_revision'] != candidate.get('revision')):
                    raise ConflictError('DEVELOPMENT_LIVE_SELECTION_PIN_CHANGED')
            live['historical'] = live['historical'] or context.get('live_history') is True
            base = live['project']
        elif (candidate.get('revision') != saved['revision']
                or view.get('catalog_id') != origin.get('catalog_id')
                or view.get('revision') != origin.get('revision')):
            raise ConflictError('DEVELOPMENT_CATALOG_SELECTION_CHANGED')
        catalog = _verified[1] if _verified is not None else self.devices.catalogs().get(view['catalog_id'], view['revision'])
        from .architecture import project_view
        from .navigation import scope_view, DRAFT_SCHEMA
        from .model import normalize_workspace

        def envelope(project):
            for key in ('project_id', 'revision', 'name', 'created_at', 'updated_at', 'frame'):
                if key in base: project[key] = deepcopy(base[key])
            project['metadata'] = {**deepcopy(base.get('metadata', {})), **project['metadata']}
            return normalize_workspace(project)

        empty_draft = None
        if 'navigation_draft' in candidate['metadata']:
            supplied = candidate['metadata']['navigation_draft']
            empty_draft = {'schema': DRAFT_SCHEMA, 'catalog_id': catalog['catalog_id'],
                           'revision': catalog['revision'], 'nodes': [], 'relations': []}
            if not same_project_snapshot(supplied, empty_draft):
                raise ConflictError('DEVELOPMENT_SAVE_CATALOG_FIRST: zapisz zmiany modelu w katalogu przed misją')
        nav = candidate['metadata'].get('navigation')
        if nav:
            # /api/architecture/navigate applies a typed draft even when empty.
            # Reproduce that producer, after validating that it contains no edit.
            applied = nav.get('draft_applied') is True
            if applied and empty_draft is None:
                raise ConflictError('DEVELOPMENT_CATALOG_SELECTION_CHANGED: brak przypiętego szkicu widoku')
            generated = scope_view(catalog, nav.get('node_id'), mode=nav.get('mode', 'design'),
                offset=nav.get('offset', 0), limit=nav.get('limit', 120), context_limit=nav.get('context_limit', 12),
                draft=empty_draft if applied else None)
        else:
            generated = project_view(catalog, view.get('node_id'), depth=view.get('depth', 1),
                max_nodes=max(1, min(450, view.get('view_nodes', 300))))
        expected = envelope(generated)
        if empty_draft is not None:
            expected['metadata']['navigation_draft'] = empty_draft
        # A persisted scene is already an owner-approved projection. Navigation
        # lenses, which do not increment the project revision, must be regenerated.
        persisted = same_project_snapshot(normalize_workspace(candidate), normalize_workspace(base))
        if persisted:
            expected = normalize_workspace(deepcopy(base))
        if not same_project_snapshot(normalize_workspace(candidate), expected):
            difference = first_snapshot_difference(normalize_workspace(candidate), expected)
            recorder(self.workspace).record('mission','VIEW_MISMATCH',operation=difference)
            raise ConflictError('DEVELOPMENT_SAVE_PROJECT_FIRST: widok zawiera rzeczywiste zmiany lub niepotwierdzone przypięcia; pole: ' + difference)
        selected = next((n for n in expected['artifacts'] if n['id'] == reference['id']), None)
        if selected is None or reference.get('revision', 1) != selected.get('revision', 1):
            raise ConflictError('DEVELOPMENT_SELECTION_REVISION_CHANGED')
        metadata = selected.get('metadata', {})
        target = metadata.get('navigation_target_id') if metadata.get('navigation_role') == 'context_boundary' else metadata.get('catalog_node_id')
        node = next((n for n in catalog['nodes'] if n['id'] == target), None)
        if node is None:
            raise ValueError('DEVELOPMENT_CATALOG_SELECTION_PIN_REQUIRED')
        source_pin = None
        source_unverified = False
        if live:
            binding = node.get('source') or {}
            path, pin = binding.get('path'), binding.get('sha256')
            if isinstance(path, str) and isinstance(pin, str) and re.fullmatch('[0-9a-f]{64}', pin):
                source_pin = {'path': path, 'sha256': pin}
                if not live['historical']:
                    observed = self.live_workspace.read(pid, live['generation'], path)
                    if observed.get('sha256') != pin:
                        raise ConflictError('DEVELOPMENT_CATALOG_SOURCE_CHANGED')
            elif node.get('kind') in {'file', 'function', 'method', 'class', 'section'}:
                # A partially observed directory can be displayed. An unread
                # source object cannot be admitted as a current source subject.
                source_unverified = True
            if not self.live_workspace.selection_current(pid, live['scope'], live['generation'],
                    live['project_revision'], live['catalog_id'], live['catalog_revision']):
                live['historical'] = True
        pointed = envelope(scope_view(catalog, target, limit=1, context_limit=1))
        real = next(n for n in pointed['artifacts'] if n['id'] == target)
        resolved = {'kind': 'ARTIFACT', 'id': target, 'revision': real.get('revision', 1), 'project_id': pid}
        proof = {'schema': 'lion.catalog-selection-resolution/v1', 'display_ref': deepcopy(reference),
                 'canonical_ref': resolved, 'catalog_id': catalog['catalog_id'], 'revision': catalog['revision'],
                 'basis': 'PERSISTED_PINNED_VIEW' if persisted else 'SERVER_REGENERATED_PINNED_VIEW', 'boundary_reference': metadata.get('navigation_role') == 'context_boundary'}
        if live:
            proof.update(basis='PUBLISHED_LIVE_VIEW' if persisted else 'SERVER_REGENERATED_LIVE_VIEW',
                live_scope=live['scope'], live_generation=live['generation'],
                live_project_revision=live['project_revision'], coverage_status=live['coverage_status'],
                historical=live['historical'], source_pin=source_pin,
                source_unverified=source_unverified)
        return resolved, {**deepcopy(context), 'project': pointed, 'project_id': pid,
                          'project_revision': base['revision']}, proof

    def _branch(self, reference, context, *, overview=False):
        selection_reference, selection_context = reference, context
        reference, context, selection_resolution = self._catalog_selection(reference, context)
        if selection_resolution and (selection_resolution.get('historical') or selection_resolution.get('source_unverified')):
            raise ConflictError('DEVELOPMENT_LIVE_SELECTION_READ_ONLY')
        if (selection_resolution and selection_resolution.get('source_model_projection')
                and not context['project'].get('metadata', {}).get('catalog_view')):
            raise ValueError('DEVELOPMENT_SOURCE_MODEL_REQUIRES_BOUND_ARTIFACT_MISSION')
        subject = self.model.subject(reference, context)
        if selection_resolution: subject['selection_resolution'] = selection_resolution
        ref = subject['ref']
        original = reference if type(reference) is dict else ref
        source = {'kind': 'PROJECT', 'source': 'NONE'}
        if original.get('kind') in ('ARTIFACT', 'RELATION') and not context.get('functional_space'):
            pid = original.get('project_id') or context.get('project_id')
            project = self.devices.store.get(pid)
            if selection_resolution:
                project = context['project']
            elif context.get('project') is not None and not same_project_snapshot(context['project'], project):
                raise ConflictError('DEVELOPMENT_SAVE_PROJECT_FIRST: zapisz bieżącą gałąź przed związaniem misji')
            if original['kind'] == 'RELATION':
                raise ValueError('DEVELOPMENT_SELECT_BRANCH_ARTIFACT')
            view = project.get('metadata', {}).get('catalog_view')
            if view is not None:
                # A saved scene is still only a projection of its pinned owner.
                # Resolve the pointed node against the complete catalog rather
                # than treating the visible scene as the functional subtree.
                selected = next((node for node in project['artifacts'] if node['id'] == original['id']), None)
                metadata = selected.get('metadata', {}) if selected else {}
                if (not isinstance(view, dict) or not view.get('catalog_id')
                        or type(view.get('revision')) is not int or view['revision'] < 1
                        or not metadata.get('catalog_node_id')
                        or metadata.get('architecture_catalog_id') != view['catalog_id']):
                    raise ValueError('DEVELOPMENT_CATALOG_SELECTION_PIN_REQUIRED')
                source = {'kind': 'PROJECT', 'source': 'CATALOG', 'id': view['catalog_id'],
                    'revision': view['revision'], 'root_id': metadata['catalog_node_id']}
                if overview:
                    source['projection'] = 'BRANCH_OVERVIEW_V1'
            else:
                source = {'kind': 'PROJECT', 'source': 'STUDIO', 'id': pid,
                    'revision': project['revision'], 'root_id': original['id']}
            try:
                branch = self.devices.scope_preview(source)
            except ValueError as error:
                if (source['source'] == 'CATALOG' and not overview
                        and str(error).startswith(('COMMUNICATION_SIZE_LIMIT', 'SCOPE_TOO_LARGE'))):
                    return self._branch(selection_reference, selection_context, overview=True)
                raise
            if source['source'] == 'CATALOG':
                if overview:
                    source['expected_digest'] = branch['full_scope_ref']['subtree_digest']
                    branch['source'] = deepcopy(source)
                    # The small display projection does not invent file bytes.
                    # Read only its explicitly represented owner nodes, at the
                    # exact full catalog revision, through the local owner.
                    catalog = self.devices.catalogs().get(source['id'], source['revision'])
                    represented = {node['id'] for node in branch['nodes']}
                    records = [node for node in catalog['nodes'] if node['id'] in represented]
                    sources, omissions = self._catalog_sources(records)
                    sources = sources[:3]
                    branch['selection_basis'] = 'EXPLICIT_BRANCH_OVERVIEW_NOT_FULL_TOPOLOGY'
                else:
                    sources, omissions = self._catalog_sources(branch['nodes'])
                    branch['selection_basis'] = 'PINNED_COMPLETE_CATALOG_SUBTREE_NOT_SCENE_PROJECTION'
            else:
                sources, omissions = self.model._sources_for_records(branch['nodes'])
        elif ref['kind'] == 'REGISTRY':
            if 'source' in subject['artifact'] and 'target' in subject['artifact']:
                raise ValueError('DEVELOPMENT_SELECT_BRANCH_ARTIFACT')
            source = {'kind': 'PROJECT', 'source': 'REGISTRY', 'id': ref['id'],
                'root_id': ref['id'], 'revision': ref['revision']}
            branch = self.devices.scope_preview(source)
            source['digest'] = branch['source_digest']
            branch['source'] = deepcopy(source)
            sources, omissions = self.model._sources_for_records(branch['nodes'])
        elif ref['kind'] == 'SOURCE_DIRECTORY':
            snapshot = self.model._directory_snapshot('' if ref['id'] == '.' else ref['id'])
            sources, omissions = snapshot['sources'], snapshot.get('omissions', [])
            branch = {'source': source, 'root_id': ref['id'], 'nodes': [
                {'id': row['path'], 'name': row['path'], 'kind': row['kind'], 'parent_id': None, 'sha256': row.get('sha256')}
                for row in snapshot['entries']], 'relations': [], 'boundary_relations': [],
                'complete_subtree': not snapshot['coverage'].get('truncated', False), 'source_digest': snapshot['manifest_digest']}
        else:
            sources, omissions = subject['sources'], subject.get('coverage', {}).get('source_omissions', [])
            branch = {'source': source, 'root_id': ref['id'], 'nodes': [deepcopy(subject['artifact'])],
                'relations': deepcopy(subject.get('relations', [])), 'boundary_relations': [], 'complete_subtree': False,
                'source_digest': subject['context_digest']}
        if len(branch['nodes']) > 100 or len(canonical(branch).encode('utf-8')) > 60000:
            if source.get('source') == 'CATALOG' and not overview:
                return self._branch(selection_reference, selection_context, overview=True)
            raise ValueError('DEVELOPMENT_BRANCH_TOO_LARGE: wybierz mniejszą gałąź (max 100 elementów)')
        branch.update(name=subject.get('core', {}).get('name') or str(ref['id']), root_id=branch.get('root_id') or source.get('root_id') or ref['id'])
        unique, extra = {}, []
        for item in sources:
            if item.get('status') != 'SOURCE_SNAPSHOT' or not item.get('path'):
                extra.append({'path': item.get('path'), 'reason': item.get('status', 'NO_SOURCE_BYTES')}); continue
            if item['path'] in unique: continue
            if len(unique) >= 32:
                extra.append({'path': item['path'], 'reason': 'SOURCE_PIN_LIMIT'}); continue
            reading = self.source.read(item['path'])
            if reading['sha256'] != item['sha256']:
                raise ConflictError('DEVELOPMENT_SOURCE_CHANGED_DURING_CAPTURE')
            unique[item['path']] = {**deepcopy(item), 'readonly': bool(reading.get('readonly'))}
        historical = ref.get('kind') == 'FUNCTIONAL_OBJECT' or bool(context.get('snapshot_id'))
        coverage = {'source_omissions': [*omissions, *extra],
            'branch_complete_subtree': branch['complete_subtree'], 'source_pin_count': len(unique),
            'qualification': 'PINNED_BRANCH_AND_BOUNDED_REDACTED_EXCERPTS_NOT_RUNTIME_OBSERVATION'}
        if source.get('source') == 'CATALOG':
            coverage['catalog_scope'] = {'catalog_id': source['id'], 'revision': source['revision'],
                'root_id': source['root_id'], 'nodes': len(branch['nodes']),
                'internal_relations': len(branch['relations']), 'boundary_relations': len(branch['boundary_relations']),
                'complete_subtree': branch['complete_subtree'], 'scene_projection_used_as_scope': False}
            if overview:
                coverage['catalog_scope'].update(full_scope_complete=branch['full_scope_complete'])
                coverage['full_scope_ref'] = deepcopy(branch['full_scope_ref'])
                coverage['communication_projection'] = deepcopy(branch['communication_projection'])
                counts = {}
                for omission in coverage['source_omissions']:
                    reason = omission['reason']; counts[reason] = counts.get(reason, 0) + 1
                coverage['source_omissions'] = [{'reason': reason, 'count': count} for reason, count in sorted(counts.items())]
                coverage['source_pin_selection'] = 'UP_TO_THREE_EXPLICIT_REPRESENTATIVE_LOCAL_FILES_NOT_ALL_SCOPE_SOURCES'
        return subject, branch, list(unique.values()), coverage, not historical and not overview

    def _catalog_sources(self, nodes):
        # Catalog nodes use source (a physical binding), whereas Registry and
        # Studio artifacts use sources[]. Only an explicit current local-file
        # binding may be read through this application's existing source owner.
        # Git blob IDs and arbitrary matching relative names are not byte pins.
        records, omitted, expected = [], [], {}
        for node in nodes:
            binding = node.get('source')
            if not isinstance(binding, dict) or not binding.get('path') or not binding.get('sha256'):
                continue  # directory/container nodes have no file payload
            path, pin = binding['path'], binding['sha256']
            local = binding.get('local_path')
            if (binding.get('identity') != 'LOCAL_FILESYSTEM_SNAPSHOT'
                    or binding.get('local_path_is_snapshot') is not False
                    or not isinstance(local, str) or not isinstance(path, str)
                    or Path(path).is_absolute() or '..' in Path(path).parts
                    or Path(local).resolve() != (self.root / path).resolve()):
                omitted.append({'path': path, 'reason': 'CATALOG_SOURCE_NOT_CURRENT_LOCAL_OWNER_BINDING'})
                continue
            if not isinstance(pin, str) or not re.fullmatch('[0-9a-f]{64}', pin):
                omitted.append({'path': path, 'reason': 'CATALOG_CONTENT_SHA256_NOT_AVAILABLE'})
                continue
            if path in expected and expected[path] != pin:
                raise ConflictError('DEVELOPMENT_CATALOG_SOURCE_PIN_CONFLICT: ' + path)
            expected[path] = pin
            records.append({'sources': [{'repo': 'local:0n', 'path': path, 'sha256': pin}]})
        sources, source_omissions = self.model._sources_for_records(records)
        for source in sources:
            if source.get('status') == 'SOURCE_SNAPSHOT' and source['sha256'] != expected[source['path']]:
                raise ConflictError('DEVELOPMENT_CATALOG_SOURCE_CHANGED: ' + source['path'])
        return sources, [*omitted, *source_omissions]

    @staticmethod
    def _pin(item):
        return {key: deepcopy(item[key]) for key in ('path', 'sha256', 'bytes', 'source_id', 'role', 'readonly', 'currentness') if key in item}

    @staticmethod
    def _prompt(run, sources, excerpt_chars=650):
        # Send explicit pins for every source. Excerpts are bounded and omissions
        # remain visible; model text never becomes execution or authority.
        excerpts = []
        for index, item in enumerate(sources):
            raw = item.get('snippet', '')
            text = raw[:excerpt_chars] if index < 8 else ''
            excerpts.append({**BranchDevelopment._pin(item), 'excerpt': text,
                'excerpt_truncated': bool(item.get('snippet_truncated')) or len(text) < len(raw),
                'excerpt_sent': bool(text)})
        data = {'request_id': run['id'], 'description': run['description'], 'subject_ref': run['subject_ref'],
            'branch': {key: run['branch'].get(key) for key in ('root_id', 'name', 'source', 'source_digest', 'complete_subtree')},
            'nodes': [{key: node.get(key) for key in ('id', 'name', 'kind', 'parent_id', 'description') if key in node} for node in run['branch']['nodes']],
            'relations': run['branch']['relations'], 'boundary_relations': run['branch']['boundary_relations'],
            'source_package': excerpts, 'coverage': run['coverage']}
        data['coverage'] = {k:v for k,v in data['coverage'].items() if k != 'prompt_projection'}
        if isinstance(data['coverage'].get('catalog_scope'), dict):
            data['coverage']['catalog_scope'] = {k:v for k,v in data['coverage']['catalog_scope'].items()
                if k in {'nodes','internal_relations','boundary_relations','complete_subtree','full_scope_complete','scene_projection_used_as_scope'}}
        if run['branch'].get('communication_projection', {}).get('policy') == 'BRANCH_OVERVIEW_V1':
            # Retain exact full_scope_ref and communication_projection. These
            # local producer details repeat them and individual excerpt flags.
            for field in ('catalog_scope', 'prompt_projection'):
                data['coverage'] = {k:v for k,v in data['coverage'].items() if k != field}
        implement = run.get('execution_mode') == 'IMPLEMENT'
        if implement:
            data['coverage'] = {k:v for k,v in data['coverage'].items() if k not in {'catalog_scope', 'prompt_projection'}}
            data['worker_contract'] = {'worker_ref': 'worker.source.local', 'intent_digest': intent_digest(run),
                'provider': 'local_model', 'source_effect': 'EXACT_PINNED_FILES_ON_OPERATOR_START'}
            if run.get('verification_contract') == REVIEW_CONTRACT:
                data['worker_contract']['verification'] = 'APP_STATIC_CHECKS_THEN_SAAS_CODE_REVIEW_THEN_OWNER_READBACK'
        instructions = (
            'Rozpisz polecenie operatora jako zadanie dla lokalnego workera kodu. Changes=[]. '
            'Dodaj worker_task: schema=lion.source-worker-order/v1, request_id=DATA.request_id, '
            'intent_digest=DATA.worker_contract.intent_digest, worker_ref=worker.source.local, '
            'instruction (konkretne polecenie do 1200 znaków), source_refs (dokładne ścieżki), '
            'verification (warunki, bez poleceń shell). Worker dostanie pełny kod i tylko zaproponuje zmianę; '
            'nie uruchamia testów. Aplikacja sprawdzi składnię, SaaS oceni kod i braki dowodów przed zapisem. '
            if implement else 'Zaplanuj rozwój wskazanej gałęzi. Przy niepełnym kodzie changes=[]. ')
        text = (instructions +
            'Zwróć przez istniejący transport ukończenia tury tylko JSON schema lion.branch-development-plan/v1: '
            'schema,title,summary,steps,unknowns,changes' + (',worker_task' if implement else '') + '. '
            'Step: id,title,description,target_refs (id nodes),source_refs (ścieżki source_package),depends_on (id kroków),'
            'verification. Change: path,expected_sha256,content (pełny plik). '
            'Nie wymyślaj brakujących źródeł. Zakres i braki określa coverage; przegląd gałęzi wymaga changes=[].\nDATA:\n' + canonical(data))
        if run.get('prompt_language') == 'LPCL/1.2':
            from .cognitive_prompt import cognitive_prompt
            instruction = text.split('\nDATA:\n',1)[0] if implement else (
                'Plan gałęzi: tylko JSON schema lion.branch-development-plan/v1: '
                'schema,title,summary,steps,unknowns,changes. Step: id,title,description,target_refs (id nodes),'
                'source_refs (ścieżki source_package),depends_on,verification (tablica). '
                'Change: path,expected_sha256,content. Coverage określa braki: '
                'niepełny kod/przegląd gałęzi => changes=[]. Nie wymyślaj źródeł.')
            text, _ = cognitive_prompt(instruction,data,mission_id=run['id'],
                call_id=run['id']+'-plan',provider='SAAS',recipient_kind='MODEL',recipient_id='saas')
        return text

    @traced('mission')
    def prepare(self, body, *, _legacy=False):
        allowed = {'id', 'description', 'ref', 'context', 'budget', 'execution_mode', 'source_selection', 'predecessor_id', 'planning_strategy'}
        if type(body) is not dict or set(body) - allowed:
            raise ValueError('DEVELOPMENT_PREPARE_FIELDS')
        description = _text(body.get('description'), 'description', 6000)
        mode = body.get('execution_mode', 'PLAN')
        if mode not in {'PLAN', 'IMPLEMENT'}: raise ValueError('DEVELOPMENT_EXECUTION_MODE')
        if mode == 'IMPLEMENT' and not _legacy: return self.fleet.prepare(body)
        if 'planning_strategy' in body:
            raise ValueError('COORDINATION_PLANNING_STRATEGY_REQUIRES_IMPLEMENT_MODE')
        if body.get('predecessor_id') is not None:
            raise ValueError('COORDINATION_SUCCESSOR_REQUIRES_IMPLEMENT_MODE')
        context = deepcopy(body.get('context') or {})
        if type(context) is not dict: raise ValueError('DEVELOPMENT_CONTEXT_OBJECT')
        budget = self._budget(body.get('budget'))
        identifier = body.get('id') or 'development-' + uuid4().hex
        _text(identifier, 'id', 100)
        if any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.' for c in identifier):
            raise ValueError('DEVELOPMENT_ID_INVALID')
        request_digest = digest({'description': description, 'ref': body.get('ref'), 'context': context, 'budget': budget, 'execution_mode': mode})
        with self.lock:
            try:
                existing = self._load(identifier)
            except KeyError: existing = None
            if existing:
                if existing['payload']['request_digest'] != request_digest: raise ConflictError('DEVELOPMENT_REQUEST_ID_REUSED')
                return self._result(existing)
            route = self._route(mode)
            subject, branch, sources, coverage, writable = self._branch(body.get('ref'), context)
            run = {'schema': SCHEMA, 'id': identifier, 'state': 'PREPARED', 'execution_mode': mode, 'description': description,
                'reference': deepcopy(body.get('ref')), 'context': context, 'subject_ref': subject['ref'],
                'selection_resolution': subject.get('selection_resolution'),
                'subject_context_digest': subject['context_digest'], 'branch': branch,
                'source_pins': [self._pin(item) for item in sources], 'coverage': coverage, 'source_writable': writable,
                'source_root_binding': digest(str(self.root)), 'budget': budget, 'request_digest': request_digest,
                'route': {kind: communication_ref(row) for kind, row in route.items()},
                'created_at': now(), 'updated_at': now(), 'result': None, 'transport': None,
                'authority_effect': 'NONE', 'source_effect': 'NONE', 'proposal_only': True,
                **({'prompt_language':'LPCL/1.2'} if mode=='PLAN' else {})}
            if mode == 'IMPLEMENT':
                run.update(verification_contract=REVIEW_CONTRACT, work_roles=deepcopy(ROLES))
                capture_sources(self.source, run)
                if not callable(self.invoke): raise ValueError('DEVELOPMENT_LOCAL_RUNTIME_NOT_CONFIGURED')
                bound = self.invoke('runtime.binding', {})
                bound = bound.get('result', bound)
                if not bound.get('enabled') or not bound.get('binding_digest') or not bound.get('local_model_url'):
                    raise ValueError('DEVELOPMENT_LOCAL_RUNTIME_NOT_CONFIGURED')
                run['local_runtime_binding'] = {k: bound[k] for k in ('binding_digest', 'local_model_url')}
            # The existing Hub compiles its own wrapper with an 8000-character
            # upstream ceiling. Keep the branch projection below a smaller byte
            # ceiling; only optional source excerpts may shrink. Description,
            # graph and all source identities remain exact or preparation fails.
            # Leave room for the canonical Hub's typed contract and references.
            prompt_limit = min(budget['max_input_bytes'], 4800) if branch['source'].get('projection') == 'BRANCH_OVERVIEW_V1' else budget['max_input_bytes']
            for excerpt_chars in ((0,) if mode == 'IMPLEMENT' or branch['source'].get('projection') == 'BRANCH_OVERVIEW_V1' else (650, 320, 128, 0)):
                is_overview = branch['source'].get('projection') == 'BRANCH_OVERVIEW_V1'
                run['coverage']['prompt_projection'] = {
                    'source_excerpt_limit_characters': excerpt_chars,
                    'max_excerpt_sources': 3 if is_overview else 8, 'source_excerpts_shortened': excerpt_chars < 650,
                    'description_truncated': False, 'branch_graph_truncated': is_overview,
                    'source_pins_truncated': False, 'transport': 'CHATGPT_SENTINELX_MCP'}
                if is_overview:
                    run['coverage']['prompt_projection']['branch_projection_explicit'] = True
                run['prompt_preview'] = self._prompt(run, sources, excerpt_chars)
                if len(run['prompt_preview'].encode('utf-8')) <= prompt_limit: break
            if (len(run['prompt_preview'].encode('utf-8')) > prompt_limit
                    and branch['source'].get('source') == 'CATALOG'
                    and branch['source'].get('projection') != 'BRANCH_OVERVIEW_V1'):
                subject, branch, sources, coverage, writable = self._branch(body.get('ref'), context, overview=True)
                prompt_limit = min(budget['max_input_bytes'], 4800)
                run.update(subject_ref=subject['ref'], subject_context_digest=subject['context_digest'], branch=branch,
                    source_pins=[self._pin(item) for item in sources], coverage=coverage, source_writable=writable)
                for excerpt_chars in (0,):
                    run['coverage']['prompt_projection'] = {'source_excerpt_limit_characters': excerpt_chars,
                        'max_excerpt_sources': 3, 'source_excerpts_shortened': True,
                        'description_truncated': False, 'branch_graph_truncated': True, 'branch_projection_explicit': True,
                        'source_pins_truncated': False, 'transport': 'CHATGPT_SENTINELX_MCP'}
                    run['prompt_preview'] = self._prompt(run, sources, excerpt_chars)
                    if len(run['prompt_preview'].encode('utf-8')) <= prompt_limit: break
            if len(run['prompt_preview'].encode('utf-8')) > prompt_limit:
                raise ValueError('DEVELOPMENT_INPUT_BUDGET_EXCEEDED: wybierz mniejszą gałąź lub krótszy opis')
            run['digest'] = digest(run)
            generation = {'id': identifier, 'mission_id': 'mission-' + identifier, 'epoch': 1,
                'context_digest': digest({'branch': branch, 'source_pins': run['source_pins']}),
                'criteria_digest': digest({'plan': IMPLEMENT_OUTPUT_SCHEMA, 'review': REVIEW_SCHEMA, 'roles': ROLES}) if mode == 'IMPLEMENT' else digest(OUTPUT_SCHEMA),
                'reference': subject['ref'], 'budget': budget}
            run['program'] = self._mission(run).register(generation)
            record = self.registry.put({'id': identifier, 'identity_ref': 'branch-development:' + identifier,
                'kind': REQUEST_KIND, 'name': 'Rozwój · ' + branch['name'][:220], 'scope': 'CANDIDATE',
                'description': description, 'payload': run}, 0)['artifact']
            return self._result(record)

    def _load(self, identifier):
        record = self.registry.get(identifier)['artifact']
        if record.get('kind') != REQUEST_KIND or record.get('payload', {}).get('schema') != SCHEMA:
            raise ValueError('DEVELOPMENT_REQUEST_REQUIRED')
        if record['payload']['source_root_binding'] != digest(str(self.root)):
            raise ConflictError('DEVELOPMENT_SOURCE_ROOT_CHANGED')
        return record

    def _save(self, record, run):
        recorder(self.workspace).record('mission','STATE_TRANSITION',request_id=run.get('id'),state=run.get('state'),reason=run.get('reason'))
        run['updated_at'] = now()
        if run['state'] in TERMINAL and not run.get('ended_unix'):run['ended_unix']=time.time()
        result=self.registry.put({'id': record['id'], 'payload': run}, record['revision'])['artifact']
        self.observations.snapshot(run)
        return result

    def _result(self, record):
        run = deepcopy(record['payload'])
        if run.get('state')=='REJECTED' and str(run.get('reason','')).startswith('FLEET_PLAN_NEEDS_SOURCE') and run.get('raw_response'):
            try:
                from .development_plan_format import parse_plan
                proposal,_=parse_plan(run['raw_response'])
                if not proposal['worker_tasks'] and proposal['unknowns']:
                    run.update(state='NEEDS_SOURCE',reason='Plan wymaga uzupełnienia źródeł funkcjonalności.',result=proposal,result_digest=digest(proposal),
                        source_gap={'code':'FLEET_PLAN_NEEDS_SOURCE','missing':proposal['unknowns'],'selected_paths':[p['path'] for p in run['source_pins']]},
                        state_projection={'stored_state':'REJECTED','basis':'ARCHIVED_VALID_SOURCE_GAP_PLAN_NO_EXECUTION'})
            except (ValueError,KeyError):pass
        run.update(id=record['id'], revision=record['revision'], artifact_digest=record['digest'])
        if run.get('workflow') == 'lion.fleet-development/v1': self.fleet.decorate(run)
        if run.get('outline_policy'):
            from .development_outline_recovery import control
            run['outline_control']=control(self.fleet,run)
        if run.get('workflow')=='lion.fleet-development/v1':
            from .development_verification_continuation import control
            run['verification_control']=control(self.fleet,run)
            from .development_worker_continuation import control as worker_control
            run['worker_control']=worker_control(self.fleet,run)
            from .development_capability_phases import control as capability_control
            run['capability_control']=capability_control(run)
        run['observations']=self.observations.view(run)
        run['progress'] = {'state':'WORKER_RUNNING', 'phase':run.get('worker_stage')} if run['state'] == 'WORKER_RUNNING' else self._mission(run).snapshot(run['id'])
        return {'schema': SCHEMA, 'run': run}

    def get(self, identifier):
        with self.lock: return self._result(self._load(identifier))

    def list(self, limit=50, offset=0, reference=None):
        if type(limit) is not int or not 1 <= limit <= 100: raise ValueError('DEVELOPMENT_LIST_LIMIT')
        if type(offset) is not int or offset < 0: raise ValueError('DEVELOPMENT_LIST_OFFSET')
        if reference is not None:
            from .development_references import canonical_reference
            try: reference = canonical_reference(self.model, reference)
            except (TypeError, ValueError, KeyError): raise ValueError('DEVELOPMENT_LIST_REFERENCE') from None
        identity = lambda ref: tuple(ref.get(key) for key in ('kind', 'id', 'project_id', 'snapshot_id'))
        records, scan = [], 0
        while True:
            page = self.registry.query(kind=REQUEST_KIND, limit=500, offset=scan)
            for row in page['items']:
                record = self.registry.get(row['id'])['artifact']; run = record['payload']
                if run.get('source_root_binding') != digest(str(self.root)): continue
                if reference is None or identity(run['subject_ref']) == identity(reference): records.append(record)
            if not page['has_more']: break
            scan += 500
        records.sort(key=lambda record: (record['payload']['created_at'], record['id']), reverse=True)
        return {'schema': SCHEMA, 'items': [self._result(record)['run'] for record in records[offset:offset+limit]],
            'total': len(records), 'offset': offset, 'has_more': offset + limit < len(records),
            'reference': reference}

    def _current(self, run):
        if ((run.get('program') or {}).get('program_kind') == 'SAVED_WORKER_CONTINUATION'
                and run.get('worker_continuation_policy') != 'SAVED_WORKER_CONTINUATION_V1'):
            raise ConflictError('WORKER_CONTINUATION_PROGRAM_POLICY_CHANGED')
        if run.get('route_mode') == 'FLEET':
            self.fleet.route_for(run)
            self.fleet.assert_plan_contract(run)
            self.fleet.assert_worker_contract(run)
            self.fleet.assert_revision_context(run)
        else:
            self._route(run.get('execution_mode', 'PLAN'))
        branch = run['branch']
        source = branch['source']
        if source.get('source') != 'NONE':
            current = self.devices.scope_preview(source)
            if current['source_digest'] != branch['source_digest']:
                raise ConflictError('DEVELOPMENT_BRANCH_CHANGED')
        else:
            subject = self.model.fresh_subject(run['reference'], run['context'])
            if subject['context_digest'] != run['subject_context_digest']:
                raise ConflictError('DEVELOPMENT_SUBJECT_CHANGED')
        for pin in run['source_pins']:
            current = self.source.read(pin['path'])
            if current['sha256'] != pin['sha256']:
                raise ConflictError('DEVELOPMENT_SOURCE_CHANGED: ' + pin['path'])
        route = (self.fleet.route_for(run) if run.get('route_mode') == 'FLEET'
                 else self._route(run.get('route_mode', run.get('execution_mode', 'PLAN'))))
        if {kind: communication_ref(row) for kind, row in route.items()} != run['route']:
            raise ConflictError('DEVELOPMENT_ROUTE_CHANGED')
        if run.get('verification_continuation_policy')=='SAVED_CANDIDATE_VERIFICATION_V1':
            from .development_verification_continuation import current
            current(self.fleet,run)
        if run.get('worker_continuation_policy')=='SAVED_WORKER_CONTINUATION_V1':
            from .development_worker_continuation import current
            current(self.fleet,run)

    @staticmethod
    def _passed(result, **evidence):
        return {'state': 'PASS', 'evidence': {'complete': True, **evidence}, 'result': result}

    @staticmethod
    def _transport_metadata(transport, exchange):
        value = {**transport, **{key: deepcopy(exchange[key]) for key in CANONICAL_TRANSPORT_FIELDS if key in exchange},
            'native_url': exchange.get('native_url'), 'send_count': exchange.get('send_count', 0),
            'proof': deepcopy(exchange.get('proof')), 'response_envelope': deepcopy(exchange.get('response_envelope'))}
        # Explicit aliases keep local Studio scope apart from actual upstream
        # canonical identities. In particular a local mission does not register
        # or bind an ai_platform Mission Control mission.
        leg = exchange.get('canonical_leg') or {}
        dispatch = leg.get('transport') or {}
        value['dispatch_wait'] = {'reason': dispatch.get('reason') or dispatch.get('error'), 'state': leg.get('status') or leg.get('state'),
            'attempt_admitted': leg.get('transport_attempt_admitted') is True, 'send_count': exchange.get('send_count', 0)}
        value['app_conversation_id'] = transport.get('conversation_id')
        value['local_mission_id'] = transport.get('mission_id')
        value['app_binding_epoch'] = transport.get('binding_epoch')
        return value

    @traced('mission')
    def start(self, body):
        if type(body) is not dict or set(body) != {'id', 'expected_digest'}: raise ValueError('DEVELOPMENT_START_FIELDS')
        with self.lock:
            record = self._load(body['id']); run = deepcopy(record['payload'])
            if run.get('coordination', {}).get('state') == 'DEFERRED':
                if body['expected_digest'] != run['digest']:
                    raise ConflictError('DEVELOPMENT_PREPARED_DIGEST_CHANGED')
                return self._result(record)
            if run.get('workflow') == 'lion.fleet-development/v1': return self.fleet.start(body, record, run)
            if body['expected_digest'] != run['digest']: raise ConflictError('DEVELOPMENT_PREPARED_DIGEST_CHANGED')
            if run['state'] not in {'PREPARED', 'BLOCKED'}: return self._result(record)
            if len(run['prompt_preview'].encode('utf-8')) > MAX_CANONICAL_INPUT_BYTES:
                run.update(state='BLOCKED', reason='DEVELOPMENT_CANONICAL_INPUT_BUDGET_EXCEEDED: przygotuj nową, mniejszą misję dla transportu Node.js')
                return self._result(self._save(record, run))
            if run.get('transport') and time.time() > run['deadline_unix']:
                run.update(state='TIMED_OUT', reason='DEVELOPMENT_TIME_BUDGET_EXHAUSTED; prepare a new mission explicitly')
                self._cancel_unsent(run)
                self._retire(run)
                return self._result(self._save(record, run))
            self._current(run)
            try:
                provider = self.ensure_provider() if self.ensure_provider is not None else self.devices.broker.snapshot().get('runtime', {})
            except (ValueError, OSError) as error:
                run.update(state='BLOCKED', reason=str(error)[:1000]); return self._result(self._save(record, run))
            # Cold startup can take tens of seconds. Re-check the exact source,
            # project and binding after waiting, before admission or dispatch.
            self._current(run)
            if run.get('transport'):
                # An explicit retry may resume only the same proven unsent
                # invocation. Never mint a replacement conversation or request.
                exchange = self.devices.broker.get(run['transport']['request_id'])
                if exchange.get('canonical_adapter') and not (exchange.get('canonical_can_dispatch') is True
                        and exchange.get('send_count') == 0 and exchange['state'] in {'WAITING_LOGIN', 'QUEUED', 'FAILED'}):
                    # Delivery or uncertainty may have changed since the UI
                    # offered retry. Reconcile that exact request rather than
                    # asking the canonical owner for another send.
                    return self.observe(run['id'])
                exchange = self.devices.broker.resume(exchange['id'], exchange['identity_digest'])
                run.update(state='SUBMITTED', reason=None, provider=provider,
                    transport={**self._transport_metadata(run['transport'], exchange), 'state': exchange['state']})
                return self._result(self._save(record, run))
            run['operator_activation'] = {'event': 'EXPLICIT_DEVELOPMENT_START', 'request_digest': run['digest'],
                'program_digest': run['program']['canonical_source_digest'], 'source_pins': deepcopy(run['source_pins']),
                'execution_mode': run.get('execution_mode', 'PLAN')}
            run.update(state='ADMITTED', admitted_at=now(), deadline_unix=time.time() + run['budget']['max_seconds'], provider=provider)
            record = self._save(record, run)  # registry CAS admits exactly one start
            program = run['program']
            self._mission(run).activate(run['id'], 1, program['canonical_source_digest'], 'EXPLICIT_DEVELOPMENT_START')
            self._mission(run).run_phase(run['id'], 'BIND_CONTEXT', lambda: (self._current(run) or self._passed(run['subject_ref'], context_digest=program['binding']['context_digest'])), 1)
            def submit():
                nonlocal record, run
                route = self._route(run.get('execution_mode', 'PLAN')); data = deepcopy(route['binding']['data'])
                data['scope'] = {**deepcopy(run['branch']['source']), 'kind': 'MISSION', 'mission_id': program['mission_id']}
                # NONE scopes carry exact selected branch metadata in the prompt;
                # STUDIO scopes additionally materialize the complete subtree.
                binding = self.devices.save('BINDING', 'bind-' + run['id'], 'Rozwój · wybrana gałąź', data)
                function = self.devices.save('FUNCTION', 'function-' + run['id'], 'Rozwój · misja', {'binding': communication_ref(binding), 'defaults': {}, 'deck': False})
                session = self.devices.create_session({'session_id': 'session-' + run['id'], 'function': communication_ref(function), 'name': 'Rozwój · ' + run['branch']['name'][:150]})
                plan = self.devices.plan({'request_id': 'request-' + run['id'], 'session_id': session['id'], 'input': {'message': run['prompt_preview']}})
                run['transport'] = {'request_id': plan['id'], 'session_id': session['id'], 'conversation_id': session['conversation_id'],
                    'mission_id': session['mission_id'], 'binding_epoch': session['binding_epoch'], 'binding': session['binding'], 'function': session['function'],
                    'plan_digest': plan['plan_digest'], 'native_url': plan.get('native_url'), 'send_count': plan.get('send_count', 0)}
                record = self._save(record, run)  # exact invocation persists before queue admission
                invocation = self.devices.execute(plan['id'], plan['plan_digest'])
                exchange = self.devices.broker.get(invocation['id'])
                run.update(state='SUBMITTED', transport={**self._transport_metadata(run['transport'], exchange), 'state': invocation['state']})
                record = self._save(record, run)
                return {'state': 'WAITING', 'evidence': {'complete': False, 'request_id': invocation['id']}, 'result': {'request_id': invocation['id']}}
            try:
                self._mission(run).run_phase(run['id'], 'SAAS_PLAN', submit, 1)
            except Exception as error:
                latest = self._load(run['id']); run = deepcopy(latest['payload'])
                known_budget_refusal = not run.get('transport') and str(error).startswith('COMMUNICATION_COMPILED_PROMPT_8000_LIMIT')
                run.update(state='REJECTED' if known_budget_refusal else 'OUTCOME_UNKNOWN', reason=str(error)[:1000]); record = self._save(latest, run)
            return self._result(record)

    def _validate_plan(self, run, candidate):
        implement = run.get('execution_mode') == 'IMPLEMENT'
        validate(candidate, IMPLEMENT_OUTPUT_SCHEMA if implement else OUTPUT_SCHEMA, 'development_plan')
        if implement:
            validate_order(run, candidate['worker_task'])
            if candidate['changes']: raise ValueError('DEVELOPMENT_SAAS_MUST_DELEGATE_NOT_WRITE')
        if not candidate['steps']: raise ValueError('DEVELOPMENT_PLAN_STEPS_REQUIRED')
        if len(canonical(candidate).encode('utf-8')) > run['budget']['max_output_bytes']: raise ValueError('DEVELOPMENT_OUTPUT_BUDGET_EXCEEDED')
        targets = {node['id'] for node in run['branch']['nodes']}
        targets.add(run['branch']['root_id'])
        sources = {pin['path']: pin for pin in run['source_pins']}
        steps = {step['id']: step for step in candidate['steps']}
        if len(steps) != len(candidate['steps']): raise ValueError('DEVELOPMENT_DUPLICATE_STEP')
        for step in steps.values():
            if set(step['target_refs']) - targets or set(step['source_refs']) - set(sources): raise ValueError('DEVELOPMENT_OUTSIDE_SCOPE')
            if set(step['depends_on']) - set(steps) or step['id'] in step['depends_on']: raise ValueError('DEVELOPMENT_STEP_DEPENDENCY_INVALID')
        active, done = set(), set()
        def visit(identifier):
            if identifier in active: raise ValueError('DEVELOPMENT_DEPENDENCY_CYCLE')
            if identifier in done: return
            active.add(identifier)
            for previous in steps[identifier]['depends_on']: visit(previous)
            active.remove(identifier); done.add(identifier)
        for key in steps: visit(key)
        paths = set()
        for change in candidate['changes']:
            path = change['path']
            if path in paths or path not in sources: raise ValueError('DEVELOPMENT_CHANGE_OUTSIDE_SCOPE_OR_DUPLICATE')
            paths.add(path)
            if change['expected_sha256'] != sources[path]['sha256']: raise ConflictError('DEVELOPMENT_CHANGE_SHA_MISMATCH')
            if sources[path].get('readonly') or not run['source_writable']: raise ValueError('DEVELOPMENT_SOURCE_READONLY')
        return candidate

    def _archive(self, record, run, candidate):
        identifier = run['id'] + ':plan'
        try: plan = self.registry.get(identifier)['artifact']
        except KeyError:
            plan = self.registry.put({'id': identifier, 'identity_ref': 'branch-development-plan:' + run['id'],
                'kind': PLAN_KIND, 'name': candidate['title'], 'description': candidate['summary'], 'scope': 'CANDIDATE',
                'payload': {'schema': PLAN_SCHEMA, 'proposal': candidate, 'request_id': run['id'], 'request_digest': run['digest'],
                    'context_digest': run['program']['binding']['context_digest'], 'source_pins': run['source_pins'],
                    'transport': run['transport'], 'qualification': 'NATIVE_SAAS_PROPOSAL_NOT_EXECUTION_FACT', 'authority_effect': 'NONE'}}, 0)['artifact']
        if plan['payload'].get('request_digest') != run['digest'] or digest(plan['payload'].get('proposal')) != digest(candidate):
            raise ConflictError('DEVELOPMENT_ARCHIVE_CONFLICT')
        for ordinal, step in enumerate(candidate['steps']):
            step_id = identifier + ':step:' + str(ordinal + 1)
            try: existing = self.registry.get(step_id)['artifact']
            except KeyError:
                self.registry.put({'id': step_id, 'identity_ref': 'branch-development-step:' + run['id'] + ':' + str(ordinal + 1),
                    'parent_id': identifier, 'kind': 'BRANCH_DEVELOPMENT_STEP', 'name': step['title'], 'description': step['description'],
                    'scope': 'CANDIDATE', 'payload': {'request_id': run['id'], 'plan_digest': digest(candidate), 'step': step}}, 0)
            else:
                if existing['payload'].get('step') != step: raise ConflictError('DEVELOPMENT_STEP_ARCHIVE_CONFLICT')
        return {'id': plan['id'], 'revision': plan['revision'], 'digest': plan['digest']}

    def _local_phase(self, run, phase, readback):
        try:
            return self._mission(run).run_phase(run['id'], phase, readback, 1)
        except HelpMissionError as error:
            if str(error) != 'HELP_MISSION_UNKNOWN_OUTCOME_REQUIRES_READBACK_NO_REPLAY':
                raise
            # These two local phases have deterministic validation and exact
            # registry IDs. Read existing records and fill only missing archive
            # records, then reconcile that same attempt. No SaaS/source replay.
            return self._mission(run).reconcile_phase(run['id'], phase, readback(), 1)

    @staticmethod
    def _awaits_readback(run):
        # A proven no-attempt refusal still owns its admitted canonical request.
        # Read its exact eventual delivery without turning a blocked state into
        # permission to retry transport or create another conversation.
        return run['state'] in PENDING or run['state'] == 'BLOCKED' and bool(run.get('transport'))

    def observe(self, identifier):
        with self.lock:
            record = self._load(identifier); run = deepcopy(record['payload'])
            if run.get('workflow') == 'lion.fleet-development/v1': return self.fleet.observe(record, run)
            if run['state'] == 'TIMED_OUT':
                # Preserve the old admission/deadline/program. Late readback is
                # visible evidence, never renewed permission for worker effects.
                return self._observe_expired(record, run)
            if run['state'] == 'REVIEW_PENDING': return self._observe_review(record, run)
            if run.get('worker_stage') and run['state'] == 'OUTCOME_UNKNOWN': return self._result(record)
            if run['state'] in {'WORKER_QUEUED', 'WORKER_RUNNING', 'APPLY_QUEUED', 'APPLY_RUNNING'}:
                if run['id'] not in self._worker_jobs:
                    if run['state'] in {'WORKER_RUNNING', 'APPLY_RUNNING'}:
                        run.update(state='OUTCOME_UNKNOWN', reason='DEVELOPMENT_LOCAL_WORKER_READBACK_REQUIRED_NO_REPLAY')
                        return self._result(self._save(record, run))
                    self._start_worker(run['id'])
                return self._result(record)
            if not self._awaits_readback(run): return self._result(record)
            if time.time() > run['deadline_unix']:
                run.update(state='TIMED_OUT', reason='DEVELOPMENT_TIME_BUDGET_EXHAUSTED; late output retained by transport, not accepted')
                self._cancel_unsent(run)
                self._retire(run); return self._result(self._save(record, run))
            transport = run.get('transport')
            if not transport:
                run.update(state='OUTCOME_UNKNOWN', reason='DEVELOPMENT_ADMISSION_WITHOUT_TRANSPORT_NO_RESEND')
                return self._result(self._save(record, run))
            try: invocation = self.devices.invocation(transport['request_id'])
            except KeyError:
                run.update(state='OUTCOME_UNKNOWN', reason='DEVELOPMENT_INVOCATION_MISSING_NO_RESEND')
                return self._result(self._save(record, run))
            exchange = self.devices.broker.get(invocation['id'])
            run['transport'] = {**self._transport_metadata(transport, exchange), 'state': invocation['state'],
                'context_digest': exchange.get('context_digest'),
                'projection_digest': exchange.get('projection_digest'), 'payload_digest': sha256(exchange['payload'].encode('utf-8')).hexdigest(),
                'proof': exchange.get('proof'), 'response_envelope': exchange.get('response_envelope')}
            if invocation['state'] == 'QUEUED':
                runtime = self.devices.broker.snapshot()['runtime']
                run['transport']['worker_state'] = runtime.get('state')
                waits = {'LOGIN_REQUIRED': 'Zaloguj się przez „Połączenie SaaS”; zapytanie czeka w kolejce.',
                    'PROFILE_IN_USE': 'Profil SaaS jest zajęty. Zamknij poprzednie okno brokera i uruchom połączenie.',
                    'FAILED': 'Nie udało się uruchomić przeglądarki SaaS. Otwórz połączenie i sprawdź diagnostykę.',
                    'BROWSER_EXITED': 'Przeglądarka SaaS zakończyła pracę. Uruchom ponownie połączenie.',
                    'HEARTBEAT_EXPIRED': 'Brak aktualnego sygnału przeglądarki SaaS. Sprawdź połączenie.'}
                run['reason'] = waits.get(runtime.get('state'))
                observation = runtime.get('session_observation') or {}
                if runtime.get('state') == 'COMPOSER_OBSERVED' and observation.get('empty') is False:
                    run['reason'] = 'W sesji SaaS jest niewysłany szkic. Sprawdź go przez „Połączenie SaaS”; zapytanie pozostaje w kolejce.'
            if invocation['state'] == 'COMPLETED':
                try:
                    self._current(run)
                    candidate = self._validate_plan(run, invocation['output'])
                except (ValueError, KeyError, ConflictError) as error:
                    run.update(state='REJECTED', reason=str(error)[:1000], rejected_output=invocation.get('output'))
                    return self._result(self._save(record, run))
                try:
                    self._mission(run).reconcile_phase(run['id'], 'SAAS_PLAN', self._passed({'result_digest': digest(candidate)}, request_id=invocation['id'], response_digest=exchange.get('response_digest')), 1)
                    self._local_phase(run, 'VALIDATE_PLAN', lambda: self._passed({'result_digest': digest(candidate)}, validation='SCOPE_SCHEMA_DAG_AND_SOURCE_PINS'))
                    archived = self._local_phase(run, 'ARCHIVE_PLAN', lambda: self._passed(self._archive(record, run, candidate), archive_readback=True))
                    run.update(state='PLAN_READY', result=candidate, result_digest=digest(candidate), plan_artifact_ref=archived['result'], completed_at=now(), reason=None)
                    if run.get('execution_mode') == 'IMPLEMENT':
                        run.update(state='WORKER_QUEUED', completed_at=None)
                except (ValueError, KeyError, ConflictError, OSError) as error:
                    run.update(state='OUTCOME_UNKNOWN', reason='DEVELOPMENT_LOCAL_READBACK_REQUIRED: ' + str(error)[:900])
            elif invocation['state'] in UNCERTAIN:
                run.update(state='OUTCOME_UNKNOWN', reason='DEVELOPMENT_READBACK_REQUIRED_NO_RESEND')
            elif (invocation['state'] in {'FAILED', 'BLOCKED', 'WAITING_LOGIN', 'DRAFT_PRESENT'}
                    or invocation['state'] == 'QUEUED' and exchange.get('canonical_can_dispatch') is True) and invocation.get('send_count', 0) == 0:
                run.update(state='BLOCKED', reason=exchange.get('error') or invocation['state'])
            elif invocation['state'] == 'CANCELLED':
                run.update(state='CANCELLED', reason='DEVELOPMENT_TRANSPORT_CANCELLED')
                self._retire(run)
            elif invocation['state'] in {'OUTPUT_INVALID', 'FAILED'}:
                run.update(state='REJECTED', reason=invocation.get('validation_error') or invocation['state'])
            else: run['state'] = 'SUBMITTED'
            saved = self._save(record, run)
            if run['state'] == 'WORKER_QUEUED': self._start_worker(run['id'])
            return self._result(saved)

    def _start_worker(self, identifier):
        if identifier in self._worker_jobs: return
        self._worker_jobs.add(identifier)
        from .diagnostics import background
        Thread(target=background(self._worker_job), args=(identifier,), daemon=True,
               name='studio-source-worker-' + identifier[-12:]).start()

    def _worker_job(self, identifier):
        try:
            with self.lock:
                record = self._load(identifier); run = deepcopy(record['payload'])
                if run['state'] not in {'WORKER_QUEUED', 'APPLY_QUEUED'}: return
                self._current(run)
                activation = run.get('operator_activation') or {}
                if (activation.get('request_digest') != run['digest'] or activation.get('execution_mode') != 'IMPLEMENT'
                        or activation.get('source_pins') != run['source_pins']
                        or activation.get('program_digest') != run['program']['canonical_source_digest']):
                    raise ConflictError('DEVELOPMENT_WORKER_ACTIVATION_MISMATCH')
                if run['state'] == 'APPLY_QUEUED':
                    self._finish_worker_write(run)
                    return
                run.update(state='WORKER_RUNNING', worker_stage='LOCAL_WORKER')
                record = self._save(record, run)
            order = run['result']['worker_task']
            recorder(self.workspace).record('worker', 'LOCAL_INFERENCE_STARTED', request_id=identifier, stage='LOCAL_WORKER')
            generated = self._mission(run).run_phase(identifier, 'LOCAL_WORKER',
                lambda: self._passed(invoke_worker(self.invoke, self.source, run, order), inference_observed=True), 1)['result']
            with self.lock:
                current = self._load(identifier)
                if current['payload']['state'] != 'WORKER_RUNNING': return
                self._current(run)
                run['local_worker'] = generated
                run['worker_stage'] = 'VERIFY_CHANGES'
                self._save(current, run)
            def prepare():
                self._current(run)
                changes = verify_edits(self.source, run, order, generated['output'])
                from .operational_spaces import OperationalSpaces
                from .functional_changes import FunctionalChanges
                spaces = OperationalSpaces(self.workspace, self.root)
                indexed = spaces.index_sources([c['path'] for c in changes])['items']
                by_path = {i['metadata']['source_workspace']['path']: i for i in indexed}
                definition = spaces.save({'kind':'FUNCTIONALITY', 'name':'Worker · ' + identifier,
                    'purpose':run['description'], 'intent':'CANDIDATE'})['definition']
                scope = spaces.save({'kind':'SCOPE', 'name':'Worker źródła · ' + identifier,
                    'functionality_id':definition['id'], 'seeds':[by_path[c['path']]['id'] for c in changes],
                    'profile':{'max_depth':0}})['definition']
                snapshot = spaces.capture(scope['id'], snapshot_role='BASELINE')['snapshot']
                bundle = FunctionalChanges(self.workspace, self.root).plan(snapshot['id'],
                    [{'artifact_id':by_path[c['path']]['id'], 'content':c['content']} for c in changes], title='Worker · ' + identifier)['bundle']
                return self._passed({'bundle':bundle, 'changes_digest':digest(changes), 'changes':changes}, static_syntax=True, source_pins_current=True)
            prepared = self._mission(run).run_phase(identifier, 'VERIFY_CHANGES', prepare, 1)['result']
            with self.lock:
                current = self._load(identifier)
                if current['payload']['state'] != 'WORKER_RUNNING': return
                run.update(change_bundle=prepared['bundle'])
                self._save(current, run)
                if run.get('verification_contract') == REVIEW_CONTRACT:
                    self._begin_review(run, prepared['changes'])
                else:
                    self._finish_worker_write(run)
        except Exception as error:
            recorder(self.workspace).exception('worker', error, request_id=identifier)
            with self.lock:
                record = self._load(identifier); run = deepcopy(record['payload'])
                if run['state'] not in {'CANCELLED', 'CHANGES_APPLIED'}:
                    # Preserve every owner plan and receipt. No inference or source replay.
                    uncertain = bool(run.get('change_bundle')) or isinstance(error, HelpMissionError)
                    if run.get('change_bundle'):
                        from .functional_changes import FunctionalChanges
                        run['change_bundle'] = FunctionalChanges(self.workspace, self.root).get(run['change_bundle']['id'])['bundle']
                        if run['change_bundle']['status'] != 'PLANNED': run['source_effect'] = 'READBACK_REQUIRED'
                    run.update(state='OUTCOME_UNKNOWN' if uncertain else 'WORKER_FAILED',
                        reason='DEVELOPMENT_WORKER_READBACK_REQUIRED: ' + str(error)[:700] if uncertain else str(error)[:900])
                    self._save(record, run)
        finally:
            with self.lock: self._worker_jobs.discard(identifier)

    def _finish_worker_write(self, run):
        from .functional_changes import FunctionalChanges
        owner = FunctionalChanges(self.workspace, self.root)
        self._current(run)
        if run.get('verification_contract') == REVIEW_CONTRACT:
            review = validate_review(run, run.get('saas_review'))
            if review['verdict'] != 'APPROVE': raise ConflictError('DEVELOPMENT_REVIEW_APPROVAL_REQUIRED')
            # Rebuild the exact proposal from the pinned original and inference,
            # rather than trusting mutable bundle display fields after review.
            changes = verify_edits(self.source, run, run['result']['worker_task'], run['local_worker']['output'])
            if package_review(self.source, run, changes)['digest'] != run['review_package']['digest']:
                raise ConflictError('DEVELOPMENT_REVIEW_PROPOSAL_CHANGED')
            bundle = owner.get(run['change_bundle']['id'])['bundle']
            if bundle['artifact_digest'] != run['reviewed_bundle_digest']:
                raise ConflictError('DEVELOPMENT_REVIEW_BUNDLE_CHANGED')
        run.update(state='APPLY_RUNNING', worker_stage='APPLY_CHANGES')
        self._save(self._load(run['id']), run)
        applied = self._mission(run).run_phase(run['id'], 'APPLY_CHANGES',
            lambda: self._apply_worker_bundle(owner, run['change_bundle']), 1)['result']
        run['change_bundle'] = applied['bundle']
        run['worker_stage'] = 'RECONCILE_CHANGES'; self._save(self._load(run['id']), run)
        reconciled = self._mission(run).run_phase(run['id'], 'RECONCILE_CHANGES',
            lambda: self._reconcile_worker_bundle(owner, applied['bundle']), 1)['result']
        run.update(change_bundle=reconciled['bundle'], state='CHANGES_APPLIED', source_effect='SOURCE_CHANGED',
            proposal_only=False, completed_at=now(), reason=None, worker_stage='DONE')
        self._save(self._load(run['id']), run)
        recorder(self.workspace).record('worker', 'SOURCE_POSTIMAGE_RECONCILED', request_id=run['id'], state='CHANGES_APPLIED')

    def _begin_review(self, run, changes):
        self._current(run)
        package = package_review(self.source, run, changes)
        prompt = review_prompt(package)
        # Reuse the canonical conversation/native SaaS thread. The review has
        # its own exact request and frozen payload, not another mission/start.
        request_id = 'request-' + run['id'] + '-review'
        source = {'communication': {'mission_id': run['program']['mission_id'],
            'session_id': run['transport']['session_id'], 'review_of': run['transport']['request_id']}}
        exchange = self.devices.broker.plan({'request_id': request_id,
            'conversation_id': run['transport']['conversation_id'], 'message': prompt,
            'route': 'SAAS', 'role': 'MODEL', 'source': source,
            'artifacts': [{'id': 'ports-and-contract', 'media_type': 'application/json',
                'content': canonical({'input': {'message': prompt}, 'output_schema': REVIEW_SCHEMA})}]})
        run.update(state='REVIEW_PENDING', worker_stage='SAAS_REVIEW', review_package=package,
            reviewed_bundle_digest=run['change_bundle']['artifact_digest'],
            review_transport={'request_id': request_id, 'identity_digest': exchange['identity_digest'],
                              'conversation_id': exchange['conversation_id'], 'state': exchange['state']})
        self._save(self._load(run['id']), run)  # durable intent before admission
        def submit():
            self._current(run)
            self.devices.broker.execute(request_id, exchange['identity_digest'])
            return {'state': 'WAITING', 'evidence': {'complete': False, 'request_id': request_id},
                    'result': {'request_id': request_id, 'review_digest': package['digest']}}
        self._mission(run).run_phase(run['id'], 'SAAS_REVIEW', submit, 1)

    def _observe_review(self, record, run):
        if time.time() > run['deadline_unix']:
            run.update(state='TIMED_OUT', reason='DEVELOPMENT_REVIEW_TIME_BUDGET_EXHAUSTED; zachowano propozycję bez zapisu')
            self._cancel_unsent(run); self._retire(run)
            return self._result(self._save(record, run))
        exchange = self.devices.broker.get(run['review_transport']['request_id'])
        run['review_transport'] = {**self._transport_metadata(run['review_transport'], exchange), 'state': exchange['state']}
        if exchange['state'] == 'DELIVERED':
            from .communication_devices import parse_output
            try:
                self._current(run)
                review = validate_review(run, parse_output(exchange['response'], REVIEW_SCHEMA))
                run['saas_review'] = review
                accepted = review['verdict'] == 'APPROVE'
                self._mission(run).reconcile_phase(run['id'], 'SAAS_REVIEW', {
                    'state': 'PASS' if accepted else 'FAIL',
                    'evidence': {'complete': True, 'review_digest': run['review_package']['digest'],
                        'response_digest': exchange.get('response_digest'), 'cognitive_review_only': True},
                    'result': review}, 1)
                run.update(state='APPLY_QUEUED' if accepted else 'REJECTED',
                    worker_stage='APPLY_CHANGES' if accepted else 'REVIEW_REJECTED',
                    reason=None if accepted else 'DEVELOPMENT_SAAS_REVIEW_' + review['verdict'] + ': ' + review['summary'])
            except (ValueError, KeyError, ConflictError) as error:
                run.update(state='REJECTED', reason=str(error)[:1000])
        elif exchange['state'] in UNCERTAIN | {'FAILED', 'WAITING_LOGIN', 'DRAFT_PRESENT'}:
            run['reason'] = exchange.get('error') or 'DEVELOPMENT_REVIEW_READBACK_REQUIRED_NO_RESEND'
            if exchange['state'] == 'FAILED' and exchange.get('send_count', 0) == 0:
                run['state'] = 'REJECTED'
        saved = self._save(record, run)
        if run['state'] == 'APPLY_QUEUED': self._start_worker(run['id'])
        return self._result(saved)

    def _observe_expired(self, record, run):
        transport = run.get('fleet_active_transport') or run.get('review_transport') or run.get('transport')
        if not transport: return self._result(record)
        exchange = self.devices.broker.get(transport['request_id'])
        observation = {'state': exchange['state'], 'request_id': exchange['id'],
            'response_digest': exchange.get('response_digest'), 'proof': exchange.get('proof'),
            'accepted_for_execution': False, 'reason': 'MISSION_TIME_BUDGET_EXHAUSTED'}
        if exchange['state'] == 'DELIVERED': observation['response'] = exchange['response']
        run['response_observation'] = observation
        key = 'review_transport' if run.get('review_transport') else 'transport'
        run[key] = {**self._transport_metadata(transport, exchange), 'state': exchange['state']}
        return self._result(self._save(record, run))

    @staticmethod
    def _apply_worker_bundle(owner, bundle):
        current = owner.get(bundle['id'])['bundle']
        if current['status'] != 'PLANNED': raise ConflictError('DEVELOPMENT_WORKER_BUNDLE_NOT_PLANNED')
        result = owner.dispatch('changes.execute', {'id':current['id'], 'expected_revision':current['revision']})
        if result['bundle']['status'] != 'APPLIED': raise ConflictError('DEVELOPMENT_WORKER_SOURCE_WRITE_UNCONFIRMED')
        return BranchDevelopment._passed(result, owner_receipts_observed=True)

    @staticmethod
    def _reconcile_worker_bundle(owner, bundle):
        current = owner.get(bundle['id'])['bundle']
        result = owner.dispatch('changes.reconcile', {'id':current['id'], 'expected_revision':current['revision']})
        if result['bundle']['status'] != 'APPLIED': raise ConflictError('DEVELOPMENT_WORKER_POSTIMAGE_NOT_RECONCILED')
        return BranchDevelopment._passed(result, independent_source_readback=True)

    def reconcile_worker(self, body):
        if type(body) is not dict or set(body) != {'id', 'expected_revision'}:
            raise ValueError('DEVELOPMENT_WORKER_RECONCILE_FIELDS')
        with self.lock:
            record = self._load(body['id']); run = deepcopy(record['payload'])
            if type(body['expected_revision']) is not int or body['expected_revision'] != record['revision']:
                raise ConflictError('DEVELOPMENT_STALE_REVISION')
            if run.get('execution_mode') != 'IMPLEMENT' or run['state'] not in {'OUTCOME_UNKNOWN', 'CHANGES_APPLIED'}:
                raise ValueError('DEVELOPMENT_WORKER_READBACK_STATE_REQUIRED')
            if run.get('verification_contract') == REVIEW_CONTRACT:
                if validate_review(run, run.get('saas_review'))['verdict'] != 'APPROVE':
                    raise ConflictError('DEVELOPMENT_REVIEW_APPROVAL_REQUIRED')
            if run.get('workflow') == 'lion.fleet-development/v1':
                self.fleet.require_review(run)
            from .functional_changes import FunctionalChanges
            owner = FunctionalChanges(self.workspace, self.root)
            if not run.get('change_bundle'):
                run['reason'] = 'DEVELOPMENT_LOCAL_RESULT_NOT_DURABLE: nie ma planu zapisu do uzgodnienia; nie ponowiono modelu ani SaaS'
                return self._result(self._save(record, run))
            current = owner.get(run['change_bundle']['id'])['bundle']
            observed = owner.dispatch('changes.reconcile', {'id':current['id'], 'expected_revision':current['revision']})
            run['change_bundle'] = observed['bundle']
            if observed['bundle']['status'] != 'APPLIED':
                run['reason'] = 'DEVELOPMENT_SOURCE_OWNER_' + observed['bundle']['status'] + ': odczyt nie wykazał pełnego zapisu; niczego nie wysłano ani nie wykonano'
                return self._result(self._save(record, run))
            # Read receipts already owned by this exact bundle. These callbacks
            # do not apply files or re-run either model, including after a crash.
            readback = lambda: self._passed(observed, owner_receipts_observed=True, independent_source_readback=True)
            self._local_phase(run, 'APPLY_CHANGES', readback)
            self._local_phase(run, 'RECONCILE_CHANGES', readback)
            run.update(state='CHANGES_APPLIED', source_effect='SOURCE_CHANGED', proposal_only=False,
                       worker_stage='DONE', completed_at=now(), reason=None)
            return self._result(self._save(record, run))

    def advance_pending(self, limit=8, request_id=None):
        # Event-driven server callbacks use this bounded readback. Merely listing
        # requests does not submit, execute phases, or create provider messages.
        if type(limit) is not int or not 1 <= limit <= 100: raise ValueError('DEVELOPMENT_ADVANCE_LIMIT')
        # Completion events address their exact persisted invocation, so many
        # older pending requests cannot starve a just-completed mission.
        selected = []
        if isinstance(request_id, str) and request_id.startswith('request-'):
            identifier = request_id.removeprefix('request-')
            fleet_match = re.fullmatch(r'(.+)-fleet-(?:plan|review|revision)-[0-9]+', identifier)
            if fleet_match:
                try: fleet_run = self._load(fleet_match[1])['payload']
                except KeyError: fleet_run = None
                if (fleet_run and self._awaits_readback(fleet_run)
                        and (fleet_run.get('fleet_active_transport') or {}).get('request_id') == request_id):
                    selected.append(fleet_run['id'])
            try: run = self._load(identifier)['payload']
            except KeyError: run = None
            if run is None and identifier.endswith('-review'):
                try: run = self._load(identifier.removesuffix('-review'))['payload']
                except KeyError: pass
                if run and run['state'] == 'REVIEW_PENDING' and (run.get('review_transport') or {}).get('request_id') == request_id:
                    selected.append(run['id'])
            if run and self._awaits_readback(run) and (run.get('transport') or {}).get('request_id') == request_id:
                selected.append(identifier)
        if not selected:
            page = self.registry.query(kind=REQUEST_KIND, limit=500, offset=self._observation_page)
            if not page['items'] and self._observation_page:
                self._observation_page = 0
                page = self.registry.query(kind=REQUEST_KIND, limit=500)
            pending = []
            for row in page['items']:
                record = self.registry.get(row['id'])['artifact']; run = record['payload']
                if run.get('source_root_binding') == digest(str(self.root)) and self._awaits_readback(run): pending.append(row['id'])
            if pending:
                offset = self._page_cursors.get(self._observation_page, 0) % len(pending)
                selected = (pending[offset:] + pending[:offset])[:limit]
                self._page_cursors[self._observation_page] = (offset + len(selected)) % len(pending)
            self._observation_page = self._observation_page + 500 if page['has_more'] else 0
        results = []
        for identifier in selected:
            try: results.append(self.observe(identifier)['run'])
            except (ValueError, KeyError, ConflictError) as error:
                results.append({'id': identifier, 'state': 'OBSERVATION_BLOCKED', 'reason': str(error)[:1000]})
        return {'schema': SCHEMA, 'items': results, 'sends_attempted': 0}

    def _retire(self, run):
        # The cursor may have committed retirement before the registry CAS was
        # acknowledged. Re-reading that same epoch is safe after a restart.
        snapshot = self._mission(run).snapshot(run['id'])
        if snapshot['epoch'] != 1:
            raise ConflictError('DEVELOPMENT_MISSION_EPOCH_CHANGED')
        if not snapshot['retired']:
            self._mission(run).retire(run['id'], 1)

    def _cancel_unsent(self, run):
        transport = run.get('fleet_active_transport') or run.get('review_transport') or run.get('transport')
        if transport:
            exchange = self.devices.broker.get(transport['request_id'])
            receipt = self.devices.broker.cancel_unsent(exchange['id'], exchange['projection_digest'])
            run['cancellation'] = {'cancelled': receipt['cancelled'], 'reason': receipt.get('reason'),
                'transport_state': receipt['exchange']['state']}

    def cancel(self, body):
        if type(body) is not dict or set(body) != {'id', 'expected_revision'}: raise ValueError('DEVELOPMENT_CANCEL_FIELDS')
        with self.lock:
            record = self._load(body['id']); run = deepcopy(record['payload'])
            if type(body['expected_revision']) is not int or body['expected_revision'] != record['revision']:
                raise ConflictError('DEVELOPMENT_STALE_REVISION')
            if run['state'] in TERMINAL: return self._result(record)
            self._cancel_unsent(run)
            run.update(state='CANCELLED', cancelled_at=now(), reason='Future inference results cannot complete this retired mission; admitted external send is not undone.')
            self._retire(run)
            return self._result(self._save(record, run))

    def prepare_changes(self, body):
        if type(body) is not dict or set(body) != {'id', 'expected_plan_digest'}: raise ValueError('DEVELOPMENT_CHANGES_FIELDS')
        with self.lock:
            record = self._load(body['id']); run = deepcopy(record['payload'])
            if run['state'] not in {'PLAN_READY', 'CHANGES_PREPARED'} or body['expected_plan_digest'] != run.get('result_digest'):
                raise ConflictError('DEVELOPMENT_ACCEPTED_PLAN_DIGEST_REQUIRED')
            self._current(run); self._validate_plan(run, run['result'])
            if not run['source_writable']: raise ValueError('DEVELOPMENT_SOURCE_READONLY')
            if not run['result']['changes']: raise ValueError('DEVELOPMENT_PLAN_HAS_NO_SOURCE_CHANGES')
            from .functional_changes import FunctionalChanges
            from .operational_spaces import OperationalSpaces
            changes_owner = FunctionalChanges(self.workspace, self.root)
            if run.get('change_bundle'):
                bundle = changes_owner.get(run['change_bundle']['id'])['bundle']
                return {**self._result(record), 'bundle': bundle}
            spaces = OperationalSpaces(self.workspace, self.root)
            changes = run['result']['changes']
            indexed = spaces.index_sources([change['path'] for change in changes])['items']
            by_path = {item['metadata']['source_workspace']['path']: item for item in indexed}
            definition = spaces.save({'kind': 'FUNCTIONALITY', 'name': 'Realizacja · ' + run['id'], 'purpose': run['description'], 'intent': 'CANDIDATE'})['definition']
            scope = spaces.save({'kind': 'SCOPE', 'name': 'Źródła · ' + run['id'], 'functionality_id': definition['id'],
                'seeds': [by_path[change['path']]['id'] for change in changes], 'profile': {'max_depth': 0}})['definition']
            snapshot = spaces.capture(scope['id'], snapshot_role='BASELINE')['snapshot']
            bundle = changes_owner.plan(snapshot['id'], [{'artifact_id': by_path[change['path']]['id'], 'content': change['content']} for change in changes], title='Rozwój · ' + run['id'])['bundle']
            run.update(state='CHANGES_PREPARED', change_bundle=bundle)
            return {**self._result(self._save(record, run)), 'bundle': bundle}

    def discover_sources(self,body):
        if type(body)is not dict or set(body)-{'id','description','ref','context'}:raise ValueError('DEVELOPMENT_SOURCE_DISCOVERY_FIELDS')
        from .development_sources import discover
        if body.get('id'):
            record=self._load(body['id']);run=record['payload']
            if run.get('source_root_binding')!=digest(str(self.root)):raise ValueError('DEVELOPMENT_SOURCE_ROOT_BINDING')
            description=run['description'];seeds=[p['path'] for p in run['source_pins']]
            projected=self._result(record)['run']
            missing=projected.get('needs') or projected.get('coordination',{}).get('needs') or (projected.get('source_gap') or {}).get('missing',[])
        else:
            description=_text(body.get('description'),'description',6000)
            _,_,sources,_,_=self._branch(body.get('ref'),body.get('context') or {})
            seeds=[p['path'] for p in sources];missing=[]
        if body.get('id') and any(type(n) is dict and n.get('kind') in {'INPUT_FILE','READ_RANGE'} for n in missing):
            from .development_source_resolution import discover_required
            result=discover_required(self.source,run)
        else:
            result=discover(self.source,description,seeds,missing)
        if body.get('id'):
            result['needs']=deepcopy(missing)
            result['coordination']=deepcopy(projected.get('coordination'))
            result['defer']=deepcopy(projected.get('defer'))
        return result

    def get_api(self, operation, query):
        first = lambda key, default=None: query.get(key, [default])[0]
        if operation.startswith('analysis/'):
            from .artifact_analysis import get_api
            return get_api(self,operation,query)
        if operation.startswith('history'):
            from .development_history import DevelopmentHistory
            return DevelopmentHistory(self).get_api(operation, query)
        if operation == 'problem/logics':
            from .problem_logics import catalog
            return catalog()
        if operation == 'problem/control':
            from .problem_control import inspect
            return inspect(self.problems,first('id'))
        if operation == 'problem/run': return self.problems.get(first('id'))
        if operation == 'problem/log': return self.problems.export_log(first('id'))
        if operation == 'problem/runs':
            return self.problems.list(json.loads(first('ref')) if first('ref') is not None else None)
        if operation == 'recovery':
            from .development_recovery import recovery_status
            return recovery_status(self)
        if operation == 'run': return self.get(first('id'))
        if operation == 'runs': return self.list(int(first('limit', '50')), int(first('offset', '0')),
            json.loads(first('ref')) if first('ref') is not None else None)
        raise KeyError('DEVELOPMENT_OPERATION_UNKNOWN')

    def post_api(self, operation, body):
        if operation.startswith('analysis/'):
            from .artifact_analysis import post_api
            return post_api(self,operation,body)
        if operation=='selection/resolve':
            from .problem_selection import resolve
            return resolve(self,body)
        if operation.startswith('history/'):
            from .development_history import DevelopmentHistory
            return DevelopmentHistory(self).post_api(operation, body)
        if operation.startswith('problem/'):
            return self.problems.api(operation.removeprefix('problem/'), body)
        if operation=='capability/prepare':
            from .development_capability_phases import prepare_construction
            return prepare_construction(self,body)
        if operation=='worker/continuation/prepare':
            from .development_worker_continuation import prepare
            return prepare(self.fleet,body)
        if operation=='worker/readback':
            from .development_worker_continuation import readback
            return readback(self.fleet,body)
        if operation=='verification/prepare':
            from .development_verification_continuation import prepare
            return prepare(self.fleet,body)
        if operation == 'outline-readback':
            from .development_outline_recovery import readback
            return readback(self.fleet,body)
        if operation == 'read-waiting':
            from .development_recovery import read_waiting
            return read_waiting(self,body)
        if operation == 'close-waiting':
            from .development_recovery import close_waiting
            return close_waiting(self,body)
        if operation in {'preview', 'prepare'}: return self.prepare(body)
        if operation == 'sources/discover': return self.discover_sources(body)
        if operation == 'start': return self.start(body)
        if operation == 'observe':
            if type(body) is not dict or set(body) != {'id'}: raise ValueError('DEVELOPMENT_OBSERVE_FIELDS')
            return self.observe(body['id'])
        if operation == 'cancel': return self.cancel(body)
        if operation == 'changes/prepare': return self.prepare_changes(body)
        if operation == 'worker/reconcile': return self.reconcile_worker(body)
        raise KeyError('DEVELOPMENT_OPERATION_UNKNOWN')
