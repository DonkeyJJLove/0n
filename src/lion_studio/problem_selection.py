"""One source-bound artifact selection shared by preview, cognition and history.

The existing SelfModel remains the materialization owner. A selection describes
an address; its artifact is the addressed object, never a synthetic `selection`
node. These records are representations, not runtime or acceptance evidence.
"""
from copy import deepcopy

from .store import ConflictError, digest

POLICY = 'BOUND_ARTIFACT_V1'
SCHEMA = 'lion.bound-artifact/v1'
ORIGINS = frozenset({'SCENE', 'PANEL', 'CONFIGURATION', 'HISTORY'})


def selection_digest(packet):
    identity = {**{key: packet[key] for key in ('ref', 'identity_ref', 'origin',
        'context_digest', 'projection_digest', 'historical')},
        'artifact_pin':{key:packet['artifact'][key] for key in ('id','revision','digest') if key in packet['artifact']}}
    resolution = packet.get('selection_resolution') or {}
    # Do not change the digest of already retained, pre-LIVE missions.
    if 'live_generation' in resolution:
        identity['live_pin'] = {key: resolution[key] for key in
            ('live_scope', 'live_generation', 'live_project_revision', 'catalog_id', 'revision', 'source_pin')}
    return digest(identity)


def materialization_digest(packet):
    return digest({key: packet[key] for key in ('artifact', 'relations', 'dependencies')})


def from_subject(subject, origin):
    if origin not in ORIGINS:
        raise ValueError('PROBLEM_SELECTION_ORIGIN')
    record = subject.get('artifact')
    if type(record) is not dict or not record.get('id'):
        raise ValueError('PROBLEM_SELECTION_MATERIALIZATION_REQUIRED')
    historical = subject['ref'].get('kind') == 'FUNCTIONAL_OBJECT' or bool(
        record.get('metadata', {}).get('functional_space', {}).get('readonly_snapshot')) or bool(
        subject.get('selection_resolution', {}).get('historical'))
    packet = {'schema': SCHEMA, 'policy': POLICY, 'status': 'READY',
        'origin': origin, 'ref': deepcopy(subject['ref']),
        'identity_ref': subject.get('identity_ref', record['id']),
        'artifact': deepcopy(record), 'core': deepcopy(subject.get('core', {})),
        'relations': deepcopy(subject.get('relations', [])),
        'dependencies': deepcopy(subject.get('dependencies', [])),
        'source_pins': [{key: deepcopy(row[key]) for key in ('path', 'sha256', 'bytes', 'role', 'currentness')
                        if key in row} for row in subject.get('sources', [])],
        'context_digest': subject['context_digest'],
        'projection_digest': subject['projection_digest'],
        'historical': historical, 'coverage': deepcopy(subject.get('coverage', {})),
        'qualification': 'SOURCE_AND_CLIENT_OBJECT_REPRESENTATION;NOT_RUNTIME_OR_GOAL_PROOF'}
    if subject.get('definition'):
        definition=subject['definition']
        packet['ui_locators']={'selectors':deepcopy(definition.get('selectors',[])),
            'definition_revision':definition.get('definition_revision'),'definition_digest':digest(definition),
            'qualification':'SOURCE_DECLARED_LOCATORS;NOT_CLIENT_VISIBILITY_OR_RUNTIME_PROOF'}
    if subject.get('selection_resolution'):packet['selection_resolution']=deepcopy(subject['selection_resolution'])
    packet['selection_digest'] = selection_digest(packet)
    packet['materialization_digest'] = materialization_digest(packet)
    return packet


def resolve_subject(owner, reference, context, *, register):
    reference, context = deepcopy(reference), deepcopy(context or {})
    resolution = None
    if hasattr(owner, '_catalog_selection'):
        reference, context, resolution = owner._catalog_selection(reference, context)
    historical = bool(resolution and (resolution.get('historical') or resolution.get('source_unverified')))
    subject = (owner.model.subject(reference, context) if register and not historical
               else owner.model.fresh_subject(reference, context))
    if resolution and 'live_generation' in resolution:
        live = owner.live_workspace
        context_project = context.get('project') or {}
        parent = context_project.get('metadata', {}).get('source_model', {}).get('live_parent') or {}
        project_id = parent.get('project_id', context_project.get('project_id'))
        if not live.selection_current(project_id, resolution['live_scope'], resolution['live_generation'],
                resolution['live_project_revision'], resolution['catalog_id'], resolution['revision']):
            resolution['historical'] = historical = True
        pin = resolution.get('source_pin')
        sources = subject.get('sources', [])
        if not historical and pin and any(row.get('path') == pin['path']
                and row.get('sha256') != pin['sha256'] for row in sources):
            raise ConflictError('DEVELOPMENT_CATALOG_SOURCE_CHANGED')
        retained, omitted = [], []
        for row in sources:
            expected = row.get('expected_sha256') or (pin['sha256'] if pin and row.get('path') == pin['path'] else None)
            changed = expected and row.get('sha256') != expected
            if changed or (historical and not expected):
                omitted.append({'path': row.get('path'), 'reason': 'LIVE_PINNED_BYTES_UNAVAILABLE'})
            else:
                retained.append(row)
        if omitted:
            subject['sources'] = retained
            subject.setdefault('coverage', {}).setdefault('source_omissions', []).extend(omitted)
            subject['core']['sources'] = [owner.model._pin(row) for row in retained]
            subject['context_digest'] = digest({'original_context_digest': subject['context_digest'],
                'live_scope': resolution['live_scope'], 'live_generation': resolution['live_generation'],
                'source_omissions': omitted})
    metadata=subject.get('artifact',{}).get('metadata',{})
    if metadata.get('navigation_role')=='context_boundary':
        raise ValueError('PROBLEM_SELECTION_POINTER_REQUIRES_OWNER_RESOLUTION')
    if resolution:subject['selection_resolution']=resolution
    # Use the very same owner snapshot for neighboring objects. A dependency
    # pin is an index; it is not a materialized object with an invented name.
    project_nodes={row['id']:row for row in (context.get('project') or {}).get('artifacts',[])}
    dependencies=[];seen={subject['artifact']['id']}
    for pin in subject.get('dependencies',[]):
        if pin.get('id')==subject['artifact']['id']:continue
        item=deepcopy(pin);record=project_nodes.get(pin.get('id'))
        if record is not None:
            from .self_model import SelfModel
            if (record.get('revision',1)!=pin.get('revision',1)
                    or digest(SelfModel._semantic_record(record))!=pin.get('digest')):
                raise ConflictError('PROBLEM_SELECTION_DEPENDENCY_CHANGED')
            item['artifact']=deepcopy(record);item['basis']='SAME_EXPLICIT_PROJECT_SNAPSHOT'
        elif subject['ref']['kind']=='REGISTRY' and pin.get('id'):
            record=owner.registry.get(pin['id'])['artifact']
            if record['revision']!=pin['revision'] or digest(record)!=pin.get('digest'):raise ConflictError('PROBLEM_SELECTION_DEPENDENCY_CHANGED')
            item['artifact']=record;item['basis']='EXACT_REGISTRY_NEIGHBOR'
        dependencies.append(item)
        if pin.get('id'):seen.add(pin['id'])
    if subject['ref']['kind']=='UI_COMPONENT':
        endpoint_ids=[]
        for edge in subject.get('relations',[]):
            for side in ('source','target'):
                value=edge.get(side);identifier=value.get('artifact_id') if type(value) is dict else value
                if identifier and identifier not in seen and identifier not in endpoint_ids:endpoint_ids.append(identifier)
        for identifier in endpoint_ids[:80]:
            record=owner.registry.get(identifier)['artifact']
            dependencies.append({'id':record['id'],'revision':record['revision'],'digest':record['digest'],
                'artifact':record,'basis':'OWNER_DECLARED_RELATION_ENDPOINT'})
    subject['dependencies']=dependencies
    return subject, context


def resolve(owner, body):
    if type(body) is not dict or set(body) - {'ref', 'context', 'origin'}:
        raise ValueError('PROBLEM_SELECTION_FIELDS')
    if body.get('ref') is None:
        raise ValueError('PROBLEM_SELECTION_REQUIRED')
    origin = body.get('origin')
    if origin not in ORIGINS:
        raise ValueError('PROBLEM_SELECTION_ORIGIN')
    # Registration, where needed, belongs to SelfModel; no second artifact DB.
    subject, context = resolve_subject(owner,body['ref'],body.get('context') or {},register=True)
    return {'selection': from_subject(subject, origin)}


def bind(body, subject):
    if body.get('selection_policy') != POLICY:
        raise ValueError('PROBLEM_SELECTION_POLICY')
    pin = body.get('selection')
    if (type(pin) is not dict or set(pin) != {'origin', 'context_digest', 'selection_digest'}
            or pin.get('origin') not in ORIGINS or subject is None):
        raise ValueError('PROBLEM_SELECTION_PIN_REQUIRED')
    packet = from_subject(subject, pin['origin'])
    if any(packet[key] != pin.get(key) for key in ('context_digest', 'selection_digest')):
        raise ConflictError('PROBLEM_SELECTION_STALE: resolve the exact selected object again')
    if packet['historical'] or packet['origin'] == 'HISTORY':
        raise ValueError('PROBLEM_SELECTION_HISTORY_READ_ONLY: choose a current object for a new mission')
    if packet.get('selection_resolution', {}).get('source_unverified'):
        raise ValueError('PROBLEM_SELECTION_SOURCE_UNVERIFIED: current source bytes required')
    return packet


def check(run):
    if run.get('selection_policy') != POLICY:
        return
    packet = run.get('bound_subject')
    if (type(packet) is not dict or packet.get('schema') != SCHEMA
            or packet != run.get('context', {}).get('bound_subject')
            or selection_digest(packet) != packet.get('selection_digest')
            or materialization_digest(packet) != packet.get('materialization_digest')):
        raise ConflictError('PROBLEM_SELECTION_BINDING_CHANGED')


def check_current(owner, run):
    check(run)
    if run.get('selection_policy') != POLICY:
        return
    # Publication readback must reconcile the same effect, even after those
    # very source bytes changed. It must never restart inference on a new one.
    if run.get('source_publication_plans') or run.get('source_effect', 'NONE') != 'NONE':
        return
    previous = run['bound_subject']
    resolution = previous.get('selection_resolution') or {}
    # operator_context is the canonical pointed view, not the original boundary.
    reference = resolution['canonical_ref'] if 'live_generation' in resolution else run['reference']
    subject,context = resolve_subject(owner,reference,run['context'].get('operator_context',{}),register=False)
    current = from_subject(subject, previous['origin'])
    if (current['selection_digest'] != previous['selection_digest']
            or current.get('selection_resolution', {}).get('source_unverified')):
        raise ConflictError('PROBLEM_SELECTION_STALE: frozen mission subject changed at its owner')


def perception(run):
    packet = run.get('bound_subject') or run.get('context', {}).get('bound_subject')
    if not packet:
        return None
    record = packet['artifact']
    return {'schema': 'lion.selected-artifact-perception/v1',
        'selected_artifact': {key: deepcopy(record[key]) for key in
            ('id', 'name', 'kind', 'revision', 'digest', 'description', 'axes') if key in record},
        **{key: deepcopy(packet[key]) for key in ('ref', 'identity_ref', 'origin',
            'context_digest', 'projection_digest', 'selection_digest', 'materialization_digest', 'historical')},
        'relation_count': len(packet['relations']), 'dependency_count': len(packet['dependencies']),
        'relations': deepcopy(packet['relations'][:16]),
        'relations_complete':len(packet['relations'])<=16,'relations_read':'/input_context/bound_subject/relations',
        'dependencies_read':'/input_context/bound_subject/dependencies',
        **({'ui_locators':deepcopy(packet['ui_locators'])} if packet.get('ui_locators') else {}),
        **({'ui_element':deepcopy(packet['core']['ui_element'])} if packet.get('core',{}).get('ui_element') else {}),
        'source_pins': deepcopy(packet['source_pins']),
        'read': '/input_context/bound_subject',
        'qualification': 'SAME_FROZEN_OBJECT_AS_PANEL_AND_MISSION;STRUCTURAL_REPRESENTATION_NOT_RUNTIME_PROOF'}


def result_binding(run):
    packet = run.get('bound_subject')
    if not packet:
        return None
    return {'schema': 'lion.problem-result-binding/v1', 'problem_id': run['id'],
        'mission_id': (run.get('program') or {}).get('mission_id') or run.get('mission_id'), 'goal_digest': digest(run['goal']),
        'subject_selection_digest': packet['selection_digest'],
        'subject_ref': deepcopy(packet['ref']),
        'artifact_pin': {key: deepcopy(packet['artifact'][key]) for key in ('id', 'revision', 'digest') if key in packet['artifact']},
        'result': deepcopy(run.get('result')), 'source_effect': run.get('source_effect', 'NONE'),
        'observations_digest': digest(run.get('observations', [])),
        'goal_verified': bool(run.get('goal_verified')),
        'declared_outcome_verified': bool(run.get('declared_outcome_verified')),
        'qualification': 'OWNER_RETAINED_LINEAGE;COMPLETION_AND_GOAL_PROOF_REMAIN_SEPARATE'}
