"""Application projections of the existing ai_platform canonical SaaS owner.

CommunicationHub owns admission and canonical conversation identity. Its Node
consumer owns browser dispatch and MCP relay. This adapter retains the local
device journal and envelopes, and observes only that exact owner's delivery.
It never launches the replacement native UI worker or consumes its receipts.
"""
from __future__ import annotations

from copy import deepcopy
import json
import re
import threading
import time
from datetime import datetime,timezone,timedelta

from .communication_profiles import digest as hub_digest
from .holomosaic import HolomosaicBroker, ROLES, canonical, identifier, now, sha

TRANSPORT = 'CHATGPT_SENTINELX_MCP'
ADAPTER = 'lion.canonical-saas-projection/v1'
FINISHED = {'DELIVERED', 'CANCELLED', 'FAILED', 'WAITING_LOGIN', 'DRAFT_PRESENT'}


from .diagnostics import background, recorder


class CanonicalSaaSBroker(HolomosaicBroker):
    def __init__(self, workspace, source_root, invoke, launch_provider=None,
                 *, max_watch_seconds=600, poll_interval=2.0, on_readback=None):
        if not callable(invoke) or launch_provider is not None and not callable(launch_provider):
            raise ValueError('CANONICAL_INVOKER_REQUIRED')
        if not 1 <= max_watch_seconds <= 600 or not 0.01 <= poll_interval <= 30:
            raise ValueError('CANONICAL_WATCH_BUDGET_INVALID')
        self.invoke = invoke
        self.launch_provider = launch_provider
        self.max_watch_seconds = max_watch_seconds
        self.poll_interval = poll_interval
        self.on_readback = on_readback
        self._stop = threading.Event()
        self._jobs = {}
        self._job_operations = {}
        self._threads = set()
        self._read_locks = {}
        self._jobs_lock = threading.RLock()
        self._runtime_observed_at = 0
        super().__init__(workspace, source_root, saas_transport=TRANSPORT, saas_plan=self._prepare_canonical)
        self.runtime = {'state': 'CANONICAL_NODE_NOT_OBSERVED', 'transport': TRANSPORT,
                        'native_worker_enabled': False, 'owned_browser_process': False}
    def restore_pending_observations(self):
        # Startup calls this after the downstream mission observer is attached.
        # A restart observes admitted work only; no execute/transport replay.
        with self.db() as db:
            rows = [json.loads(row[0]) for row in db.execute('SELECT body FROM hm_exchanges')]
        restored = []
        for doc in rows:
            if (self._ours(doc) and doc['state'] not in FINISHED | {'PLANNED'}
                    and doc.get('canonical_watch_deadline', 0) > time.time()):
                self._start_job(doc['id'], 'observe')
                restored.append(doc['id'])
        return {'restored': restored, 'sends_attempted': 0}

    @staticmethod
    def _ours(doc):
        return doc.get('route') == 'SAAS' and doc.get('canonical_adapter') == ADAPTER

    def _call(self, operation, arguments):
        value = self.invoke(operation, deepcopy(arguments))
        # ControlPlane.dispatch returns a routing receipt; direct Hub composition
        # is also supported without inventing a second owner.
        if isinstance(value, dict) and 'result' in value:
            value = value['result']
        if not isinstance(value, dict):
            raise ValueError('CANONICAL_OWNER_RESPONSE_REQUIRED')
        return value

    @staticmethod
    def _branch_data(rid, identity):
        """Recognize only the owned branch contract and its complete JSON DATA."""
        from .branch_development import OUTPUT_SCHEMA, IMPLEMENT_OUTPUT_SCHEMA, PLAN_SCHEMA
        ports = next((item for item in identity['artifacts'] if item['id'] == 'ports-and-contract'
                      and item['media_type'] == 'application/json'), None)
        if ports is None:
            return None
        try:
            contract = json.loads(ports['content'])
            if contract.get('output_schema') not in (OUTPUT_SCHEMA, IMPLEMENT_OUTPUT_SCHEMA) or contract.get('input', {}).get('message') != identity['message']:
                return None
            header = identity['message']
            if header.startswith('RUN=cognitive-'):
                from .cognitive_prompt import prompt_data
                data = prompt_data(header)
            else:
                header, data = header.split('\nDATA:\n', 1)
                data = json.loads(data)
            if (PLAN_SCHEMA not in header or not isinstance(data, dict)
                    or rid != 'request-' + data.get('request_id', '')
                    or not isinstance(data.get('branch'), dict)
                    or any(not isinstance(data.get(key), list) for key in
                           ('nodes', 'relations', 'boundary_relations', 'source_package'))):
                return None
            return data
        except (ValueError, TypeError, AttributeError):
            return None

    @staticmethod
    def _branch_scope_projection(artifact, data, mission_id):
        """Deduplicate an exact branch topology; retain nonduplicated semantics.

        The local reference names retained provenance, never model access. Any
        mismatched scope remains a full artifact and faces the ordinary budget.
        """
        if (data is None or artifact['id'] != 'operating-space-part-1-of-1'
                or artifact['media_type'] not in {'text/plain', 'application/json'}):
            return None
        try:
            scope = json.loads(artifact['content'])
            branch = data['branch']
            expected_source = {**branch['source'], 'kind': 'MISSION', 'mission_id': mission_id}
            allowed = {'schema', 'source', 'nodes', 'relations', 'boundary_relations',
                       'complete_subtree', 'source_digest', 'participants'}
            overview = branch['source'].get('projection') == 'BRANCH_OVERVIEW_V1'
            if overview:
                allowed |= {'full_scope_complete', 'full_scope_ref', 'communication_projection'}
                coverage = data.get('coverage', {})
                if (scope.get('full_scope_complete') is not True
                        or scope.get('full_scope_ref') != coverage.get('full_scope_ref')
                        or scope.get('communication_projection') != coverage.get('communication_projection')
                        or scope.get('full_scope_ref', {}).get('subtree_digest') != branch['source'].get('expected_digest')
                        or scope.get('full_scope_ref', {}).get('source_digest') != branch.get('source_digest')):
                    return None
            if (not isinstance(scope, dict) or set(scope) != allowed
                    or scope['schema'] != '0n.operating-space/v1' or scope['participants'] != []
                    or not mission_id or mission_id != 'mission-' + data['request_id']
                    or scope['source'] != expected_source
                    or scope['source_digest'] != branch['source_digest']
                    or scope['complete_subtree'] != branch['complete_subtree']
                    or branch.get('root_id') != branch['source'].get('root_id')
                    or scope['relations'] != data['relations'] or scope['boundary_relations'] != data['boundary_relations']):
                return None
            fields = ('id', 'name', 'kind', 'parent_id', 'description')
            nodes = scope['nodes']
            topology = [{key: node[key] for key in fields if key in node} for node in nodes]
            if (topology != data['nodes'] or len({node['id'] for node in nodes}) != len(nodes)
                    or branch['root_id'] not in {node['id'] for node in nodes}):
                return None
            pins = data['source_package']
            supplemental, omitted = [], set()
            for index, node in enumerate(nodes):
                extra = {key: deepcopy(value) for key, value in node.items() if key not in fields}
                metadata = extra.get('metadata')
                if isinstance(metadata, dict) and 'mtime_ns' in metadata:
                    metadata.pop('mtime_ns'); omitted.add('/nodes/*/metadata/mtime_ns')
                    if not metadata: extra.pop('metadata')
                source = extra.get('source')
                if isinstance(source, dict):
                    for key in ('local_path', 'local_path_is_snapshot', 'observed_at'):
                        if key in source:
                            source.pop(key); omitted.add('/nodes/*/source/' + key)
                    matches = [at for at, pin in enumerate(pins) if pin.get('path') == source.get('path')]
                    if matches:
                        if len(matches) != 1 or pins[matches[0]].get('sha256') != source.get('sha256'):
                            return None
                        source['source_package_index'] = matches[0]
                        source.pop('path'); source.pop('sha256')
                        omitted.update(('/nodes/*/source/path', '/nodes/*/source/sha256'))
                    if 'repository_id' in extra and extra['repository_id'] == source.get('repo_id'):
                        extra.pop('repository_id', None)
                        omitted.add('/nodes/*/repository_id')
                    raw_path = node.get('source', {}).get('path')
                    if 'path' in extra and extra['path'] == raw_path:
                        extra.pop('path', None)
                        omitted.add('/nodes/*/path')
                    # Null provider addresses carry no additional source fact.
                    for key in list(source):
                        if source[key] is None:
                            source.pop(key); omitted.add('/nodes/*/source/' + key)
                if extra:
                    supplemental.append({'operator_node_index': index, **extra})
            common_source = {}
            if len(supplemental) == len(nodes) and all(isinstance(node.get('source'), dict) for node in supplemental):
                first = supplemental[0]['source']
                common_source = {key: deepcopy(value) for key, value in first.items()
                    if all(node['source'].get(key) == value for node in supplemental)
                    and key not in {'path', 'sha256', 'source_package_index', 'line_start', 'line_end'}}
                for node in supplemental:
                    for key in common_source:
                        node['source'].pop(key)
                    if not node['source']:
                        node.pop('source')
            projection = {key: deepcopy(data[key]) for key in
                          ('branch', 'nodes', 'relations', 'boundary_relations', 'source_package')}
            if overview:
                projection.update(full_scope_ref=deepcopy(coverage['full_scope_ref']),
                                  communication_projection=deepcopy(coverage['communication_projection']))
            return {'id': artifact['id'], 'original_sha256': artifact['sha256'],
                'local_ref': 'local:' + artifact['id'], 'local_ref_access': 'NOT_MODEL_ACCESSIBLE',
                'projection_policy': 'BRANCH_SCOPE_TO_EXACT_OPERATOR_DATA_V1',
                'context_ref': 'operator_request.DATA', 'projected_sha256': sha(canonical(projection)),
                'projected_sha256_scope': 'OPERATOR_DATA_BRANCH_TOPOLOGY_AND_SOURCE_PACKAGE' + ('_AND_OVERVIEW' if overview else ''),
                'supplemental_node_index_basis': 'operator_request.DATA.nodes',
                'source_package_index_basis': 'operator_request.DATA.source_package',
                'common_source_for_all_nodes': common_source,
                'supplemental_nodes': supplemental, 'omitted_fields': sorted(omitted)}
        except (ValueError, TypeError, KeyError, AttributeError):
            return None

    def _canonical_body(self, rid, identity, context, conversation):
        """Pure application projection; no journal, provider call or admission."""
        if conversation.get('transport') != TRANSPORT:
            raise ValueError('CANONICAL_NEW_SESSION_REQUIRED_LEGACY_NATIVE_ARCHIVE')
        text = identity['message']
        source = identity['source']
        # Preserve the full application source locally. Large scope snapshots
        # are represented by an explicit digest here; the bounded branch prompt
        # remains the source of the deliberately selected model context.
        communication = source.get('communication') or {}
        source_ref = {'application_source_digest': sha(canonical(source)),
                      'source_qualification': 'APPLICATION_SCOPE_REFERENCE_NOT_FULL_PAYLOAD'}
        branch_data = self._branch_data(rid, identity)
        artifacts = []
        for artifact in identity['artifacts']:
            projected = deepcopy(artifact)
            branch_projection = self._branch_scope_projection(artifact, branch_data, communication.get('mission_id'))
            if branch_projection is not None:
                artifacts.append(branch_projection)
                continue
            if artifact['id'] == 'operating-space-part-1-of-1':
                try:
                    scope = json.loads(artifact['content'])
                except ValueError:
                    scope = None
                if (isinstance(scope, dict) and set(scope) <= {'schema', 'source', 'nodes', 'relations', 'boundary_relations', 'complete_subtree', 'source_digest', 'participants'}
                        and isinstance(scope.get('source'), dict) and scope['source'].get('source') == 'NONE'
                        and all(scope.get(key) == [] for key in ('nodes', 'relations', 'boundary_relations', 'participants'))):
                    projected = {'id': artifact['id'], 'media_type': artifact['media_type'],
                        'sha256': artifact['sha256'], 'content_ref': 'local:' + artifact['id'],
                        'projection': 'EMPTY_NONE_SCOPE_REFERENCE_V1'}
            if artifact['id'] == 'ports-and-contract' and artifact['media_type'] == 'application/json':
                contract = json.loads(artifact['content'])
                policies = []
                # Devices includes the rendered operator prompt again inside
                # input.message. Retain its exact reference, not a second copy.
                if isinstance(contract.get('input'), dict) and contract['input'].get('message') == text:
                    contract['input'] = {**contract['input'], 'message': {'context_ref': 'operator_request', 'sha256': sha(text)}}
                    policies.append('IDENTICAL_OPERATOR_MESSAGE_REPLACED_BY_EXACT_CONTEXT_REFERENCE')
                # Only this exact owned branch contract has a second full
                # description in operator_request. Generic contracts/RAG retain
                # their contents and must fit the canonical owner's budget.
                from .branch_development import OUTPUT_SCHEMA, IMPLEMENT_OUTPUT_SCHEMA, PLAN_SCHEMA
                described = ('schema', 'title', 'summary', 'steps', 'unknowns', 'changes',
                             'target_refs', 'source_refs', 'depends_on', 'verification',
                             'path', 'expected_sha256', 'content')
                if (contract.get('output_schema') in (OUTPUT_SCHEMA, IMPLEMENT_OUTPUT_SCHEMA) and PLAN_SCHEMA in text
                        and all(field in text for field in described)):
                    contract['output_schema'] = {'schema_ref': PLAN_SCHEMA,
                        'source_sha256': sha(canonical(contract['output_schema'])),
                        'projection_policy': 'BRANCH_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V1'}
                    policies.append('BRANCH_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V1')
                from .development_review import REVIEW_SCHEMA, SCHEMA as REVIEW_SCHEMA_ID
                if (contract.get('output_schema') == REVIEW_SCHEMA and REVIEW_SCHEMA_ID in text
                        and all(field in text for field in REVIEW_SCHEMA['required'])):
                    contract['output_schema'] = {'schema_ref': REVIEW_SCHEMA_ID,
                        'source_sha256': sha(canonical(REVIEW_SCHEMA)),
                        'projection_policy': 'REVIEW_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V1'}
                    policies.append('REVIEW_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V1')
                from .development_fleet import plan_schema, PLAN_ID, ACK_SCHEMA, ACK_ID, COORDINATION_PROFILE, COORDINATED_PLAN_ID
                from .development_context_receipts import POLICY as CONTEXT_RECEIPT_POLICY
                for owned_schema, schema_id in ((plan_schema(), PLAN_ID), (ACK_SCHEMA, ACK_ID)):
                    if (contract.get('output_schema') == owned_schema and schema_id in text
                            and not (schema_id==ACK_ID and communication.get('context_receipt_policy')==CONTEXT_RECEIPT_POLICY)
                            and (schema_id != PLAN_ID or 'FLEET_TYPED_OUTPUT_V1' in text)
                            and all(field in text for field in owned_schema['required'])):
                        contract['output_schema'] = {'schema_ref':schema_id,
                            'source_sha256':sha(canonical(owned_schema)), 'projection_policy':'FLEET_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V1'}
                        policies.append('FLEET_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V1')
                # R16.8 has a separately versioned owned port. Its normative
                # instruction and JSON example describe the complete shape;
                # preserve the exact schema digest instead of sending it twice.
                # Generic or even slightly changed schemas retain every byte.
                from .development_fleet_routes import supported_schemas
                for coordinated_schema in supported_schemas(COORDINATION_PROFILE):
                    need=coordinated_schema['properties']['needs']['items']['properties']
                    coordinated_fields=(*coordinated_schema['required'],'source_requirements',*need,
                        *need['kind']['enum'],*(['verification_profile'] if 'verification_profile' in coordinated_schema['properties'] else []))
                    from .development_source_requirements import is_owned,is_whole_file_port,field_layouts
                    whole_files=is_whole_file_port(coordinated_schema['properties']['worker_tasks']['items']['properties']['source_requirements'])
                    if whole_files:
                        from .development_plan_contract import described
                        if contract.get('output_schema')==coordinated_schema and described(text,coordinated_schema):
                            projection_policy='FLEET_SCHEMA_DERIVED_TYPED_PORT_V4'
                            contract['output_schema']={'schema_ref':COORDINATED_PLAN_ID,
                                'source_sha256':sha(canonical(coordinated_schema)),
                                'projection_policy':projection_policy}
                            policies.append(projection_policy)
                            break
                        continue
                    source_ids=is_owned(coordinated_schema['properties']['worker_tasks']['items']['properties']['source_requirements'])
                    ownership_complete=(not source_ids or (all(part in text for part in field_layouts(coordinated_schema))
                        and 'sha256?=source_pins.sha256 całego pliku; zgodność obowiązkowa.' in text))
                    if (contract.get('output_schema')==coordinated_schema and COORDINATED_PLAN_ID in text
                            and 'FLEET_TYPED_OUTPUT_V2' in text and all(field in text for field in coordinated_fields) and ownership_complete):
                        projection_policy='FLEET_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V3' if source_ids else 'FLEET_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V2'
                        contract['output_schema']={'schema_ref':COORDINATED_PLAN_ID,
                            'source_sha256':sha(canonical(coordinated_schema)),
                            'projection_policy':projection_policy}
                        policies.append(projection_policy)
                        break
                if policies:
                    # JSON is a typed value in the Hub context, rather than a
                    # JSON string encoded a second time. All fields survive;
                    # the projected hash still names its canonical UTF-8 bytes.
                    projected.pop('content', None)
                    projected['content_json'] = contract
                    projected['original_sha256'] = artifact['sha256']
                    projected['sha256'] = sha(canonical(contract))
                    projected['projection'] = [*policies, 'JSON_VALUE_PROJECTION_V1']
                # LPCL carries the typed branch request itself. Only the exact
                # owned, empty-default MODEL port is redundant: retain target,
                # original digest and a local reference. Generic/RAG ports and
                # nonempty variables/participants keep their complete content.
                if (branch_data is not None and text.startswith('RUN=cognitive-')
                        and contract.get('variables')=={} and contract.get('participants')==[]
                        and contract.get('instruction')=='Address the selected participant. Return only a value satisfying output_schema. Logical participants are roles, not material workers.'
                        and set(contract)=={'input','instruction','output_schema','participants','target','variables'}
                        and 'BRANCH_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V1' in policies):
                    projected={'id':artifact['id'],'media_type':artifact['media_type'],'sha256':artifact['sha256'],
                        'content_ref':'local:'+artifact['id'],'target':contract['target'],
                        'schema_ref':PLAN_SCHEMA,'projection':'LPCL_OWNED_BRANCH_PORT_REFERENCE_V1'}
            artifacts.append(projected)
        projection = {'application_conversation_ref': identity['conversation_id'],
            'application_binding_epoch': identity['binding_epoch'], 'application_request_ref': rid,
            'application_mission_ref': source.get('communication', {}).get('mission_id'),
            'remote_mission_binding': 'NOT_ASSERTED', 'role': identity['role'],
            'source': source_ref, 'artifacts': artifacts}
        if identity['role'] != 'MODEL':
            projection['role_description'] = ROLES[identity['role']]
        # Keep the operator's structured prompt contiguous. Splitting a DATA
        # document between Hub.message and an earlier context section would
        # reorder it and destroy its JSON boundary.
        supplied = {'application_projection': projection, 'operator_request': text,
                    'operator_request_sha256': sha(text)}
        resource = communication.get('cognitive_resource_input')
        if resource is not None:
            from .resource_transport import bootstrap,verify
            if (identity['artifacts'] or resource.get('call_id') != rid
                    or resource.get('provider') != 'SAAS'
                    or resource.get('mission_id') != communication.get('mission_id')
                    or resource.get('context_digest') != communication.get('call_context_digest')
                    or text != bootstrap(resource)):
                raise ValueError('CANONICAL_COGNITIVE_RESOURCE_BINDING_CHANGED')
            # The pure sizing instance has no workspace. Real broker planning
            # must read back every resource before exposing a control request.
            if hasattr(self,'workspace'):
                verify(resource,workspace=self.workspace)
            supplied['cognitive_resource_input']=deepcopy(resource)
        # New, explicitly marked cognitive programs already have one complete
        # LPCL document. Mark it for literal Hub rendering instead of
        # serializing that document as a JSON string inside another prompt.
        # Keep the existing API message field short (its own limit is4000).
        # The owner pins
        # the exact same bytes before planning; generic/earlier requests retain
        # their original representation. No section, input or intent is cut.
        cognitive_wire=communication.get('cognitive_wire')
        contiguous=False
        if cognitive_wire is None and branch_data is not None and text.startswith('RUN=cognitive-'):
            # All exact attachments survive alongside the literal LPCL DATA.
            from .cognitive_prompt import wire_metadata
            cognitive_wire=wire_metadata(text,typed_artifacts=artifacts)
            contiguous=True
        if cognitive_wire is not None:
            from .cognitive_prompt import validate_wire
            validate_wire(text,cognitive_wire,typed_artifacts=artifacts if contiguous else None)
            # Artifact projections can address operator_request.DATA. Keep
            # their original layout and references; do not rewrite user RAG.
            contiguous=contiguous or not identity['artifacts']
        if contiguous:
            supplied['cognitive_wire']=deepcopy(cognitive_wire)
        leg = {'leg_id': 'saas', 'kind': 'MODEL', 'route': 'SAAS'}
        remote = conversation.get('canonical_conversation_id')
        if remote:
            leg['conversation_id'] = remote
        body = {'request_id': 'studio-hmk-' + sha(rid)[:40], 'source': {'artifact_id': rid},
                'message': 'Odpowiedz na operator_request z kontekstu, zachowując wskazany tam format odpowiedzi.',
                'context': supplied, 'legs': [leg],
                'aggregation': 'ALL', 'output_language': 'pl'}
        return body

    def _prepare_canonical(self, rid, identity, context, conversation):
        body=self._canonical_body(rid,identity,context,conversation)
        source=identity['source']
        remote=conversation.get('canonical_conversation_id')
        prepared = self._call('communication.plan', body)
        if prepared.get('request_id') != body['request_id'] or not prepared.get('plan_digest'):
            raise ValueError('CANONICAL_PLAN_IDENTITY_MISMATCH')
        plan = prepared.get('plan', {})
        legs = plan.get('legs', [])
        if len(legs) != 1 or legs[0].get('leg_id') != 'saas' or legs[0].get('route') != 'SAAS':
            raise ValueError('CANONICAL_SINGLE_SAAS_LEG_REQUIRED')
        payload = legs[0].get('compiled_message')
        if not isinstance(payload, str) or not payload or len(payload) > 8000:
            raise ValueError('CANONICAL_COMPILED_PROMPT_8000_LIMIT')
        if legs[0].get('conversation_id') != remote:
            raise ValueError('CANONICAL_CONVERSATION_MAPPING_CHANGED')
        return {'payload': payload, 'metadata': {'canonical_adapter': ADAPTER,
            'canonical_hub_request_id': body['request_id'], 'canonical_hub_plan_digest': prepared['plan_digest'],
            'canonical_conversation_id': remote, 'canonical_mission_id': None,
            'canonical_mission_binding': 'UNBOUND_REMOTE_MISSION',
            'canonical_plan_runtime_binding': plan.get('runtime_binding'),
            'canonical_compiled_message_digest': hub_digest(payload),
            'canonical_sent_message_sha256': sha(payload),
            'source_projection': {'inline': False, 'source_digest': sha(canonical(source)),
                'qualification': 'REFERENCE_ONLY_FULL_APPLICATION_SOURCE_RETAINED_LOCALLY'},
            'canonical_sent_message_digest_scope': 'HUB_COMPILED_MESSAGE_UTF8_NOT_BROWSER_ENVELOPE_OR_HTTP_BODY',
            'application_projection_only': True}}

    def _raw(self, rid):
        return super().get(rid)

    def _notify(self, rid):
        if not self._stop.is_set() and callable(self.on_readback):
            try:
                self.on_readback(rid)
            except Exception as error:
                # Owner delivery must survive a downstream projection failure.
                recorder(self.workspace).exception('transport', error, request_id=rid,
                                                  stage='CANONICAL_DOWNSTREAM_READBACK')

    def _record_error(self, rid, error, *, notify=False):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            doc = self._raw(rid)
            if doc['state'] not in {'DELIVERED', 'CANCELLED'}:
                code = str(error).split(':', 1)[0].split(' [run=', 1)[0]
                if not re.fullmatch(r'(?:CANONICAL|BROWSER|RUNTIME|COMMUNICATION)_[A-Z0-9_]{1,110}', code):
                    code = 'CANONICAL_OWNER_READBACK_REQUIRED'
                doc.update(state='SEND_UNKNOWN', error=code,
                           canonical_error_type=type(error).__name__)
                self._save(db, doc)
        if notify:
            self._notify(rid)

    def execute(self, rid, expected, local_call=None):
        doc = self._raw(rid)
        if doc['identity_digest'] != expected:
            raise ValueError('HM_PLAN_CHANGED')
        if doc['route'] != 'SAAS':
            return super().execute(rid, expected, local_call)
        if not self._ours(doc):
            raise ValueError('CANONICAL_LEGACY_NATIVE_REQUEST_ARCHIVED_NO_REPLAY')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            doc = json.loads(db.execute('SELECT body FROM hm_exchanges WHERE id=?', (rid,)).fetchone()[0])
            if doc['state'] != 'PLANNED':
                return doc
            cv = json.loads(db.execute('SELECT body FROM hm_conversations WHERE id=?', (doc['conversation_id'],)).fetchone()[0])
            if cv.get('canonical_conversation_id') != doc.get('canonical_conversation_id'):
                raise ValueError('CANONICAL_CONVERSATION_MAPPING_CHANGED_REPLAN_REQUIRED')
            if not cv.get('canonical_conversation_id'):
                if cv.get('canonical_initial_request_id') not in (None, rid):
                    raise ValueError('CANONICAL_CONVERSATION_CREATION_PENDING')
                cv['canonical_initial_request_id'] = rid
                db.execute('UPDATE hm_conversations SET body=? WHERE id=?', (canonical(cv), cv['id']))
            doc.update(state='CANONICAL_SUBMITTING', canonical_admitted_at=now(),
                       canonical_watch_deadline=time.time() + self.max_watch_seconds)
            self._save(db, doc)
        self._start_job(rid, 'execute')
        return doc

    def _start_job(self, rid, operation):
        with self._jobs_lock:
            if self._stop.is_set() or rid in self._jobs:
                return
            thread = threading.Thread(target=background(self._job), args=(rid, operation),
                                      name='studio-canonical-' + sha(rid)[:12], daemon=True)
            self._jobs[rid] = thread
            self._job_operations[rid] = operation
            self._threads.add(thread)
            thread.start()

    def _job(self, rid, operation):
        try:
            doc = self._raw(rid)
            args = {'request_id': doc['canonical_hub_request_id'], 'plan_digest': doc['canonical_hub_plan_digest']}
            if operation == 'execute':
                self._call('communication.execute', args)
            elif operation == 'transport':
                self._call('communication.transport', {**args, 'leg_id': 'saas'})
            while not self._stop.is_set():
                doc = self._refresh(rid, notify=True)
                if doc['state'] in FINISHED:
                    break
                if doc.get('canonical_can_dispatch') and doc['state'] == 'QUEUED':
                    break
                if time.time() >= doc.get('canonical_watch_deadline', 0):
                    break
                self._stop.wait(self.poll_interval)
        except Exception as error:
            recorder(self.workspace).exception('transport',error,request_id=rid)
            if not self._stop.is_set():
                self._record_error(rid, error, notify=True)
        finally:
            with self._jobs_lock:
                if self._jobs.get(rid) is threading.current_thread():
                    self._jobs.pop(rid, None)
                    self._job_operations.pop(rid, None)
                self._threads.discard(threading.current_thread())

    def _refresh(self, rid, *, notify=False, wait_for_readback=False):
        with self._jobs_lock:
            lock = self._read_locks.setdefault(rid, threading.Lock())
        # Foreground reads may use the last durable projection. The background
        # owner must wait for a fresh read: a stale can_dispatch flag could stop
        # its watcher after the native send had already been admitted.
        if not lock.acquire(blocking=notify or wait_for_readback):
            return self._raw(rid)
        try:
            doc = self._raw(rid)
            if not self._ours(doc) or doc['state'] in {'PLANNED', 'DELIVERED', 'CANCELLED'}:
                # A foreground read can win the delivery CAS. Its no-callback
                # rule must not suppress the background owner's later publish.
                if notify and self._ours(doc) and doc['state'] in {'DELIVERED', 'CANCELLED'}:
                    self._notify(rid)
                return doc
            observed = self._call('communication.status', {'request_id': doc['canonical_hub_request_id'], 'refresh': True})
            if observed.get('request_id') != doc['canonical_hub_request_id'] or observed.get('plan_digest') != doc['canonical_hub_plan_digest']:
                raise ValueError('CANONICAL_RUN_IDENTITY_MISMATCH')
            legs = observed.get('legs', [])
            if len(legs) != 1 or legs[0].get('leg_id') != 'saas' or legs[0].get('route') != 'SAAS':
                raise ValueError('CANONICAL_SINGLE_SAAS_LEG_REQUIRED')
            with self._jobs_lock:
                if legs[0].get('status') == 'PLANNED' and self._job_operations.get(rid) == 'execute':
                    return doc
            return self._project(rid, legs[0], notify=notify)
        finally:
            lock.release()

    def _project(self, rid, leg, *, notify=False):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            doc = json.loads(db.execute('SELECT body FROM hm_exchanges WHERE id=?', (rid,)).fetchone()[0])
            if doc['state'] in {'DELIVERED', 'CANCELLED'}:
                return doc
            cv = json.loads(db.execute('SELECT body FROM hm_conversations WHERE id=?', (doc['conversation_id'],)).fetchone()[0])
            cid = leg.get('conversation_id')
            if cid:
                if cv.get('canonical_conversation_id') not in (None, cid) or doc.get('canonical_conversation_id') not in (None, cid):
                    raise ValueError('CANONICAL_CONVERSATION_MAPPING_SUBSTITUTED')
                cv['canonical_conversation_id'] = cid
                doc['canonical_conversation_id'] = cid
            request = leg.get('canonical_request') or {}
            pins = leg.get('dispatch_pins') or {}
            for target, value in {
                'canonical_request_id': pins.get('request_id'),
                'canonical_request_message_id': request.get('message_id'),
                'canonical_binding_epoch': request.get('binding_epoch'),
                'canonical_lane_id': request.get('lane_id'),
                'canonical_correlation_id': request.get('correlation_id'),
                'canonical_context_digest': request.get('context_digest'),
                'canonical_shared_context_digest': pins.get('shared_context_digest'),
                'canonical_projection_digest': pins.get('projection_digest'),
                'canonical_causation_id': pins.get('causation_id')}.items():
                if value is not None:
                    if doc.get(target) not in (None, value):
                        raise ValueError('CANONICAL_REQUEST_PIN_SUBSTITUTED')
                    doc[target] = value
            if request.get('binding_epoch') is not None:
                if cv.get('canonical_binding_epoch') not in (None, request['binding_epoch']):
                    raise ValueError('CANONICAL_CONVERSATION_EPOCH_CHANGED')
                cv['canonical_binding_epoch'] = request['binding_epoch']
            thread = leg.get('saas_thread') or {}
            if thread.get('state') == 'BOUND_AND_SENT' and thread.get('external_thread_ref'):
                native = thread['external_thread_ref']
                self._native(doc, 'https://chatgpt.com/c/' + native, native)
                doc['canonical_thread_ref'] = native
                cv.update(native_thread_ref=native, native_url=doc['native_url'])
            db.execute('UPDATE hm_conversations SET body=? WHERE id=?', (canonical(cv), cv['id']))
            doc['canonical_leg'] = deepcopy(leg)
            doc['canonical_observation_error']=deepcopy(leg.get('observation_error'))
            doc['canonical_readback_status']='UNAVAILABLE' if leg.get('observation_error') else 'OBSERVED'
            doc['send_count'] = 1 if leg.get('transport_attempt_admitted') is True else 0
            state = leg.get('status')
            if state == 'COMPLETED':
                response = leg.get('response_ref') or {}
                answer = leg.get('answer')
                if (not cid or response.get('conversation_id') != cid or response.get('provider') != 'SAAS'
                        or not response.get('message_id') or not response.get('event_id')
                        or not isinstance(answer, str) or not answer.strip()
                        or leg.get('answer_digest') != hub_digest(answer)
                        or any(not request.get(key) for key in ('message_id', 'lane_id', 'correlation_id', 'binding_epoch', 'context_digest'))):
                    raise ValueError('CANONICAL_DELIVERED_EVENT_REQUIRED')
                doc['canonical_response_message_id'] = response['message_id']
                doc = self._finish(db, doc, answer, {'response_transport': TRANSPORT,
                    'method': 'CANONICAL_DELIVERED_EVENT', 'canonical_response_ref': response,
                    'canonical_request': request, 'dispatch_pins': pins,
                    'qualification': 'CANONICAL_OWNER_DELIVERY_NOT_NATIVE_DOM_READBACK'})
            else:
                no_attempt = leg.get('transport_attempt_admitted') is False
                if state in {'WAITING_SESSION'} and no_attempt:
                    projected = 'WAITING_LOGIN'
                elif state in {'WAITING_TURN_READY', 'WAITING_TRANSPORT_SLOT', 'CANONICAL_QUEUED'} and no_attempt:
                    projected = 'QUEUED'
                elif state in {'DISPATCH_UNCONFIRMED', 'SUBMISSION_UNCONFIRMED', 'RUNTIME_BINDING_CHANGED_NO_RESEND'}:
                    projected = 'SEND_UNKNOWN'
                elif state in {'FAILED', 'BLOCKED', 'PRE_DISPATCH_BLOCKED', 'REJECTED_BEFORE_SUBMISSION', 'UNAVAILABLE', 'INVALID', 'NOT_CONFIGURED', 'NO_FINAL_TEXT', 'NO_SEND'}:
                    projected = 'FAILED' if no_attempt or state == 'REJECTED_BEFORE_SUBMISSION' else 'SEND_UNKNOWN'
                elif state == 'PLANNED':
                    projected = 'SEND_UNKNOWN'
                else:
                    projected = 'QUEUED'
                observation_error=leg.get('observation_error')
                error = observation_error or leg.get('error') or leg.get('diagnostic')
                doc.update(state=projected, error=error, canonical_status=state,
                           canonical_observation_error=deepcopy(observation_error),
                           canonical_readback_status='UNAVAILABLE' if observation_error else 'OBSERVED',
                           canonical_can_dispatch=leg.get('can_dispatch') is True)
                self._save(db, doc)
        # Release the completed/proven-no-attempt operation before publishing
        # its result. An explicit resume from that callback can then register
        # its one new transport step, without silently losing it to this job.
        if doc['state'] in FINISHED or doc.get('canonical_can_dispatch') and doc['state'] == 'QUEUED':
            with self._jobs_lock:
                if self._jobs.get(rid) is threading.current_thread():
                    self._jobs.pop(rid, None)
                    self._job_operations.pop(rid, None)
        if notify:
            self._notify(rid)
        return doc

    def get(self, rid):
        doc = self._raw(rid)
        if self._ours(doc) and doc['state'] not in {'PLANNED', 'DELIVERED', 'CANCELLED'}:
            try:
                return self._refresh(rid)
            except Exception as error:
                self._record_error(rid, error)
                return self._raw(rid)
        return doc

    def resume(self, rid, expected):
        doc = self.get(rid)
        if doc['identity_digest'] != expected:
            raise ValueError('HM_PLAN_CHANGED')
        if not self._ours(doc) or not doc.get('canonical_can_dispatch') or doc.get('send_count') != 0:
            raise ValueError('CANONICAL_EXACT_NO_ATTEMPT_REQUIRED')
        with self._jobs_lock:
            if rid in self._jobs:
                raise ValueError('CANONICAL_EXACT_OPERATION_STILL_ACTIVE')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            current = json.loads(db.execute('SELECT body FROM hm_exchanges WHERE id=?', (rid,)).fetchone()[0])
            if current['state'] not in {'WAITING_LOGIN', 'QUEUED', 'FAILED'}:
                raise ValueError('CANONICAL_EXACT_NO_ATTEMPT_REQUIRED')
            current.update(state='CANONICAL_SUBMITTING', error=None, resumed_at=now())
            self._save(db, current)
        self._start_job(rid, 'transport')
        return current

    def close_waiting(self,rid,expected_canonical_request_id):
        """Close one admitted cognitive wait through its existing owner.

        This never undoes the browser send, manufactures a response, or resumes
        another request. A partial remote outcome remains available for exact
        readback with these same immutable pins.
        """
        doc=self.get(rid)
        if not self._ours(doc) or doc.get('canonical_request_id')!=expected_canonical_request_id:
            raise ValueError('CANONICAL_CLOSE_WAIT_REQUEST_MISMATCH')
        if doc.get('waiting_closure',{}).get('closed'):return deepcopy(doc['waiting_closure'])
        leg=doc.get('canonical_leg') or {};transport=leg.get('transport') or {}
        pins=deepcopy(leg.get('dispatch_pins') or {})
        if (pins.get('request_id')!=expected_canonical_request_id or doc.get('send_count')!=1
                or transport.get('external_send_count')!=1 or not transport.get('dispatch_digest')):
            raise ValueError('CANONICAL_CLOSE_WAIT_ADMITTED_SEND_REQUIRED')
        result=self._call('runtime.conversations.close-waiting',{
            'schema':'lion.canonical-saas-close-wait/v1',**pins,
            'dispatch_digest':transport['dispatch_digest'],
            'expires_at':(datetime.now(timezone.utc)+timedelta(seconds=60)).isoformat(timespec='milliseconds').replace('+00:00','Z')})
        if (result.get('request_id')!=expected_canonical_request_id
                or any(type(result.get(k)) is not type(v) or result.get(k)!=v for k,v in pins.items())
                or result.get('dispatch_digest')!=transport['dispatch_digest']
                or result.get('authority_effect')!='NONE' or type(result.get('external_send_count')) is not int or result['external_send_count']!=0
                or type(result.get('prior_external_send_count')) is not int or result['prior_external_send_count']!=1
                or result.get('automatic_queue_dispatch') is not False
                or type(result.get('closed')) is not bool
                or result.get('state') not in {'ABANDONED_NO_RESPONSE','RECONCILED','WAITING_CANONICAL_TERMINAL_READBACK'}
                or result['closed']!=(result['state'] in {'ABANDONED_NO_RESPONSE','RECONCILED'})):
            raise ValueError('CANONICAL_CLOSE_WAIT_OWNER_READBACK_REQUIRED')
        if result.get('closed') and result['state']=='ABANDONED_NO_RESPONSE':
            with self.db() as db:
                db.execute('BEGIN IMMEDIATE')
                current=json.loads(db.execute('SELECT body FROM hm_exchanges WHERE id=?',(rid,)).fetchone()[0])
                if current.get('canonical_request_id')!=expected_canonical_request_id or current.get('response') is not None:
                    raise ValueError('CANONICAL_CLOSE_WAIT_STATE_CHANGED')
                current.update(state='CANCELLED',cancelled_at=now(),waiting_closure=deepcopy(result),
                    error='Zakończono oczekiwanie bez odpowiedzi. Wcześniejsza wysyłka pozostaje w historii.')
                self._save(db,current)
        elif result.get('closed'):
            self.get(rid) # Read the existing response; never apply a retired run.
        return result

    def read_waiting(self,rid,expected_canonical_request_id):
        """Read one admitted old result through its exact existing owners.

        A completed ingress response may be handed to its existing MC request.
        This neither completes a cognitive turn nor dispatches another request.
        The subsequent Gateway read supplies the application's answer evidence.
        """
        from .runtime_bridge import DISPATCH_PINS
        doc=self._raw(rid)
        if not self._ours(doc) or doc.get('canonical_request_id')!=expected_canonical_request_id:
            raise ValueError('CANONICAL_READ_WAIT_REQUEST_MISMATCH')
        leg=doc.get('canonical_leg') or {};transport=leg.get('transport') or {};pins=deepcopy(leg.get('dispatch_pins') or {})
        if (set(pins)-set(DISPATCH_PINS)-{'synchronization_checkpoint_digest'} or not set(DISPATCH_PINS)<=set(pins)
                or pins.get('request_id')!=expected_canonical_request_id or doc.get('send_count')!=1
                or transport.get('external_send_count')!=1 or not isinstance(transport.get('dispatch_digest'),str)
                or not re.fullmatch(r'[a-f0-9]{64}',transport['dispatch_digest'])):
            raise ValueError('CANONICAL_READ_WAIT_ADMITTED_SEND_REQUIRED')
        result=self._call('runtime.conversations.read-waiting',{'schema':'lion.canonical-saas-read-wait/v1',**pins,
            'dispatch_digest':transport['dispatch_digest'],
            'expires_at':(datetime.now(timezone.utc)+timedelta(seconds=115)).isoformat(timespec='milliseconds').replace('+00:00','Z')})
        states={'RESPONDED','WAITING_TURN_COMPLETION','WAITING_EXISTING_CLAIM','RESPONSE_OUTCOME_UNKNOWN','TERMINAL_NO_RESPONSE','READBACK_UNKNOWN'}
        if (result.get('schema')!='lion.canonical-saas-read-wait-result/v1'
                or result.get('readback_revision')!='EXACT_ADMITTED_RESPONSE_READBACK_V1'
                or any(type(result.get(key)) is not type(value) or result.get(key)!=value for key,value in pins.items())
                or result.get('dispatch_digest')!=transport['dispatch_digest']
                or result.get('authority_effect')!='NONE' or result.get('automatic_queue_dispatch') is not False
                or type(result.get('external_send_count')) is not int or result['external_send_count']!=0
                or type(result.get('prior_external_send_count')) is not int or result['prior_external_send_count']!=1
                or result.get('state') not in states or type(result.get('closed')) is not bool
                or type(result.get('response_observed')) is not bool
                or result['response_observed']!=(result['state']=='RESPONDED')
                or result['closed'] and result['state'] not in {'RESPONDED','TERMINAL_NO_RESPONSE'}
                or result['state']=='RESPONDED' and (result['closed'] is not True or any(
                    not isinstance(result.get(key),str) or not re.fullmatch(r'[a-f0-9]{64}',result[key]) for key in ('response_digest','receipt_digest')))):
            raise ValueError('CANONICAL_READ_WAIT_OWNER_READBACK_REQUIRED')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            current=json.loads(db.execute('SELECT body FROM hm_exchanges WHERE id=?',(rid,)).fetchone()[0])
            if (current.get('canonical_request_id')!=expected_canonical_request_id
                    or (current.get('canonical_leg') or {}).get('dispatch_pins')!=pins):
                raise ValueError('CANONICAL_READ_WAIT_STATE_CHANGED')
            current['waiting_readback_owner']=deepcopy(result)
            if result['state']=='TERMINAL_NO_RESPONSE' and result['closed'] and current.get('response') is None:
                current.update(state='CANCELLED',cancelled_at=now(),error='Odczytano zakończone oczekiwanie bez odpowiedzi; wcześniejsza wysyłka pozostaje w historii.')
            self._save(db,current)
        projection_error=None
        try:current=self._refresh(rid,wait_for_readback=True)
        except Exception as error:
            current=self._raw(rid);projection_error=str(error)[:1000]
        return {'exchange':current,'owner_readback':result,'projection_error':projection_error,
            'external_send_count':0,'authority_effect':'NONE'}

    def cancel_unsent(self, rid, expected_projection_digest):
        doc = self._raw(rid)
        if doc['projection_digest'] != expected_projection_digest:
            raise ValueError('HM_PLAN_CHANGED')
        if not self._ours(doc):
            return super().cancel_unsent(rid, expected_projection_digest)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            doc = json.loads(db.execute('SELECT body FROM hm_exchanges WHERE id=?', (rid,)).fetchone()[0])
            if doc['state'] in {'PLANNED', 'CANCELLED'}:
                doc.update(state='CANCELLED', cancelled_at=now())
                self._save(db, doc)
                return {'cancelled': True, 'reason': None, 'exchange': doc}
        return {'cancelled': False, 'reason': 'CANONICAL_REQUEST_ALREADY_ADMITTED', 'exchange': doc}

    def launch(self, url=None, show=False):
        if self._closed:
            raise ValueError('HM_BROWSER_CLOSED')
        if self.launch_provider is None:
            raise ValueError('CANONICAL_NODE_CONNECTION_NOT_CONFIGURED')
        result = self.launch_provider(show=show)
        if not isinstance(result, dict):
            raise ValueError('CANONICAL_NODE_OBSERVATION_REQUIRED')
        self.runtime = {**result, 'transport': TRANSPORT, 'native_worker_enabled': False, 'at': time.time()}
        self._runtime_observed_at = 0
        return self.runtime

    def claim(self, instance):
        # The old native worker cannot consume canonical or historical requests.
        return None

    def event(self, body, worker=True):
        if self._raw(body.get('request_id'))['route'] == 'SAAS':
            raise ValueError('CANONICAL_DELIVERY_REQUIRES_OWNER_EVENT')
        return super().event(body, worker=worker)

    def complete(self, body):
        raise ValueError('CANONICAL_DELIVERY_REQUIRES_OWNER_EVENT')

    def recover(self, rid, url):
        raise ValueError('CANONICAL_RECOVERY_USES_OWNER_READBACK_NOT_URL_REBIND')

    def heartbeat(self, body):
        raise ValueError('CANONICAL_SESSION_REQUIRES_TYPED_OWNER_OBSERVATION')

    def _observe_runtime(self):
        if self._closed:
            return {'state': 'STOPPED', 'transport': TRANSPORT,
                    'native_worker_enabled': False, 'owned_browser_process': False}
        # Both operations are read-only calls through the existing bounded
        # RuntimeBridge endpoints. No service startup, navigation, heartbeat or
        # request dispatch can turn into a composer observation here.
        observed = {'state': 'CANONICAL_NODE_NOT_OBSERVED', 'transport': TRANSPORT,
            'native_worker_enabled': False, 'owned_browser_process': False,
            'session_attestation': 'NOT_ASSERTED', 'canonical_binding': 'NOT_ASSERTED',
            'qualification': 'TYPED_NODE_UI_OBSERVATION_NOT_AUTHENTICATION_OR_DELIVERY',
            'authority_effect': 'NONE', 'external_send_count': 0, 'at': time.time()}
        try:
            browser = self._call('runtime.conversations.browser-status', {})
            observed['browser'] = {key: browser[key] for key in
                ('schema', 'status', 'error', 'protocol', 'source_sha256', 'consumer_enabled',
                 'automatic_queue_dispatch', 'unresolved_count', 'background_revision') if key in browser}
            if browser.get('status') != 'SCOPED_DISPATCH_READY':
                observed.update(state='CANONICAL_NODE_TRANSPORT_NOT_READY')
                return observed
            session = self._call('runtime.browser.session.status', {})
            states = {'NOT_OBSERVED', 'COMPOSER_OBSERVED', 'AUTH_OR_UI_REQUIRED',
                      'WORK_MODE_FORBIDDEN', 'RENDERER_UNAVAILABLE'}
            if (session.get('schema') != 'lion.browser-session-observation/v1'
                    or session.get('session_observed') not in states
                    or type(session.get('transport_ready')) is not bool
                    or session.get('session_attestation') != 'NOT_ASSERTED'
                    or session.get('canonical_binding') != 'NOT_ASSERTED'
                    or session.get('automatic_queue_dispatch') is not False
                    or session.get('observation_source') != 'UI_HEURISTIC'
                    or session.get('authority_effect') != 'NONE'):
                raise ValueError('CANONICAL_SESSION_OBSERVATION_CONTRACT_MISMATCH')
            observed['session_observation'] = {key: session[key] for key in
                ('schema', 'status', 'error', 'session_observed', 'surface', 'transport_ready',
                 'session_attestation', 'canonical_binding', 'navigation_in_progress',
                 'observed_at', 'observation_source') if key in session}
            observed['state'] = (session['session_observed'] if session['transport_ready']
                                 else 'CANONICAL_NODE_TRANSPORT_NOT_READY')
        except Exception as error:
            observed.update(state='CANONICAL_NODE_NOT_OBSERVED',
                            error='CANONICAL_SESSION_OBSERVATION_UNAVAILABLE',
                            diagnostic_type=type(error).__name__)
        return observed

    def snapshot(self):
        value = super().snapshot()
        # Native heartbeat expiry is irrelevant to the canonical Node owner.
        # Cache only this read-only observation, never an ACK or launch result.
        with self._lock:
            if self._closed or time.monotonic() - self._runtime_observed_at >= 2:
                self.runtime = self._observe_runtime()
                self._runtime_observed_at = time.monotonic()
            value['runtime'] = deepcopy(self.runtime)
        value.update(transport=TRANSPORT, native_worker_enabled=False,
                     legacy_requests_replayed=False, canonical_owner='ai_platform.CommunicationHub')
        return value

    def close(self):
        self._stop.set()
        self._closed = True
        self.runtime = {'state': 'STOPPED', 'transport': TRANSPORT, 'owned_browser_process': False}
        # This adapter owns no Node/browser process and never terminates it.
        end = time.monotonic() + 2
        with self._jobs_lock:
            threads = list(self._threads)
        for thread in threads:
            if thread is not threading.current_thread():
                thread.join(max(0, end - time.monotonic()))
