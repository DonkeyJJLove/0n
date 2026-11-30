"""Registered bounded operations shared by all Studio problem families.

Recipes compose these actual operations. They cannot import code, execute a
shell, widen source scope, create authority or promote model assertions. Source
publication remains a separate existing-owner action after independent review.
"""
from copy import deepcopy
from hashlib import sha256
import ast
import json
import math
from pathlib import PurePosixPath
import statistics

from .communication_contracts import validate, schema_check, pointer
from .store import canonical, digest
from .problem_kernel import strict_json, text, criteria_status

BLOCKED = 'tests/fixtures/automatic_context_r16_7_5.html'
PURE = {'data.aggregate', 'data.select', 'text.transform'}


def string(maximum=6000):
    return {'type': 'string', 'minLength': 1, 'maxLength': maximum}


def obj(properties=None, required=(), *, extras=False):
    return {'type': 'object', 'properties': properties or {}, 'required': list(required),
            'additionalProperties': extras}


def capability(identifier, purpose, properties=None, required=(), *, extras=False):
    return {'id': identifier, 'description': purpose,
            'input_schema': obj(properties, required, extras=extras),
            'effect_ceiling': 'NONE', 'owner': 'STUDIO_PROBLEM_ADAPTER',
            'output_epistemic_class': 'INFER' if identifier == 'cognition.delegate' else 'OBS'}


def behavior_provider_ids():
    # Registered checker identities, not model locations. Availability remains
    # an observation made by the selected owner on the exact pinned source.
    from .problem_verifiers import providers
    return sorted(providers())


def catalog(*, analysis=False):
    from .problem_agenda import plan_schema, revise_schema, evidence_schema
    integer = lambda hi: {'type': 'integer', 'minimum': 0, 'maximum': hi}
    entries = [
        {'id':'goal.plan','owner':'STUDIO_PROBLEM_ADAPTER','description':'Declare or extend the semantic obligations of the whole operator goal. This is a plan, never proof or authority.',
         'effect_ceiling':'NONE','output_epistemic_class':'INFER','input_schema':plan_schema()},
        {'id':'goal.revise','owner':'STUDIO_PROBLEM_ADAPTER','description':'Explicitly correct mistaken model work-plan assumptions with reason and retained revision history. Goal and operator criteria remain fixed; old evidence does not prove revised obligations.',
         'effect_ceiling':'NONE','output_epistemic_class':'INFER','input_schema':revise_schema()},
        {'id':'goal.inspect','owner':'STUDIO_PROBLEM_ADAPTER','description':'Retain a model assessment of the exact current plan before construction. It is neither acceptance evidence nor effect authority.',
         'effect_ceiling':'NONE','output_epistemic_class':'INFER','input_schema':obj({
             'plan_digest':{'type':'string','minLength':64,'maxLength':64},
             'assessment':string(1500),'verdict':{'type':'string','enum':['ACCEPT','REVISE','NEEDS_INPUT']}},['plan_digest','assessment'])},
        {'id':'goal.evidence','owner':'STUDIO_PROBLEM_ADAPTER','description':'Bind an exact existing behavioral checker observation to evidence obligations; never supply a verdict.',
         'effect_ceiling':'NONE','output_epistemic_class':'OBS','input_schema':evidence_schema()},
        capability('context.read', 'Read an exact JSON pointer. Pages count text characters, array items, or object fields in lexical key order; keys=true indexes field names only.',
                   {'pointer': {'type': 'string', 'maxLength': 1000},
                    'offset': integer(1000000), 'limit': integer(10000), 'keys': {'type': 'boolean'},
                    'representation':{'type':'string','enum':['VALUE','JSON_TEXT']},
                    'expected_digest':{'type':'string','minLength':64,'maxLength':64}}, ['pointer']),
        capability('source.discover', 'List immediate child names in path (a directory, optional trailing /). q filters those names only; it is not recursive or content search. Use source.search on a concrete file for code text.',
                   {'path': {'type': 'string', 'maxLength': 1000}, 'q': {'type': 'string', 'maxLength': 200},
                    'offset': integer(100000)}, []),
        capability('source.read', 'Read a bounded current source page and pin the whole-file hash. Follow next_read for further pages. offset/limit select original characters within the line range, including minified lines.',
                   {'path': string(1000), 'artifact_id': string(100), 'start_line': {**integer(1000000), 'minimum': 1},
                    'end_line': {**integer(1000000), 'minimum': 1},
                    'offset': integer(10000000), 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 10000},
                    'refresh': {'type': 'boolean'}}, ['path']),
        capability('source.search', 'Find a literal symbol or phrase within one current source file (artifact_id selects its draft). Returns exact matching character windows and worker ranges. No regex, shell, execution or whole-project scan.',
                   {'path': string(1000), 'needle': string(200), 'artifact_id': string(100),
                    'offset': integer(10000000)}, ['path', 'needle']),
        capability('source.snapshot', 'Capture an unchanged candidate from already read and pinned existing source files. Verify existing behavior before deciding whether a repair is necessary. No files are changed and this is not acceptance proof.',
                   {'artifact_id':string(100),'paths':{'type':'array','minItems':1,'maxItems':16,'items':string(1000)}},
                   ['artifact_id','paths']),
        capability('source.edit', 'Propose one exact unique replacement on a pinned file or an existing source candidate. old_text must match exactly once; no original file is changed. Empty old_text is allowed only for a new empty file.',
                   {'artifact_id': string(100), 'path': string(1000),
                    'old_text': {'type': 'string', 'maxLength': 12000},
                    'new_text': {'type': 'string', 'maxLength': 24000}},
                   ['artifact_id', 'path', 'old_text', 'new_text']),
        capability('source.worker', 'Delegate a bounded source change to LOCAL or SAAS. sources are EDITABLE files within the selected work.paths. Read-only companions use context_refs: select an observed source result/content for literal code; selecting result includes its metadata too. Each source uses path+selection=CURRENT_FILE for the complete current file (owner bound <=10000 characters; new file 1..1), or exact observed start_line/end_line with optional offset/limit. Never guess ranges. Larger files require source.read and an exact returned window. Owner binds paths/hashes; worker proposes patches only; checks and publication stay separate.',
                   {'artifact_id': string(100), 'provider': {'type': 'string', 'enum': ['LOCAL', 'SAAS']},
                    'provider_fallbacks':{'type':'array','maxItems':1,
                        'items':{'type':'string','enum':['LOCAL','SAAS']}},
                    'obligation_id':string(80),
                    'task': string(4000), 'role': string(100),
                    'completion': {'type': 'string', 'enum': ['CONTINUE', 'REVIEW']},
                    'context_refs': {'type': 'array', 'maxItems': 8, 'items': string(1000)},
                    'sources': {'type': 'array', 'minItems': 1, 'maxItems': 4, 'items': obj({
                        'path': string(1000), 'selection':{'type':'string','enum':['CURRENT_FILE']},
                        'start_line': {**integer(1000000), 'minimum': 1},
                        'end_line': {**integer(1000000), 'minimum': 1},
                        'offset': integer(10000000), 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 10000}},
                        ['path'])}},
                   ['artifact_id', 'provider', 'task', 'sources']),
        capability('artifact.propose', 'Create or revise an artifact candidate; value is a JSON object. For source changes use kind=SOURCE_CHANGES and value.changes=[{path,content}]. New file drafts are allowed.',
                   {'id': string(100), 'kind': string(100), 'value': obj(extras=True)}, ['id', 'kind', 'value']),
        capability('artifact.read', 'Read one candidate artifact.', {'id': string(100)}, ['id']),
        capability('artifact.analyze', 'Capture the bound artifact and fixed-root project context through the shared analysis composition. No source edits; store typed evidence in ArtifactRegistry.', {}, []),
        capability('analysis.validate', 'Reproduce the report from pinned evidence and delivered citations; recheck source hashes. This checks provenance/structure, not semantic truth.', {'artifact_id':string(100)}, ['artifact_id']),
        capability('data.aggregate', 'Compute a finite aggregate over supplied numbers. Its proof concerns arithmetic, not the origin of those numbers.',
                   {'values': {'type': 'array', 'maxItems': 4096, 'items': {'type': 'number'}},
                    'operation': {'type': 'string', 'enum': ['sum', 'mean', 'min', 'max', 'count']}}, ['values', 'operation']),
        capability('data.select', 'Read an exact JSON pointer from a supplied JSON value object.',
                   {'value': obj(extras=True), 'pointer': {'type': 'string', 'maxLength': 1000}}, ['value', 'pointer']),
        capability('text.transform', 'Apply a named standard text operation.',
                   {'text': {'type': 'string', 'maxLength': 48000},
                    'operation': {'type': 'string', 'enum': ['upper', 'lower', 'strip', 'split_lines', 'length']}}, ['text', 'operation']),
        capability('capability.discover', 'Inspect exact registered operations and their schemas. Availability does not imply execution or authority.',
                   {'id': {'type': 'string', 'maxLength': 160}}, []),
        capability('capability.compose', 'Create a reusable pure composition from registered operations. Recipe steps have id,capability,arguments and optional bindings {argument_name: JSON pointer into {input,steps}}. No source/model/write operations.',
                   {'id': string(100), 'input_schema': obj(extras=True),
                    'steps': {'type': 'array', 'minItems': 1, 'maxItems': 12, 'items': obj({
                        'id': string(100), 'capability': {'type': 'string', 'enum': sorted(PURE)},
                        'arguments': obj(extras=True), 'bindings': {'type': 'object', 'additionalProperties': {'type': 'string'}}
                    }, ['id', 'capability', 'arguments'])},
                    'output_pointer': string(1000)}, ['id', 'input_schema', 'steps', 'output_pointer']),
        capability('evidence.check', 'Observe declarative predicates on current retained in-memory candidate artifacts, including PROPOSED candidates BEFORE publication. No CURRENT lifecycle status or disk write is required. paths address /artifact_id/value/property. checks=[{path,predicate:{op,value?},criterion_id?}]. Ops: equals,contains,gte,lte,length_equals,syntax,schema. Criterion coverage requires the exact operator-bound predicate; checks never publish.',
                   {'checks': {'type': 'array', 'maxItems': 32, 'items': obj(extras=True)}}, ['checks']),
        capability('source.check', 'Validate current source candidate bytes, expected originals, syntax and registered behavioral providers. Nothing is applied.',
                   {'artifact_id': string(100), 'behavior_provider': {'type': 'string', 'enum': behavior_provider_ids()},
                    'configuration': obj(extras=True),
                    'obligation_ids':{'type':'array','maxItems':16,'items':string(100)}}, ['artifact_id']),
        capability('verification.discover', 'Inspect registered behavioral checker contracts, parameter schemas and current availability. Optional id selects its complete contract; full=true also returns its full owner schema.',
                   {'id': string(100), 'full': {'type':'boolean'}}, []),
        capability('cognition.delegate', 'Choose LOCAL or SAAS for any cognitive role. Results are proposals. Supply a bounded task and exact artifact/source/evidence references.',
                   {'provider': {'type': 'string', 'enum': ['LOCAL', 'SAAS']}, 'role': string(100),
                    'task': string(6000), 'refs': {'type': 'array', 'maxItems': 16, 'items': string(1000)}},
                   ['provider', 'role', 'task']),
        capability('problem.finish', 'Return a useful retained artifact, with the actual acceptance-evidence status. Source changes require independent semantic review and owner publication.',
                   {'artifact_id': string(100), 'summary': string(1500),
                    'review_provider': {'type': 'string', 'enum': ['LOCAL', 'SAAS']}}, ['artifact_id', 'summary']),
        capability('problem.defer', 'Preserve candidates and name the concrete unresolved input/capability/boundary.',
                   {'reason': string(1500), 'missing': obj(extras=True)}, ['reason', 'missing']),
    ]
    return entries if analysis else [entry for entry in entries if entry['id'] not in {'artifact.analyze','analysis.validate'}]


def _evidence_predicate_generation(value_type=None):
    values = {'number': {'type': 'number'}, 'integer': {'type': 'number'},
        'string': {'type': 'string'}, 'object': obj(extras=True),
        'array': {'type': 'array', 'items': {}}, 'boolean': {'type': 'boolean'}, 'null': {'type': 'null'}}
    if value_type is not None and (type(value_type) is not str or value_type not in values):
        raise ValueError('PROBLEM_ARTIFACT_VALUE_TYPE_GRAMMAR')
    predicates = [obj({'op': {'type': 'string', 'enum': ['equals']},
        'value': deepcopy(values[value_type]) if value_type is not None else {}},
        ['op', 'value'] if value_type is not None else ['op'])]
    if value_type is None or value_type in {'string', 'object', 'array'}:
        predicates.append(obj({'op': {'type': 'string', 'enum': ['contains']},
            'value': {'type': 'string'}}, ['op', 'value']))
        predicates.append(obj({'op': {'type': 'string', 'enum': ['length_equals']},
            'value': {'type': 'integer', 'minimum': 0}}, ['op', 'value']))
    if value_type is None or value_type in {'integer', 'number'}:
        predicates.append(obj({'op': {'type': 'string', 'enum': ['gte', 'lte']},
            'value': {'type': 'number'}}, ['op', 'value']))
    if value_type is None or value_type == 'string':
        predicates.append(obj({'op': {'type': 'string', 'enum': ['syntax']},
            'value': {'type': 'string', 'enum': ['python', 'json']}}, ['op', 'value']))
    predicates.append(obj({'op': {'type': 'string', 'enum': ['schema']},
        'value': obj(extras=True)}, ['op', 'value']))
    return {'oneOf': predicates}


def _evidence_check_generation_schema(criterion_ids=None, artifact_value_types=None):
    """Describe actual check records without changing the public adapter port."""
    fields = {'path': {**string(1000), 'pattern': '^/'}, 'predicate': _evidence_predicate_generation()}
    if criterion_ids is None:
        fields['criterion_id'] = string(100)
    elif criterion_ids:
        fields['criterion_id'] = {'type': 'string', 'enum': list(criterion_ids)}
    items = obj(fields, ['path', 'predicate'])
    if artifact_value_types is not None:
        import re
        if type(artifact_value_types) is not dict or not 1 <= len(artifact_value_types) <= 128:
            raise ValueError('PROBLEM_ARTIFACT_VALUE_TYPES_GRAMMAR')
        choices = []
        for pointer_path, value_type in artifact_value_types.items():
            if (type(pointer_path) is not str or not pointer_path.startswith('/') or
                    not 1 <= len(pointer_path) <= 1000 or '\0' in pointer_path or re.search(r'~(?![01])', pointer_path)):
                raise ValueError('PROBLEM_ARTIFACT_VALUE_PATH_GRAMMAR')
            selected = deepcopy(items)
            selected['properties']['path'] = {'type': 'string', 'enum': [pointer_path]}
            selected['properties']['predicate'] = _evidence_predicate_generation(value_type)
            choices.append(selected)
        items = {'oneOf': choices}
    return obj({'checks': {'type': 'array', 'minItems': 1, 'maxItems': 32, 'items': items}}, ['checks'])


def _initial_argument_choices(registered, identifier, arguments_list):
    """Only owner-projected exact read/list calls enter initial generation."""
    port = next(row['input_schema'] for row in registered if row['id'] == identifier)
    if type(arguments_list) is not list or len(arguments_list) > 128:
        raise ValueError('PROBLEM_INITIAL_SOURCE_ARGUMENT_GRAMMAR')
    choices, seen = [], set()
    for arguments in arguments_list:
        validate(arguments, port, 'initial_source_arguments')
        if identifier == 'source.read' or arguments.get('path'):
            path(arguments['path'])
        signature = canonical(arguments)
        if signature in seen:continue
        seen.add(signature)
        choices.append(obj({key: {**deepcopy(port['properties'][key]), 'enum': [value]}
            for key, value in arguments.items()}, list(arguments)))
    return choices[0] if len(choices) == 1 else {'oneOf': choices}


def _data_verification_generation_schema(focus, artifact_value_types):
    """A model designs a check for existing DATA evidence; no verdict exists."""
    from .problem_agenda import revise_schema
    if type(focus) is not dict or set(focus) != {'artifact_id', 'obligation_ids'}:
        raise ValueError('PROBLEM_DATA_VERIFICATION_FOCUS_GRAMMAR')
    identifier, obligations = focus['artifact_id'], focus['obligation_ids']
    if (type(identifier) is not str or not 1 <= len(identifier) <= 100 or '\0' in identifier or
            type(obligations) is not list or not 1 <= len(obligations) <= 32 or
            any(type(key) is not str or not 1 <= len(key) <= 80 for key in obligations) or
            len(set(obligations)) != len(obligations)):
        raise ValueError('PROBLEM_DATA_VERIFICATION_FOCUS_GRAMMAR')
    if type(artifact_value_types) is not dict:
        raise ValueError('PROBLEM_DATA_VERIFICATION_VALUE_TYPES_REQUIRED')
    subject = '/' + identifier.replace('~', '~0').replace('/', '~1')
    selected = {key: value for key, value in artifact_value_types.items()
        if type(key) is str and (key == subject or key.startswith(subject + '/'))}
    if not selected:
        raise ValueError('PROBLEM_DATA_VERIFICATION_VALUE_TYPES_REQUIRED')
    check = _evidence_check_generation_schema([], selected)['properties']['checks']['items']
    row = obj({'id': {'type': 'string', 'enum': list(obligations)},
        'kind': {'type': 'string', 'enum': ['EVIDENCE']}, 'description': string(1200),
        'artifact_id': {'type': 'string', 'enum': [identifier]}, 'check': check},
        ['id', 'kind', 'description', 'artifact_id', 'check'])
    schema = revise_schema()
    schema['properties']['obligations'] = {'type': 'array', 'minItems': 1,
        'maxItems': len(obligations), 'items': {'oneOf': [row]}}
    return schema


def data_verification_port(focus, artifact_value_types):
    """Losslessly factor the existing DATA design grammar for SaaS display.

    LOCAL already receives this exact grammar as its constrained response
    format. SaaS needs a readable copy too; a role/task without its argument
    contract invites wrong fields, relative pointers and invented op aliases.
    No predicate, path or expected value is selected by this projection.
    """
    from .problem_recovery import compact_schema
    readable=compact_schema(_data_verification_generation_schema(focus,artifact_value_types))
    row=readable['obligations*']['items']['oneOf'][0]
    variants=row['check*']['oneOf'];grammars=[];choices=[]
    for variant in variants:
        predicate=variant['predicate*']
        if predicate not in grammars:grammars.append(deepcopy(predicate))
        choices.append([variant['path*'][0],grammars.index(predicate)])
    row['check*']={'path*':'one exact literal path from check_path_choices.rows',
        'predicate*':'one complete predicate object from check_predicate_grammars[matching row grammar index]'}
    readable['obligations*']['items']=row
    return {'interface':readable,
        'check_path_choices':{'columns':['path','predicate_grammar_index'],'rows':choices},
        'check_predicate_grammars':grammars,
        'record_rule':'Only the shown argument fields; reason belongs to goal.revise arguments, not an obligation. Each obligation requires id,kind,description,artifact_id,check. Copy the full absolute artifact JSON pointer and an exact predicate op name; no aliases. This designs a check, never PASS or publication.'}


def action_response_schema(composed_ids=(), *, worker_code=False, workspace=None, focus_ids=None, finish_ids=None, allowed_ids=None, strict_carrier=False, source_paths=None, verification_focus=None, operation_subjects=None, initial_plan_binding=None, initial_source_reads=None, initial_source_directories=None):
    """Representation grammar of the registered API, independent of the goal."""
    from .problem_kernel import response_schema
    schema = response_schema()
    if strict_carrier:
        # Provider generation should end after a complete brief, rather than
        # spend its remaining tokens inventing arbitrary annotation keys.
        # The public decoder still retains complete semantic extensions from
        # other legs; executable arguments remain independently validated.
        schema['additionalProperties']=False
        schema['properties']['core']['additionalProperties']=False
        schema['properties']['subproblems']['items']['additionalProperties']=False
        schema['properties'].pop('notes',None)
    if focus_ids is not None:
        if (type(focus_ids) is not list or not 1 <= len(focus_ids) <= 128 or
                any(type(key) is not str or not 1 <= len(key) <= 100 for key in focus_ids) or len(set(focus_ids)) != len(focus_ids)):
            raise ValueError('PROBLEM_FOCUS_GRAMMAR')
        schema['properties']['focus'] = {'type': 'string', 'enum': list(focus_ids)}
    import re
    registered = catalog()
    valid_ids = sorted({s for s in composed_ids if type(s) is str and re.fullmatch(r'composed:[0-9a-f]{32}', s)})
    if len(valid_ids) > 128: raise ValueError('PROBLEM_COMPOSED_GRAMMAR_BUDGET')
    exact_sources = {identifier: _initial_argument_choices(registered, identifier, arguments)
        for identifier, arguments in [('source.read', initial_source_reads), ('source.discover', initial_source_directories)]
        if arguments is not None}
    choices = []
    for entry in registered:
        if entry['id']=='goal.inspect' and not (operation_subjects or {}).get('plan_review_focus'):continue
        if allowed_ids is not None and entry['id'] not in allowed_ids:continue
        if worker_code and entry['id'] == 'source.edit': continue
        if entry['id'] == 'problem.finish' and finish_ids == []: continue
        args = deepcopy(entry['input_schema'])
        if entry['id']=='goal.inspect':
            args['properties']['plan_digest']={'type':'string','enum':[operation_subjects['plan_review_focus']['plan_digest']]}
            if operation_subjects['plan_review_focus'].get('verdict_required'):
                args['required'].append('verdict')
        if entry['id'] in exact_sources:
            args = deepcopy(exact_sources[entry['id']])
            if args == {'oneOf': []}:continue
        if entry['id'] in {'source.read','source.search'} and operation_subjects is not None and 'properties' in args:
            identifiers=operation_subjects.get('source_artifact_ids',[])
            if not identifiers:args['properties'].pop('artifact_id',None)
            elif 'artifact_id' in args['properties']:
                args['properties']['artifact_id']={'type':'string','enum':list(identifiers)}
        if strict_carrier and entry['id'] == 'capability.discover':
            identifiers = ['', *sorted({row['id'] for row in registered} | set(valid_ids))]
            observed = operation_subjects.get('discovered_capability_ids', []) if operation_subjects is not None else []
            if type(observed) is not list or len(observed) > 512 or any(type(key) is not str for key in observed):
                raise ValueError('PROBLEM_DISCOVERED_CAPABILITY_GRAMMAR')
            identifiers = [key for key in identifiers if key not in observed]
            if not identifiers:continue
            args['properties']['id'] = {'type': 'string', 'enum': identifiers}
            # Omission historically means all entries, so when that exact
            # metadata read has already occurred omission must not revive it.
            if '' in observed:args['required'] = ['id']
        if strict_carrier and entry['id'] == 'evidence.check':
            criterion_ids = operation_subjects.get('criterion_ids') if operation_subjects is not None else None
            value_types = operation_subjects.get('artifact_value_types') if operation_subjects is not None else None
            if value_types == {}:continue
            args = _evidence_check_generation_schema(criterion_ids, value_types)
        if operation_subjects is not None:
            if entry['id']=='source.snapshot' and 'snapshot_paths' in operation_subjects:
                pins=operation_subjects['snapshot_paths']
                if not pins:continue
                args['properties']['paths']['items']={'type':'string','enum':list(pins)}
            scopes={'source.check':('artifact_id','source_artifact_ids'),
                'artifact.read':('id','artifact_ids'),'goal.evidence':('observation_id','behavior_observation_ids')}
            if entry['id'] in scopes:
                field,source=scopes[entry['id']];identifiers=operation_subjects.get(source,[])
                if not identifiers:continue
                args['properties'][field]={'type':'string','enum':list(identifiers)}
            if entry['id']=='artifact.propose':
                identifiers=operation_subjects.get('data_artifact_ids')
                if identifiers==[]:continue
                if identifiers:args['properties']['id']={'type':'string','enum':list(identifiers)}
                if strict_carrier:
                    args['properties']['kind']={'type':'string','enum':list(operation_subjects.get('data_kinds') or ['REPORT','DATA_RESULT','GENERIC'])}
        if verification_focus is not None and entry['id']=='source.check':
            for name,source in [('artifact_id','artifact_ids'),('behavior_provider','providers')]:
                args['properties'][name]={'type':'string','enum':list(verification_focus[source])}
            args['properties']['obligation_ids']['items']={'type':'string','enum':list(verification_focus['obligation_ids'])}
            args['properties']['obligation_ids']['minItems']=1
            args['required']=['artifact_id','behavior_provider','configuration','obligation_ids']
            if verification_focus.get('diagnostic_only'):
                args['properties'].pop('obligation_ids')
                args['required'].remove('obligation_ids')
            # The cognitive designer proposes a call to an existing checker.
            # Its generation grammar is that actual owner's configuration,
            # rather than a free-form object which guarantees late rejection.
            from .problem_verifiers import configuration_generation_schema
            for identifier in verification_focus['providers']:
                selected=deepcopy(args)
                selected['properties']['behavior_provider']={'type':'string','enum':[identifier]}
                selected['properties']['configuration']=configuration_generation_schema(identifier,
                    verification_focus['obligation_ids'],verification_focus.get('source_paths',[]),
                    verification_focus.get('baseline_paths'))
                choices.append(obj({'capability':{'type':'string','enum':['source.check']},
                    'arguments':selected,'role':string(100)},['capability','arguments','role']))
            continue
        if entry['id']=='goal.plan' and initial_plan_binding is not None:
            from . import problem_plan
            args=problem_plan.schema(initial_plan_binding)
        elif entry['id'] in {'goal.plan','goal.revise'}:
            from .problem_agenda import plan_grammar_schema,revise_grammar_schema
            args=plan_grammar_schema(source_paths=source_paths) if entry['id']=='goal.plan' else revise_grammar_schema(
                source_paths=source_paths,allow_future_source_paths=bool((operation_subjects or {}).get('plan_review_focus')))
            if entry['id']=='goal.revise' and (operation_subjects or {}).get('plan_review_focus'):
                focus=operation_subjects['plan_review_focus'];declarations=focus.get('declarations')
                variants=[]
                for row in args['properties']['obligations']['items']['oneOf']:
                    kind=row['properties']['kind']['enum'][0]
                    identifiers=([d['id'] for d in declarations if d['kind']==kind]
                        if declarations is not None else list(focus['obligation_ids']))
                    if not identifiers:continue
                    row['properties']['id']={'type':'string','enum':identifiers}
                    if kind=='EVIDENCE' and declarations is not None:
                        parents=sorted({d['artifact_id'] for d in declarations if
                            d['kind']=='IMPLEMENTATION' and d.get('artifact_id')})
                        shared=focus.get('source_artifact_id')
                        if shared and shared not in parents:parents.append(shared)
                        if parents:row['properties']['artifact_id']={'type':'string','enum':parents}
                        checks=[deepcopy(d['check']) for d in declarations if d['kind']=='EVIDENCE' and d.get('check')]
                        if checks:row['properties']['check']={'enum':checks}
                        else:row['properties'].pop('check',None)
                    variants.append(row)
                args['properties']['obligations']['items']['oneOf']=variants
            if entry['id']=='goal.plan' and (operation_subjects or {}).get('plan_review_focus'):
                for row in args['properties']['obligations']['items']['oneOf']:
                    if row['properties']['kind']['enum']==['EVIDENCE']:
                        row['properties'].pop('check',None)
            if operation_subjects is not None and 'criterion_ids' in operation_subjects:
                for row in args['properties']['obligations']['items']['oneOf']:
                    if 'criterion_ids' not in row['properties']:continue
                    if operation_subjects['criterion_ids']:
                        row['properties']['criterion_ids']['items']={'type':'string','enum':list(operation_subjects['criterion_ids'])}
                    else:row['properties'].pop('criterion_ids')
            if operation_subjects is not None and operation_subjects.get('implementation_ids'):
                for row in args['properties']['obligations']['items']['oneOf']:
                    if 'artifact_id' in row['properties']:
                        row['properties']['artifact_id']={'type':'string','enum':list(operation_subjects['implementation_ids'])}
            if operation_subjects is not None and operation_subjects.get('data_output_ids'):
                # Compile the frozen output representation, not the words of
                # the task or a model's guessed file destination. A canonical
                # source worker cannot produce value fields beside changes.
                variants=[];data_ids=set(operation_subjects['data_output_ids'])
                source_ids=set(operation_subjects.get('source_output_ids',[]))-data_ids
                for row in args['properties']['obligations']['items']['oneOf']:
                    if row['properties']['kind']['enum']!=['IMPLEMENTATION']:
                        variants.append(row);continue
                    declared=row['properties']['artifact_id'].get('enum')
                    known=set(declared) if declared is not None else data_ids|set(operation_subjects.get('worker_artifact_ids',[]))
                    eligible=known-data_ids if 'paths' in row['properties'] else known-source_ids
                    # Existing DATA(no paths) / SOURCE(required paths) cases
                    # stay disjoint, now also by their frozen output identity.
                    if eligible:
                        selected=deepcopy(row)
                        selected['properties']['artifact_id']={'type':'string','enum':sorted(eligible)}
                        variants.append(selected)
                args['properties']['obligations']['items']['oneOf']=variants
            if entry['id']=='goal.plan' and allowed_ids is not None and set(allowed_ids)=={'goal.plan','problem.defer'}:
                # Establish outcomes and observations before optional support
                # requirements. SOURCE means a file, not an operation to run.
                args['properties']['obligations']['items']['oneOf']=[row for row in
                    args['properties']['obligations']['items']['oneOf'] if row['properties']['kind']['enum'][0]
                    in {'IMPLEMENTATION','EVIDENCE'}]
                for row in args['properties']['obligations']['items']['oneOf']:
                    if row['properties']['kind']['enum']==['EVIDENCE']:
                        # The first plan names required observations before
                        # the candidate's actual data shape is available.
                        # Exact frozen criterion ids may already be known;
                        # model-derived predicates are bound after creation.
                        row['properties'].pop('check',None)
        if (strict_carrier and entry['id'] == 'goal.revise' and operation_subjects is not None
                and operation_subjects.get('data_verification_focus') is not None):
            args = _data_verification_generation_schema(operation_subjects['data_verification_focus'],
                operation_subjects.get('artifact_value_types'))
        if entry['id'] == 'problem.finish' and finish_ids is not None:
            args['properties']['artifact_id'] = {'type':'string', 'enum': list(finish_ids)}
        if workspace is not None and entry['id'] == 'source.worker':
            args['required'] = [*args['required'], 'completion']
            if workspace.get('artifact_id'):
                args['properties']['artifact_id'] = {'type': 'string', 'enum': [workspace['artifact_id']]}
            elif operation_subjects is not None and operation_subjects.get('worker_artifact_ids'):
                args['properties']['artifact_id']={'type':'string','enum':list(operation_subjects['worker_artifact_ids'])}
        choices.append(obj({'capability': {'type': 'string', 'enum': [entry['id']]},
            'arguments': args, 'role': string(100)}, ['capability', 'arguments', 'role']))
    # Only recipes actually present in this working set enter its response
    # grammar. A wildcard would teach the model to invent an executable id.
    if allowed_ids is not None:valid_ids=[key for key in valid_ids if key in allowed_ids]
    if valid_ids:
        choices.append(obj({'capability': {'type': 'string', 'enum': valid_ids},
                            'arguments': obj(extras=True), 'role': string(100)}, ['capability', 'arguments', 'role']))
    schema['properties']['operation'] = {'oneOf': choices}
    return schema


def path(value):
    text(value, 'source path', 1000)
    if value.casefold() == BLOCKED.casefold():
        raise ValueError('PROBLEM_EXCLUDED_HISTORICAL_FIXTURE')
    p = PurePosixPath(value)
    if p.is_absolute() or str(p) != value or any(x in {'', '.', '..'} for x in value.split('/')) or '\\' in value or ':' in value:
        raise ValueError('PROBLEM_SOURCE_PATH')
    return value


def snapshot_paths(state):
    """Offer an unchanged snapshot only while the shared draft has no edits."""
    shared = (state.get('source_workflow') or {}).get('artifact_id')
    artifact = state.get('artifacts', {}).get(shared, {})
    if artifact.get('kind') == 'SOURCE_CHANGES' and artifact.get('value', {}).get('changes'):
        return []
    return sorted(name for name, pin in state.get('source_pins', {}).items() if pin is not None)


def file_exists(source, selected):
    # Do not snapshot a directory merely to distinguish absent file output.
    # In particular no recursive access to legacy fixture directories occurs.
    target = source._path(selected)
    if target.is_dir(): raise ValueError('PROBLEM_FILE_PATH_REQUIRED')
    return target.exists()


def basis_for_read(args):
    return {'artifact_id': args['artifact_id']} if args.get('artifact_id') else {}


def json_equivalent(left, right):
    if type(left) in {int, float} and type(right) in {int, float}:
        return left == right
    if type(left) is not type(right): return False
    if type(left) is dict:
        return set(left) == set(right) and all(json_equivalent(left[k], right[k]) for k in left)
    if type(left) is list:
        return len(left) == len(right) and all(json_equivalent(a, b) for a, b in zip(left, right))
    return left == right


def predicate(value, rule):
    if type(rule) is not dict or set(rule) - {'op', 'value'}:
        raise ValueError('PROBLEM_PREDICATE_FIELDS')
    op, expected = rule.get('op'), rule.get('value')
    if op == 'equals': return json_equivalent(value, expected)
    if op == 'contains':
        return type(value) in {str, list, dict} and type(expected) is str and expected in value
    if op in {'gte', 'lte'}:
        if type(value) not in {int, float} or type(expected) not in {int, float}:
            raise ValueError('PROBLEM_NUMERIC_PREDICATE')
        return value >= expected if op == 'gte' else value <= expected
    if op == 'length_equals':
        return type(value) in {str, list, dict} and type(expected) is int and len(value) == expected
    if op == 'syntax':
        if type(value) is not str: raise ValueError('PROBLEM_SYNTAX_VALUE')
        if expected == 'python': ast.parse(value); return True
        if expected == 'json': json.loads(value); return True
        raise ValueError('PROBLEM_SYNTAX_PROVIDER_UNBOUND')
    if op == 'schema':
        schema_check(expected); validate(value, expected, 'artifact'); return True
    raise ValueError('PROBLEM_PREDICATE_UNBOUND')


class ProblemTools:
    def __init__(self, source=None, *, owner=None):
        self.source = source
        self.owner = owner

    def run(self, state, operation):
        name, args = operation['capability'], operation['arguments']
        if state.get('delivery_mode')=='ANALYSIS' and name not in {'artifact.analyze','analysis.validate','artifact.read','context.read','source.read','source.search','source.discover','capability.discover','evidence.check','problem.finish','problem.defer'}:
            raise ValueError('ANALYSIS_SOURCE_READ_ONLY_CONTRACT')
        if name=='artifact.analyze':
            from .problem_analysis import enabled
            if self.owner is None or not enabled(state):raise ValueError('ANALYSIS_COMPOSITION_OWNER_REQUIRED')
            from .artifact_analysis import ArtifactAnalysis,specification
            service=ArtifactAnalysis(self.owner)
            capture=service.capture(state.get('bound_subject') or {},state.get('context',{}).get('analysis_spec') or specification(),
                mission={'problem_id':state['id'],'mission_id':state.get('mission_id')})
            state['analysis_capture']=deepcopy(capture)
            state['artifacts']['analysis-evidence']={'kind':'ANALYSIS_EVIDENCE','value':deepcopy(capture)}
            facts=service.evidence(capture['record'])
            for source_name in facts['selected_paths']:state['source_pins'][source_name]=facts['source_pins'][source_name]
            return capture
        if name=='analysis.validate':
            from .problem_analysis import enabled,validate as validate_report
            if self.owner is None or not enabled(state):raise ValueError('ANALYSIS_WORK_PRODUCT_REQUIRED')
            return validate_report(self.owner,state,args['artifact_id'])
        if name.startswith('composed:'):
            return self._composition(state, name, args)
        if name == 'goal.plan':
            from .problem_agenda import plan
            return plan(state,args)
        if name == 'goal.revise':
            from .problem_agenda import revise
            return revise(state,args)
        if name == 'goal.inspect':
            if state.get('planning_review_policy')!='MODEL_PLAN_REVIEW_V1':
                raise ValueError('PROBLEM_PLAN_REVIEW_POLICY_REQUIRED')
            from .problem_agenda import view
            current=view(state)
            if current.get('planning_required'):raise ValueError('PROBLEM_PLAN_REVIEW_PLAN_REQUIRED')
            validate(args,next(row['input_schema'] for row in catalog() if row['id']==name),'goal.inspect')
            if args['plan_digest']!=current['plan_digest']:raise ValueError('PROBLEM_PLAN_REVIEW_BASIS_CHANGED')
            if not args['assessment'].strip():raise ValueError('PROBLEM_PLAN_REVIEW_ASSESSMENT_REQUIRED')
            record={'plan_digest':current['plan_digest'],'assessment':args['assessment'],
                'verdict':args.get('verdict','LEGACY_UNCLASSIFIED'),
                'epistemic_class':'INFER','authority_effect':'NONE','execution_effect':'NONE',
                'control_progress':'EXACT_PLAN_ASSESSMENT_PREREQUISITE_ONLY;NOT_EVIDENCE_OR_GOAL_PROGRESS',
                'qualification':'MODEL_PLAN_ASSESSMENT_ONLY;NOT_ACCEPTANCE_EVIDENCE_OR_EFFECT_AUTHORITY'}
            from .problem_kernel import evidence_digest
            record['input_evidence_digest']=evidence_digest(state)
            state.setdefault('model_plan_reviews',{})[current['plan_digest']]=deepcopy(record)
            return {'status':'MODEL_ASSESSMENT_RETAINED',**record}
        if name == 'goal.evidence':
            from .problem_agenda import record_behavior
            return record_behavior(state,args['obligation_ids'],args['observation_id'])
        if name == 'context.read':
            from .problem_context import read
            return read(state,args)
        if name == 'source.discover':
            if self.source is None: raise ValueError('PROBLEM_SOURCE_OWNER_UNAVAILABLE')
            prefix = args.get('path', '')
            # Directory notation may end in one slash. Do not canonicalize
            # other malformed paths or turn absolute "/" into the root.
            if (type(prefix) is str and len(prefix)>1
                    and prefix.endswith('/') and not prefix.endswith('//')):
                prefix=prefix[:-1]
            if prefix: path(prefix)
            # SourceWorkspace protects secrets/reparse points. This exclusion
            # precedes any access to the quarantined historical fixture.
            folded = prefix.casefold()
            if folded in {'tests', 'tests/fixtures'} or folded.startswith('tests/fixtures/'):
                raise ValueError('PROBLEM_FIXTURE_DIRECTORY_NOT_ENUMERATED')
            query=args.get('q', '')
            result={'status':'OBSERVED', **self.source.list(prefix,query,args.get('offset',0),50)}
            if query and result.get('total')==0:
                result.update(
                    qualification='NO_MATCHING_IMMEDIATE_CHILD_NAMES;NOT_COMPONENT_OR_CONTENT_ABSENCE',
                    next='LIST_WITHOUT_Q_OR_SELECT_A_KNOWN_DIRECTORY;SOURCE_SEARCH_READS_ONE_CONCRETE_FILE',
                    navigation={'capability':'source.discover','arguments':{'path':prefix}})
            return result
        if name in {'source.read', 'source.search'}:
            if self.source is None: raise ValueError('PROBLEM_SOURCE_OWNER_UNAVAILABLE')
            selected = path(args['path'])
            try:
                exists = file_exists(self.source, selected)
            except ValueError as exc:
                if str(exc) != 'PROBLEM_FILE_PATH_REQUIRED': raise
                return {'status': 'INVALID_INPUT', 'reason': 'PROBLEM_FILE_PATH_REQUIRED',
                    'path': selected, 'provided_kind': 'DIRECTORY',
                    'next': 'SELECT_A_FILE_PATH_FOR_READ_OR_SEARCH;DIRECTORY_LISTING_IS_SOURCE_DISCOVER',
                    'navigation': {'capability': 'source.discover', 'arguments': {'path': selected}}}
            if not exists:
                draft = state['artifacts'].get(args.get('artifact_id'), {})
                exists_as_draft = (draft.get('kind') == 'SOURCE_CHANGES' and
                    any(c['path'] == selected for c in draft['value']['changes']))
                if not exists_as_draft:
                    candidates=[{'path':selected,'artifact_id':key} for key,value in state['artifacts'].items()
                        if value.get('kind')=='SOURCE_CHANGES' and
                        any(c['path']==selected for c in value.get('value',{}).get('changes',[]))]
                    return {'status': 'MISSING_INPUT', 'path': selected,
                            'next': 'READ_RETAINED_CANDIDATE_WITH_ARTIFACT_ID' if candidates else
                                'DISTINGUISH_REQUIRED_INPUT_FROM_INTENDED_NEW_OUTPUT',
                            **({'candidate_reads':candidates} if candidates else {})}
                row = {'kind': 'file', 'text': '', 'sha256': None}
            else:
                row = self.source.read(selected)
            if row.get('kind') != 'file': raise ValueError('PROBLEM_SOURCE_READ_REQUIRES_FILE_RANGE')
            previous = state.setdefault('source_pins', {}).get(selected)
            if previous is not None and previous != row['sha256']:
                if not args.get('refresh'):
                    return {'status': 'STALE_INPUT', 'path': selected, 'old_sha256': previous,
                            'current_sha256': row['sha256'], 'next': 'EXPLICIT_REFRESH_THEN_NEW_CANDIDATE_ON_CURRENT_BYTES'}
            from .problem_ranges import select
            content = row['text']; basis = {}
            if args.get('artifact_id'):
                artifact = state['artifacts'][args['artifact_id']]
                if artifact['kind'] != 'SOURCE_CHANGES': raise ValueError('PROBLEM_SOURCE_ARTIFACT_KIND')
                change = next((c for c in artifact['value']['changes'] if c['path'] == selected), None)
                if change:
                    if state.get('candidate_source_bases', {}).get(args['artifact_id'], {}).get(selected) != row['sha256']:
                        raise ValueError('PROBLEM_CANDIDATE_REBASE_REQUIRED')
                    content = change['content']
                basis = {'artifact_id': args['artifact_id'], 'candidate_digest': digest(artifact),
                         'draft_sha256': sha256(content.encode()).hexdigest()}
            if name == 'source.search':
                from .problem_ranges import search
                found = search(content, args)
                state['source_pins'][selected] = row['sha256']
                from .problem_generation import enabled,navigation
                nav={'source_navigation':navigation(content,selected,state.get('context',{}).get('construction_contract',{}).get('source_mounts'),with_structure=True)} if enabled(state) and not found['matches'] else {}
                return {'status': 'OBSERVED', 'path': selected, 'sha256': row['sha256'], **basis,
                        **found, **nav, 'qualification': 'EXACT_LITERAL_SOURCE_MATCHES;NOT_BEHAVIORAL_EVIDENCE'}
            page = select(content, args)
            if previous is not None and previous != row['sha256']:
                state.setdefault('source_rebindings', []).append({'path': selected, 'before': previous, 'after': row['sha256']})
            state['source_pins'][selected] = row['sha256']
            from .problem_generation import enabled,navigation
            nav={'source_navigation':navigation(content,selected,state.get('context',{}).get('construction_contract',{}).get('source_mounts'),with_structure=True)} if enabled(state) else {}
            return {'status': 'OBSERVED', 'path': selected, 'sha256': row['sha256'],
                    **basis, **page, **nav, 'file_characters':len(content),
                    'next_read': {'path': selected, **basis_for_read(args), **page['next_read']} if page['next_read'] else None,
                    'readonly': row.get('readonly', False), 'qualification': 'EXACT_SOURCE_WINDOW;WHOLE_FILE_PIN;NOT_EXECUTION'}
        if name == 'artifact.propose':
            key = args['id']
            if not all(c.isalnum() or c in '-_.:' for c in key): raise ValueError('PROBLEM_ARTIFACT_ID')
            value = strict_json(args)
            # This is a known typed protocol, not a task-name heuristic.
            # A patch batch under an arbitrary label must never take the
            # report-only completion path and masquerade as applied code.
            self._source_protocol(value)
            bases = None
            if value['kind'] == 'SOURCE_CHANGES':
                from .problem_workspace import require_identity
                require_identity(state, key)
                changes = value['value'].get('changes', [])
                if type(changes) is not list or not 1 <= len(changes) <= 16:
                    raise ValueError('PROBLEM_SOURCE_CHANGE_COUNT')
                bases = {}
                for row in changes:
                    if (type(row) is not dict or set(row) != {'path', 'content'}
                            or type(row['content']) is not str or '\0' in row['content']):
                        raise ValueError('PROBLEM_SOURCE_CHANGE_FIELDS')
                    selected = path(row['path'])
                    if selected in bases: raise ValueError('PROBLEM_DUPLICATE_SOURCE_PATH')
                    bases[selected] = state.get('source_pins', {}).get(selected)
            proposed = {**state['artifacts'], key: value}
            if len(canonical(proposed).encode('utf-8')) > state['budget']['max_artifact_bytes']:
                raise ValueError('PROBLEM_ARTIFACT_BUDGET: decompose into smaller artifacts')
            old = state['artifacts'].get(key)
            if old is not None and old != value:
                state.setdefault('artifact_versions', []).append({'id': key, 'digest': digest(old), 'value': deepcopy(old)})
            state['artifacts'][key] = value
            if bases is not None: state.setdefault('candidate_source_bases', {})[key] = bases
            if bases is not None:
                from .problem_workspace import bind
                bind(state, key)
            return {'status': 'PROPOSED', 'artifact_id': key, 'digest': digest(value),
                    'qualification': 'CANDIDATE_BYTES_OBSERVED;CONTENTS_ARE_MODEL_PROPOSAL'}
        if name == 'source.snapshot':
            key=args['artifact_id']; pins={}
            for selected in args['paths']:
                selected=path(selected)
                if selected in pins:raise ValueError('PROBLEM_DUPLICATE_SOURCE_PATH')
                row=self.source.read(selected)
                if row.get('readonly') or state.get('source_pins',{}).get(selected)!=row['sha256']:
                    raise ValueError('PROBLEM_SOURCE_MUST_BE_READ_AND_PINNED')
                pins[selected]=row['sha256']
            artifact={'id':key,'kind':'SOURCE_CHANGES','value':{'changes':[]}}
            if key in state['artifacts'] and state['artifacts'][key]!=artifact:
                raise ValueError('PROBLEM_SNAPSHOT_MUST_NOT_REPLACE_A_CHANGED_CANDIDATE')
            previous=state.get('baseline_candidates',{}).get(key)
            if previous and previous.get('pins')!=pins:
                raise ValueError('PROBLEM_SNAPSHOT_NEW_BASIS_REQUIRES_NEW_ARTIFACT_ID')
            state['artifacts'][key]=artifact
            state.setdefault('baseline_candidates',{})[key]={'pins':pins,'artifact_digest':digest(artifact)}
            return {'status':'PROPOSED','artifact_id':key,'artifact_digest':digest(artifact),
                'source_pins':deepcopy(pins),'qualification':'OWNER_CAPTURED_UNCHANGED_CANDIDATE;NO_EFFECT_OR_ACCEPTANCE_PROOF'}
        if name == 'source.edit':
            selected = path(args['path']); key = args['artifact_id']
            artifact = deepcopy(state['artifacts'].get(key, {'id': key, 'kind': 'SOURCE_CHANGES', 'value': {'changes': []}}))
            if artifact['kind'] != 'SOURCE_CHANGES': raise ValueError('PROBLEM_SOURCE_ARTIFACT_KIND')
            changes = artifact['value']['changes']
            prior = next((c for c in changes if c['path'] == selected), None)
            if prior:
                expected_basis = state.get('candidate_source_bases', {}).get(key, {}).get(selected)
                if expected_basis != state.get('source_pins', {}).get(selected):
                    raise ValueError('PROBLEM_CANDIDATE_REBASE_REQUIRED: create a new candidate from the refreshed source')
                old = prior['content']
            else:
                if file_exists(self.source, selected):
                    row = self.source.read(selected)
                    if row.get('readonly') or state.get('source_pins', {}).get(selected) != row['sha256']:
                        raise ValueError('PROBLEM_SOURCE_MUST_BE_READ_AND_PINNED')
                    old = row['text']
                else:
                    old = ''
            anchor = args['old_text']
            if not anchor and old: raise ValueError('PROBLEM_EMPTY_ANCHOR_ON_EXISTING_TEXT')
            replacement = args['new_text']
            if anchor:
                from .source_anchor_encoding import resolve_anchor
                anchor, replacement, encoding_proof = resolve_anchor(old, anchor, replacement, allow_crlf=True)
            count = old.count(anchor) if anchor else 1
            if count != 1:
                raise ValueError('PROBLEM_ANCHOR_NOT_UNIQUE: matches=' + str(count) + '; read a larger qualified range')
            content = old.replace(anchor, replacement, 1) if anchor else replacement
            if prior: prior['content'] = content
            else: changes.append({'path': selected, 'content': content})
            return self.run(state, {'capability': 'artifact.propose', 'arguments': artifact})
        if name == 'artifact.read':
            return {'status': 'OBSERVED', 'artifact': deepcopy(state['artifacts'][args['id']])}
        if name == 'data.aggregate':
            values, op = args['values'], args['operation']
            if op != 'count' and not values: raise ValueError('PROBLEM_EMPTY_AGGREGATE')
            if any(abs(x) > 1e100 for x in values): raise ValueError('PROBLEM_AGGREGATE_MAGNITUDE')
            result = {'sum': lambda: sum(values), 'mean': lambda: statistics.mean(values),
                      'min': lambda: min(values), 'max': lambda: max(values), 'count': lambda: len(values)}[op]()
            if type(result) is float and not math.isfinite(result): raise ValueError('PROBLEM_NONFINITE_RESULT')
            return {'status': 'OBSERVED', 'value': result, 'input_digest': digest(values),
                    'qualification': 'ARITHMETIC_ONLY;INPUT_TRUTH_NOT_ATTESTED'}
        if name == 'data.select':
            return {'status': 'OBSERVED', 'value': pointer(args['value'], args['pointer'])}
        if name == 'text.transform':
            value = args['text']
            result = {'upper': str.upper, 'lower': str.lower, 'strip': str.strip,
                      'split_lines': str.splitlines, 'length': len}[args['operation']](value)
            return {'status': 'OBSERVED', 'value': result, 'input_digest': digest(value)}
        if name == 'capability.discover':
            identifier = args.get('id')
            found = [deepcopy(c) for c in state['catalog'] if not identifier or c['id'] == identifier]
            value = {'status': 'FOUND' if found else 'MISSING_CAPABILITY', 'requested_id': identifier or '',
                'discovery_basis': digest({'catalog_digest': state.get('catalog_digest'),
                    'goal_agenda': state.get('goal_agenda')}), 'authority_effect': 'NONE'}
            from . import problem_agenda
            gated = {'source.snapshot', 'source.edit', 'artifact.propose', 'source.worker', 'problem.finish', 'goal.revise'}
            if found and identifier in gated and problem_agenda.enabled(state) and problem_agenda.view(state)['planning_required']:
                value.update(current_admission='PLAN_REQUIRED', planning_required=True, next='goal.plan',
                    prerequisite={'capability': 'goal.plan', 'generation_interface': 'DATA.interfaces["goal.plan"]',
                        'qualification': 'MODEL_WORKING_SET_REFERENCE;MODEL_PLAN_REQUIRED;NO_EXECUTION_OR_PROOF'})
            else:
                value['next'] = 'REUSE_OR_PURE_COMPOSITION_OR_CONSTRUCTION_SUBPROBLEM'
            # Preconditions precede large registered schemas so bounded
            # recent observations retain the actionable prerequisite.
            value['capabilities'] = found
            return value
        if name == 'capability.compose':
            return self._compose(state, args)
        if name == 'evidence.check':
            subject = digest(state['artifacts']); rows, covered, scopes = [], [], {}
            if not args['checks']: raise ValueError('PROBLEM_EMPTY_CHECKS')
            for check in args['checks']:
                if set(check) - {'path', 'predicate', 'criterion_id'} or not {'path', 'predicate'} <= set(check):
                    raise ValueError('PROBLEM_CHECK_FIELDS')
                if not isinstance(check['path'], str) or not check['path'].startswith('/'):
                    raise ValueError('PROBLEM_CHECK_ARTIFACT_POINTER_REQUIRED')
                key = check['path'].split('/')[1].replace('~1', '/').replace('~0', '~')
                scopes[key] = digest(state['artifacts'][key]) if key in state['artifacts'] else None
                try:
                    value = pointer(state['artifacts'], check['path'])
                    passed = predicate(value, check['predicate'])
                    diagnostic = None
                except (ValueError, TypeError, KeyError, SyntaxError) as exc:
                    passed, diagnostic = False, {'reason': str(exc)[:500], 'requested_path': check['path'],
                        'available_artifact_ids': list(state['artifacts']),
                        'next': 'RECONCILE_ACTUAL_CANDIDATE_ID_AND_REQUIRED_OPERATOR_DESTINATION;DO_NOT_REPEAT_A_MISSING_REFERENCE'}
                rows.append({'path': check['path'], 'predicate': deepcopy(check['predicate']),
                             'status': 'PASS' if passed else 'FAIL', 'diagnostic': diagnostic})
                criterion = next((c for c in state['criteria'] if c['id'] == check.get('criterion_id')), None)
                # Coverage comes from exact predicate identity, not from the
                # model remembering to echo an optional criterion label.
                if passed:
                    for required in state['criteria']:
                        if json_equivalent(required.get('check'), {k: check[k] for k in ('path', 'predicate')}):
                            covered.append(required['id'])
            return {'status': 'PASS' if all(r['status'] == 'PASS' for r in rows) else 'FAIL',
                    'subject_digest': subject, 'artifact_digests': scopes, 'cases': rows, 'criterion_ids': covered,
                    'operator_conditions_not_covered_by_this_check': [deepcopy(c) for c in state['criteria'] if c['id'] not in covered],
                    'qualification': 'DECLARED_PREDICATES_ONLY;NO_MODEL_ASSERTIONS_PROMOTED'}
        if name == 'source.check':
            return self._source_check(state, args)
        if name == 'verification.discover':
            from .problem_verifiers import discover
            identifier=args.get('id')
            if identifier is not None and identifier not in behavior_provider_ids():
                raise ValueError('PROBLEM_VERIFIER_UNKNOWN_ID: '+identifier)
            shared=(state.get('source_workflow') or {}).get('artifact_id')
            candidates=[key for key,value in state.get('artifacts',{}).items()
                if value.get('kind')=='SOURCE_CHANGES']
            if shared in state.get('artifacts',{}) and shared not in candidates:
                raise ValueError('PROBLEM_VERIFIER_SOURCE_ARTIFACT_REQUIRED')
            if shared in candidates:selected=shared
            elif len(candidates)==1:selected=candidates[0]
            elif candidates:raise ValueError('PROBLEM_VERIFIER_CANDIDATE_AMBIGUOUS: select the shared source candidate before checker discovery')
            else:selected=None
            registered=discover(state,self.source,artifact_id=selected)
            if identifier is not None:registered=[row for row in registered if row['id']==identifier]
            if identifier is not None and args.get('full') is not True:
                registered=[{**{key:deepcopy(value) for key,value in row.items() if key!='configuration_schema'},
                    'configuration_schema_read':{'capability':'verification.discover',
                        'arguments':{'id':identifier,'full':True}}} for row in registered]
            return {'status':'OBSERVED','candidate_artifact_id':selected,
                'basis':'CURRENT_SOURCE_CANDIDATE' if selected else 'PINNED_ORIGINAL_BASELINE;NO_SOURCE_CANDIDATE_EXISTS',
                'providers':registered,
                'qualification':'EXACT_SELECTED_CHECKER_SUPPORT_METADATA;NOT_BEHAVIOR_PROOF'}
        if name == 'problem.finish':
            if args['artifact_id'] not in state['artifacts']: raise ValueError('PROBLEM_RESULT_ARTIFACT_MISSING')
            self._source_protocol(state['artifacts'][args['artifact_id']])
            if args['artifact_id'] not in state['artifacts']: raise ValueError('PROBLEM_RESULT_ARTIFACT_MISSING')
            statuses = criteria_status(state)
            return {'status': 'RESULT_READY', 'artifact_id': args['artifact_id'], 'summary': args['summary'],
                    'artifact_digest': digest(state['artifacts'][args['artifact_id']]),
                    'criteria': statuses, 'goal_verified': bool(statuses) and all(c['status'] == 'PASS' for c in statuses),
                    'qualification': 'RETAINED_RESULT;ACCEPTANCE_EVIDENCE_SEPARATE'}
        if name == 'problem.defer':
            return {'status': 'DEFERRED', **deepcopy(args)}
        if name in {'cognition.delegate', 'source.worker'}:
            raise ValueError('PROBLEM_COGNITIVE_OPERATION_REQUIRES_BOUND_PROVIDER_PORT')
        raise ValueError('PROBLEM_REGISTERED_OPERATION_MISSING')

    @staticmethod
    def _source_protocol(artifact):
        changes = artifact.get('value', {}).get('changes')
        source_batch = (type(changes) is list and bool(changes) and all(
            type(row) is dict and {'path', 'content'} <= set(row)
            and type(row['path']) is str and type(row['content']) is str for row in changes))
        if source_batch and artifact.get('kind') != 'SOURCE_CHANGES':
            raise ValueError('PROBLEM_SOURCE_RESULT_PROTOCOL_REQUIRED: value.changes[{path,content}] is a source proposal, '
                'not an applied report. Read/pin the inputs and use source.worker; its canonical candidate kind is SOURCE_CHANGES. '
                'Do not finish or rename a report to claim a source write.')

    def _compose(self, state, args):
        schema_check(args['input_schema'])
        if args['input_schema']['type'] != 'object': raise ValueError('PROBLEM_COMPOSITION_INPUT_OBJECT')
        if not args['steps']: raise ValueError('PROBLEM_COMPOSITION_EMPTY')
        seen = set()
        for step in args['steps']:
            if set(step) - {'id', 'capability', 'arguments', 'bindings'} or not {'id', 'capability', 'arguments'} <= set(step):
                raise ValueError('PROBLEM_COMPOSITION_STEP')
            text(step['id'], 'composition.step', 100)
            if step['id'] in seen or step['capability'] not in PURE:
                raise ValueError('PROBLEM_COMPOSITION_NONPURE_OR_DUPLICATE')
            if type(step['arguments']) is not dict or type(step.get('bindings', {})) is not dict:
                raise ValueError('PROBLEM_COMPOSITION_ARGUMENTS')
            for key, reference in step.get('bindings', {}).items():
                text(key, 'binding.name', 80); text(reference, 'binding.pointer', 1000)
                if not reference.startswith(('/input/', '/steps/')):
                    raise ValueError('PROBLEM_COMPOSITION_BINDING')
                if reference.startswith('/steps/') and reference.split('/')[2] not in seen:
                    raise ValueError('PROBLEM_COMPOSITION_FORWARD_OR_CYCLIC_REFERENCE')
            seen.add(step['id'])
        key = 'composed:' + digest(args)[:32]
        state.setdefault('compositions', {})[key] = deepcopy(args)
        entry = capability(key, 'Pure composition: ' + args['id'])
        entry['input_schema'] = deepcopy(args['input_schema'])
        entry['recipe_digest'] = digest(args)
        if not any(c['id'] == key for c in state['catalog']): state['catalog'].append(entry)
        state['catalog_digest'] = digest(state['catalog'])
        return {'status': 'AVAILABLE', 'capability': entry,
                'qualification': 'COMPOSITION_OF_EXISTING_PURE_OPERATIONS;NO_NEW_CODE_OR_AUTHORITY'}

    def _composition(self, state, name, arguments):
        recipe = state.get('compositions', {}).get(name)
        if recipe is None or name != 'composed:' + digest(recipe)[:32]:
            raise ValueError('PROBLEM_COMPOSITION_IDENTITY_CHANGED')
        validate(arguments, recipe['input_schema'])
        scope = {'input': deepcopy(arguments), 'steps': {}}
        for step in recipe['steps']:
            args = deepcopy(step['arguments'])
            for key, reference in step.get('bindings', {}).items(): args[key] = pointer(scope, reference)
            selected = next(c for c in catalog() if c['id'] == step['capability'])
            validate(args, selected['input_schema'])
            scope['steps'][step['id']] = self.run(state, {'capability': step['capability'], 'arguments': args})
        return {'status': 'OBSERVED', 'value': pointer(scope, recipe['output_pointer']),
                'recipe_digest': digest(recipe), 'step_results': scope['steps']}

    def _source_check(self, state, args):
        artifact = state['artifacts'][args['artifact_id']]
        if artifact['kind'] != 'SOURCE_CHANGES': raise ValueError('PROBLEM_SOURCE_ARTIFACT_KIND')
        changes = artifact['value'].get('changes')
        if type(changes) is not list or not 0 <= len(changes) <= 16:
            raise ValueError('PROBLEM_SOURCE_CHANGE_COUNT')
        paths, checked, baseline = set(), [], {}
        snapshot_pins=None
        if not changes:
            snapshot=state.get('baseline_candidates',{}).get(args['artifact_id'],{})
            snapshot_pins=snapshot.get('pins')
            if (type(snapshot_pins) is not dict or not snapshot_pins or
                    snapshot.get('artifact_digest')!=digest(artifact)):
                raise ValueError('PROBLEM_EMPTY_SOURCE_CANDIDATE_REQUIRES_OWNER_SNAPSHOT')
            for selected,pin in snapshot_pins.items():
                selected=path(selected);row=self.source.read(selected)
                if not pin or state.get('source_pins',{}).get(selected)!=pin or row['sha256']!=pin:
                    raise ValueError('PROBLEM_BASELINE_SNAPSHOT_STALE')
        for change in changes:
            if type(change) is not dict or set(change) != {'path', 'content'}:
                raise ValueError('PROBLEM_SOURCE_CHANGE_FIELDS')
            selected = path(change['path'])
            if selected in paths: raise ValueError('PROBLEM_DUPLICATE_SOURCE_PATH')
            paths.add(selected)
            if type(change['content']) is not str or len(change['content']) > 96000 or '\0' in change['content']:
                raise ValueError('PROBLEM_SOURCE_CONTENT')
            # An absent input is an explicit creation candidate, never a
            # repeated request for a nonexistent source file.
            if file_exists(self.source, selected):
                row = self.source.read(selected)
                if row.get('readonly'): raise ValueError('PROBLEM_SOURCE_READONLY')
                pin = state.get('source_pins', {}).get(selected)
                if pin is None or pin != row['sha256']: raise ValueError('PROBLEM_SOURCE_MUST_BE_READ_AND_PINNED')
                if state.get('candidate_source_bases', {}).get(args['artifact_id'], {}).get(selected) != pin:
                    raise ValueError('PROBLEM_CANDIDATE_SOURCE_BASIS_STALE')
                baseline[selected] = row['text']; before = row['sha256']
            else:
                baseline[selected] = None; before = None
            suffix = PurePosixPath(selected).suffix.lower()
            checker = 'TEXT_FORMAT_ONLY'
            if suffix == '.py': ast.parse(change['content'].encode('utf-8'), filename=selected); checker = 'PYTHON_AST_PARSE'
            elif suffix == '.json': json.loads(change['content']); checker = 'JSON_PARSE'
            elif suffix in {'.js', '.mjs', '.cjs'}:
                import os, shutil, subprocess
                node = shutil.which('node')
                if not node: raise ValueError('PROBLEM_JAVASCRIPT_CHECKER_UNAVAILABLE')
                checked_js = subprocess.run([node, '--check', *([] if suffix == '.cjs' else ['--input-type=module'])],
                    input=change['content'].encode('utf-8'), capture_output=True, timeout=15,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                if checked_js.returncode:
                    raise ValueError('PROBLEM_JAVASCRIPT_SYNTAX: ' + checked_js.stderr.decode('utf-8', errors='replace')[-800:])
                checker = 'NODE_SYNTAX_CHECK'
            checked.append({'path': selected, 'expected_sha256': before,
                            'content': change['content'], 'after_sha256': sha256(change['content'].encode()).hexdigest(),
                            'checker': checker, 'operation': 'CREATE' if before is None else 'REPLACE'})
        behavior = {'status': 'NOT_RUN', 'qualification': 'NO_BEHAVIORAL_PROVIDER_SELECTED'}
        if args.get('behavior_provider'):
            from .problem_verifiers import verify
            behavior = verify(state, self.source, checked, args['behavior_provider'], args.get('configuration') or {})
        status = 'FAIL' if behavior['status'] == 'FAIL' else 'NEEDS_CAPABILITY' if behavior['status'] == 'UNAVAILABLE' else 'PASS'
        if behavior.get('configuration_error'):status='REJECTED_PROPOSAL'
        return {'status': status,
                **({'reason':'CHECK_CONFIGURATION_TARGET_NOT_FOUND'} if behavior.get('configuration_error') else {}),
                'artifact_id': args['artifact_id'], 'artifact_digest': digest(artifact), 'changes': checked,
                **({'baseline_pins':deepcopy(snapshot_pins)} if snapshot_pins is not None else {}),
                'behavior': behavior, 'qualification': 'STATIC_AND_EXPLICIT_PROVIDER_SCOPE_ONLY;NOT_GENERAL_GOAL_PROOF'}
