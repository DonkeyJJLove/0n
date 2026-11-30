"""Failed amendment execution returns to acquisition, with no fake progress."""
from copy import deepcopy
import json,unittest
from pathlib import Path
from unittest.mock import patch
from lion_studio import problem_plan_revision as revision,problem_plan_feedback as feedback
from lion_studio import problem_plan_acquisition as acquisition,problem_delivery as delivery
from lion_studio import problem_kernel as kernel,problem_generation as generation,problem_context as context
from lion_studio.problem_solving import ProblemSolving
from lion_studio.store import digest

class PlanFeedbackTests(unittest.TestCase):
    def fixture(self):
        import test_problem_bound_plan_revision_r16_9_47 as old
        h=old.BoundPlanRevisionTests('runTest');self.addCleanup(h.doCleanups)
        original=ProblemSolving.prepare
        with patch.object(ProblemSolving,'prepare',lambda service,body:original(service,{**body,
                'coordination_policy':generation.POLICY,'delivery_mode':'SOURCE_CHANGE'})):
            host,service,models,state=h.state()
        (host.root/'a.js').write_text('export function calculate(x){return x+2;}')
        return host,service,models,state
    def reject(self,state):
        identifier='controlled-repair-'+str(len(state['calls']))
        call={'id':identifier,'purpose':'PLAN_REPAIR','plan_revision_contract':revision.bind(state)}
        state['calls'].append(call)
        body={'reason':'Unknown actual file owners require discovery.','changes':[
            {'row':'r0','set':{'kind':'IMPLEMENTATION','artifact_id':'implementation'},'unset':['paths']},
            {'row':'r1','set':{'kind':'IMPLEMENTATION','artifact_id':'implementation'},'unset':['paths']}]}
        op,compiled=revision.compile_response(state,call,json.dumps(body))
        bound=kernel.reserve_plan_revision(state,op,identifier);call['plan_revision_compilation']={**compiled,'operation_id':bound['id']}
        try:delivery.check_plan(state,bound)
        except ValueError as exc:reason=str(exc)
        else:raise AssertionError('A source-less SOURCE_CHANGE plan passed')
        kernel.settle(state,bound['id'],{'status':'FAILED','reason':reason},observer='deterministic:goal.revise')
        return call,body
    def test_executed_failure_is_present_without_another_plan_review_or_metadata_read(self):
        _,_,_,s=self.fixture();call,_=self.reject(s);value=revision.feedback(s)
        self.assertEqual(value['call_id'],call['id']);self.assertIn('PROBLEM_DELIVERY_REQUIRES_SOURCE_WORK',value['reason'])
        self.assertEqual(context.read(s,{'pointer':value['arguments_read']})['value']['obligations'][0]['id'],'original:work:0')
    def test_two_rejected_amendments_on_same_source_require_actual_acquisition(self):
        _,_,models,s=self.fixture();self.reject(s);self.assertFalse(acquisition.required(s))
        self.reject(s);before=deepcopy(s);self.assertTrue(acquisition.required(s));self.assertEqual(s,before)
        self.assertTrue(revision.bind(s)['input_acquisition']['required']);self.assertEqual(models.calls,[])
        self.assertEqual(s['source_effect'],'NONE')
    def test_metadata_aliases_or_plan_words_do_not_release_acquisition(self):
        _,_,_,s=self.fixture();self.reject(s);self.reject(s)
        for pointer in ['/problem/goal_agenda','/problem/goal_agenda/obligations/0/description','/input_context']:
            op={'capability':'context.read','arguments':{'pointer':pointer,'limit':30}}
            kernel.observe(s,op,context.read(s,op['arguments']),observer='deterministic:context.read')
            self.assertTrue(acquisition.required(s))
    def test_real_source_read_releases_only_control_gate_not_review_or_goal(self):
        _,service,_,s=self.fixture();self.reject(s);self.reject(s)
        op={'capability':'source.read','arguments':{'path':'a.js','limit':1500}}
        kernel.observe(s,op,service.tools.run(s,op),observer='deterministic:source.read')
        self.assertFalse(acquisition.required(s));self.assertFalse(s['goal_verified']);self.assertEqual(s['source_effect'],'NONE')
        self.assertEqual(s['model_plan_reviews'][s['goal_agenda']['plan_digest']]['verdict'],'REVISE')
    def test_reading_structural_index_does_not_pretend_to_deliver_another_body(self):
        _,service,_,s=self.fixture()
        op={'capability':'source.read','arguments':{'path':'a.js','limit':8}}
        row=kernel.observe(s,op,service.tools.run(s,op),observer='deterministic:source.read')
        self.reject(s);self.reject(s)
        op={'capability':'context.read','arguments':{'pointer':context.child('/observations',row['id'])+'/result/source_navigation/structure'}}
        kernel.observe(s,op,context.read(s,op['arguments']),observer='deterministic:context.read')
        self.assertTrue(acquisition.required(s))
    def test_bound_search_carrier_reaches_existing_search_owner(self):
        _,service,_,s=self.fixture();self.reject(s);self.reject(s)
        call={'id':'acquire-search','plan_revision_contract':revision.bind(s)}
        op,_=revision.compile_response(s,call,json.dumps({'source_search':{'path':'a.js','needle':'calculate'}}))
        bound=kernel.reserve_plan_revision(s,op,call['id'])
        self.assertEqual(bound['capability'],'source.search')
        result=service.tools.run(s,bound);kernel.settle(s,bound['id'],result,observer='deterministic:source.search')
        self.assertTrue(result['matches']);self.assertFalse(acquisition.required(s))
    def test_another_amendment_is_refused_until_a_new_source_body_is_acquired(self):
        _,_,_,s=self.fixture();self.reject(s);_,body=self.reject(s)
        call={'id':'third','plan_revision_contract':revision.bind(s)}
        with self.assertRaisesRegex(ValueError,'PROBLEM_PLAN_REPAIR_INPUT_REQUIRED'):
            revision.compile_response(s,call,json.dumps(body))
    def test_unknown_foreign_or_tampered_receipt_cannot_supply_failure_feedback(self):
        for change in ['fact','origin','plan','observer']:
            _,_,_,s=self.fixture();call,_=self.reject(s);row=s['observations'][-1]
            if change=='fact':row['result']['reason']='forged'
            elif change=='origin':row['operation']['origin']='MODEL'
            elif change=='plan':call['plan_revision_contract']['plan_digest']='f'*64
            else:row['observer']='model:SAAS'
            with self.subTest(change=change):self.assertEqual(feedback.failures(s),[])
    def test_data_product_keeps_its_existing_plan_semantics(self):
        _,_,_,s=self.fixture();s['delivery_mode']='DATA';self.reject_without_source_requirement(s)
    def reject_without_source_requirement(self,s):
        self.assertFalse(feedback.needs_source(s));op={'arguments':{'obligations':[
            {'id':'original:work:0','kind':'IMPLEMENTATION','artifact_id':'implementation','description':'Produce a data result'},
            {'id':'original:work:1','kind':'IMPLEMENTATION','artifact_id':'implementation','description':'Produce a second data result'}]}}
        delivery.check_plan(s,op)


class AcquiredMissionTests(unittest.TestCase):
    def test_two_failed_amendments_structure_lookup_source_read_then_real_complete_cycle(self):
        import test_cognitive_mission_r86 as cycle
        from lion_studio.cognitive_prompt import prompt_data
        original_prepare=ProblemSolving.prepare;original_submit=cycle.CognitiveBoundary.submit
        helper=cycle.CognitiveMissionTests('runTest');self.addCleanup(helper.doCleanups)
        reference='from style_owner import TARGET\ndef appearance():\n    return "compass"\n'
        seen=[];forced={'rejected':0,'index':False,'source':False}
        def prepare(service,body):return original_prepare(service,{**body,'delivery_mode':'SOURCE_CHANGE','version_control':'GIT_REVIEW_V1'})
        def submit(boundary,run,call):
            if call['purpose']=='PLAN_REPAIR'and forced['rejected']<2:
                forced['rejected']+=1
                answer={'reason':'The actual editable source owner is not yet confirmed.',
                    'changes':[{'row':'r0','set':{'kind':'IMPLEMENTATION','artifact_id':'implementation'},'unset':['paths']}]}
            elif call['purpose']=='PLAN_REPAIR'and not forced['index']:
                forced['index']=True;self.assertTrue(call['plan_revision_contract']['input_acquisition']['required'])
                packet=prompt_data(call['prompt']);self.assertIn('PROBLEM_DELIVERY_REQUIRES_SOURCE_WORK',str(packet['repair_feedback']))
                row=next(o for o in run['observations']if o['operation']['capability']=='source.read'and o['result'].get('path')=='compass.py')
                answer={'read':{'pointer':context.child('/observations',row['id'])+'/result/source_navigation/structure/source_refs'}}
            elif call['purpose']=='PLAN_REPAIR'and not forced['source']:
                forced['source']=True;self.assertTrue(call['plan_revision_contract']['input_acquisition']['required'])
                answer={'source_read':{'path':'style_owner.py','limit':1000}}
            else:return original_submit(boundary,run,call)
            seen.append(call['id']);boundary.calls.append(deepcopy(call))
            value={'status':'COMPLETED','answer':json.dumps(answer),'receipt':{'id':call['id'],'qualification':'CONTROLLED_MODEL_RESPONSE;NO_LIVE_INFERENCE'}}
            boundary.results[call['id']]=deepcopy(value);return value
        with patch.dict(cycle.ORIGINALS,{'compass.py':reference}),patch.object(ProblemSolving,'prepare',prepare),\
                patch.object(cycle.CognitiveBoundary,'submit',submit):
            host,service,models,start=helper.fixture(coordinator='SAAS')
            (host.root/'style_owner.py').write_text('TARGET="compass"\n')
            run,_=helper.drive(service,start)
        self.assertEqual(run['state'],'RESULT_READY',str(run.get('defer')))
        self.assertEqual(forced,{'rejected':2,'index':True,'source':True})
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(run['git_finalization']['state'],'COMPLETE')
        failed=[o for o in run['observations']if o['operation']['capability']=='goal.revise'and o['result']['status']=='FAILED']
        self.assertEqual(len(failed),2)
        checks=[o['result']['status']for o in run['observations']if o['operation']['capability']=='source.check']
        self.assertIn('FAIL',checks);self.assertIn('PASS',checks)
        self.assertEqual(models.worker_turns,2)
        self.assertTrue(any(o['operation']['capability']=='source.read'and o['result'].get('path')=='style_owner.py'for o in run['observations']))

if __name__=='__main__':unittest.main()
