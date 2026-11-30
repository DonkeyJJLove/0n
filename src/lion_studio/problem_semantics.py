"""Application projection through the unchanged canonical Semantic Cloud types.

The canonical owner remains ai_platform. This adapter binds actual retained
inputs/briefs/observations to its existing non-effectful contracts; no source,
model result or diagram is promoted to current truth or execution authority.
"""
from dataclasses import asdict
from datetime import datetime
import json

from .holomosaic_envelope import CommunicationEnvelope
from ._vendor.lion_canonical.mission_intent import MissionIntent
from ._vendor.lion_canonical.query_plan import QueryPlan
from ._vendor.lion_canonical.rag_context_envelope import RagContextEnvelope, RagContextSource
from ._vendor.lion_canonical.semantic_scaffold import SemanticScaffoldIR, ScaffoldRelation
from .store import canonical, digest
from .problem_knowledge import current_source, source_evidence_identity

OWNER_HEAD = 'd367e47cf4f72e450cc212908b2cdfed14ceb805'
RETAINED_VIEW_CAPABILITIES = frozenset({'context.read', 'capability.discover',
                                      'verification.discover', 'decision_contract'})


def build(run):
    prefix = 'problem:' + digest(run['id'])[:20]
    references = {}
    def ref(kind, value, location=None):
        identifier = prefix + ':' + kind + ':' + digest(value)[:24]
        references[identifier] = {'kind': kind, 'content_digest': digest(value),
                                  'application_pointer': location, 'authority_effect': 'NONE'}
        return identifier
    goal_ref = ref('goal', run['goal'], '/goal')
    context_ref = ref('context', run['context'], '/context')
    goal_payload = {'goal': run['goal'], 'context_digest': run['context_digest'],
                    'criteria': run['criteria'], 'budget': run['budget']}
    mission_id = run.get('mission_id', 'mission-' + run['id'])
    created = run['created_at'].replace('+00:00', 'Z')
    envelope = CommunicationEnvelope.build(envelope_id=prefix + ':operator-envelope',
        sender_ref='urn:0n:operator', recipient_refs=['urn:0n:problem-adapter'],
        conversation_ref=None, mission_ref=mission_id,
        correlation_ref=prefix + ':correlation', causation_ref=None, causal_group_ref=prefix,
        payload_schema_ref='lion.studio-problem-input/v1', payload_ref=prefix + ':input',
        payload_digest=digest(goal_payload), created_at=created)
    intent = MissionIntent(intent_id=prefix + ':intent', mission_ref=mission_id,
        conversation_ref=None, source_envelope_ref=envelope.envelope_id,
        source_envelope_digest=envelope.envelope_digest, correlation_ref=prefix + ':correlation',
        causation_ref=None, causal_group_ref=prefix, intent_class='BOUNDED_PROBLEM_SOLVING',
        goal_ref=goal_ref, goal_digest=digest(run['goal']), required_capabilities=('STUDIO_TIGER_PROBLEM_LOOP',),
        constraints=('REGISTERED_OPERATIONS_ONLY', 'GLOBAL_BUDGET_FIXED', 'PROPOSAL_NE_AUTHORITY'),
        preconditions=('EXPLICIT_PROBLEM_START',), evidence_requirements=('OPERATION_OBSERVATION',),
        currentness_requirements=('SOURCE_PINS_BEFORE_EFFECT', 'MODEL_BINDING'),
        next_representation='QueryPlan').sealed()
    question_refs = tuple(ref('question', {'id': key, 'goal': node['goal']}, '/nodes/' + key)
                          for key, node in sorted(run['nodes'].items()) if node['state'] == 'OPEN') or (goal_ref,)
    query = QueryPlan(plan_id=prefix + ':query:' + digest(question_refs)[:20],
        mission_intent_ref=intent.intent_id, mission_intent_digest=intent.intent_digest,
        question_refs=question_refs, retrieval_semantics=('EXACT_REFERENCE_THEN_BOUNDED_RELEVANT_RANGE',),
        evidence_requirements=('SOURCE_PROVENANCE', 'EPISTEMIC_CLASS'),
        scope=(context_ref, 'source-root:' + run['source_root_binding']), budget_limit=run['budget']['max_steps'],
        stop_conditions=('GLOBAL_BUDGET_EXHAUSTED', 'RECONCILED_RESULT', 'EXPLICIT_DEFER'),
        currentness_requirements=('SOURCE_PINS_BEFORE_EFFECT',)).sealed()
    sources = [RagContextSource(source_ref=context_ref, content_digest=run['context_digest'],
        currentness='VERSIONED_STATIC', observed_at=created, available_at=created,
        provenance_refs=(envelope.envelope_id,))]
    factual_refs = []; seen_facts = set(); view_count = 0; view_capabilities = set(); stale_source_count = 0
    for index, observation in enumerate(run['observations']):
        if observation['epistemic_class'] not in {'OBS', 'ANCH'}: continue
        operation=observation['operation']; name=operation.get('capability'); result=observation['result']
        # Exact retained owner views teach navigation/schema, not another
        # independently observed fact. They remain in the original history.
        if name in RETAINED_VIEW_CAPABILITIES:
            view_count += 1; view_capabilities.add(name); continue
        if result.get('status') in {'FAILED', 'REJECTED_PROPOSAL'}: continue
        if name in {'source.read', 'source.search'} and not current_source(run,result):
            stale_source_count += 1; continue
        fact=source_evidence_identity(operation,result) or observation['fact_digest']
        if fact in seen_facts: continue
        seen_facts.add(fact)
        source_ref = ref('observation', fact, '/observations/' + str(index))
        observed = observation.get('observed_at', created).replace('+00:00', 'Z')
        sources.append(RagContextSource(source_ref=source_ref, content_digest=fact,
            currentness='VERSIONED_STATIC', observed_at=observed, available_at=observed,
            provenance_refs=('observer:' + digest(observation['observer']),)))
        factual_refs.append(source_ref)
    # Source replay references are deduplicated without counting them as new
    # independent anchors. A later timestamp alone does not invent a new fact.
    unique = {s.source_ref: s for s in sources}
    cutoff = max((s.available_at for s in unique.values()),
                 key=lambda value: datetime.fromisoformat(value.replace('Z', '+00:00')))
    context = RagContextEnvelope(envelope_id=prefix + ':retrieval:' + digest([query.plan_digest, list(unique)])[:20],
        query_plan_ref=query.plan_id, query_plan_digest=query.plan_digest,
        knowledge_release_ref='studio-problem-input-v1', retrieval_time=cutoff, input_cutoff=cutoff,
        sources=tuple(unique.values())).sealed()
    entities = {key: ref('entity', key, '/nodes/' + key.replace('~', '~0').replace('/', '~1')) for key in sorted(run['nodes'])}
    relations, hypotheses, counters, falsifiers, reasons = [], [], [], [], []
    for key, node in sorted(run['nodes'].items()):
        if node['parent'] is not None:
            relations.append(ScaffoldRelation(relation_id=ref('relation', [key, node['parent']]),
                subject_ref=entities[key], predicate='supports_goal', object_ref=entities[node['parent']],
                evidence_refs=(goal_ref,)))
    for index, brief in enumerate(run['briefs']):
        if 'value' not in brief: continue
        for field, target in (('hypothesis', hypotheses), ('counter_hypothesis', counters), ('falsifier', falsifiers)):
            if field not in brief['value']:continue
            target.append(ref(field.replace('_', '-'), [brief['step'], brief['value'][field]],
                              '/briefs/' + str(index) + '/value/' + field))
        if 'reason' in brief['value']:
            reasons.append(ref('decision-reason',[brief['step'],brief['value']['reason']],
                '/briefs/'+str(index)+'/value/reason'))
    artifacts = tuple(ref('candidate', {'id': key, 'digest': digest(value)}, '/artifacts/' + key)
                      for key, value in sorted(run['artifacts'].items()))
    scaffold = SemanticScaffoldIR(scaffold_id=prefix + ':scaffold:' + digest([run['step'], list(entities), hypotheses, factual_refs, artifacts])[:20],
        mission_intent_ref=intent.intent_id, mission_intent_digest=intent.intent_digest,
        query_plan_ref=query.plan_id, query_plan_digest=query.plan_digest,
        rag_context_ref=context.envelope_id, rag_context_digest=context.context_digest,
        entity_refs=tuple(entities.values()), relations=tuple(relations),
        gap_refs=tuple(entities[key] for key, n in sorted(run['nodes'].items()) if n['state'] == 'OPEN'),
        dependency_refs=tuple(r.relation_id for r in relations), constraint_refs=intent.constraints,
        hypothesis_refs=tuple(hypotheses), counter_hypothesis_refs=tuple(counters), falsifier_refs=tuple(falsifiers),
        unknown_refs=question_refs,
        capability_need_refs=tuple(entities[key] for key, n in sorted(run['nodes'].items()) if n['kind'] == 'CAPABILITY'),
        representation_candidates=artifacts, evidence_bindings=tuple(factual_refs), currentness_basis=(context_ref,),
        next_frontier=entities.get((run.get('pending') or {}).get('focus'), entities['root'])).sealed()
    payload = {'owner': 'DonkeyJJLove/ai_platform', 'owner_head': OWNER_HEAD,
        'input_payload': goal_payload,
        'communication_envelope': envelope.to_dict(), 'mission_intent': asdict(intent),
        'query_plan': asdict(query), 'rag_context': asdict(context), 'scaffold': asdict(scaffold),
        'reference_index': references,
        'model_decisions':{'reason_refs':reasons,
            'qualification':'INFER;UNSUPPLIED_HYPOTHESES_REMAIN_UNKNOWN;NOT_EVIDENCE_OR_AUTHORITY'},
        'retained_views': {'count':view_count,'capabilities':sorted(view_capabilities),
            'history_read':'/observations','qualification':'RETAINED_OWNER_VIEWS;NOT_INDEPENDENT_FACTUAL_ANCHORS'},
        'source_currentness': {'excluded_stale_count':stale_source_count,
            'qualification':'HISTORICAL_BYTES_RETAINED;ONLY_CURRENT_PINNED_SOURCE_BASIS_IS_FACTUAL'},
        'qualification': 'ACTUAL_CANONICAL_TYPES;APPLICATION_PROJECTION;RETAINED_VIEWS_NE_INDEPENDENT_EVIDENCE;NO_LIVE_TRUTH_OR_AUTHORITY'}
    from .problem_selection import perception
    selected=perception(run)
    if selected:
        payload['selected_artifact']=selected
    return json.loads(canonical(payload))
