"""Captured exact worker inputs, finite corrections and immutable old programs."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from lion_studio import development_input_negotiation as policy
from lion_studio.development_fleet import Overlay
from lion_studio.development_worker import worker_prompt_preflight,worker_input_contract
from lion_studio.store import ConflictError,digest

INCIDENT=json.loads((Path(__file__).parent/'fixtures/input_budget_incident_r16_9_19.json').read_text(encoding='utf-8'))


class InputNegotiationTests(unittest.TestCase):
    def test_exact_both_archived_orders_reproduce_old_rejection(self):
        for row in INCIDENT['exact_worker_inputs']:
            m=worker_prompt_preflight(Overlay(INCIDENT['source_baseline']),row['child'],row['order'])
            self.assertEqual(m['metrics'],row['preflight']['metrics'])
            self.assertEqual(m['reason'],'FLEET_WORKER_INPUT_BUDGET')
        self.assertEqual([r['preflight']['metrics']['characters'] for r in INCIDENT['exact_worker_inputs']],[9907,9894])

    def test_same_exact_inputs_fit_existing_transport_with_complete_required_spans(self):
        before=deepcopy(INCIDENT['source_baseline'])
        for row in INCIDENT['exact_worker_inputs']:
            child={**deepcopy(row['child']),'input_negotiation_contract':policy.contract()}
            m=worker_prompt_preflight(Overlay(before),child,row['order'])
            self.assertEqual(m['status'],'READY');self.assertLessEqual(m['metrics']['characters'],12000)
            self.assertEqual(m['source_coverage'],row['preflight']['source_coverage'])
            self.assertEqual(m['metrics']['source_characters'],row['preflight']['metrics']['source_characters'])
            self.assertEqual(sha256(m['prompt'].encode()).hexdigest(),m['prompt_sha256'])
            self.assertEqual(m['metrics']['provider_tokens'],'MEASURED_AT_RUNTIME_ADMISSION')
        self.assertEqual(INCIDENT['source_baseline'],before)

    def test_genuinely_oversized_full_input_preserves_obligation_instead_of_truncating(self):
        row=deepcopy(INCIDENT['exact_worker_inputs'][0]);child=row['child'];path=child['source_pins'][0]['path']
        text='/*'+('a'*16000)+'*/\n';pin=sha256(text.encode()).hexdigest()
        child.update(input_negotiation_contract=policy.contract(),source_pins=[{'path':path,'sha256':pin,'readonly':False}],
            source_requirements=[{'kind':'READ_RANGE','path':path,'sha256':pin,'start_line':1,'end_line':1,'reason':'Complete indivisible physical line.'}])
        from lion_studio.development_worker import intent_digest
        order={**row['order'],'intent_digest':intent_digest(child)}
        m=worker_prompt_preflight(Overlay({path:text}),child,order)
        self.assertEqual(m['status'],'DEFER');self.assertEqual(m['metrics']['source_characters'],len(text))
        self.assertGreater(m['metrics']['characters'],12000);self.assertEqual(m['reason'],'FLEET_WORKER_INPUT_BUDGET')

    def test_legacy_limit_remains_8000_and_new_transport_and_output_do_not_increase(self):
        old=worker_input_contract();new=worker_input_contract({'input_negotiation_contract':policy.contract()})
        self.assertEqual(old['initial_prompt_characters'],8000);self.assertEqual(new['initial_prompt_characters'],12000)
        self.assertEqual(new['transport_characters'],old['transport_characters']);self.assertEqual(new['revision_prompt_characters'],old['revision_prompt_characters'])
        self.assertEqual(policy.contract()['max_plan_corrections'],1)

    def test_contract_tampering_fails_instead_of_enabling_a_larger_prompt(self):
        run={'input_negotiation_contract':policy.contract()};run['input_negotiation_contract']['initial_prompt_characters']=30000
        with self.assertRaises(ConflictError):worker_input_contract(run)

    def test_correction_requests_have_distinct_stable_identity_and_review_is_unchanged(self):
        old={'id':'demo'};new={**old,'input_negotiation_contract':policy.contract(),'planning_repair_attempt':1}
        self.assertNotEqual(policy.request_id(old,'plan',0),policy.request_id(new,'plan',0))
        self.assertEqual(policy.request_id(old,'review',0),policy.request_id(new,'review',0))
        with self.assertRaises(ConflictError):policy.request_id({**old,'planning_repair_attempt':1},'plan',0)
        with self.assertRaises(ConflictError):policy.request_id({**new,'planning_repair_attempt':2},'plan',0)

    def test_archived_input_rejection_can_prepare_one_new_contract_but_unknown_outcome_cannot(self):
        run={'id':INCIDENT['id'],'state':'NEEDS_CAPABILITY','reason':'FLEET_WORKER_INPUT_BUDGET',
            'program':{'canonical_source_digest':'a'*64},'result':INCIDENT['plan_effective_proposal'],
            'worker_input_preflight':INCIDENT['worker_input_preflight']}
        self.assertIsNotNone(policy.upgrade_proof(run))
        self.assertIsNone(policy.upgrade_proof({**run,'state':'OUTCOME_UNKNOWN'}))
        self.assertIsNone(policy.upgrade_proof({**run,'input_negotiation_contract':policy.contract()}))

    def test_history_cannot_change_pins_goal_program_or_attempt_count(self):
        run={'input_negotiation_contract':policy.contract(),'description':'Goal','source_pins':[],
            'program':{'canonical_source_digest':'a'*64},'planning_repair_attempt':1}
        entry={'source_pins_digest':digest([]),'description_digest':digest('Goal'),'program_digest':'a'*64}
        entry['proof_digest']=digest(entry);run['planning_repair_history']=[entry];policy.assert_history(run)
        for field,value in [('description','Other'),('source_pins',[{'path':'other'}]),('planning_repair_attempt',0)]:
            with self.assertRaises(ConflictError):policy.assert_history({**run,field:value})


if __name__=='__main__':unittest.main()
