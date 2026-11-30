"""Operator-selected result contract, independent of free-text task heuristics."""
from copy import deepcopy

MODES={'SOURCE_CHANGE','DESIGN','DATA','ANALYSIS'}

def view(run):
    mode=run.get('delivery_mode')
    if not mode:return None
    if mode=='ANALYSIS':
        return {'mode':mode,'source_required':False,'source_effect_ceiling':'NONE',
            'instruction':'Deliver a cited analytical report about the bound artifact, its readers, code consumers, relations, architecture and temporal limits. Do not create source changes.',
            'qualification':'FROZEN_ANALYSIS_PRODUCT;STRUCTURAL_VALIDATION_IS_NOT_SEMANTIC_TRUTH'}
    return {'mode':mode,'source_required':mode=='SOURCE_CHANGE',
        'instruction':('Deliver source changes in the existing stack. Declare actual file paths in source work. '
            'A PLAN or prose describing implementation is a supporting representation, never the software result. '
            'Reuse observed modules and their contracts; a new dependency/framework needs its own verified setup.'
            if mode=='SOURCE_CHANGE' else 'Deliver the explicitly selected design/data result; do not claim source effects.'),
        'qualification':'FROZEN_OPERATOR_RESULT_MODE;NOT_AN_OBSERVED_RESULT'}

def check_plan(run,operation):
    if run.get('delivery_mode')!='SOURCE_CHANGE':return
    rows={r['id']:deepcopy(r) for r in (run.get('goal_agenda') or {}).get('obligations',[])}
    args=operation['arguments']
    for row in args.get('obligations',[]):rows[row['id']]=row
    for row in args.get('additions',[]):rows[row['id']]=row
    for row in args.get('supersedes',[]):rows.pop(row['id'],None)
    work=[r for r in rows.values() if r['kind']=='IMPLEMENTATION']
    if not work or not any(r.get('paths') for r in work):
        raise ValueError('PROBLEM_DELIVERY_REQUIRES_SOURCE_WORK: selected result is SOURCE_CHANGE; declare source implementation with file paths, not a data-only plan')

def check_finish(run,artifact):
    if run.get('delivery_mode')=='ANALYSIS' and (not artifact or artifact.get('kind')!='ANALYSIS_REPORT'):
        raise ValueError('PROBLEM_DELIVERY_REQUIRES_ANALYSIS_REPORT')
    if run.get('delivery_mode')=='SOURCE_CHANGE' and (not artifact or artifact.get('kind')!='SOURCE_CHANGES'):
        raise ValueError('PROBLEM_DELIVERY_REQUIRES_SOURCE_CHANGES: a design does not implement the requested software')


def resolve_mode(requested, goal):
    """Versioned product inference; explicit operator mode always wins.

    The artifact suffix does not select the product. Mixed analysis-and-change
    goals remain source work; an analytical question is a read-only report.
    """
    import re, unicodedata
    if requested != 'AUTO':
        if requested not in MODES:raise ValueError('PROBLEM_DELIVERY_MODE')
        return {'requested':requested,'mode':requested,'basis':'EXPLICIT_OPERATOR_CHOICE','policy':'WORK_PRODUCT_V1'}
    value=unicodedata.normalize('NFKD',goal.casefold())
    value=''.join(c for c in value if not unicodedata.combining(c))
    value=re.sub(r'\b(?:nie|do not|dont)\s+(?:zmieniaj|modyfikuj|pisz|generuj|change|modify|write)\b','',value)
    mutation=bool(re.search(r'\b(?:napraw|zmien|zmodyfikuj|zaimplementuj|dodaj|usun|refaktoryzuj|fix|implement|modify|refactor|remove|update|add)\b',value))
    analytic=bool(re.search(r'\b(?:ocene|ocena|ocen|analize|analiza|analizuj|przeanalizuj|wyjasnij|przebadaj|assess|evaluate|analyse|analyze|explain|review|audit|raport)\b|jaka role|do czego sluzy|what role',value))
    # An explicit audit or integrity check asks for evidence about the selected artifact.
    # Keep mixed instructions on the existing source-change path.
    evidence_request = re.search(
        r'\b(?:sprawdz|zweryfikuj)\s+integralnosc\b|\b(?:przeprowadz|wykonaj|zrob)\s+audyt\b|^\s*audyt\b',
        value)
    if evidence_request:
        mutation = mutation or bool(re.search(r'\b(?:popraw|skoryguj|dopisz|uzupelnij|przepisz|przywroc)\b', value))
        analytic = True
    # A standalone description of the selection is a report. A destination
    # or an additional instruction can instead request a documentation edit.
    description = (r'opisz\s+(?:mi\s+)?(?:(?:ten|wybrany|wskazany|biezacy)\s+)?(?:artefakt|plik|moduł)'
                   r'|(?:stworz|utworz|przygotuj|sporzadz)\s+opis\s+'
                   r'(?:(?:tego|wybranego|wskazanego|biezacego)\s+)?(?:artefaktu|pliku|modułu)')
    if re.fullmatch(r'\s*(?:' + description + r')(?:\s+i\s+jego\s+(?:role|roli|działanie|działania|zaleznosci))?'
                    r'\s*[.!?]?\s*', value):
        analytic = True
    mode=('SOURCE_CHANGE' if mutation else 'ANALYSIS' if analytic else
          'DESIGN' if re.search(r'\b(?:zaplanuj|zaprojektuj|specyfikacja|design|plan)\b',value) else
          'DATA' if re.search(r'\b(?:oblicz|policz|calculate|compute|aggregate)\b',value) else 'SOURCE_CHANGE')
    return {'requested':'AUTO','mode':mode,'basis':'VERSIONED_GOAL_RULES;OPERATOR_MAY_OVERRIDE_BEFORE_LAUNCH',
            'policy':'WORK_PRODUCT_V1','reason':{'ANALYSIS':'Cel żąda oceny, objaśnienia lub raportu.',
                'SOURCE_CHANGE':'Cel żąda zmiany albo przyjęto domyślną pracę nad plikami; sprawdź przed uruchomieniem.',
                'DESIGN':'Cel żąda projektu lub planu.','DATA':'Cel żąda wyniku obliczeń lub danych.'}[mode]}
