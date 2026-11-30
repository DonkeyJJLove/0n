"""Derived goal obligations and owner-bound evidence over the existing agenda.

Models describe work and required observations. They cannot mark obligations
passed, replace frozen operator predicates or manufacture a checker receipt.
This module has no scheduler, provider, source writer or runtime authority.
"""
from copy import deepcopy
import re

from .store import canonical, digest
from .communication_contracts import validate

POLICY = 'GOAL_OBLIGATIONS_V1'
LEGACY = 'LEGACY_PROPOSAL_V1'
KINDS = ('IMPLEMENTATION', 'EVIDENCE', 'SOURCE', 'CAPABILITY')
LIMIT = 32
DECLARATIVE_UI = 'DECLARATIVE_UI_NATIVE_BROWSER_V1'


def plan_schema():
    text = lambda length: {'type':'string','minLength':1,'maxLength':length}
    return {'type':'object','properties':{'obligations':{'type':'array','minItems':1,'maxItems':LIMIT,
        'items':{'type':'object','properties':{
            'id':text(80),'description':text(1200),'kind':{'type':'string','enum':list(KINDS)},
            'depends_on':{'type':'array','maxItems':12,'items':text(80)},
            'artifact_id':text(100),
            'paths':{'type':'array','minItems':1,'maxItems':8,'items':text(1000)},
            'target':text(1000),
            'criterion_ids':{'type':'array','maxItems':32,'items':text(100)},
            'check':{'type':'object','properties':{'path':text(1000),
                'predicate':{'type':'object','additionalProperties':True}},
                'required':['path','predicate'],'additionalProperties':False}},
            'required':['id','description','kind'],'additionalProperties':False}}},
        'required':['obligations'],'additionalProperties':False}


def _row_schema(kind):
    flat=plan_schema()['properties']['obligations']['items']
    fields={'id','description','kind','depends_on'}|{
        'IMPLEMENTATION':{'artifact_id','paths'},
        'EVIDENCE':{'artifact_id','check','criterion_ids'},
        'SOURCE':{'target'},'CAPABILITY':{'target'}}[kind]
    properties={key:deepcopy(value) for key,value in flat['properties'].items() if key in fields}
    properties['kind']={'type':'string','enum':[kind]}
    return {'type':'object','properties':properties,
        'required':['id','description','kind','artifact_id' if kind in {'IMPLEMENTATION','EVIDENCE'} else 'target'],
        'additionalProperties':False}


def _operator_source_paths(state):
    context=state.get('context',{}).get('operator_context',{})
    supplied=context.get('paths',[]) if type(context) is dict else []
    return supplied if type(supplied) is list else []


def _known_source_paths(state):
    paths={row['path'] for row in state.get('context',{}).get('source_index',[]) if type(row) is dict and type(row.get('path')) is str}
    paths.update(path for path in _operator_source_paths(state) if type(path) is str)
    paths.update(state.get('source_pins',{}))
    for baseline in state.get('baseline_candidates',{}).values():paths.update(baseline.get('pins',{}))
    for artifact in state.get('artifacts',{}).values():
        if artifact.get('kind')=='SOURCE_CHANGES':
            paths.update(row['path'] for row in artifact.get('value',{}).get('changes',[]) if type(row) is dict and type(row.get('path')) is str)
    return {path for path in paths if _valid_source_path(path)}


def _valid_source_path(path):
    if type(path) is not str:return False
    try:_paths([path])
    except ValueError:return False
    return True


def known_source_paths(state):
    """Known input/output paths, with explicit operator targets first for grammar."""
    known=_known_source_paths(state)
    explicit=list(dict.fromkeys(path for path in _operator_source_paths(state) if type(path) is str and path in known))
    return explicit+sorted(known-set(explicit))


def _grammar_rows(source_paths, *, allow_future_source_paths=False):
    if type(allow_future_source_paths) is not bool:
        raise ValueError('PROBLEM_GRAMMAR_FUTURE_SOURCE_PATH_POLICY')
    data=_row_schema('IMPLEMENTATION');data['properties'].pop('paths')
    data['description']='DATA/REPORT implementation artifact; omit paths entirely.'
    source=_row_schema('IMPLEMENTATION');source['required'].append('paths')
    source['description']='SOURCE_CHANGES implementation; paths are required relative filesystem destinations, never artifact JSON pointers.'
    source['properties']['paths']['items']['pattern']=r'^[^/\\:][^\\:]*$'
    rows=[data,source,*[_row_schema(kind) for kind in KINDS if kind!='IMPLEMENTATION']]
    if allow_future_source_paths:
        # An opted-in model plan reviewer can correct a mistaken DATA/file
        # interpretation before the destination exists. Inventory describes
        # known input; it grants neither output scope nor write authority.
        rows[3]['properties']['target']['pattern']=r'^[^/\\:][^\\:]*$'
    if source_paths is not None:
        if type(source_paths) is not list:raise ValueError('PROBLEM_GRAMMAR_SOURCE_PATH_LIST_REQUIRED')
        choices=list(dict.fromkeys(path for path in source_paths if _valid_source_path(path)))
        # Input inventory does not whitelist future output destinations.
        # IMPLEMENTATION.paths is an explicit source construction proposal;
        # the source owner validates absence/pins and publication separately.
        if choices and not allow_future_source_paths:rows[3]['properties']['target']['enum']=choices[:64]
    return {'oneOf':rows}


def plan_grammar_schema(source_paths=None):
    """Typed LOCAL grammar; the public port keeps its supported flat schema."""
    schema=plan_schema()
    schema['properties']['obligations']['items']=_grammar_rows(source_paths)
    return schema


def evidence_schema():
    return {'type':'object','properties':{
        'obligation_ids':{'type':'array','minItems':1,'maxItems':32,
            'items':{'type':'string','minLength':1,'maxLength':80}},
        'observation_id':{'type':'string','minLength':1,'maxLength':160}},
        'required':['obligation_ids','observation_id'],'additionalProperties':False}


def revise_schema():
    schema=plan_schema()
    # The deployed grammar compiler rejects this string bound at 2000.
    # 1500 is qualified against that exact backend, ample for a correction.
    schema['properties']['reason']={'type':'string','minLength':1,'maxLength':1500}
    schema['properties']['additions']=deepcopy(plan_schema()['properties']['obligations'])
    schema['properties']['supersedes']={'type':'array','minItems':1,'maxItems':LIMIT,'items':{
        'type':'object','properties':{
            'id':{'type':'string','minLength':1,'maxLength':80},
            'replaced_by':{'type':'array','minItems':1,'maxItems':8,'items':{
                'type':'string','minLength':1,'maxLength':80}}},
        'required':['id','replaced_by'],'additionalProperties':False}}
    schema['required'].append('reason')
    return schema


def revise_grammar_schema(source_paths=None, *, allow_future_source_paths=False):
    """Model revisions may opt into future paths without changing owner gates.

    IMPLEMENTATION.paths always names proposed source destinations rather
    than an inventory whitelist. The reviewer opt-in also leaves SOURCE
    support targets open for an explicit correction of the derived plan.
    Actual paths, frozen identities, reads, worker bindings and publication
    are still checked by their existing owners.
    """
    schema=revise_schema()
    # General next-action generation keeps the original revision subset.
    # Atomic supersession/addition uses the call-bound PLAN_REPAIR protocol;
    # its full registered owner port remains discoverable and validated.
    schema['properties'].pop('additions');schema['properties'].pop('supersedes')
    schema['properties']['obligations']['items']=_grammar_rows(source_paths,
        allow_future_source_paths=allow_future_source_paths)
    return schema


def enabled(state):
    return state.get('acceptance_policy', LEGACY) == POLICY


def _binding(state):
    from .problem_kernel import observation_lineage
    return {'goal_digest':digest(state['goal']), 'operator_criteria_digest':digest(state.get('criteria',[])),
        **(observation_lineage(state) or {})}


def _agenda(state):
    agenda=state.get('goal_agenda')
    if agenda is not None and any(agenda[k] != v for k,v in _binding(state).items()):
        raise ValueError('PROBLEM_GOAL_AGENDA_BINDING_CHANGED')
    return agenda


def _identifier(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}',value) is not None


def _pointer_subject(path):
    if type(path) is not str or not path.startswith('/') or len(path)<2:return None
    return path.split('/')[1].replace('~1','/').replace('~0','~')


def _verification_contract(state, row):
    identifiers=row.get('criterion_ids',[])
    defaulted=not row.get('check') and not identifiers
    if defaulted:
        identifiers=[criterion['id'] for criterion in state.get('criteria',[])
            if _pointer_subject(criterion.get('check',{}).get('path'))==row.get('artifact_id')]
    mode=('DECLARED_PREDICATE_AND_OPERATOR_CRITERIA' if row.get('check') and identifiers else
          'DECLARED_ARTIFACT_PREDICATE' if row.get('check') else
          'FROZEN_OPERATOR_CRITERIA_DEFAULT' if identifiers and defaulted else
          'DECLARED_OPERATOR_CRITERIA' if identifiers else 'ACTUAL_BEHAVIORAL_CHECKER_REQUIRED')
    return {'verification_mode':mode,'effective_criterion_ids':list(identifiers),
        'criterion_defaults_applied':bool(identifiers and defaulted),
        'verification_default_contract':'NO_CHECK_OR_IDS_USES_ALL_FROZEN_OPERATOR_CRITERIA_FOR_EXACT_ARTIFACT_SUBJECT;OTHERWISE_REAL_BEHAVIOR_REQUIRED'}


def _paths(values):
    from .problem_tools import path
    for value in values:
        # This check precedes any source access; targets are metadata only.
        if value.replace('\\','/').casefold()=='tests/fixtures/automatic_context_r16_7_5.html':
            raise ValueError('PROBLEM_EXCLUDED_HISTORICAL_FIXTURE')
        path(value)


def _validated_rows(state, arguments, port='goal.plan'):
    validate(arguments,plan_schema(),port)
    rows=deepcopy(arguments['obligations'])
    if not rows:raise ValueError('PROBLEM_OBLIGATION_ROWS_REQUIRED')
    if len({row['id'] for row in rows})!=len(rows):raise ValueError('PROBLEM_OBLIGATION_DUPLICATE_ID')
    criteria={row['id'] for row in state.get('criteria',[])}
    for index,row in enumerate(rows):
        validate(row,_row_schema(row['kind']),port+'.obligations/'+str(index))
        if not _identifier(row['id']) or any(not _identifier(v) for v in row.get('depends_on',[])):
            raise ValueError('PROBLEM_OBLIGATION_ID')
        if not row['description'].strip() or '\0' in row['description']:
            raise ValueError('PROBLEM_OBLIGATION_DESCRIPTION')
        for key in ('depends_on','paths','criterion_ids'):
            if key in row and len(row[key])!=len(set(row[key])):raise ValueError('PROBLEM_OBLIGATION_DUPLICATE_REFERENCE')
        _paths(row.get('paths',[]))
        if 'paths' in row and not row['paths']:raise ValueError('PROBLEM_SOURCE_PATHS_EMPTY')
        if 'paths' in row:
            artifact=state.get('artifacts',{}).get(row.get('artifact_id'))
            if artifact is not None and artifact.get('kind')!='SOURCE_CHANGES':
                raise ValueError('PROBLEM_DATA_OBLIGATION_HAS_SOURCE_PATHS: omit paths for data/report artifacts; retain data properties in EVIDENCE.check JSON pointers')
        if row['kind']=='SOURCE' and row.get('target'):_paths([row['target']])
        if not set(row.get('criterion_ids',[]))<=criteria:raise ValueError('PROBLEM_OBLIGATION_UNKNOWN_OPERATOR_CRITERION')
        if row.get('check') is not None:
            if row['kind']!='EVIDENCE':raise ValueError('PROBLEM_CHECK_REQUIRES_EVIDENCE_OBLIGATION')
            if not row['check']['path'].startswith('/') or '\0' in row['check']['path']:
                raise ValueError('PROBLEM_OBLIGATION_CHECK_PATH')
            if _pointer_subject(row['check']['path'])!=row['artifact_id']:
                raise ValueError('PROBLEM_OBLIGATION_CHECK_ARTIFACT_MISMATCH: check pointer subject must equal artifact_id')
            rule=row['check']['predicate'];op=rule.get('op')
            if set(rule)-{'op','value'} or op not in {'equals','contains','gte','lte','length_equals','syntax','schema'}:
                raise ValueError('PROBLEM_PREDICATE_FIELDS_OR_OPERATOR')
            if op in {'gte','lte'} and type(rule.get('value')) not in {int,float}:
                raise ValueError('PROBLEM_NUMERIC_PREDICATE')
            if op=='contains' and type(rule.get('value')) is not str:
                raise ValueError('PROBLEM_CONTAINS_PREDICATE')
            if op=='length_equals' and (type(rule.get('value')) is not int or rule['value']<0):
                raise ValueError('PROBLEM_LENGTH_PREDICATE')
            if op=='syntax' and rule.get('value') not in {'python','json'}:
                raise ValueError('PROBLEM_SYNTAX_PROVIDER_UNBOUND')
            if op=='schema':
                from .communication_contracts import schema_check
                schema_check(rule.get('value'))
    return rows


def _check_dependencies(combined):
    if len(combined)>LIMIT:raise ValueError('PROBLEM_OBLIGATION_BUDGET')
    def visit(key, stack):
        if key not in combined:raise ValueError('PROBLEM_OBLIGATION_DEPENDENCY_MISSING: '+key)
        if key in stack:raise ValueError('PROBLEM_OBLIGATION_DEPENDENCY_CYCLE')
        for dep in combined[key].get('depends_on',[]):visit(dep,stack|{key})
    for key in combined:visit(key,set())


def _check_evidence_targets(state, rows):
    known=set(state.get('artifacts',{}))|{row['artifact_id'] for row in rows if row['kind']=='IMPLEMENTATION' and row.get('artifact_id')}
    invalid=next((row for row in rows if row['kind']=='EVIDENCE' and row.get('artifact_id') not in known),None)
    if invalid:
        raise ValueError('PROBLEM_EVIDENCE_ARTIFACT_NOT_PLANNED: row='+invalid['id']+
            '; artifact_id='+str(invalid.get('artifact_id'))+'; producer artifact_ids='+str(sorted(known))+
            '; use a combined IMPLEMENTATION artifact_id or a current artifact, not this evidence row handle')
    from .problem_generation import enabled as generation_enabled
    if generation_enabled(state):
        # Symbolic reachability, not readiness or proof. Any independent
        # producer may create a shared artifact before a later repair uses
        # its observation. Explicit frozen criteria can address input data;
        # do not assume those require a future candidate to exist.
        available=set(state.get('artifacts',{}));reachable=set()
        while True:
            added=False
            for row in rows:
                if row['id'] in reachable or not set(row.get('depends_on',[]))<=reachable:continue
                needs_artifact=row['kind']=='EVIDENCE' and not row.get('criterion_ids')
                if needs_artifact and row['artifact_id'] not in available:continue
                reachable.add(row['id']);added=True
                if row['kind']=='IMPLEMENTATION':available.add(row['artifact_id'])
            if not added:break
        impossible=[row['id'] for row in rows if row['kind']=='EVIDENCE'
            and not row.get('criterion_ids') and row['artifact_id'] not in available]
        if impossible:
            raise ValueError('PROBLEM_EVIDENCE_REQUIRES_UNBUILT_CANDIDATE: '+','.join(impossible)+
                '; no construction path precedes this evidence; source owner captures baseline pins/absence before workers')
    source_artifacts={row['artifact_id'] for row in rows if row['kind']=='IMPLEMENTATION' and 'paths' in row}
    source_implementations=source_artifacts|{row['artifact_id'] for row in rows if row['kind']=='IMPLEMENTATION' and
        state.get('artifacts',{}).get(row['artifact_id'],{}).get('kind')=='SOURCE_CHANGES'}
    bound=(state.get('source_workflow') or {}).get('artifact_id')
    if bound:source_implementations.add(bound)
    if len(source_implementations)>1:
        raise ValueError('PROBLEM_SINGLE_SOURCE_WORKSPACE: put all source files into one shared SOURCE_CHANGES artifact_id; use goal.revise with complete replacement implementation/evidence records to unify a mistaken plan')
    source_artifacts.update(key for key,value in state.get('artifacts',{}).items() if value.get('kind')=='SOURCE_CHANGES')
    for row in rows:
        if row['kind']!='EVIDENCE' or not row.get('check') or row['artifact_id'] not in source_artifacts:continue
        prefix='/'+row['artifact_id'].replace('~','~0').replace('/','~1')+'/value/changes'
        path=row['check']['path']
        if path!=prefix and not path.startswith(prefix+'/'):
            raise ValueError('PROBLEM_SOURCE_EVIDENCE_CHECK_SHAPE: SOURCE_CHANGES checks must select '+prefix+
                ' or its descendants; omit check and use an actual behavioral checker for runtime behavior')


def _adopt(state, prior, values, history=None, superseded=None):
    previous={row['id']:row for row in (prior or {}).get('obligations',[])}
    versions=deepcopy((prior or {}).get('obligation_revisions',{}))
    floors=deepcopy((prior or {}).get('evidence_floors',{}))
    invalidated={row['id'] for row in values if row!=previous.get(row['id'])}
    while True:
        descendants={row['id'] for row in values if set(row.get('depends_on',[]))&invalidated}
        if descendants<=invalidated:break
        invalidated.update(descendants)
    for row in values:
        key=row['id']
        if key in invalidated:
            versions[key]=versions.get(key,1 if key in previous else 0)+1
            floors[key]=len(state.get('observations',[]))
        else:versions.setdefault(key,1);floors.setdefault(key,0)
    revision=(prior or {}).get('revision',0)+1
    proposal={'policy':POLICY,**_binding(state),'revision':revision,'obligations':values,
        'obligation_revisions':versions,'evidence_floors':floors,
        'revision_history':deepcopy(history if history is not None else (prior or {}).get('revision_history',[])),
        'behavior_bindings':deepcopy((prior or {}).get('behavior_bindings',[]))}
    retained=superseded if superseded is not None else (prior or {}).get('superseded_obligations')
    if retained:proposal['superseded_obligations']=deepcopy(retained)
    if history is not None:proposal['revision_history'][-1]['invalidated_obligation_ids']=sorted(invalidated)
    proposal['plan_digest']=digest({k:v for k,v in proposal.items() if k!='behavior_bindings'})
    state['goal_agenda']=proposal
    return proposal


def _obligation_digest(agenda, row):
    return digest({'obligation':row,'revision':agenda.get('obligation_revisions',{}).get(row['id'],1)})


def plan(state, arguments):
    """Append or enrich a model plan; changed hypotheses require goal.revise."""
    prior=_agenda(state)
    rows=_validated_rows(state,arguments)
    if any(row['id'] in (prior or {}).get('superseded_obligations',{}) for row in rows):
        raise ValueError('PROBLEM_OBLIGATION_SUPERSEDED_ID')
    combined={r['id']:deepcopy(r) for r in (prior or {}).get('obligations',[])}
    for row in rows:
        previous=combined.get(row['id'])
        if previous is not None:
            for key,value in previous.items():
                if key=='depends_on':
                    if not set(value)<=set(row.get(key,value)):raise ValueError('PROBLEM_OBLIGATION_CANNOT_REMOVE_DEPENDENCY')
                elif key in row and row[key]!=value:raise ValueError('PROBLEM_OBLIGATION_BOUND_MEANING_CHANGED: '+row['id']+'.'+key)
            row={**previous,**row}
        combined[row['id']]=row
    _check_dependencies(combined)
    values=list(combined.values())
    _check_evidence_targets(state,values)
    if prior is not None and values==prior['obligations']:
        return {'status':'PLAN_UNCHANGED','plan_digest':prior['plan_digest'],
            'revision':prior['revision'],'qualification':'SAME_DERIVED_PLAN;NO_NEW_PROOF_OR_AUTHORITY'}
    proposal=_adopt(state,prior,values)
    return {'status':'PLAN_RETAINED','plan_digest':proposal['plan_digest'],'revision':proposal['revision'],
        'obligation_ids':list(combined),'qualification':'MODEL_DERIVED_WORK_AND_EVIDENCE_NEEDS;NOT_GOAL_PROOF_OR_AUTHORITY'}


def _reclassified_model_result(state, old, original, combined, retired, targets):
    """A rejected, unmaterialized DATA hypothesis can become source EVIDENCE.

    Whole-output reclassification is explicit in this amendment. It must not
    drop an operator-bound identity, materialized result, file construction
    or any frozen predicate. A new plan review and actual observations are
    still required after adoption. No language heuristic selects a meaning.
    """
    from .problem_generation import enabled
    if not enabled(state):return False
    key=old.get('artifact_id')
    from .problem_workspace import outputs
    if (not key or key in state.get('artifacts',{}) or key in {r['id'] for r in outputs(state)}
            or key==state.get('context',{}).get('operator_context',{}).get('artifact_id')):
        return False
    former=[row for row in original.values() if row.get('artifact_id')==key]
    if any(row.get('paths') for row in former):return False
    source_ids={row['artifact_id'] for name,row in combined.items() if name not in retired
        and row['kind']=='IMPLEMENTATION' and row.get('paths')}
    replacements=[combined[name] for name in targets]
    if not all(row['kind']=='EVIDENCE' and row.get('artifact_id') in source_ids for row in replacements):
        return False
    # Every former row leaves this model-only product in the same revision.
    # A partial merge must not orphan the remaining product or its proof.
    return all(row['id'] in retired or
        (combined[row['id']]['kind']=='EVIDENCE' and combined[row['id']].get('artifact_id') in source_ids)
        for row in former)


def _same_result_with_input_dependencies(state,old,combined,targets,replacements):
    """A product's replacement may also name its actual input prerequisites.

    SOURCE/CAPABILITY inputs do not replace a product or a predicate. At
    least one explicit replacement must keep the same result and row kind;
    every additional input must be a dependency in the future graph. Frozen
    criteria, plan review, history and observation floors remain separate.
    """
    from .problem_generation import enabled
    if not enabled(state) or old['kind'] not in {'IMPLEMENTATION','EVIDENCE'}:return False
    product=old.get('artifact_id')
    kept=[key for key in targets if combined[key].get('artifact_id')==product]
    inputs=[key for key in targets if key not in kept]
    if (not kept or not inputs or not any(combined[key]['kind']==old['kind'] for key in kept)
            or any(combined[key]['kind'] not in {'SOURCE','CAPABILITY'}
                or combined[key].get('artifact_id') for key in inputs)):
        return False
    reached=set();pending=list(kept)
    while pending:
        key=pending.pop()
        if key in reached:continue
        reached.add(key)
        for dependency in combined.get(key,{}).get('depends_on',[]):
            pending.extend(replacements.get(dependency,[dependency]))
    return set(inputs)<=reached


def revise(state, arguments):
    """Correct model-derived hypotheses without replacing the operator's goal.

    A mistaken model kind can be corrected. Explicit supersession can retire
    a duplicate model-derived row into named, retained replacement duties.
    Each changed record is replaced in
    full, with its old meaning retained in history. An owner generation and
    observation boundary prevent A-to-B-to-A from reviving earlier proof.
    """
    prior=_agenda(state)
    validate(arguments,revise_schema(),'goal.revise')
    if not arguments['reason'].strip() or '\0' in arguments['reason']:
        raise ValueError('PROBLEM_GOAL_REVISION_REASON')
    rows=_validated_rows(state,{'obligations':arguments['obligations']},'goal.revise')
    if prior is None:raise ValueError('PROBLEM_GOAL_PLAN_REQUIRED')
    combined={row['id']:deepcopy(row) for row in prior['obligations']}
    for row in rows:
        if row['id'] not in combined:raise ValueError('PROBLEM_GOAL_REVISION_UNKNOWN_ID_USE_PLAN: '+row['id'])
    additions=_validated_rows(state,{'obligations':arguments['additions']},'goal.revise.additions') if arguments.get('additions') else []
    inactive=deepcopy(prior.get('superseded_obligations',{}))
    if any(row['id'] in combined or row['id'] in inactive for row in additions):
        raise ValueError('PROBLEM_GOAL_REVISION_ADDITION_ID')
    supersedes=arguments.get('supersedes',[])
    retired=[item['id'] for item in supersedes]
    if len(retired)!=len(set(retired)) or set(retired)&{row['id'] for row in rows}:
        raise ValueError('PROBLEM_GOAL_SUPERSESSION_SUBJECTS')
    if supersedes:
        assessment=state.get('model_plan_reviews',{}).get(prior['plan_digest'],{})
        if (state.get('planning_review_policy')!='MODEL_PLAN_REVIEW_V1'
                or assessment.get('verdict') not in {'REVISE','NEEDS_INPUT'}
                or state.get('source_effect','NONE')!='NONE'):
            raise ValueError('PROBLEM_GOAL_SUPERSESSION_NEGATIVE_PLAN_REVIEW_REQUIRED')
    original=deepcopy(combined)
    changed=[row for row in rows if row!=combined[row['id']]]
    if not changed and not additions and not supersedes:return {'status':'PLAN_UNCHANGED','plan_digest':prior['plan_digest'],
        'revision':prior['revision'],'qualification':'SAME_DERIVED_PLAN;NO_NEW_PROOF_OR_AUTHORITY'}
    previous=[deepcopy(combined[row['id']]) for row in changed]
    for row in changed:combined[row['id']]=row
    for row in additions:combined[row['id']]=row
    explicit={row['id'] for row in rows+additions}
    replacements={item['id']:item['replaced_by'] for item in supersedes}
    for item in supersedes:
        key=item['id'];targets=item['replaced_by']
        if (key not in original or not targets or len(targets)!=len(set(targets))
                or set(targets)&set(retired) or not set(targets)<=explicit
                or any(target not in combined for target in targets)):
            raise ValueError('PROBLEM_GOAL_SUPERSESSION_REPLACEMENT_SCOPE')
        old=original[key]
        if (old.get('artifact_id') and any(combined[target].get('artifact_id')!=old['artifact_id'] for target in targets)
                and not _reclassified_model_result(state,old,original,combined,retired,targets)
                and not _same_result_with_input_dependencies(state,old,combined,targets,replacements)):
            raise ValueError('PROBLEM_GOAL_SUPERSESSION_RESULT_SCOPE: row='+key+'; artifact_id='+old['artifact_id']+
                '; replacements='+str([(target,combined[target]['kind'],combined[target].get('artifact_id')) for target in targets])+
                '; unrelated result containers cannot replace this duty; keep its product or explicitly reclassify a whole rejected model-only DATA product into source EVIDENCE')
        if old['kind']=='EVIDENCE' and not set(_verification_contract(state,old)['effective_criterion_ids'])<=set(
                criterion for target in targets if combined[target]['kind']=='EVIDENCE'
                for criterion in _verification_contract(state,combined[target])['effective_criterion_ids']):
            raise ValueError('PROBLEM_GOAL_SUPERSESSION_FROZEN_CRITERIA')
        inactive[key]={'revision':prior['revision']+1,'replaced_by':list(targets),
            'history_index':len(prior.get('revision_history',[]))}
    for key in retired:combined.pop(key)
    rewired=[]
    for row in combined.values():
        if not set(row.get('depends_on',[]))&set(retired):continue
        before=deepcopy(row)
        row['depends_on']=list(dict.fromkeys(target for dep in row['depends_on']
            for target in replacements.get(dep,[dep])))
        rewired.append({'prior':before,'replacement':deepcopy(row)})
    for item in rewired:
        key=item['prior']['id']
        if key not in {row['id'] for row in previous}:previous.append(original[key])
        if key not in {row['id'] for row in changed}:changed.append(combined[key])
    _check_dependencies(combined)
    _check_evidence_targets(state,list(combined.values()))
    history=deepcopy(prior.get('revision_history',[]))
    history.append({'revision':prior['revision']+1,'reason':arguments['reason'],
        'prior_plan_digest':prior['plan_digest'],'prior_rows':previous,
        'replacement_rows':deepcopy(changed),'observation_floor':len(state.get('observations',[]))})
    if additions:history[-1]['added_rows']=deepcopy(additions)
    if supersedes:
        history[-1].update(superseded_rows=[original[key] for key in retired],
            supersedes=deepcopy(supersedes),rewired_rows=rewired)
    proposal=_adopt(state,prior,list(combined.values()),history,inactive)
    return {'status':'PLAN_REVISED','plan_digest':proposal['plan_digest'],'revision':proposal['revision'],
        'changed_obligation_ids':[row['id'] for row in changed],
        **({'added_obligation_ids':[row['id'] for row in additions]} if additions else {}),
        **({'superseded_obligation_ids':retired} if retired else {}),
        'qualification':'MODEL_HYPOTHESIS_CORRECTED;ORIGINAL_GOAL_AND_OPERATOR_CRITERIA_UNCHANGED;OLD_EVIDENCE_INVALIDATED'}


def _trusted(row, state):
    from .problem_kernel import observation_current
    return (row.get('epistemic_class') in {'OBS','ANCH'}
        and row.get('observer','').startswith('deterministic:') and observation_current(state,row))


def _scope(state, value):
    scopes=value.get('artifact_digests') or ({value['artifact_id']:value['artifact_digest']}
        if value.get('artifact_id') and value.get('artifact_digest') else {})
    return bool(scopes) and all(key in state.get('artifacts',{}) and digest(state['artifacts'][key])==pin
        for key,pin in scopes.items())


def _unchanged_source_available(state, selected):
    """Unchanged postimage bytes require an actual owner read of this pin.

    A draft-tagged read is usable only if its whole-content hash equals the
    unchanged original. Changes to another file need not discard that read.
    This establishes candidate availability, never behavior or goal evidence.
    """
    pin=state.get('source_pins',{}).get(selected)
    if not pin:return False
    for row in reversed(state.get('observations',[])):
        operation=row.get('operation',{});value=row.get('result',{})
        if (not _trusted(row,state) or operation.get('capability')!='source.read'
                or operation.get('arguments',{}).get('path')!=selected
                or value.get('status')!='OBSERVED' or value.get('path')!=selected
                or value.get('sha256')!=pin or type(value.get('content')) is not str):continue
        if value.get('artifact_id') and value.get('draft_sha256')!=pin:continue
        return True
    return False


def behavior_binding(state, obligation_ids, artifact_id):
    """Capture the checker assignment before execution, outside model args."""
    agenda=_agenda(state)
    if agenda is None:raise ValueError('PROBLEM_GOAL_PLAN_REQUIRED')
    requirements={row['id']:row for row in agenda['obligations']}
    if (type(obligation_ids) is not list or not obligation_ids or len(obligation_ids)>LIMIT
            or len(set(obligation_ids))!=len(obligation_ids)
            or any(key not in requirements or requirements[key]['kind']!='EVIDENCE' for key in obligation_ids)):
        raise ValueError('PROBLEM_BEHAVIOR_REQUIRES_EVIDENCE_OBLIGATION')
    artifact=state.get('artifacts',{}).get(artifact_id)
    if artifact is None:raise ValueError('PROBLEM_BEHAVIOR_CANDIDATE_MISSING')
    if any(requirements[key].get('artifact_id',artifact_id)!=artifact_id for key in obligation_ids):
        raise ValueError('PROBLEM_BEHAVIOR_WRONG_OBLIGATION_ARTIFACT')
    return {'policy':POLICY,**_binding(state),'artifact_id':artifact_id,
        'candidate_digest':digest(artifact),
        'obligation_digests':{key:_obligation_digest(agenda,requirements[key]) for key in obligation_ids},
        'qualification':'OWNER_CAPTURED_BEFORE_CHECKER_EXECUTION;NO_EFFECT_OR_PASS'}


def record_behavior(state, obligation_ids, observation_id, candidate_digest=None):
    """Bind an existing deterministic behavioral observation to requirements.

    The caller supplies references, never a verdict. Static syntax PASS,
    cognitive approval, regression-only summaries and stale candidates cannot
    be substituted for an actual selected behavioral checker observation.
    """
    validate({'obligation_ids':obligation_ids,'observation_id':observation_id},evidence_schema(),'goal.evidence')
    if len(set(obligation_ids))!=len(obligation_ids):raise ValueError('PROBLEM_OBLIGATION_DUPLICATE_REFERENCE')
    agenda=_agenda(state)
    if agenda is None:raise ValueError('PROBLEM_GOAL_PLAN_REQUIRED')
    rows={r['id']:r for r in agenda['obligations']}
    if any(key not in rows or rows[key]['kind']!='EVIDENCE' for key in obligation_ids):
        raise ValueError('PROBLEM_BEHAVIOR_REQUIRES_EVIDENCE_OBLIGATION')
    row=next((r for r in state.get('observations',[]) if r['id']==observation_id),None)
    if row is None or not _trusted(row,state) or row['operation']['capability']!='source.check':
        raise ValueError('PROBLEM_BEHAVIOR_OWNER_OBSERVATION_REQUIRED')
    value=row['result'];provider=row['operation']['arguments'].get('behavior_provider')
    declared=row['operation']['arguments'].get('obligation_ids',[])
    before=row['operation'].get('goal_evidence_binding')
    if (not set(obligation_ids)<=set(declared) or type(before) is not dict
            or any(before.get(k)!=v for k,v in _binding(state).items())
            or any(before.get('obligation_digests',{}).get(key)!=_obligation_digest(agenda,rows[key]) for key in obligation_ids)):
        raise ValueError('PROBLEM_BEHAVIOR_ASSIGNMENT_NOT_BOUND_BEFORE_EXECUTION')
    from .problem_verifiers import providers
    if not provider or provider not in providers() or value.get('behavior',{}).get('status') not in {'PASS','FAIL'}:
        raise ValueError('PROBLEM_BEHAVIOR_RESULT_NOT_OBSERVED')
    if not _scope(state,value) or (candidate_digest is not None and candidate_digest!=value.get('artifact_digest')):
        raise ValueError('PROBLEM_BEHAVIOR_CANDIDATE_CHANGED')
    key=value['artifact_id']
    if before.get('artifact_id')!=key or before.get('candidate_digest')!=value['artifact_digest']:
        raise ValueError('PROBLEM_BEHAVIOR_EXECUTION_BINDING_CHANGED')
    if any(rows[item].get('artifact_id',key)!=key for item in obligation_ids):
        raise ValueError('PROBLEM_BEHAVIOR_WRONG_OBLIGATION_ARTIFACT')
    case_bindings={}
    if provider==DECLARATIVE_UI:
        configuration=row['operation']['arguments'].get('configuration') or {}
        observed=value['behavior']
        if observed.get('specification')!=configuration or observed.get('scenario_digest')!=digest(configuration):
            raise ValueError('PROBLEM_BEHAVIOR_SCENARIO_IDENTITY_CHANGED')
        proposed_cases=configuration.get('cases',[]);actual_cases=observed.get('cases',[])
        for item in obligation_ids:
            proposed=[case for case in proposed_cases if case.get('id')==item]
            actual=[case for case in actual_cases if case.get('case')==item]
            if len(proposed)!=1 or len(actual)!=1 or actual[0].get('status') not in {'PASS','FAIL'}:
                raise ValueError('PROBLEM_BEHAVIOR_OBLIGATION_CASE_NOT_OBSERVED: '+item)
            if actual[0]['status']=='PASS':
                expected_assertions=proposed[0].get('assertions',[])
                observed_assertions=actual[0].get('assertions',[])
                if (not expected_assertions or not observed_assertions
                        or [a.get('id') for a in expected_assertions]!=[a.get('id') for a in observed_assertions]
                        or any(a.get('status')!='PASS' for a in observed_assertions)):
                    raise ValueError('PROBLEM_BEHAVIOR_OBLIGATION_ASSERTION_NOT_OBSERVED: '+item)
            case_bindings[item]={'specification_digest':digest(proposed[0]),
                'result_digest':digest(actual[0]),'status':actual[0]['status']}
    binding={'obligation_ids':list(obligation_ids),'observation_id':observation_id,
        'artifact_id':key,'candidate_digest':value['artifact_digest'],'provider':provider,
        'configuration_digest':digest(row['operation']['arguments'].get('configuration') or {}),
        'result_digest':digest(value['behavior']),
        'obligation_digests':{item:before['obligation_digests'][item] for item in obligation_ids},
        'case_bindings':case_bindings}
    if binding not in agenda['behavior_bindings']:agenda['behavior_bindings'].append(binding)
    return {'status':'BEHAVIOR_EVIDENCE_BOUND','binding':deepcopy(binding),
        'observed_status':value['behavior']['status'],'qualification':'EXACT_CHECKER_OBSERVATION_SCOPE;NOT_MODEL_OR_OPERATOR_AUTHORITY'}


def _evidence(state, requirement, agenda):
    matches=[]
    if not requirement.get('artifact_id'):return {'status':'UNKNOWN','evidence':[]}
    required_ids=_verification_contract(state,requirement)['effective_criterion_ids']
    criteria={criterion['id']:criterion for criterion in state.get('criteria',[])}
    observed_ids=set();predicate_seen=False
    floor=agenda.get('evidence_floors',{}).get(requirement['id'],0)
    for index,row in enumerate(state.get('observations',[])):
        if index<floor:continue
        if not _trusted(row,state):continue
        value=row['result']
        scopes=value.get('artifact_digests') or {}
        if (row['operation']['capability']=='evidence.check' and _scope(state,value)
                and (not requirement.get('artifact_id') or requirement['artifact_id'] in scopes)):
            for case in value.get('cases',[]):
                if requirement.get('check')=={k:case.get(k) for k in ('path','predicate')}:
                    matches.append({'status':case['status'],'ref':row['id'],'scope':'DECLARED_ARTIFACT_PREDICATE'})
                    predicate_seen=True
                for identifier in required_ids:
                    if (criteria.get(identifier,{}).get('check')=={k:case.get(k) for k in ('path','predicate')}
                            and (case.get('status')=='FAIL' or identifier in value.get('criterion_ids',[]))):
                        observed_ids.add(identifier)
                        matches.append({'status':case['status'],'ref':row['id'],'scope':'FROZEN_OPERATOR_CRITERIA',
                            'criterion_id':identifier})
    for bound in agenda.get('behavior_bindings',[]):
        if requirement['id'] not in bound['obligation_ids']:continue
        row=next((r for r in state.get('observations',[]) if r['id']==bound['observation_id']),None)
        if (row and _trusted(row,state) and _scope(state,row['result'])
                and bound.get('obligation_digests',{}).get(requirement['id'])==_obligation_digest(agenda,requirement)
                and row['result'].get('artifact_id')==bound['artifact_id']
                and row['result'].get('artifact_digest')==bound['candidate_digest']
                and row['operation']['arguments'].get('behavior_provider')==bound['provider']
                and digest(row['operation']['arguments'].get('configuration') or {})==bound['configuration_digest']
                and digest(row['result'].get('behavior'))==bound['result_digest']):
            case=bound.get('case_bindings',{}).get(requirement['id'])
            status=case['status'] if case is not None else row['result']['behavior']['status']
            if bound['provider']==DECLARATIVE_UI and case is None:continue
            matches.append({'status':status,'ref':row['id'],'scope':'SELECTED_BEHAVIORAL_CHECKER',
                'provider':bound['provider']})
    if not matches:return {'status':'UNKNOWN','evidence':[]}
    failed=[m for m in matches if m['status']=='FAIL']
    complete=(not requirement.get('check') or predicate_seen) and set(required_ids)<=observed_ids
    return {'status':'FAIL' if failed else 'PASS' if complete and all(m['status']=='PASS' for m in matches) else 'UNKNOWN', 'evidence':matches}


def historical_failure_resolutions(state, artifact_id):
    """Index explicitly replaced model-test generations without erasing FAIL.

    Only an exactly prebound behavioral failure can become historical, and
    only after every assigned EVIDENCE row was explicitly revised and its
    current generation has a new owner-observed behavioral PASS. Frozen,
    declarative, unbound and current-generation failures are never retired.
    This is scope bookkeeping for independent review, not goal proof.
    """
    if not enabled(state):return []
    agenda=_agenda(state)
    if agenda is None:return []
    observations=state.get('observations',[]);positions={row['id']:index for index,row in enumerate(observations)}
    by_observation={row['id']:row for row in observations}
    requirements={row['id']:row for row in agenda['obligations']}
    artifact=state.get('artifacts',{}).get(artifact_id)
    if not artifact or artifact.get('kind')!='SOURCE_CHANGES':return []
    current_digest=digest(artifact);bindings=agenda.get('behavior_bindings',[])
    pin_digest=digest([{'path':key,'sha256':value} for key,value in state.get('source_pins',{}).items()])

    def fact(row, current_pins=False):
        from .problem_kernel import observation_fact_digest
        operation=row.get('operation',{});value=row.get('result',{});args=operation.get('arguments',{})
        before=operation.get('goal_evidence_binding')
        if (not _trusted(row,state) or operation.get('capability')!='source.check' or not _scope(state,value)
                or args.get('artifact_id')!=artifact_id or value.get('artifact_id')!=artifact_id
                or type(before) is not dict or before.get('policy')!=POLICY
                or before.get('artifact_id')!=artifact_id or before.get('candidate_digest')!=current_digest
                or any(before.get(key)!=val for key,val in _binding(state).items())
                or row.get('fact_digest')!=observation_fact_digest(row)):
            return None
        changes=artifact.get('value',{}).get('changes',[]);checked=value.get('changes')
        bases=state.get('candidate_source_bases',{}).get(artifact_id,{})
        if changes:
            if (type(checked) is not list or len(checked)!=len(changes) or set(bases)!={part['path'] for part in changes}
                    or any(part.get('path')!=change['path'] or part.get('content')!=change['content']
                        or part.get('expected_sha256')!=bases.get(change['path'])
                        or state.get('source_pins',{}).get(change['path'])!=bases.get(change['path'])
                        for part,change in zip(checked,changes))):return None
        else:
            snapshot=state.get('baseline_candidates',{}).get(artifact_id,{})
            if (snapshot.get('artifact_digest')!=current_digest or not snapshot.get('pins')
                    or value.get('baseline_pins')!=snapshot['pins']
                    or any(state.get('source_pins',{}).get(key)!=pin for key,pin in snapshot['pins'].items())):return None
        if current_pins and value.get('behavior',{}).get('source_pins_digest')!=pin_digest:return None
        return before

    def recorded(row, before, key):
        value=row['result'];args=row['operation']['arguments']
        return any(bound.get('observation_id')==row['id'] and key in bound.get('obligation_ids',[])
            and bound.get('artifact_id')==artifact_id and bound.get('candidate_digest')==current_digest
            and bound.get('provider')==args.get('behavior_provider')
            and bound.get('configuration_digest')==digest(args.get('configuration') or {})
            and bound.get('result_digest')==digest(value.get('behavior'))
            and bound.get('obligation_digests',{}).get(key)==before.get('obligation_digests',{}).get(key)
            for bound in bindings)

    resolutions=[]
    for old in observations:
        value=old.get('result',{});old_index=positions[old['id']]
        if value.get('status')!='FAIL' or value.get('behavior',{}).get('status')!='FAIL':continue
        before=fact(old)
        if before is None:continue
        args=old['operation']['arguments'];identifiers=args.get('obligation_ids')
        if (type(identifiers) is not list or not identifiers or len(set(identifiers))!=len(identifiers)
                or set(before.get('obligation_digests',{}))!=set(identifiers)):continue
        proposed=(args.get('configuration') or {}).get('cases',[]);actual=value['behavior'].get('cases',[])
        if (type(proposed) is not list or type(actual) is not list
                or len(proposed)!=len(identifiers) or len(actual)!=len(identifiers)
                or {case.get('id') for case in proposed}!=set(identifiers)
                or {case.get('case') for case in actual}!=set(identifiers)
                or any(case.get('status') not in {'PASS','FAIL'} for case in actual)):continue
        revisions=[];replacements=[]
        for key in identifiers:
            current=requirements.get(key);version=agenda.get('obligation_revisions',{}).get(key,1)
            if (current is None or current.get('kind')!='EVIDENCE' or current.get('artifact_id')!=artifact_id
                    or type(version) is not int or not 1<version<=161 or not recorded(old,before,key)):
                break
            revision=None
            for index,history in enumerate(agenda.get('revision_history',[])):
                if (type(history.get('reason')) is not str or not history['reason'].strip()
                        or type(history.get('observation_floor')) is not int or history['observation_floor']<=old_index):continue
                prior=next((row for row in history.get('prior_rows',[]) if row.get('id')==key),None)
                replacement=next((row for row in history.get('replacement_rows',[]) if row.get('id')==key),None)
                if (prior is None or replacement is None or prior==replacement or current==prior
                        or prior.get('kind')!='EVIDENCE' or prior.get('artifact_id')!=artifact_id):continue
                if any(digest({'obligation':prior,'revision':number})==before['obligation_digests'][key]
                        for number in range(1,version)):
                    revision={'obligation_id':key,'reason':history['reason'],
                        'history_read':'/problem/goal_agenda/revision_history/'+str(index)}
                    break
            if revision is None:break
            current_evidence=_evidence(state,current,agenda)
            if current_evidence['status']!='PASS':break
            refs=[]
            for evidence in current_evidence['evidence']:
                new=by_observation.get(evidence['ref'])
                if (evidence.get('scope')!='SELECTED_BEHAVIORAL_CHECKER' or evidence.get('status')!='PASS'
                        or new is None or positions[new['id']]<=old_index or new['result'].get('status')!='PASS'
                        or digest(new['operation']['arguments'].get('configuration') or {})==digest(args.get('configuration') or {})):continue
                binding=fact(new,current_pins=True)
                if (binding is not None and binding.get('obligation_digests',{}).get(key)==_obligation_digest(agenda,current)
                        and recorded(new,binding,key)):refs.append(new['id'])
            if not refs:break
            revisions.append(revision)
            replacements.append({'obligation_id':key,'obligation_revision':version,
                'observation_refs':refs,'evidence_reads':['/observations/'+ref.replace('~','~0').replace('/','~1') for ref in refs]})
        else:
            old_ref='/observations/'+old['id'].replace('~','~0').replace('/','~1')
            resolutions.append({'observation_ref':old['id'],'artifact_id':artifact_id,'candidate_digest':current_digest,
                'old_configuration_read':old_ref+'/operation/arguments/configuration','old_result_read':old_ref+'/result',
                'revision_records':revisions,'replacement_evidence':replacements,'authority_effect':'NONE',
                'qualification':'EXPLICITLY_REVISED_BOUND_MODEL_TEST_GENERATION;HISTORICAL_FAIL_RETAINED;NOT_GOAL_PROOF_OR_PUBLICATION_AUTHORITY'})
    return resolutions


def pending_declarative_checks(state, max_checks=32):
    """Select existing pure declarations for real owner execution, never infer PASS.

    A current owner attempt (PASS or FAIL) consumes that exact declaration for
    its current candidate and obligation generation. A changed candidate or
    explicit hypothesis revision can require a new observation. The caller
    reserves a normal budgeted kernel operation and records its actual result.
    """
    if type(max_checks) is not int or not 1<=max_checks<=32:
        raise ValueError('PROBLEM_DECLARED_CHECK_LIMIT')
    empty={'operation':None,'obligation_ids':[],'criterion_ids':[],
        'qualification':'OWNER_SELECTION_OF_EXISTING_DECLARATIONS;NO_EXECUTION_OR_VERDICT'}
    if not enabled(state):return empty
    agenda=_agenda(state)
    artifacts=state.get('artifacts',{});selected={};obligations=[];criteria_ids=[]
    criteria={row['id']:row for row in state.get('criteria',[])}
    from .communication_contracts import pointer
    def present(check):
        try:pointer(artifacts,check['path'])
        except (ValueError,TypeError,KeyError,IndexError):return False
        return True
    def subject(check):
        path=check.get('path')
        if type(path) is not str or not path.startswith('/') or len(path)<2:return None
        return path.split('/')[1].replace('~1','/').replace('~0','~')
    def attempted(check,floor):
        wanted={key:check[key] for key in ('path','predicate')}
        for index,row in enumerate(state.get('observations',[])):
            if index<floor or not _trusted(row,state) or row['operation'].get('capability')!='evidence.check':continue
            if not _scope(state,row['result']):continue
            if any({key:case.get(key) for key in ('path','predicate')}==wanted
                   and case.get('status') in {'PASS','FAIL'} for case in row['result'].get('cases',[])):
                return True
        return False
    def add(check,floor,obligation_id=None,criterion_id=None):
        key=subject(check)
        if key not in artifacts or attempted(check,floor):return
        bare={name:deepcopy(check[name]) for name in ('path','predicate')}
        signature=digest(bare)
        if signature not in selected:
            if len(selected)>=max_checks:return
            selected[signature]={**bare,**({'criterion_id':criterion_id} if criterion_id else {})}
        if obligation_id and obligation_id not in obligations:obligations.append(obligation_id)
        if criterion_id and criterion_id not in criteria_ids:criteria_ids.append(criterion_id)
    for requirement in (agenda or {}).get('obligations',[]):
        if requirement['kind']!='EVIDENCE' or requirement.get('artifact_id') not in artifacts:continue
        if _evidence(state,requirement,agenda)['status']=='PASS':continue
        floor=agenda.get('evidence_floors',{}).get(requirement['id'],0)
        check=requirement.get('check')
        if check and subject(check)==requirement['artifact_id']:
            add(check,floor,requirement['id'])
        for identifier in _verification_contract(state,requirement)['effective_criterion_ids']:
            check=criteria.get(identifier,{}).get('check')
            if check and subject(check)==requirement['artifact_id'] and present(check):
                add(check,floor,requirement['id'],identifier)
    for identifier,criterion in criteria.items():
        check=criterion.get('check')
        if not check or subject(check) not in artifacts:continue
        if not present(check):continue
        add(check,0,criterion_id=identifier)
    if not selected:return empty
    return {**empty,'operation':{'capability':'evidence.check','arguments':{'checks':list(selected.values())}},
        'obligation_ids':obligations,'criterion_ids':criteria_ids,
        'plan_digest':(agenda or {}).get('plan_digest')}


def view(state):
    agenda=_agenda(state)
    base={'policy':state.get('acceptance_policy',LEGACY),'enabled':enabled(state),
        'qualification':'DERIVED_OBLIGATIONS;OWNER_OBSERVATIONS_ONLY;FROZEN_OPERATOR_CRITERIA_SEPARATE'}
    if agenda is None:return {**base,'planning_required':enabled(state),'obligations':[],
        'ready_for_review':False,'declared_outcome_verified':False,'evidence_complete':False,
        'next':'goal.plan' if enabled(state) else 'LEGACY_PROPOSAL_WITH_SEPARATE_GOAL_PROOF'}
    rows=[];artifacts=state.get('artifacts',{})
    for requirement in agenda['obligations']:
        row={**deepcopy(requirement),'status':'UNKNOWN','evidence':[],
            'obligation_revision':agenda.get('obligation_revisions',{}).get(requirement['id'],1)}
        if requirement['kind']=='EVIDENCE':
            row.update(_verification_contract(state,requirement))
            row.update(_evidence(state,requirement,agenda))
        elif requirement['kind']=='IMPLEMENTATION':
            key=requirement.get('artifact_id')
            artifact=artifacts.get(key)
            paths={r.get('path') for r in (artifact or {}).get('value',{}).get('changes',[])}
            required=set(requirement.get('paths',[]))
            unchanged={selected for selected in required-paths if _unchanged_source_available(state,selected)} if artifact and artifact.get('kind')=='SOURCE_CHANGES' else set()
            available=artifact is not None and required<=paths|unchanged
            if artifact is not None and artifact.get('kind')!='SOURCE_CHANGES' and 'paths' in requirement:
                available=False
            baseline_paths=set()
            if artifact is not None and artifact.get('kind')=='SOURCE_CHANGES' and artifact.get('value',{}).get('changes')==[]:
                pins=(state.get('baseline_candidates',{}).get(key) or {}).get('pins',{})
                current=state.get('source_pins',{})
                available=(bool(pins) and set(requirement.get('paths',[]))<=set(pins)
                    and all(pin is not None and path in current and current[path]==pin for path,pin in pins.items()))
                if available:baseline_paths=required&set(pins)
            if required and artifact is not None and artifact.get('kind')=='SOURCE_CHANGES':
                uncovered=sorted(required-paths-unchanged-baseline_paths)
                row['source_coverage']={'candidate_paths':sorted(required&paths),
                    'unchanged_paths':sorted(unchanged),'baseline_paths':sorted(baseline_paths),
                    'uncovered_paths':uncovered,
                    'read_options':[{'capability':'source.read','arguments':{'path':selected}} for selected in uncovered],
                    'qualification':'SOURCE_AVAILABILITY_ONLY;READ_UNCHANGED_INPUT_OR_CONSTRUCT_REQUESTED_CHANGE;NOT_BEHAVIOR_PROOF'}
            if available:
                row.update(status='PROPOSED',artifact_id=key,candidate_digest=digest(artifact))
                if unchanged:row['unchanged_source_basis']={selected:state['source_pins'][selected] for selected in sorted(unchanged)}
        elif requirement['kind']=='SOURCE':
            selected=requirement.get('target')
            for observation in reversed(state.get('observations',[])):
                value=observation['result']
                if (_trusted(observation,state) and observation['operation']['capability'] in {'source.read','source.search'}
                        and value.get('status')=='OBSERVED' and selected and value.get('path')==selected
                        and selected in state.get('source_pins',{})
                        and state['source_pins'][selected]==value.get('sha256')
                        and (value.get('sha256') is not None or value.get('candidate_digest'))
                        and (not value.get('candidate_digest') or
                            (value.get('artifact_id') in artifacts and
                             digest(artifacts[value['artifact_id']])==value['candidate_digest']))):
                    row.update(status='OBSERVED',evidence=[{'ref':observation['id'],'scope':'PINNED_SOURCE_OBSERVATION'}]);break
        elif requirement['kind']=='CAPABILITY':
            selected=requirement.get('target')
            if selected and any(c.get('id')==selected for c in state.get('catalog',[])):
                row.update(status='AVAILABLE',evidence=[{'scope':'REGISTERED_CAPABILITY;NOT_RUNTIME_READINESS_OR_AUTHORITY'}])
        if row['status'] in {'UNKNOWN','FAIL'}:
            kind=requirement['kind'];key=requirement.get('artifact_id')
            if kind in {'IMPLEMENTATION','EVIDENCE'} and not key:
                row.update(missing=['artifact_id'],next='goal.plan: fill artifact_id with the intended artifact id; target is only for SOURCE/CAPABILITY')
            elif kind=='IMPLEMENTATION':
                if key in artifacts and artifacts[key].get('kind')!='SOURCE_CHANGES' and 'paths' in requirement:
                    row.update(missing=['paths_only_valid_for_SOURCE_CHANGES'],
                        next='goal.revise: replace this complete IMPLEMENTATION record without paths; data/report fields belong in an EVIDENCE check JSON pointer, not source file paths')
                else:
                    missing=['artifact:'+key] if key not in artifacts else ['required_paths_or_current_owner_snapshot_pins']
                    if row.get('source_coverage'):
                        row.update(missing=missing,next='Resolve source_coverage.uncovered_paths: source.read acquires an unchanged current original; '
                            'source.worker implements requested changes on the same candidate. goal.revise corrects mistaken model kinds/paths. '
                            'Do not replace a changed candidate with source.snapshot. Availability alone is not goal or behavior proof.')
                    else:
                        row.update(missing=missing,next='Construct the named artifact with artifact.propose or source.worker; correct a mistaken model path with goal.revise')
            elif kind=='EVIDENCE':
                if key not in artifacts:
                    row.update(missing=['artifact:'+key],next='Construct the explicitly named artifact before observing its required result')
                elif requirement.get('check'):
                    row.update(missing=['current_matching_evidence.check'],next='evidence.check: execute the exact declared check against the current artifact; correct a mistaken model check with goal.revise')
                elif row.get('effective_criterion_ids'):
                    row.update(missing=['current_matching_operator_criteria_observation'],next='evidence.check: observe these exact frozen input criterion_ids against the current artifact')
                else:
                    row.update(missing=['check_or_criterion_ids_or_current_behavioral_binding'],next='goal.plan: fill check={path,predicate} or exact input criterion_ids; alternatively source.check with behavior_provider and this obligation_id must produce an actual bound behavioral observation')
            elif kind=='SOURCE':
                row.update(missing=['target' if not requirement.get('target') else 'current_pinned_source_observation'],
                    next='source.read: read and pin target; correct a mistaken model target with goal.revise')
            elif kind=='CAPABILITY':
                row.update(missing=['target' if not requirement.get('target') else 'registered_capability'],
                    next='capability.discover: identify a registered adapter or plan construction within the frozen scope; correct the model target with goal.revise')
        from .problem_generation import enrich
        rows.append(enrich(state,requirement,row))
    by_id={r['id']:r for r in rows}
    usable={'PROPOSED','OBSERVED','AVAILABLE','PASS'}
    def blocked(key,stack=()):
        if key in stack:return True
        row=by_id[key]
        return any(by_id[dep]['status'] not in usable or blocked(dep,stack+(key,)) for dep in row.get('depends_on',[]))
    for row in rows:
        if blocked(row['id']):
            row['observed_status']=row['status'];row['status']='BLOCKED'
            row['missing_dependencies']=[dep for dep in row.get('depends_on',[]) if by_id[dep]['status'] not in usable or blocked(dep)]
            row.setdefault('next','Resolve the named dependencies or correct an erroneous model dependency with goal.revise')
    evidence=[row for row in rows if row['kind']=='EVIDENCE']
    implementation=[row for row in rows if row['kind']=='IMPLEMENTATION']
    ready=bool(implementation) and all(row['status'] in usable for row in rows if row['kind']!='EVIDENCE')
    declared=bool(evidence) and ready and all(row['status']=='PASS' for row in evidence)
    from .problem_kernel import criteria_status
    frozen=criteria_status(state)
    frozen_pass=bool(frozen) and all(row['status']=='PASS' for row in frozen)
    if frozen and not frozen_pass:declared=False
    return {**base,'planning_required':False,'revision':agenda['revision'],'plan_digest':agenda['plan_digest'],
        'obligations':rows,'ready_for_review':ready,'declared_outcome_verified':declared,'evidence_complete':declared,
        'operator_criteria_status':frozen,'operator_conditions_verified':frozen_pass,
        'next':'REVIEW_COMPLETE_GOAL_AND_COVERAGE' if declared else 'IMPLEMENT_MISSING_WORK_OR_OBSERVE_REQUIRED_EVIDENCE',
        'counts':{'total':len(rows),'proposed':sum(r['status']=='PROPOSED' for r in rows),
            'observed':sum(r['status'] in {'OBSERVED','AVAILABLE','PASS'} for r in rows),
            'unresolved':sum(r['status'] in {'UNKNOWN','FAIL','BLOCKED'} for r in rows)}}


def closure(state):
    value=view(state)
    if not value['enabled']:return {'status':'LEGACY_PROPOSAL','ready':True,**value}
    if value['planning_required']:return {'status':'GOAL_PLAN_REQUIRED','ready':False,**value}
    return {'status':'DECLARED_EVIDENCE_COMPLETE' if value['declared_outcome_verified'] else 'NEEDS_GOAL_EVIDENCE',
        'ready':value['declared_outcome_verified'],**value}


INSTRUCTION = ('DATA.goal_agenda is a model-derived work/evidence plan under the original goal and frozen scope. '
    'Use goal.plan to decompose the whole goal into IMPLEMENTATION, EVIDENCE, SOURCE or CAPABILITY obligations. '
    'IMPLEMENTATION and EVIDENCE require artifact_id, the exact planned or existing artifact id; never use target for an artifact. '
    'Only IMPLEMENTATION for a SOURCE_CHANGES artifact may name paths, which are source file paths such as src/view.js. '
    'paths may explicitly declare safe relative output destinations before they exist, including new names chosen for this goal. '
    'Known source paths describe inputs; they never whitelist future outputs. Planning creates no files and grants no publication authority. '
    'All source files in a mission use one shared SOURCE_CHANGES artifact_id, including multifile work; never assign a source artifact per file. '
    'Reuse source_workspace.artifact_id once bound; goal.revise can unify mistaken implementation/evidence artifact IDs in complete replacement records. '
    'Omit paths entirely for DATA, REPORT and other data artifacts; paths never names artifact properties, input references or operator_context.numbers. '
    'A data property is addressed only by an EVIDENCE check JSON pointer such as /result/value/mean. '
    'Only SOURCE and CAPABILITY use target (source path or registered adapter id). '
    'depends_on contains existing obligation ids. There are three ways to prove an EVIDENCE obligation: '
    '(1) declare check={path,predicate}, for example path=/result/value/mean and predicate={op:equals,value:10}, '
    'then execute that exact evidence.check against its current artifact; '
    '(2) name criterion_ids exactly from the frozen input criteria and execute their evidence.check; never invent criterion_ids; '
    '(3) execute a real source.check behavioral provider with this obligation id declared before execution, '
    'then bind its actual observation_id via goal.evidence. A source.check syntax PASS alone is not behavioral proof. '
    'If EVIDENCE omits both check and criterion_ids, its explicit default is ALL frozen operator criteria whose JSON pointer subject equals artifact_id; '
    'only their exact current owner observations satisfy it. With no such frozen criteria, an actual behavioral checker is still required. '
    'A declared check JSON pointer subject must equal artifact_id, which must be a planned IMPLEMENTATION artifact or a current artifact. '
    'For SOURCE_CHANGES (also implied by IMPLEMENTATION.paths), check must select /artifact_id/value/changes or its descendants, '
    'never an invented runtime result object. Omit check and use a real behavioral checker for runtime behavior. '
    'The owner schedules already declared artifact checks and exact frozen operator checks as normal budgeted evidence.check operations; '
    'a current actual FAIL is feedback to repair the candidate, not a request to repeat the same check unchanged. '
    'goal.evidence accepts actual source.check behavioral observations only, never a goal.plan result or a data check. '
    'goal.plan appends obligations or fills missing details. If reading code disproves a model target, path, description, check or dependency, '
    'use goal.revise with reason plus complete replacement records for the affected existing ids. '
    'goal.revise retains original goal/criteria, obligation ids and full prior history; it may correct a mistaken model kind, '
    'and every changed obligation plus its transitive dependents needs new observations. The controller still requires IMPLEMENTATION and EVIDENCE coverage of the original goal. '
    'New ids still use goal.plan. A model cannot mark obligations PASS or replace operator authority. '
    'Read each unresolved obligation missing/next diagnostic. PROPOSED means retained candidate, not verified behavior. '
    'Missing evidence requires its concrete observation, not source.snapshot on an artifact JSON pointer or rereading already known source.')
