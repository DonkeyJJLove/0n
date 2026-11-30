"""Finite role delivery and explicit worker choice, with real private owners.

Controlled model choices test mechanics; they do not attest model quality.
"""
from copy import deepcopy
from unittest.mock import patch
import json,unittest
from lion_studio import problem_agenda as agenda,problem_kernel as kernel
from lion_studio import problem_generation as generation,problem_work_review as review
from lion_studio import problem_provider_strategy as strategy,problem_saas_roles as roles
from lion_studio.problem_solving import ProblemSolving
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest,ConflictError
import test_problem_loop_r16_9_24 as loop
import test_problem_bound_plan_revision_r16_9_47 as revisions
import test_problem_work_review_r16_9_50 as work_fixtures


class CooperationTests(unittest.TestCase):
    def service(self):
        h=loop.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        return h,h.service([])

    def planned(self):
        helper=revisions.BoundPlanRevisionTests('runTest');self.addCleanup(helper.doCleanups)
        h,s,models,state=helper.state();state['coordination_policy']=generation.POLICY
        state['coordinator']='SAAS';state['review_provider']='SAAS'
        state['context']['construction_contract']={'source_pin':{'path':'contract.json','sha256':'a'*64},
            'rules':['Owner rule '+str(i)+' retain the complete model goal and current source.'for i in range(60)]}
        state['context']['operator_context']={'literal':'Preserve this operator context exactly. Łódź 🌌'}
        return s,state

    def work(self):
        h=work_fixtures.WorkReviewTests('runTest');self.addCleanup(h.doCleanups)
        state,work,attempt,tools=h.fixture()
        state.setdefault('events',[])
        return h,state,work,attempt,tools

    def test_new_saas_generation_uses_coordinator_worker_choice(self):
        _,s=self.service()
        body={'id':'saas-choice','description':'Use the real reference to change the selected UI',
            'acceptance_policy':agenda.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordination_policy':generation.POLICY,'coordinator':'SAAS'}
        value=s.prepare(body)['run'];self.assertEqual(value['work_dispatch_policy'],'COORDINATOR_WORK_V1')
        self.assertEqual(value['default_worker_provider'],'LOCAL')
        explicit=s.prepare({**body,'id':'explicit','work_dispatch_policy':'DECLARED_SOURCE_WORK_V1'})['run']
        self.assertEqual(explicit['work_dispatch_policy'],'DECLARED_SOURCE_WORK_V1')

    def test_local_and_historical_programs_keep_their_original_dispatch(self):
        _,s=self.service()
        value=s.prepare({'id':'local-choice','description':'Build the file','acceptance_policy':agenda.POLICY,
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','coordinator':'LOCAL'})['run']
        self.assertEqual(value['work_dispatch_policy'],'DECLARED_SOURCE_WORK_V1')

    def test_complete_plan_fits_saas_with_literal_operator_input_and_unread_owner_rules(self):
        s,state=self.planned();state['model_plan_reviews']={}
        with patch.object(s,'_current'):
            call=s._plan_review_call(state)
        self.assertEqual(call['provider'],'SAAS');self.assertEqual(call['purpose'],'PLAN_REVIEW')
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        data=prompt_data(call['prompt'])
        self.assertEqual(data['goal'],state['goal']);self.assertEqual(data['input_context']['operator_context'],state['context']['operator_context'])
        self.assertEqual(data['input_context']['construction_contract']['read'],'/input_context/construction_contract')
        self.assertNotIn('input_routing',state)

    def test_repair_stays_on_saas_and_keeps_exact_current_row_binding(self):
        s,state=self.planned()
        with patch.object(s,'_current'):call=s._plan_review_call(state)
        self.assertEqual(call['purpose'],'PLAN_REPAIR');self.assertEqual(call['provider'],'SAAS')
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(call['plan_revision_contract']['plan_digest'],state['goal_agenda']['plan_digest'])
        self.assertIn('repair_port',prompt_data(call['prompt']))

    def test_large_operator_literal_is_refused_without_silent_local_handoff(self):
        s,state=self.planned();state['context']['operator_context']={'literal':'original '*2000}
        with patch.object(s,'_current'):call=s._plan_review_call(state)
        self.assertIn('admission_failure',call)
        self.assertEqual(state['calls'],[])
        self.assertFalse(any(r.get('to')=='LOCAL'for r in state.get('input_routing',[])))

    def test_indexed_plan_preserves_all_scopes_predicates_and_dependency_edges(self):
        value={'goal':'literal','frozen_criteria':[{'id':'criterion'}],
            'input_context':{},'derived_plan':{'columns':['description','paths','check','kind'],
            'rows':[['long meaning',['component.css'],{'op':'equals'},'IMPLEMENTATION']],
            'dependencies':{'0':[1]}}}
        state={'context':{'operator_context':{'literal':'same'}}};before=deepcopy(value)
        projected=roles.plan_review(state,value,9)
        self.assertEqual(value,before);self.assertEqual(projected['derived_plan']['dependencies'],{'0':[1]})
        self.assertEqual(projected['derived_plan']['rows'][0],[['component.css'],{'op':'equals'},'IMPLEMENTATION'])
        self.assertEqual(projected['derived_plan']['meanings_read'],'/problem/goal_agenda/obligations')

    def test_repeated_postimages_are_factored_without_losing_any_changed_coordinate(self):
        windows=[{'path':'component.css','sha256':'a'*64,'content_read':'/artifacts/a/value/changes/0/content',
            'changed_start':i,'changed_end':i+1,'start_offset':0,'end_offset':300,'content':'x'*300,'complete_file':False}
            for i in range(18)]
        supplied={'goal':'same','operator_context':{'literal':'same'},'current_candidate_windows':windows}
        value=roles.work_review({},supplied)
        self.assertEqual(len(value['current_candidate_windows']),1)
        group=value['current_candidate_windows'][0]
        self.assertEqual(len(group['windows']),1);self.assertEqual(group['changed_regions'],[[i,i+1]for i in range(18)])
        self.assertEqual(group['windows'][0]['content'],'x'*300);self.assertEqual(supplied['current_candidate_windows'],windows)

    def test_intermediate_critic_can_read_current_bytes_without_creating_an_opinion(self):
        _,s=self.service();_,state,work,attempt,_=self.work()
        state['work_dispatch_policy']='COORDINATOR_WORK_V1'
        call={'id':'critic-read','provider':'SAAS','work_review_binding':review.binding(state,work,attempt)}
        root='/artifacts/'+work['artifact_id']+'/value/changes/0/content'
        step=state['step'];before=deepcopy(state['artifacts'])
        s._accept_work_review(state,{'answer':json.dumps({'read':{'pointer':root,'offset':0,'limit':100}})},call)
        self.assertEqual(state['pending']['capability'],'context.read')
        self.assertEqual(state['step'],step+1);self.assertEqual(state['artifacts'],before)
        self.assertFalse(state['source_workflow'].get('work_assessments'))
        self.assertNotIn('last_review',state)

    def test_late_critic_read_does_not_retarget_a_changed_candidate(self):
        _,s=self.service();_,state,work,attempt,_=self.work()
        call={'id':'critic-read','provider':'SAAS','work_review_binding':review.binding(state,work,attempt)}
        state['artifacts'][work['artifact_id']]['value']['changes'][0]['content']+='changed'
        with self.assertRaises(ConflictError):s._accept_work_review(state,{'answer':'{"read":{"pointer":"/artifacts"}}'},call)
        self.assertIsNone(state['pending'])

    def test_read_cannot_turn_into_an_effect_or_bypass_the_step_budget(self):
        _,state,_,_,_=self.work()
        with self.assertRaisesRegex(ValueError,'READ_CAPABILITY'):
            kernel.reserve_work_review_read(state,{'capability':'source.worker','arguments':{}},'critic')
        state['step']=state['budget']['max_steps']
        self.assertIsNone(kernel.reserve_work_review_read(state,{'capability':'context.read','arguments':{'pointer':'/artifacts'}},'critic'))
        self.assertEqual(state['state'],'DEFERRED')

    def test_candidate_gap_returns_to_coordinator_without_rejecting_the_plan(self):
        _,state,work,attempt,_=self.work();state['work_dispatch_policy']='COORDINATOR_WORK_V1'
        review.retain(state,review.binding(state,work,attempt),{'verdict':'REJECT','summary':'Incomplete delivery',
            'findings':[],'blocking_issues':['Missing this work behavior'],'unverified':[]},call_id='critic',provider='SAAS')
        from lion_studio.problem_plan_review import execution_obstacles
        self.assertEqual(execution_obstacles(state),[])
        selected=generation.focus(state)
        self.assertIsNotNone(selected['work_assessment']);self.assertEqual(selected['work']['id'],work['id'])
        self.assertFalse(agenda.closure(state)['ready'])

    def test_provider_experience_is_scoped_and_never_turns_opinion_into_quality_or_authority(self):
        state={'calls':[{'id':'a','provider':'SAAS','purpose':'REASON','status':'COMPLETED','duration_seconds':20},
            {'id':'b','provider':'LOCAL','purpose':'SOURCE_WORKER','status':'COMPLETED','duration_seconds':3,
             'proposal_status':'REJECTED_PROPOSAL'}],
            'local_runtime_binding':{'binding_digest':'b'*64},'source_workflow':{'work_assessments':{
            'x':{'provider':'LOCAL','value':{'verdict':'REJECT'}}}}}
        original=deepcopy(state);value=strategy.view(state);small=strategy.compact(state)
        self.assertEqual(value['providers'][1]['mean_response_seconds'],3)
        self.assertEqual(value['providers'][1]['work_opinions'],{'REJECT':1})
        self.assertNotIn('quality_score',value);self.assertEqual(state,original)
        self.assertEqual(small['experience_digest'],digest(value));self.assertIn('NOT_QUALITY',small['qualification'])

    def test_coordinator_prompt_exposes_explicit_provider_choice_and_observed_experience(self):
        from lion_studio.problem_solving import model_projection
        s,state=self.planned()
        (s.o.root/'a.js').write_text('const value=1;\n')
        op={'capability':'source.read','arguments':{'path':'a.js'}}
        kernel.observe(state,op,s.tools.run(state,op),observer='deterministic:source.read')
        s.tools.run(state,{'capability':'goal.inspect','arguments':{'plan_digest':state['goal_agenda']['plan_digest'],
            'verdict':'ACCEPT','assessment':'Controlled plan opinion.'}})
        state['coordinator']='SAAS';state['reasoning_provider']='SAAS';state['work_dispatch_policy']='COORDINATOR_WORK_V1'
        with patch.object(s,'_current'):
            call=s._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
                instruction='Choose one bounded step',data=model_projection(state),allow_input_handoff=True)
        self.assertNotIn('admission_failure',call)
        self.assertEqual(call['provider'],'SAAS');self.assertLessEqual(call['transport_preflight']['characters'],7000)
        data=prompt_data(call['prompt']);self.assertIn('provider_strategy',data)
        self.assertEqual(data['provider_strategy']['read'],'/problem/provider_strategy')
        self.assertIn('source.worker',data['allowed_action_ids'])
        self.assertIn('Supply context_refs',call['prompt'])

    def test_local_worker_receives_literal_reference_without_write_scope_expansion(self):
        from lion_studio import problem_worker as worker
        h,s=self.service();(h.root/'target.css').write_bytes(b'.panel { color: red; }\n')
        (h.root/'reference.css').write_bytes(b'.compass { color: blue; }\n')
        state=s.prepare({'id':'reference-work','description':'Match target color to reference',
            'coordinator':'SAAS','acceptance_policy':agenda.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordination_policy':generation.POLICY,'publish_sources':False})['run']
        state=s.start({'id':state['id'],'expected_digest':state['digest']})['run']
        for name in ['target.css','reference.css']:
            op={'capability':'source.read','arguments':{'path':name}}
            kernel.observe(state,op,s.tools.run(state,op),observer='deterministic:source.read')
        source=next(o for o in state['observations']if o['operation'].get('arguments',{}).get('path')=='reference.css')
        key='implementation'
        agenda.plan(state,{'obligations':[{'id':'work','kind':'IMPLEMENTATION','description':'Match reference color',
            'artifact_id':key,'paths':['target.css']}]})
        op={'capability':'source.worker','arguments':{'provider':'LOCAL','artifact_id':key,'obligation_id':'work',
            'task':'Use the literal reference to change only target color','sources':[{'path':'target.css','selection':'CURRENT_FILE'}],
            'context_refs':['/observations/'+source['id']+'/result/content'],'completion':'CONTINUE'}}
        bound=worker.capture(state,op,h.owner.source)
        data=worker.task_data(state,op,bound)
        self.assertEqual(list(data['refs'].values()),['.compass { color: blue; }\n'])
        self.assertEqual([row['path']for row in bound['files']],['target.css'])
        self.assertEqual((h.root/'reference.css').read_text(),'.compass { color: blue; }\n')

    def test_read_carrier_rejects_duplicate_fields_and_mixed_verdict(self):
        from lion_studio import problem_review
        with self.assertRaisesRegex(ValueError,'DUPLICATE_KEY'):
            problem_review.decode_value('{"read":{},"read":{}}')
        _,s=self.service();_,state,work,attempt,_=self.work()
        call={'id':'critic','provider':'SAAS','work_review_binding':review.binding(state,work,attempt)}
        s._accept_work_review(state,{'answer':'{"read":{"pointer":"/artifacts"},"verdict":"APPROVE"}'},call)
        self.assertIsNone(state['pending'])
        self.assertFalse(next(iter(state['source_workflow']['work_assessments'].values()))['approved_for_work_candidate'])

    def test_role_requested_literal_read_is_kept_while_earlier_intake_tail_is_indexed(self):
        from lion_studio.problem_context import child
        result={'status':'OBSERVED','content':'exact code — not a summary'}
        row={'id':'read-1','operation':{'capability':'source.read','origin':'BOUND_PLAN_REVISION_PROTOCOL'},'result':result}
        value={'latest_tool_result':{'read':child('/observations',row['id'])+'/result',
            'result_digest':digest(result),'capability':'source.read','result':deepcopy(result)}}
        state={'observations':[row]}
        self.assertEqual(roles.assessment_delivery(state,value,'PLAN_REPAIR'),value)
        row['operation'].update(origin='OTHER_ROLE',capability='context.read')
        row['result']={'status':'OBSERVED','root_ref':'/problem/initial_plan_port/schema','value':{'type':'object'}}
        value={'latest_tool_result':{'read':child('/observations',row['id'])+'/result',
            'result_digest':digest(row['result']),'capability':'context.read','result':deepcopy(row['result'])}}
        indexed=roles.assessment_delivery(state,value,'PLAN_REPAIR')
        self.assertNotIn('latest_tool_result',indexed)
        self.assertEqual(indexed['earlier_input_index']['read'],value['latest_tool_result']['read'])
        self.assertEqual(value['latest_tool_result']['result'],row['result'])

    def test_unbound_tool_result_cannot_be_silently_indexed(self):
        value={'latest_tool_result':{'read':'/foreign','result_digest':'wrong','result':{'content':'must stay'}}}
        self.assertEqual(roles.assessment_delivery({'observations':[]},value,'PLAN_REVIEW'),value)


if __name__=='__main__':unittest.main()
