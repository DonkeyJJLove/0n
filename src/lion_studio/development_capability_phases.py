"""Resolve capability requirements at the phase which actually consumes them.

No capability is created by this projection. A missing verifier remains a write
gate; it need not prevent an already available worker from proposing bytes.
Unknown execution capabilities remain prerequisites. Archived programs retain
their original semantics until a separate new program is prepared and started.
"""
from copy import deepcopy
import re

from .store import ConflictError, digest

POLICY = 'PHASED_CAPABILITY_REQUIREMENTS_V1'
_CONTRACT = {
    'policy': POLICY, 'schema': 'lion.capability-phase-contract/v1',
    'proposal': 'LOCAL_SOURCE_PROPOSAL;NO_SOURCE_WRITE',
    'verification': 'VERIFY_CANDIDATE_BEFORE_APPLY;MISSING_PROOF_REMAINS_UNAVAILABLE',
    'verification_operations': ['run_generated_tests', 'generic_behavioral_runner'],
    'registered_checks': 'EXACT_OWNER_VERIFICATION_CATALOG_AND_SELECTED_TASK_SCOPE',
    'unknown_operations': 'BEFORE_WORKER;DO_NOT_GUESS_FROM_PROSE',
    'input_planning': 'FULL_PINNED_OWNER_SOURCE_IS_NOT_FULL_MODEL_INPUT;EXACT_RENDER_PREVIEW',
    'packet_ceiling': 5000, 'compiled_prompt_ceiling': 7000,
    'authority_effect': 'NONE', 'additional_inference_attempts': 0,
}


def contract():
    return deepcopy(_CONTRACT)


def enabled(run):
    if 'capability_phase_contract' not in run:
        return False
    if run['capability_phase_contract'] != _CONTRACT:
        raise ConflictError('DEVELOPMENT_CAPABILITY_PHASE_CONTRACT_CHANGED')
    return True


def verification_role(run, plan, need):
    if not enabled(run) or need.get('kind') != 'CAPABILITY':
        return False
    from .development_verification import catalog
    names = set(_CONTRACT['verification_operations']) | {p['id'] for p in catalog(run)['providers']}
    if need.get('capability') not in names:
        return False
    scope = {path for task in plan.get('worker_tasks', []) for path in task.get('order', {}).get('source_refs', [])}
    pins = {p['path']: p for p in run.get('source_pins', [])}
    if not scope <= set(pins):
        return False
    if need.get('path'):
        path = need['path']
        if path not in scope or need.get('sha256', pins[path]['sha256']) != pins[path]['sha256']:
            return False
    return bool(scope) or not plan.get('worker_tasks') and not need.get('path')


def verification_requirements(run, plan, needs):
    return [deepcopy(n) for n in needs if n['kind'] == 'VERIFICATION' or verification_role(run, plan, n)]


def instruction():
    return (' capability_phases rozdziela wykonanie: worker przygotowuje kandydat, a VERIFY sprawdza go przed APPLY. '
        'Brak run_generated_tests/generic_behavioral_runner to obowiązek dowodu po kandydacie; nie blokuj nim samego tworzenia kodu. '
        'Nie wnioskuj o nowe komendy. Nazwij istniejący checker tylko gdy pokrywa predicate; brak pozostaje VERIFICATION, nigdy PASS. '
        'worker_envelopes pokazuje dolną granicę pełnego wejścia: REQUIRES_QUALIFIED_RANGES wymaga READ_RANGE/symbol lub mniejszych zależnych zadań. '
        'Nie żądaj INPUT_FILE dla modelu, gdy pełny plik nie mieści się. Pełny pin weryfikuje owner; worker widzi jawne wymagane zakresy. '
        'Realny prompt i tokeny podlegają osobnemu preflight; nie pomijaj niezbędnych zakresów ani celu.')


def preview_worker_envelopes(fleet, run):
    """Measure a minimal complete-file order without inference or token guesses."""
    from .development_worker import intent_digest, worker_prompt_preflight
    from .development_fleet import Overlay
    rows = []
    probe = deepcopy(run)
    probe.setdefault('program', {'mission_id': 'mission-' + run['id']})
    capabilities={row['path']:row for row in run.get('execution_capabilities',{}).get('files',[])}
    for index, pin in enumerate(run['source_pins']):
        path = pin['path']
        if not capabilities.get(path,{}).get('replace_existing'):
            rows.append({'path':path,'sha256':pin['sha256'],'whole_file':'NO_REPLACE_ADAPTER',
                'reason':capabilities.get(path,{}).get('limitation','SOURCE_EXECUTOR_UNAVAILABLE'),
                'metrics':None,'qualification':'OWNER_CATALOG;NOT_EXECUTION'})
            continue
        spec = {'id': 'input-probe-' + str(index), 'drone_id': 'drone:builder-01', 'depends_on': [],
            'order': {'schema': 'lion.source-worker-order/v1', 'request_id': run['id'],
                'intent_digest': intent_digest(run), 'worker_ref': 'worker.source.local',
                'instruction': 'Przygotuj ograniczoną zmianę w przypiętym źródle.',
                'source_refs': [path], 'verification': ['Niezależne sprawdzenia przed zapisem.']},
            'source_requirements': [{'kind': 'INPUT_FILE', 'path': path, 'sha256': pin['sha256'], 'reason': 'Pełne wejście — wyłącznie pomiar.'}]}
        from .development_source_requirements import normalize,schema
        requirements=normalize(probe,spec,index,port=schema(whole_files=True))
        probe.setdefault('task_source_requirements',{})[spec['id']]=[{k:v for k,v in item.items() if k!='need_id'} for item in requirements]
        child, order = fleet.child_order(probe, spec, run['source_baseline'])
        measured = worker_prompt_preflight(Overlay(run['source_baseline']), child, order)
        rows.append({'path': path, 'sha256': pin['sha256'],
            'whole_file': 'LOWER_BOUND_FITS' if measured['status'] == 'READY' else 'REQUIRES_QUALIFIED_RANGES',
            'reason': measured.get('reason'), 'metrics': measured['metrics'],
            'qualification': 'MINIMAL_ORDER_ENVELOPE_ONLY;REAL_ORDER_AND_RUNTIME_TOKENS_MUST_BE_RECHECKED'})
    return rows


def planning_projection(run):
    from .development_verification import catalog
    providers = catalog(run)['providers']
    return {'policy': POLICY, 'before_worker': 'INPUT_READ_AND_SOURCE_PROPOSAL_EXECUTOR',
        'before_apply': [*_CONTRACT['verification_operations'], *[p['id'] for p in providers]],
        'unknown': 'BEFORE_WORKER', 'missing_verification': 'PRESERVE_OBLIGATION;NEVER_EXECUTE_GENERATED_COMMANDS',
        'worker_envelopes': deepcopy(run.get('worker_envelope_preview', [])), 'authority_effect': 'NONE'}


def compiled_call_preview(run,kind,index,call):
    """Use the actual canonical projection and Hub renderer, without admission.

    The session id is not created during preparation. Its fixed-width UUID
    carrier is used only for length; it is never published as a real binding.
    """
    from .canonical_saas import CanonicalSaaSBroker,TRANSPORT
    from .communication_hub import compile_cognitive_message,SAAS_COMPILED_PROMPT_CHARACTERS
    from .development_context_receipts import POLICY as RECEIPTS
    from .store import canonical
    from .development_input_negotiation import request_id
    rid=request_id(run,kind,index)
    session=run.get('fleet_session') or {}
    cid=session.get('conversation_id','hm-conv-'+'0'*32)
    source={'communication':{'mission_id':run.get('program',{}).get('mission_id','mission-'+run['id']),
        'session_id':session.get('id','session-'+run['id']),'fleet_ref':run['id']+':fleet',
        'stage':kind,'sequence_index':index,
        **({'context_receipt_policy':RECEIPTS} if run.get('context_receipt_policy')==RECEIPTS else {})}}
    content=canonical({'input':{'message':call['text']},'output_schema':call['schema']})
    identity={'conversation_id':cid,'binding_epoch':1,'source':source,'role':'MODEL','message':call['text'],
        'artifacts':[{'id':'ports-and-contract','media_type':'application/json','content':content,
            'sha256':sha256_text(content)}]}
    adapter=CanonicalSaaSBroker.__new__(CanonicalSaaSBroker)
    body=adapter._canonical_body(rid,identity,{}, {'transport':TRANSPORT})
    text=compile_cognitive_message(body['source'],body['context'],body['message'])
    return {'characters':len(text),'ceiling':SAAS_COMPILED_PROMPT_CHARACTERS,
        'compiled_sha256':sha256_text(text),
        'qualification':'ACTUAL_CANONICAL_AND_HUB_RENDERERS;SESSION_UUID_LENGTH_PLACEHOLDER_IF_UNBOUND;NO_ADMISSION_OR_SEND'}


def sha256_text(text):
    from hashlib import sha256
    return sha256(text.encode('utf-8')).hexdigest()


def upgrade_proof(previous):
    from .development_input_negotiation import upgrade_proof as input_upgrade
    proof=input_upgrade(previous)
    if proof:return proof
    if 'capability_phase_contract' in previous or previous.get('state') != 'NEEDS_CAPABILITY':
        return None
    plan = previous.get('result') or {}
    program = previous.get('program', {}).get('canonical_source_digest')
    if not isinstance(program, str) or not re.fullmatch('[0-9a-f]{64}', program) or not plan.get('worker_tasks'):
        return None
    probe = {**previous, 'capability_phase_contract': contract()}
    if not any(verification_role(probe, plan, n) for n in plan.get('needs', [])):
        return None
    return {'predecessor_id': previous['id'], 'predecessor_program_digest': program,
        'plan_digest': digest(plan), 'successor_contract_digest': digest(_CONTRACT),
        'qualification': 'NEW_PHASE_AND_INPUT_PLANNING;ARCHIVED_PLAN_UNCHANGED;EXPLICIT_NEW_START_REQUIRED'}


def control(run):
    """Read-only resolution/work-package projection, including archived plans."""
    from .development_verification import catalog
    plan = run.get('result') or {}
    probe = deepcopy(run)
    probe.setdefault('capability_phase_contract', contract())
    providers = {p['id']: p for p in catalog(probe)['providers']}
    rows = []
    for need in plan.get('needs', []):
        if need.get('kind') not in {'CAPABILITY', 'VERIFICATION'}:
            continue
        verify = need['kind'] == 'VERIFICATION' or verification_role(probe, plan, need)
        name = need.get('capability')
        provider = providers.get(name)
        scope = {p for t in plan.get('worker_tasks', []) for p in t.get('order', {}).get('source_refs', [])}
        paths = sorted(set(provider['paths']) & scope) if provider else []
        if need.get('path'):
            paths = [need['path']] if need['path'] in paths else []
        input_proof=None
        if not verify:
            from .development_capabilities import resolve_named_input
            input_proof=resolve_named_input(run,plan,need)
            if input_proof:paths=[p['path'] for p in input_proof['source_pins']]
        identity = digest(need)
        rows.append({'requirement_digest': identity, 'requirement': deepcopy(need),
            'phase': 'BEFORE_APPLY' if verify else 'BEFORE_WORKER',
            'provider': name if paths else None,
            'status': 'AVAILABLE_NOT_ADMITTED' if input_proof else 'REGISTERED_NOT_EXECUTED' if paths else 'MISSING_PROOF_PROVIDER' if verify else 'MISSING_EXECUTOR',
            'construction_proposal': None if paths else {
                'id': 'capability-work-' + identity[:24], 'state': 'PROPOSED_UNLAUNCHED',
                'goal': 'Zbuduj i zakwalifikuj ograniczony adapter dowodu dla: ' + (name or need.get('predicate') or need['reason']),
                'required_predicate': need.get('predicate') or need['reason'],
                'source_scope': sorted(scope),
                'steps': ['Ustal wejścia, ownera i izolację wykonawcy.',
                    'Przygotuj kandydat adaptera i przypadki pozytywne oraz negatywne.',
                    'Niezależnie sprawdź dowód, zarejestruj kontrakt i przygotuj osobny binding.'],
                'completion': 'IMPLEMENTATION_AND_CHECK_EVIDENCE_AND_REGISTERED_BINDING;NOT_MODEL_ASSERTION',
                'authority_effect': 'NONE'},
            'prepare_construction': ({'parent_id':run['id'],'expected_parent_revision':run['revision'],
                'expected_parent_digest':run['artifact_digest'],'requirement_digest':identity}
                if verify and not paths and run.get('state') in {'NEEDS_CAPABILITY','NEEDS_VERIFICATION'}
                and all(k in run for k in ('id','revision','artifact_digest')) else None)})
    return {'policy': POLICY, 'requirements': rows, 'upgrade': upgrade_proof(run),
        'worker_envelopes': deepcopy(run.get('worker_envelope_preview', [])),
        'qualification': 'READ_ONLY_RESOLUTION_AND_CONSTRUCTION_PROPOSALS;NO_EXECUTION_OR_AVAILABILITY_GRANT',
        'authority_effect': 'NONE'}


def prepare_construction(owner, body):
    """Prepare one source-bound adapter-development program, never start it."""
    fields={'parent_id','expected_parent_revision','expected_parent_digest','requirement_digest'}
    if type(body) is not dict or set(body)!=fields:
        raise ValueError('CAPABILITY_CONSTRUCTION_FIELDS')
    with owner.lock:
        record=owner._load(body['parent_id']);parent=deepcopy(record['payload'])
        if (type(body['expected_parent_revision']) is not int or record['revision']!=body['expected_parent_revision']
                or record['digest']!=body['expected_parent_digest']):
            raise ConflictError('CAPABILITY_CONSTRUCTION_PARENT_CHANGED')
        if parent.get('state') not in {'NEEDS_CAPABILITY','NEEDS_VERIFICATION'} or not parent.get('result'):
            raise ConflictError('CAPABILITY_CONSTRUCTION_WAIT_REQUIRED')
        public={**parent,'revision':record['revision'],'artifact_digest':record['digest']}
        choices=[row for row in control(public)['requirements']
            if row['requirement_digest']==body['requirement_digest'] and row['prepare_construction']]
        if len(choices)!=1:raise ConflictError('CAPABILITY_CONSTRUCTION_REQUIREMENT_CHANGED')
        owner._current(parent)
        row=choices[0];proposal=row['construction_proposal']
        # These are the already implemented local verifier/catalog consumers,
        # not guessed names of a future tool. SourceWorkspace supplies new pins.
        paths=['src/lion_studio/development_verification.py',
            'src/lion_studio/development_capabilities.py',
            'src/lion_studio/development_capability_phases.py',
            'tests/test_verification_bindings_r16_9_7.py']
        selection=[]
        for path in dict.fromkeys(paths):
            source=owner.source.read(path)
            if source.get('readonly'):raise ConflictError('CAPABILITY_CONSTRUCTION_SOURCE_READONLY')
            selection.append({'path':path,'sha256':source['sha256']})
        origin={**body,'parent_program_digest':parent['program']['canonical_source_digest'],
            'plan_digest':digest(parent['result']),'requirement':deepcopy(row['requirement']),
            'verification_requirements':[deepcopy(n) for n in parent['result'].get('needs',[]) if n['kind']=='VERIFICATION'],
            'target_source_pins':deepcopy(parent['source_pins']),
            'target_source_context':deepcopy(parent.get('planning_data',{}).get('source_package',[])),
            'target_source_qualification':'READ_ONLY_OWNER_PROJECTIONS;NOT_CONSTRUCTION_EDIT_SCOPE',
            'purpose':'BUILD_AND_QUALIFY_VERIFICATION_ADAPTER;NO_RUNTIME_ACTIVATION',
            'authority_effect':'NONE'}
        identifier='capability-build-'+digest({'origin':origin,'sources':selection})[:40]
        description=(proposal['goal']+'\nZachowaj istniejącego ownera weryfikacji i katalog zdolności. '
            'Przygotuj implementację ograniczonego adaptera oraz pozytywne i negatywne przypadki; '
            'wyjście wiąż z hashem kandydata i zakresem predicate. Nie uruchamiaj kodu wygenerowanego jako test '
            'ani dowolnych komend. Rejestracja dostępności wymaga faktycznego adaptera i dowodu. '
            'Nie nadawaj sobie zdolności, zgody ani PASS. Nie zmieniaj źródeł pierwotnej misji dla pozorowania jej wyniku. '
            'Pierwotny warunek odbioru: '+proposal['required_predicate']+
            '\nPełne warunki i źródła celu są w DATA.capability_construction jako kontekst tylko do odczytu.')
        if len(description)>6000:raise ValueError('CAPABILITY_CONSTRUCTION_DESCRIPTION_BUDGET')
        return owner.prepare({'id':identifier,'execution_mode':'IMPLEMENT','description':description,
            'ref':deepcopy(parent['reference']),'context':{**deepcopy(parent.get('context') or {}),'capability_origin':origin},
            'source_selection':selection,'planning_strategy':'DECOMPOSE_REQUIRED_CONTEXT'})
