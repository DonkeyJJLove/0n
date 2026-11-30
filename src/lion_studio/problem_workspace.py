"""One evolving source candidate and explicit, non-authoritative repair memory.

The owner binds the first candidate identity. Models select tasks and decide
when a complete candidate should be reviewed; a file edit is not a goal. This
module neither writes files nor closes an acceptance condition by inference.
"""
from copy import deepcopy
import difflib
from hashlib import sha256
from .store import digest

POLICY = 'SHARED_SOURCE_CANDIDATE_EXPLICIT_REVIEW_V1'


def outputs(state):
    """Names come from frozen artifact predicates, never language heuristics."""
    result = {}
    for criterion in state['criteria']:
        check = criterion.get('check', {}); path = check.get('path')
        if type(path) is not str or not path.startswith('/') or len(path) < 2: continue
        key = path[1:].split('/',1)[0].replace('~1','/').replace('~0','~')
        result.setdefault(key, {'id': key, 'present': key in state['artifacts'], 'checks': []})['checks'].append({
            'criterion_id': criterion['id'], 'path': path, 'predicate': deepcopy(check['predicate'])})
    return list(result.values())


def output_protocols(state):
    """Read representation requirements from frozen JSON pointers only.

    The registered source worker emits a SOURCE_CHANGES value containing
    `changes`. A required sibling value field cannot be emitted by that port.
    This observation never changes a goal, predicate, model plan or artifact.
    """
    data,source=set(),set()
    for criterion in state.get('criteria',[]):
        path=(criterion.get('check') or {}).get('path')
        if type(path) is not str or not path.startswith('/'):continue
        raw=path[1:].split('/')
        if len(raw)<3:continue
        # Reject malformed escape metadata without accessing any file/value.
        import re
        if any(re.search(r'~(?![01])',part) for part in raw):continue
        parts=[part.replace('~1','/').replace('~0','~') for part in raw]
        if not parts[0] or parts[1]!='value':continue
        (source if parts[2]=='changes' else data).add(parts[0])
    return {'data_output_ids':sorted(data),'source_changes_output_ids':sorted(source),
        'qualification':'FROZEN_POINTER_SHAPE;SOURCE_WORKER_VALUE_CHANGES_ONLY;NO_MODEL_OR_PREDICATE_VALUE_CLASSIFIER'}


def finish_ids(state):
    required = outputs(state)
    if any(not row['present'] for row in required): return []
    return [r['id'] for r in required] if required else list(state['artifacts'])


def require_identity(state, identifier):
    workflow = state.get('source_workflow')
    key = (workflow or {}).get('artifact_id')
    if key is not None and identifier != key:
        raise ValueError('PROBLEM_WORKING_CANDIDATE_ID: continue artifact_id=' + key +
            '; a new label would discard the existing implementation. Start a separate goal for a separate branch.')


def bind(state, identifier):
    require_identity(state, identifier)
    if state.get('source_workflow') is not None:
        state['source_workflow']['artifact_id'] = identifier


def record_original_delta(state, source):
    """Observe the working copy against its pinned original, never a new goal.

    Small projections are explicitly indexed; both complete texts remain with
    their existing owners. Relative requests refer to this ORIGINAL basis,
    not to the last successful worker transformation.
    """
    workflow = state.get('source_workflow')
    if not workflow or not workflow.get('artifact_id'): return
    key = workflow['artifact_id']; artifact = state['artifacts'][key]
    result = []
    for i, change in enumerate(artifact['value']['changes']):
        pin = state['candidate_source_bases'][key][change['path']]
        before = source.read(change['path'])['text'] if pin else ''
        if pin and sha256(before.encode()).hexdigest() != pin:
            raise ValueError('PROBLEM_WORKING_BASELINE_CHANGED')
        edits = deltas(before, change['content'])
        result.append({'path': change['path'], 'original_sha256': pin,
            'candidate_sha256': sha256(change['content'].encode()).hexdigest(),
            'edits': edits,
            'original_read': {'capability': 'source.read', 'arguments': {'path': change['path']}},
            'current_read': '/artifacts/' + key.replace('~','~0').replace('/','~1') + '/value/changes/' + str(i) + '/content'})
    workflow['original_delta'] = result


def feedback(state):
    """Always carry the actual critic's blockers, even after unrelated reads."""
    row = state.get('last_review')
    if not row: return None
    review = row['value']
    key = (state.get('source_workflow') or {}).get('artifact_id')
    current = state['artifacts'].get(key)
    # Required corrections and missing proof are never silently shortened.
    # Findings are observations, not automatically outstanding obligations.
    return {'call_id': row.get('call_id'), 'provider': row.get('provider', 'UNKNOWN'),
        'reviewed_candidate_digest': row.get('candidate_digest'),
        'applies_to_current_bytes': digest(current) == row.get('candidate_digest') if current else None,
        'verdict': review.get('verdict', 'UNCLASSIFIED'), 'summary': deepcopy(review.get('summary', '')),
        'blocking_issues': deepcopy(review.get('blocking_issues', [])), 'unverified': deepcopy(review.get('unverified', [])),
        'read': '/problem/last_review',
        'qualification': 'CRITIC_PROPOSAL;DISPUTE_WITH_EVIDENCE_OR_REPAIR;NOT_AN_EXECUTED_TEST'}


def view(state):
    workflow = state.get('source_workflow')
    if workflow is None: return None
    key = workflow.get('artifact_id'); artifact = state['artifacts'].get(key)
    if not key:
        planned=list(dict.fromkeys(row['artifact_id'] for row in
            (state.get('goal_agenda') or {}).get('obligations',[]) if
            row['kind']=='IMPLEMENTATION' and row.get('paths') and row.get('artifact_id')))
        return {'policy':POLICY,'artifact_id':None,
            'planned_artifact_id':planned[0] if len(planned)==1 else None,
            'planned_artifact_ids':planned,'state':'PLANNED_UNMATERIALIZED' if planned else 'NOT_PLANNED',
            'qualification':'MODEL_DERIVED_DESTINATION_ONLY;NO_CANDIDATE_BYTES_PINS_OR_EFFECT'}
    changes = (artifact or {}).get('value', {}).get('changes', [])
    from .problem_context import child, window
    from .problem_kernel import criteria_status
    delivery = deepcopy(workflow.get('last_delivery'))
    if delivery: delivery.pop('task', None)
    acceptance = criteria_status(state)
    ready = bool(acceptance) and all(c['status'] == 'PASS' for c in acceptance)
    return {'policy': POLICY, 'artifact_id': key,
        'candidate_digest': digest(artifact) if artifact else None,
        'paths': [{'path': c['path'], 'characters': len(c['content']),
                   'total_lines': max(1, len(c['content'].splitlines()))} for c in changes],
        'current_files': [{'path': c['path'], 'content': window(c['content'],
            child('/artifacts', key) + '/value/changes/' + str(i) + '/content', 1200),
            'basis': 'CURRENT_WORKING_DRAFT;ORIGINAL_DISK_READS_ARE_EARLIER_INPUTS'} for i,c in enumerate(changes[-4:], start=max(0,len(changes)-4))],
        'candidate_read': child('/artifacts', key),
        'comparison_basis': 'PINNED_ORIGINAL_BEFORE_THIS_MISSION;RELATIVE_GOALS_ARE_NOT_REAPPLIED_TO_EACH_DRAFT',
        'original_delta': window(workflow.get('original_delta', []), '/problem/source_workspace/original_delta', 3500),
        'last_delivery': delivery, 'acceptance': acceptance,
        'next': ('BOUND_CHECKS_PASS;SELECT_problem.finish_FOR_FULL_GOAL_REVIEW;DO_NOT_REPEAT_FINISHED_EDIT' if ready else
                'CONTINUE_MISSING_WORK_ON_SAME_ARTIFACT_ID;completion=CONTINUE_FOR_PARTIAL_TASK;'
                'completion=REVIEW_OR_problem.finish_FOR_COMPLETE_GOAL'),
        'qualification': 'WORKING_COPY;NOT_SOURCE_PUBLICATION_OR_GOAL_VERIFICATION'}


def deltas(before, after):
    """Lossless edits on original character coordinates, useful for minified code.

    Unchanged context is explicitly bounded. All changed bytes survive; if a
    large change cannot fit the provider envelope, normal preflight refuses it.
    """
    edits = []
    # Popular-token suppression bounds work on large repeated/minified tails.
    for tag, lo, hi, alo, ahi in difflib.SequenceMatcher(None, before, after, autojunk=True).get_opcodes():
        if tag == 'equal': continue
        edits.append({'start_offset': lo, 'end_offset': hi,
            'old_text': before[lo:hi], 'new_text': after[alo:ahi],
            'context_before': before[max(0, lo - 120):lo],
            'context_after': before[hi:hi + 120]})
    return edits


INSTRUCTION = ('DATA.source_workspace to JEDEN wspólny kandydat całego zadania. '
    'Żądania względne porównuj z przypiętym ORYGINAŁEM sprzed misji, nie z kolejnym szkicem. '
    'original_delta pokazuje rzeczywiste zmiany od oryginału: nie wykonuj tej samej transformacji ponownie na jej wyniku. '
    'Gdy artifact_id jest podane, używaj dokładnie tej tożsamości dla kolejnych workerów; '
    'nowa nazwa nie przenosi poprzednich zmian. Dziel pracę na konkretne podzadania obejmujące wszystkie części celu. '
    'source.worker wymaga completion=CONTINUE dla kroku częściowego lub REVIEW gdy całość będzie gotowa do oceny. '
    'Po CONTINUE zmiany są zachowane, ale nie uruchamia się recenzji całego celu. '
    'Gotowy wspólny kandydat może też wejść do oceny przez problem.finish. '
    'DATA.review_feedback zawiera uwagi ostatniego krytyka; napraw konkretny brak lub zdobądź kontrdowód, '
    'nie zaczynaj od nowej nazwy ani od źródeł już poznanych. '
    'source.search znajduje literalne symbole/selektory i dokładne zakresy także w długich liniach. '
    'source.read/source.search z artifact_id czyta szkic, bez artifact_id oryginał. '
    'Nie zgaduj numerów wierszy poza total_lines. source_context może być fragmentem: brak w nim kodu nie dowodzi braku w pliku. '
    'Opis zachowania, klasa CSS i komentarz TODO nie są implementacją działania ani dowodem testu.')

SAAS_INSTRUCTION = ('source_workspace.artifact_id wiąże wspólny szkic; kontynuuj ten sam id. '
    'Zmiany względne odnoszą się do przypiętego oryginału, nigdy do ostatniego szkicu; porównaj original_delta. '
    'source.worker: completion=CONTINUE dla części pracy, REVIEW dopiero dla całego celu. '
    'review_feedback to zachowane uwagi krytyka: popraw konkretny brak lub zdobądź kontrdowód. '
    'source.search znajduje literalne symbole i dokładne zakresy. source.read/search z artifact_id czyta szkic. '
    'Nie zgaduj wierszy ponad total_lines. Brak kodu we fragmencie nie dowodzi braku w pliku. '
    'TODO lub styl kursora nie zastępuje działania.')
