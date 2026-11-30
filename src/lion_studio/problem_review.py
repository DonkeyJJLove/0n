"""A critique's observations are separate from blocking defects and proof gaps."""
from copy import deepcopy
import json
from .communication_contracts import validate
from .store import digest, canonical


class AmbiguousReview(ValueError):
    pass


EVALUATION_PHASE = (
    'PRE_PUBLICATION_CANDIDATE_REVIEW: assess proposed code and actual supplied checks. '
    'source_basis is current owner revalidation of present hashes or absent destinations. '
    'Writes and post-write readback are subsequent mandatory host gates; they are not missing pre-review evidence. '
    'Required candidate behavior or inadequate tests must still block approval. No opinion grants write authority.')


def source_basis(bound):
    """Render exact revalidated owner facts, including absent output leaves."""
    return {'files': [{'path': row['path'], 'sha256': row['sha256'],
        'presence': 'ABSENT' if row['sha256'] is None else 'PRESENT'} for row in bound['source_pins']],
        'qualification': 'OWNER_REVALIDATED_BEFORE_REVIEW;NOT_PUBLICATION;RECHECK_REQUIRED_AT_WRITE'}


def schema():
    return {'type': 'object', 'properties': {
        'verdict': {'type': 'string', 'enum': ['APPROVE', 'REJECT', 'NEEDS_EVIDENCE']},
        'summary': {'type': 'string'},
        'findings': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 32},
        'blocking_issues': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 32},
        'unverified': {'type': 'array', 'items': {'type': 'string'}, 'maxItems': 32}},
        'required': ['verdict', 'summary', 'findings', 'blocking_issues', 'unverified'],
        'additionalProperties': False}


INSTRUCTION = ('Oceń pełny DATA.goal względem aktualnego KANDYDATA, diff i zakresu dowodów. '
    'DATA.goal_agenda zawiera obowiązki wyprowadzone z celu, nie autoryzację operatora. '
    'Sprawdź, czy pokrywają cały cel, a wykonane konkretne przypadki rzeczywiście sprawdzają deklarowane zachowanie. '
    'Sam status PASS, identyczne id przypadku i obowiązku albo słaby test zawartości nie dowodzą adekwatności testu. '
    'Kod nie został jeszcze zapisany; nie deklaruj wykonania zmian ani testów. '
    'Zwróć wyłącznie JSON {verdict:APPROVE|REJECT|NEEDS_EVIDENCE,summary:tekst,'
    'findings:lista_zaobserwowanych_uwag,blocking_issues:lista_koniecznych_poprawek,unverified:lista_brakujących_dowodów}. '
    'findings może zawierać pozytywne obserwacje i NIE oznacza usterek. '
    'Każdą konieczną poprawkę wpisz do blocking_issues, każdy wymagany brak dowodu do unverified. '
    'APPROVE tylko gdy obie te listy są puste i kandydat realizuje cel. '
    'Nie wymagaj wykonania zapisu przed oceną kandydata. Składnia i wspólne źródła nie są niezależnym dowodem zachowania. '
    'candidate_changes, jeśli podane, to bezstratne zamiany old_text na new_text na pozycjach oryginału. '
    'source_context to jawnie opisane fragmenty źródeł: brak implementacji w fragmencie nie dowodzi jej braku w pliku. '
    'Same deklaracje klas, komentarze i nazwy symboli nie dowodzą działającej funkcji. '
    'Dla nowej interakcji potrzebna jest ścieżka zdarzenie → handler → rzeczywista zmiana stanu; '
    'sprawdzenie regresji obejmuje tylko wymienione przypadki, nie potwierdza automatycznie nowych możliwości. '
    'Rozróżniaj konkretny defekt od brakującej obserwacji. Nie uznawaj różnych wymiarów celu za sprzeczne bez uzasadnienia w kontekście.')

SYSTEM = ('You critique a retained candidate against the original operator goal before completion. '
    'It may be SOURCE_CHANGES or a non-file result. You have no tools or write authority. '
    'Return the exact typed review JSON requested in LPCL. findings are observations, including positive ones; '
    'blocking_issues are concrete required corrections; unverified are required missing evidence. '
    'APPROVE requires blocking_issues=[] and unverified=[]. Never claim the candidate was already applied. '
    'A CSS class name, comment or symbol alone does not implement a feature. For a new interaction, '
    'identify its actual event, handler and state transition. Passing old regression cases does not prove a new behavior. '
    'Do not invent defects to populate arrays. Preserve uncertainty and assess only actual supplied evidence.')

SAAS_INSTRUCTION = ('Review FULL DATA.goal against the exact CURRENT candidate and observed evidence. '
    'Return JSON {verdict:APPROVE|REJECT|NEEDS_EVIDENCE,summary:string,findings:[string],blocking_issues:[string],unverified:[string]}. '
    'APPROVE requires no blocking_issues or unverified and coverage of the whole goal. Positive findings are not defects. '
    'goal_agenda is a derived plan, not operator authority. Check whether its cases actually prove the requested behaviors; '
    'PASS labels, matching ids, syntax, CSS classes and comments alone are insufficient. '
    'For interaction identify event, handler and actual state change. Regression proves only its listed cases. '
    'candidate_changes.edits are lossless original-to-candidate replacements. Source snippets are bounded views, not whole files. '
    'The candidate is not yet published: do not require or claim writes before review. Name concrete defects or genuinely missing observations.')


COMPACT_SAAS_INSTRUCTION = (
    'Review FULL goal+frozen_criteria against literal candidate_changes and observed behavior. '
    'JSON {verdict:APPROVE|REJECT|NEEDS_EVIDENCE,summary:string,findings:[string],blocking_issues:[string],unverified:[string]}. '
    'APPROVE only for full goal coverage with both blocking_issues/unverified empty; positive findings are not defects. '
    'Judge test adequacy: PASS/ids/syntax/classes are not behavior proof; interactions need event-handler-state change. '
    'Regressions cover listed cases only. Edits are exact original replacements; snippets are partial. '
    'evidence_id_table expands lossless case-id aliases. '
    'goal_agenda is an unread model-plan INDEX, not goal meaning or proof. Name indispensable missing input; never invent it. '
    'Candidate is unpublished; do not demand prior writes. No opinion grants effects.')

INDEXED_RECEIPT_INSTRUCTION = (
    'Review FULL goal+frozen_criteria vs exact candidate_changes/source_context and observed behavior/specification. '
    'JSON {verdict:APPROVE|REJECT|NEEDS_EVIDENCE,summary:string,findings:[string],blocking_issues:[string],unverified:[string]}. '
    'APPROVE needs full coverage and empty blocking_issues/unverified. Check adequacy: PASS/ids/syntax/classes are not proof; '
    'interactions need event-handler-state change. Positive findings are not defects. Edits exact; snippets partial. '
    'evidence_id_table=case ids; behavior_qualifications=policy scopes. '
    'Receipt/subject metadata and goal_agenda: UNREAD indexes at read addresses, not proof. Candidate unpublished.')


def compact_source_packet(state, supplied):
    """Final critique uses the operator goal, literal candidate and receipts.

    Derived-plan navigation/status prose is automatic metadata. Index it
    explicitly rather than losing the independent reviewer to input refusal.
    The host still checks the entire current agenda before/after critique.
    Every candidate edit, behavioral case, frozen condition and selected
    operator input remains literal. No review opinion is supplied here.
    """
    value=deepcopy(supplied)
    value['frozen_criteria']=deepcopy(state.get('criteria',[]))
    value['goal_agenda']={'read':'/problem/goal_agenda',
        'delivery':'UNREAD_DERIVED_PLAN_INDEX;ASSESS_FULL_OPERATOR_GOAL_AND_ACTUAL_CANDIDATE'}
    value.pop('projection',None)
    # IDs link evidence; their long repeated bytes are not test semantics.
    # Factor only these addresses, reversibly. Inputs, expected/observed
    # values, statuses, all samples and the complete scenario stay present.
    slots=[]
    for entry in value.get('behavior',[]):
        behavior=entry.get('behavior') or {}
        slots.extend((row,'case') for row in behavior.get('cases',[]) if type(row) is dict)
        slots.extend((row,'id') for row in (behavior.get('specification') or {}).get('cases',[]) if type(row) is dict)
    counts={}
    for row,key in slots:
        identity=row.get(key)
        if type(identity) is str:counts[identity]=counts.get(identity,0)+1
    selected=[identity for identity,count in counts.items() if len(identity)>=24 and count>=2]
    if selected:
        handles={};index=0
        for identity in selected:
            while 'e'+str(index) in counts:index+=1
            handles[identity]='e'+str(index);index+=1
        value['evidence_id_table']={handle:identity for identity,handle in handles.items()}
        for row,key in slots:
            if row.get(key) in handles:row[key]=handles[row[key]]
    return value


def expand_source_packet_metadata(supplied):
    """Audit inverse of address factoring; it grants no execution authority."""
    value=deepcopy(supplied);table=value.pop('evidence_id_table',{})
    for entry in value.get('behavior',[]):
        behavior=entry.get('behavior') or {}
        for row in behavior.get('cases',[]):
            if row.get('case') in table:row['case']=table[row['case']]
        for row in (behavior.get('specification') or {}).get('cases',[]):
            if row.get('id') in table:row['id']=table[row['id']]
    return value


def indexed_receipt_packet(state, supplied):
    """Index owner binding metadata, keeping all candidate/test semantics.

    The final reviewer cannot validate hash equality by reading repeated SHA
    strings. Currentness remains the source owner's gate before and after
    critique. Only rows explicitly bound to this candidate can use the index;
    mismatched receipts stay literal. No observation is removed or combined.
    Operator data, selected source, cases, scenarios and statuses are untouched.
    """
    value=deepcopy(supplied)
    context=value.get('input_context')
    if type(context) is dict and ('subject' in context or 'source_index' in context):
        value['input_context']={k:deepcopy(v) for k,v in context.items()
            if k not in {'subject','source_index'}}
        value['input_context']['metadata_read']='/input_context'
    current=state.get('publication_candidate',{}).get('artifact_digest')
    scoped=[]
    for entry in value.get('behavior',[]):
        if (type(entry) is not dict or type(entry.get('behavior')) is not dict
                or not entry.get('full_receipt_read') or not current
                or entry.get('artifact_digest')!=current or value.get('candidate_digest')!=current):
            continue
        entry.pop('artifact_digest',None);entry.pop('artifact_id',None)
        proof=entry['behavior']
        for key in ('candidate_digest','source_pins_digest','scenario_digest','provider_digest','request_digest'):
            proof.pop(key,None)
        if type(proof.get('policy')) is str and type(proof.get('qualification')) is str:
            scoped.append(proof)
    policies={row['policy'] for row in scoped}
    shared={policy:next(row['qualification'] for row in scoped if row['policy']==policy)
        for policy in policies if sum(row['policy']==policy for row in scoped)>1
        and len({row['qualification'] for row in scoped if row['policy']==policy})==1}
    if shared:
        value['behavior_qualifications']=dict(sorted(shared.items()))
        for row in scoped:
            if row['policy'] in shared:row.pop('qualification')
    return value


SHARED_RECEIPT_INSTRUCTION=(
    'Review FULL goal+frozen_criteria vs candidate_changes/source_context and behavior/specification. '
    'JSON {verdict:APPROVE|REJECT|NEEDS_EVIDENCE,summary:string,findings:[string],blocking_issues:[string],unverified:[string]}. '
    'APPROVE needs full coverage, empty blockers/gaps; PASS/ids/syntax alone are not adequacy. Snippets partial. '
    'behavior_ref repeats exact earlier behavior; case_id_map/evidence_id_table rename ids only. '
    'Case/assertion tables: common+columns/rows reconstruct each record; nested_assertion_tables lists transformed paths. '
    'behavior_qualifications=scope. Indexes UNREAD. Candidate unpublished; no write authority.')


def shared_receipt_packet(supplied):
    """Factor exactly repeated test semantics, preserving every receipt.

    Different agenda addresses do not make identical samples different
    experiments. Compare the whole behavior, allowing only a bijective rename
    of case identifiers. No result, assertion, input or scope is discarded.
    The inverse below is used to audit the representation before admission.
    """
    value=deepcopy(supplied);seen={}
    for index,entry in enumerate(value.get('behavior',[])):
        behavior=entry.get('behavior')
        # Mismatched/unindexed receipts remain literal, as in the preceding
        # owner-binding projection. Generic result rows are not native proof.
        if (type(behavior) is not dict or 'artifact_digest' in entry
                or not entry.get('full_receipt_read')):continue
        normalized=deepcopy(behavior);ids=[];slots=[]
        slots.extend((row,'case') for row in normalized.get('cases',[]) if type(row) is dict)
        slots.extend((row,'id') for row in (normalized.get('specification') or {}).get('cases',[]) if type(row) is dict)
        for row,key in slots:
            identity=row.get(key)
            if type(identity) is not str:continue
            if identity not in ids:ids.append(identity)
            row[key]={'case_address_index':ids.index(identity)}
        pin=digest(normalized)
        prior=seen.get(pin)
        if prior is None:
            seen[pin]=(index,ids);continue
        earlier,previous_ids=prior
        # Digest is only an index; equality of the literal normalized value
        # is the sharing condition. Retained owner data stays unchanged.
        previous=deepcopy(value['behavior'][earlier]['behavior'])
        replacement=dict(zip(previous_ids,ids))
        for row in previous.get('cases',[]):
            if type(row) is dict and type(row.get('case')) is str and row['case'] in replacement:row['case']=replacement[row['case']]
        for row in (previous.get('specification') or {}).get('cases',[]):
            if type(row) is dict and type(row.get('id')) is str and row['id'] in replacement:row['id']=replacement[row['id']]
        if canonical(previous)!=canonical(behavior):continue
        entry.pop('behavior')
        entry.update(behavior_ref=earlier,case_id_map=replacement)
    nested=[]
    for entry_index,entry in enumerate(value.get('behavior',[])):
        behavior=entry.get('behavior')
        if type(behavior) is not dict or 'artifact_digest' in entry:continue
        joined=_join_ui_samples(behavior)
        if joined is not None and len(canonical(joined))<len(canonical(behavior)):
            if canonical(_expand_ui_samples(joined))!=canonical(behavior):
                raise ValueError('PROBLEM_REVIEW_UI_SAMPLE_REPRESENTATION_CHANGED')
            entry['behavior']=behavior=joined
        # Native UI receipts repeat six or more assertion field sets inside
        # a single case. Factor those literal records too, with explicit
        # transformation paths so original dictionaries are never confused
        # with a table. Scope, values, false/null and number types survive.
        if 'nested_assertion_tables'not in supplied:
            for root,cases in [('cases',behavior.get('cases')),
                    ('specification/cases',(behavior.get('specification')or{}).get('cases'))]:
                if type(cases)is not list:continue
                for case_index,case in enumerate(cases):
                    if type(case)is not dict or type(case.get('assertions'))is not list:continue
                    table=_case_table(case['assertions'])
                    if type(table)is dict:
                        case['assertions']=table
                        nested.append('/behavior/'+str(entry_index)+'/behavior/'+root+'/'+str(case_index)+'/assertions')
        if type(behavior.get('cases')) is list:behavior['cases']=_case_table(behavior['cases'])
        spec=behavior.get('specification')
        if type(spec) is dict and type(spec.get('cases')) is list:spec['cases']=_case_table(spec['cases'])
    if nested:value['nested_assertion_tables']=nested
    if canonical(expand_shared_receipt_packet(value))!=canonical(supplied):
        raise ValueError('PROBLEM_REVIEW_RECEIPT_REPRESENTATION_CHANGED')
    return value


def expand_shared_receipt_packet(supplied):
    """Pure inverse: a reference never asserts another observed verdict."""
    value=deepcopy(supplied)
    for entry in value.get('behavior',[]):
        behavior=entry.get('behavior')
        if type(behavior) is not dict:continue
        if 'ui_samples'in behavior:entry['behavior']=behavior=_expand_ui_samples(behavior)
        if type(behavior.get('cases')) is dict:behavior['cases']=_expand_case_table(behavior['cases'])
        spec=behavior.get('specification')
        if type(spec) is dict and type(spec.get('cases')) is dict:spec['cases']=_expand_case_table(spec['cases'])
    for pointer in value.pop('nested_assertion_tables',[]):
        at=value
        for part in pointer.split('/')[1:-1]:at=at[int(part)]if type(at)is list else at[part]
        at['assertions']=_expand_case_table(at['assertions'])
    for index,entry in enumerate(value.get('behavior',[])):
        if 'behavior_ref' not in entry:continue
        earlier=entry.pop('behavior_ref');mapping=entry.pop('case_id_map')
        if type(earlier) is not int or not 0<=earlier<index or 'behavior' in entry:
            raise ValueError('PROBLEM_REVIEW_RECEIPT_REFERENCE')
        behavior=deepcopy(value['behavior'][earlier]['behavior'])
        for row in behavior.get('cases',[]):
            if type(row) is dict and type(row.get('case')) is str and row['case'] in mapping:row['case']=mapping[row['case']]
        for row in (behavior.get('specification') or {}).get('cases',[]):
            if type(row) is dict and type(row.get('id')) is str and row['id'] in mapping:row['id']=mapping[row['id']]
        entry['behavior']=behavior
    return value


def _join_ui_samples(behavior):
    """Join each exact native assertion declaration with its observation."""
    spec=behavior.get('specification');cases=behavior.get('cases')
    if (type(spec)is not dict or type(cases)is not list or type(spec.get('cases'))is not list
            or not cases or len(cases)!=len(spec['cases'])or 'ui_samples'in behavior):return None
    joined=[];columns=['before','after','original']
    for observed,declared in zip(cases,spec['cases']):
        if (type(observed)is not dict or type(declared)is not dict or observed.get('case')!=declared.get('id')
                or type(observed.get('assertions'))is not list or type(declared.get('assertions'))is not list
                or len(observed['assertions'])!=len(declared['assertions'])):return None
        samples=[]
        for result,predicate in zip(observed['assertions'],declared['assertions']):
            if (type(result)is not dict or type(predicate)is not dict
                    or set(result)!={'id','op','expected','observed','status'}
                    or set(predicate)&{'observed','status'}
                    or any(canonical(result.get(key))!=canonical(predicate.get(key))for key in ('id','op'))
                    or 'value'not in predicate or canonical(result['expected'])!=canonical(predicate['value'])
                    or type(result['observed'])is not dict or set(result['observed'])!=set(columns)):return None
            samples.append({**deepcopy(predicate),'observed':[deepcopy(result['observed'][key])for key in columns],
                'status':result['status']})
        joined.append({'configuration':{k:deepcopy(v)for k,v in declared.items()if k!='assertions'},
            'case_observation':{k:deepcopy(v)for k,v in observed.items()if k not in {'case','assertions'}},
            'assertions':_case_table(samples)})
    value=deepcopy(behavior);value.pop('cases');value['specification'].pop('cases')
    value['ui_samples']={'observed_columns':columns,'cases':joined}
    return value


def _expand_ui_samples(behavior):
    value=deepcopy(behavior);samples=value.pop('ui_samples');columns=samples['observed_columns']
    cases=[];declarations=[]
    for row in samples['cases']:
        assertions=row['assertions'];assertions=_expand_case_table(assertions)if type(assertions)is dict else assertions
        supplied=[];observed=[]
        for item in assertions:
            predicate={k:deepcopy(v)for k,v in item.items()if k not in {'observed','status'}}
            supplied.append(predicate)
            observed.append({'id':item['id'],'op':item['op'],'expected':deepcopy(item['value']),
                'observed':dict(zip(columns,deepcopy(item['observed']))),'status':item['status']})
        declarations.append({**deepcopy(row['configuration']),'assertions':supplied})
        cases.append({'case':row['configuration']['id'],**deepcopy(row['case_observation']),'assertions':observed})
    value['cases']=cases;value['specification']['cases']=declarations
    return value


def _case_table(rows):
    if len(rows)<2 or any(type(row) is not dict or set(row)!=set(rows[0]) for row in rows):return rows
    common={key:deepcopy(rows[0][key]) for key in rows[0]
        if all(canonical(row[key])==canonical(rows[0][key]) for row in rows)}
    columns=[key for key in rows[0] if key not in common]
    table={'common':common,'columns':columns,'rows':[[deepcopy(row[key]) for key in columns] for row in rows]}
    return table if len(canonical(table))<len(canonical(rows)) else rows


def _expand_case_table(table):
    return [{**deepcopy(table['common']),**dict(zip(table['columns'],deepcopy(row)))} for row in table['rows']]


def decode_value(answer):
    if type(answer) is not str or len(answer.encode()) > 96000:
        raise ValueError('PROBLEM_REVIEW_RESPONSE_BUDGET')
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out: raise ValueError('PROBLEM_REVIEW_DUPLICATE_KEY')
            out[key] = value
        return out
    value = json.loads(answer, object_pairs_hook=pairs,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError('PROBLEM_REVIEW_NONFINITE_JSON')))
    return value


def decode(answer):
    value=decode_value(answer)
    if type(value) is not dict or value.get('verdict') not in {'APPROVE', 'REJECT', 'NEEDS_EVIDENCE'}:
        raise ValueError('PROBLEM_REVIEW_VERDICT')
    if type(value.get('unverified')) is not list:
        raise AmbiguousReview('Explicit unverified list is missing; classify proof gaps without proposing new code')
    if 'blocking_issues' not in value:
        findings = value.get('findings')
        if type(findings) is not list: raise AmbiguousReview('Classify observations and blocking issues separately')
        if value['verdict'] == 'APPROVE' and findings:
            raise AmbiguousReview('Legacy APPROVE has unclassified findings; classify their disposition explicitly')
        # Old empty findings are explicitly empty defects. A negative legacy
        # verdict remains negative; its findings can safely remain blocking.
        value['blocking_issues'] = deepcopy(findings) if value['verdict'] != 'APPROVE' else []
    if type(value.get('blocking_issues')) is not list:
        raise ValueError('PROBLEM_REVIEW_BLOCKING_ISSUES_TYPE')
    if type(value.get('findings', [])) is not list:
        raise ValueError('PROBLEM_REVIEW_FINDINGS_TYPE')
    return value
