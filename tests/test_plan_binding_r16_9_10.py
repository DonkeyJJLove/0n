"""Fresh plan notation remains bound to its immutable phase observation."""
from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_fleet_r16_7 as fixture
from lion_studio.development_fleet import FleetWorkflow
from lion_studio.development_plan_format import PLAN_CODEC_POLICY,decode_plan,plan_codec_contract
from lion_studio.store import ConflictError,digest


class PlanBindingR16910Tests(unittest.TestCase):
    setUp=fixture.FleetTests.setUp
    invoke=fixture.FleetTests.invoke
    wait_for=fixture.FleetTests.wait_for
    ready=fixture.FleetTests.ready

    def accepted(self):
        run=self.ready()
        text=json.dumps(self.owner.plan_factory({}),ensure_ascii=False)
        raw,effective,receipt=decode_plan(text,run)
        receipt.update(response_digest=sha256(text.encode()).hexdigest(),exchange_id='captured-exchange')
        run.update(raw_response=text,plan_proposal=raw,plan_effective_proposal=effective,
            plan_format=receipt,result=effective,result_digest=digest(effective),
            tasks={t['id']:{'spec':deepcopy(t),'state':'QUEUED'} for t in effective['worker_tasks']})
        observed={'state':'PASS','result':self.service.fleet.plan_observation(run,effective)}
        return run,observed

    def owner_snapshot(self,observed):
        return SimpleNamespace(snapshot=lambda identifier:{'phases':[{'phase_id':'SAAS_PLAN','result':observed}]})

    def test_fresh_program_declares_codec_contract_and_bound_input_notation(self):
        run=self.ready()
        self.assertEqual(run['plan_codec_policy'],PLAN_CODEC_POLICY)
        self.assertEqual(run['plan_codec_contract'],plan_codec_contract())
        self.assertEqual(run['planning_data']['plan_codec_contract'],plan_codec_contract())
        self.assertIn('PLAN_CODEC_CONTRACT',run['program']['canonical_source'])
        self.assertIn('LPCL_VERSION=1.2',run['program']['canonical_source'])
        self.assertIn('source_requirements jest OBOK order',run['plan_instruction_snapshot']['text'])
        self.service._current(run)
        self.assertEqual(self.local_calls,[])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_maximum_identity_decomposition_final_call_fits_unchanged_production_hub(self):
        from lion_studio.store import canonical
        from lion_studio.development_context_receipts import POLICY as RECEIPTS
        self.ready()
        run=self.service.prepare({'id':'d'*100,'description':'Dodaj komentarz do istniejącego kodu.',
            'execution_mode':'IMPLEMENT','ref':{'kind':'SOURCE_FILE','id':'core.py'},
            'planning_strategy':'DECOMPOSE_REQUIRED_CONTEXT'})['run']
        fleet=self.service.fleet
        calls=fleet.sequence_calls(run,'plan',fleet.instruction_for(run),run['planning_data'],fleet.schema_for(run))
        call=calls[-1];index=len(calls)-1
        conversation=self.broker.conversation('Maximum supported mission identity')
        exchange=self.broker.plan({'request_id':'request-'+run['id']+'-fleet-plan-'+str(index),
            'conversation_id':conversation['id'],'message':call['text'],'route':'SAAS','role':'MODEL',
            'source':{'communication':{'mission_id':run['program']['mission_id'],'session_id':'session-'+run['id'],
                'fleet_ref':run['id']+':fleet','stage':'plan','sequence_index':index,'context_receipt_policy':RECEIPTS}},
            'artifacts':[{'id':'ports-and-contract','media_type':'application/json',
                'content':canonical({'input':{'message':call['text']},'output_schema':call['schema']})}]})
        self.assertLessEqual(len(exchange['payload']),7000)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),0)
        self.assertEqual(self.local_calls,[])

    def test_current_accepted_output_recomputes_receipt_and_owner_phase(self):
        run,observed=self.accepted()
        with patch.object(self.service.fleet,'mission_for',return_value=self.owner_snapshot(observed)):
            self.service._current(run)
        self.assertEqual(self.local_calls,[])

    def test_deleted_evidence_never_bypasses_accepted_plan_validation(self):
        run,observed=self.accepted()
        for key in ('raw_response','plan_proposal','plan_effective_proposal','plan_format'):
            with self.subTest(key=key):
                changed=deepcopy(run);changed.pop(key)
                with patch.object(self.service.fleet,'mission_for',return_value=self.owner_snapshot(observed)),self.assertRaises((ValueError,ConflictError)):
                    self.service._current(changed)
        changed=deepcopy(run)
        for key in ('result','plan_proposal','plan_effective_proposal','plan_format'):changed.pop(key)
        with self.assertRaisesRegex(ConflictError,'FLEET_PLAN_CODEC_EVIDENCE_REQUIRED'):
            self.service.fleet.assert_plan_contract(changed)

    def test_self_consistent_replacement_cannot_replace_the_observed_saas_plan(self):
        run,observed=self.accepted();changed=deepcopy(run)
        value=deepcopy(run['plan_proposal']);value['worker_tasks'][0]['order']['instruction']='Different source change.'
        text=json.dumps(value,ensure_ascii=False)
        raw,effective,receipt=decode_plan(text,changed)
        receipt.update(response_digest=sha256(text.encode()).hexdigest(),exchange_id='replacement-exchange')
        changed.update(raw_response=text,plan_proposal=raw,plan_effective_proposal=effective,
            plan_format=receipt,result=effective,result_digest=digest(effective),
            tasks={t['id']:{'spec':deepcopy(t),'state':'QUEUED'} for t in effective['worker_tasks']})
        with patch.object(self.service.fleet,'mission_for',return_value=self.owner_snapshot(observed)),self.assertRaisesRegex(ConflictError,'FLEET_PLAN_OWNER_OBSERVATION_CHANGED'):
            self.service._current(changed)

    def test_result_digest_and_phase_state_are_required_independently(self):
        run,observed=self.accepted()
        changed=deepcopy(run);changed['result_digest']='0'*64
        with self.assertRaisesRegex(ConflictError,'FLEET_PLAN_RESULT_DIGEST_CHANGED'):
            self.service.fleet.assert_plan_contract(changed)
        for result in (None,{'state':'WAITING','result':observed['result']},{'state':'PASS','result':{'result_digest':run['result_digest']}}):
            with self.subTest(result=result),patch.object(self.service.fleet,'mission_for',return_value=self.owner_snapshot(result)),self.assertRaisesRegex(ConflictError,'FLEET_PLAN_OWNER_OBSERVATION_CHANGED'):
                self.service.fleet.assert_plan_contract(run)

    def test_worker_specs_and_result_presence_cannot_diverge_from_accepted_plan(self):
        run,observed=self.accepted()
        for mutation in ('instruction','missing_result','extra_task'):
            with self.subTest(mutation=mutation):
                changed=deepcopy(run)
                if mutation=='instruction':changed['tasks']['t1']['spec']['order']['instruction']='Unobserved work.'
                elif mutation=='missing_result':changed.pop('result')
                else:changed['tasks']['other']=deepcopy(changed['tasks']['t1'])
                with self.assertRaises(ConflictError):self.service.fleet.assert_plan_contract(changed)

    def test_worker_preflight_gap_keeps_observed_plan_available_for_explicit_successor(self):
        from test_upgrade_r16_8_fleet import VersionedFleetTests
        text='def huge():\n'+''.join('    value_'+str(i)+' = '+repr('must keep complete '*6)+'\n' for i in range(140))
        (self.root/'core.py').write_text(text,encoding='utf-8')
        run=self.ready()
        self.owner.plan_factory=lambda data:VersionedFleetTests.task_plan(self,run,requirements=[{
            'kind':'READ_RANGE','path':'core.py','symbol':'huge','reason':'Complete existing function body.'}])
        fixture.FleetTests.start(self,run)
        result=fixture.FleetTests.until(self,run['id'],{'NEEDS_CAPABILITY','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN','BLOCKED'})
        self.assertEqual(result['state'],'NEEDS_CAPABILITY',result.get('reason'))
        self.assertEqual(result['worker_stage'],'CONTEXT_PREFLIGHT')
        self.assertEqual(result['reason'],'FLEET_WORKER_INPUT_BUDGET')
        self.service._current(result)
        self.assertEqual(self.local_calls,[])
        self.assertEqual((self.root/'core.py').read_text(),text)

    def test_policy_removal_or_change_cannot_restore_legacy_parser_under_fresh_program(self):
        run=self.ready()
        for keys in (('plan_codec_policy',),('plan_codec_contract',),('plan_codec_policy','plan_codec_contract')):
            with self.subTest(keys=keys):
                changed=deepcopy(run)
                for key in keys:changed.pop(key)
                with self.assertRaises(ConflictError):self.service._current(changed)
        changed=deepcopy(run);changed['plan_codec_contract']['external_send_count']=True
        with self.assertRaises(ConflictError):self.service._current(changed)

    def test_legacy_context_has_no_codec_field_or_new_currentness_requirement(self):
        from lion_studio.development_fleet import compile_outline_recovery_program
        run=self.ready();legacy=deepcopy(run)
        for key in ('plan_codec_policy','plan_codec_contract'):legacy.pop(key)
        context=FleetWorkflow.worker_context(legacy)
        self.assertNotIn('plan_codec_policy',context);self.assertNotIn('plan_codec_contract',context)
        legacy['program']['binding']['context_digest']=digest(context)
        FleetWorkflow.assert_worker_contract(legacy)
        generation={'id':'legacy-1699','mission_id':'mission-legacy-1699','epoch':1,
            'context_digest':digest(context),'criteria_digest':'a'*64,'budget':legacy['budget'],
            'worker_output_policy':legacy['worker_output_policy'],'worker_output_contract':legacy['worker_output_contract']}
        old=compile_outline_recovery_program(generation)
        self.assertNotIn('PLAN_CODEC_CONTRACT',old['canonical_source'])
        fresh=compile_outline_recovery_program({**generation,'plan_codec_policy':PLAN_CODEC_POLICY,'plan_codec_contract':plan_codec_contract()})
        self.assertIn('PLAN_CODEC_CONTRACT',fresh['canonical_source'])
        self.assertEqual(old['binding']['budget'],fresh['binding']['budget'])


if __name__=='__main__':unittest.main()
