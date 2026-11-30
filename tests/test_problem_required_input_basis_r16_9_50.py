"""I47 retained candidate: stale draft read must not trigger another edit.

Historical owner receipts are controlled fixture input, not a mission replay.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from lion_studio import problem_agenda as agenda,problem_generation as gen,problem_input_view as inputs
from lion_studio import problem_kernel as kernel,problem_reconnaissance as recon
from lion_studio.problem_semantics import build
from lion_studio.problem_solving import ProblemSolving,capability_registration
from lion_studio.problem_tools import action_response_schema
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as loop


class RequiredInputBasisTests(unittest.TestCase):
    def actual(self):
        x=json.loads((Path(__file__).with_name('fixtures')/'problem_baseline_prerequisite_i47.json').read_text(encoding='utf-8'))
        state=deepcopy(x['state']);state['acceptance_policy']=agenda.POLICY
        consumer=next(o for o in state['observations'] if o['operation']['capability']=='source.worker'
            and o['result'].get('changed_paths')==['consumer.py'])
        index=next(i for i,o in enumerate(state['observations']) if o['operation']['capability']=='source.work_assessment'
            and o['operation']['arguments']['obligation_id']==consumer['operation']['arguments']['obligation_id'])
        # Reconstruct the actual prefix immediately after consumer review,
        # before diagnostics and the later repeated no-change workers.
        state['observations']=state['observations'][:index+1]
        self.assertEqual(state['observations'][-1]['result']['assessment']['value']['verdict'],'APPROVE')
        return x,state

    def private(self):
        x,historical=self.actual();h=loop.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        originals=deepcopy(x['original_sources'])
        self.assertTrue(all(sha256(text.encode()).hexdigest()==historical['source_pins'][p] for p,text in originals.items()))
        self.assertEqual(set(originals),{'api.py','consumer.py'})
        for p,text in originals.items():(h.root/p).write_bytes(text.encode())
        subject=deepcopy(historical['context']['subject']);subject['sources']=deepcopy(historical['context']['source_index'])
        h.owner.model=SimpleNamespace(fresh_subject=lambda ref,context:deepcopy(subject))
        service=ProblemSolving(h.owner,models=loop.Models([]),background=False)
        state=service.prepare({'id':'required-original-input','description':historical['goal'],
            'ref':historical['context']['selection'],'context':historical['context']['operator_context'],
            'acceptance_policy':agenda.POLICY,'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'criteria':[],'budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        for key in ('goal_agenda','model_plan_reviews','source_pins','observations','knowledge_ledger','source_workflow','artifacts','candidate_source_bases'):
            state[key]=deepcopy(historical[key])
        state['semantic_cloud']=build(state)
        return h,service,state,x

    def test_actual_required_input_precedes_diagnostic_and_reediting_an_approved_candidate(self):
        h,service,state,_=self.private();before=deepcopy(state)
        self.assertEqual(gen.focus(state)['mode'],'EVIDENCE_REPAIR')
        chosen=inputs.focus(state);self.assertEqual(chosen['obligation']['target'],'consumer.py')
        self.assertEqual(chosen['source_basis'],'PINNED_ORIGINAL')
        with patch.object(service,'_verification_call',side_effect=AssertionError('No diagnostic before ready required input')):
            call=service._prepare_call(deepcopy(state))
        self.assertEqual(call['role'],'Koordynator wejścia');self.assertNotIn('admission_failure',call)
        packet=prompt_data(call['prompt']);self.assertEqual(packet['input_focus'],chosen)
        self.assertNotIn('source.worker',packet['allowed_action_ids'])
        self.assertEqual(packet['goal'],state['goal']);self.assertEqual(packet['frozen_criteria'],state['criteria'])
        self.assertEqual(state,before);self.assertEqual(service.models.calls,[])

    def test_real_original_read_releases_only_source_input_and_survives_later_draft_edits(self):
        h,service,state,_=self.private();before=deepcopy(state['artifacts'])
        original=inputs.focus(state)['obligation'];self.assertEqual(next(r for r in agenda.view(state)['obligations'] if r['id']==original['id'])['status'],'UNKNOWN')
        op={'capability':'source.read','arguments':{'path':'consumer.py','limit':4000}}
        result=service.tools.run(state,op);kernel.observe(state,op,result,observer='deterministic:source.read')
        self.assertEqual(next(r for r in agenda.view(state)['obligations'] if r['id']==original['id'])['status'],'OBSERVED')
        self.assertEqual(state['artifacts'],before);self.assertFalse(agenda.closure(state)['ready'])
        state['artifacts']['implementation']['value']['changes'][0]['content']+='\n'
        self.assertEqual(next(r for r in agenda.view(state)['obligations'] if r['id']==original['id'])['status'],'OBSERVED')
        self.assertEqual((h.root/'consumer.py').read_bytes(),result['content'].encode())
        self.assertEqual(state['source_effect'],'NONE');self.assertEqual(service.models.calls,[])

    def test_original_input_generation_port_omits_draft_identity_in_display_and_actual_grammar(self):
        _,service,state,_=self.private();selected=inputs.focus(state)
        _,packet=inputs.packet(state,{},selected,'LOCAL',capability_registration(state)['current_role_allowed_ids'])
        generated=action_response_schema(allowed_ids=packet['allowed_action_ids'],focus_ids=['root'],strict_carrier=True)
        actual=recon.constrain_read_grammar(generated,packet)
        for option in actual['properties']['operation']['oneOf']:
            if option['properties']['capability']['enum'][0] in {'source.read','source.search'}:
                self.assertNotIn('artifact_id',option['properties']['arguments']['properties'])
        self.assertNotIn('artifact_id',packet['interfaces']['source.read'])
        self.assertNotIn('artifact_id',packet['interfaces']['source.search'])

    def test_new_file_input_keeps_current_candidate_read_without_creating_an_original(self):
        h,service,state,_=self.private();source=inputs.focus(state)['obligation']
        changed=deepcopy(source);changed['target']='new_module.py'
        agenda.revise(state,{'reason':'Controlled new-source input graph','obligations':[changed]})
        plan=state['goal_agenda']['plan_digest'];state['model_plan_reviews'][plan]={
            'plan_digest':plan,'epistemic_class':'INFER','authority_effect':'NONE','execution_effect':'NONE','verdict':'ACCEPT'}
        state['source_pins']['new_module.py']=None
        state['candidate_source_bases']['implementation']['new_module.py']=None
        state['artifacts']['implementation']['value']['changes'].append({'path':'new_module.py','content':'VALUE = 1\n'})
        selected=inputs.focus(state);self.assertEqual(selected['source_basis'],'CURRENT_CANDIDATE')
        _,packet=inputs.packet(state,{},selected,'LOCAL',capability_registration(state)['current_role_allowed_ids'])
        grammar=recon.constrain_read_grammar(action_response_schema(allowed_ids=packet['allowed_action_ids'],focus_ids=['root'],strict_carrier=True),packet)
        port=next(o for o in grammar['properties']['operation']['oneOf'] if o['properties']['capability']['enum']==['source.read'])
        self.assertIn('artifact_id',port['properties']['arguments']['properties'])
        op={'capability':'source.read','arguments':{'path':'new_module.py','artifact_id':'implementation','limit':4000}}
        result=service.tools.run(state,op);kernel.observe(state,op,result,observer='deterministic:source.read')
        self.assertEqual(result['content'],'VALUE = 1\n');self.assertFalse((h.root/'new_module.py').exists())
        self.assertEqual(state['source_effect'],'NONE')

    def test_unassigned_diagnostic_stays_unassigned_until_real_bound_check_after_input_read(self):
        h,service,state,x=self.private();before=deepcopy(state['artifacts'])
        diagnostic=next(o for o in x['state']['observations'] if o['operation']['capability']=='source.check' and o['result']['status']=='PASS')
        self.assertNotIn('goal_evidence_binding',diagnostic['operation'])
        state['observations'].append(deepcopy(diagnostic))
        self.assertFalse(agenda.closure(state)['ready'])
        op={'capability':'source.read','arguments':{'path':'consumer.py','limit':4000}}
        kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.read')
        ids=[r['id'] for r in state['goal_agenda']['obligations'] if r['kind']=='EVIDENCE']
        args=deepcopy(diagnostic['operation']['arguments']);args['obligation_ids']=ids
        self.assertIsNotNone(kernel.reserve(state,loop.brief('source.check',args)))
        state=service._operate(state)['run']
        observed=next(o for o in reversed(state['observations']) if o['operation']['capability']=='source.check'
            and o['operation']['arguments'].get('obligation_ids')==ids)
        self.assertEqual(observed['result']['status'],'PASS');self.assertIn('goal_evidence_binding',observed['operation'])
        self.assertTrue(agenda.closure(state)['ready']);self.assertEqual(state['artifacts'],before)
        self.assertEqual(state['source_effect'],'NONE','Final independent review and publication remain separate')
        self.assertEqual(state['pending']['capability'],'problem.finish')


if __name__=='__main__':unittest.main()
