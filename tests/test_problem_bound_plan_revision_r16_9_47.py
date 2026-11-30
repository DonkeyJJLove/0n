"""Address/lifecycle tests; fixture decisions are not autonomous quality proof."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_plan_revision as revision
from lion_studio import problem_plan_review as review, problem_kernel as kernel
from lion_studio.problem_solving import ProblemSolving, model_plan_review_required
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest


class BoundPlanRevisionTests(unittest.TestCase):
    def state(self):
        f=fixtures.ProblemLoopTests('runTest');f.setUp();self.addCleanup(f.doCleanups)
        models=fixtures.Models([]);s=ProblemSolving(f.owner,models=models,background=False)
        run=s.prepare({'id':'bound-plan-revision','description':'Change behavior, retain all requested outcomes.',
            'criteria':[],'context':{'operator_literal':'All original input is preserved.'},
            'coordinator':'LOCAL','review_provider':'LOCAL','planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'budget':{'max_steps':24,'max_model_calls':64}})['run']
        run=s.start({'id':run['id'],'expected_digest':run['digest']})['run']
        rows=[{'id':'original:work:0','kind':'IMPLEMENTATION','description':'First behavior plus shared movement',
               'artifact_id':'implementation','paths':['a.js']},
              {'id':'original:work:1','kind':'IMPLEMENTATION','description':'Movement duplicate',
               'artifact_id':'implementation','paths':['a.js'],'depends_on':['original:work:0']},
              {'id':'original:proof:0','kind':'EVIDENCE','description':'Observe all requested behavior',
               'artifact_id':'implementation','depends_on':['original:work:0','original:work:1']}]
        agenda.plan(run,{'obligations':rows});self.negative(s,run)
        return f,s,models,run

    def negative(self,service,state):
        service.tools.run(state,{'capability':'goal.inspect','arguments':{
            'plan_digest':state['goal_agenda']['plan_digest'],'verdict':'REVISE',
            'assessment':'Merge duplicate movement, preserve actual work and evidence on the complete result.'}})
        from lion_studio.problem_prompt_view import plan_material_basis
        state['model_plan_reviews'][state['goal_agenda']['plan_digest']]['material_input_digest']=plan_material_basis(state)

    def call(self,service,state):
        call=service._prepare_call(state)
        self.assertEqual(call['purpose'],'PLAN_REPAIR')
        return call

    def compile(self,state,call,value):return revision.compile_response(state,call,json.dumps(value))

    def amendment(self):
        return {'reason':'Merge the duplicate into actual work, retaining evidence.',
            'changes':[{'row':'r0','set':{'description':'All behavior including shared movement'}}],
            'supersedes':[{'row':'r1','replaced_by':['r0']}]}

    def test_exact_short_handles_preserve_canonical_dependencies_and_do_not_mutate(self):
        _,s,_,run=self.state();call=self.call(s,run);before=deepcopy(run)
        op,receipt=self.compile(run,call,{'reason':'Clarify evidence','changes':[{
            'row':'r2','set':{'description':'Observe all actual end states'}}]})
        self.assertEqual(op['arguments']['obligations'][0]['id'],'original:proof:0')
        self.assertEqual(op['arguments']['obligations'][0]['depends_on'],['original:work:0','original:work:1'])
        self.assertEqual(receipt['authority_effect'],'NONE');self.assertEqual(run,before)
        bound=kernel.reserve_plan_revision(run,op,call['id'])
        self.assertEqual(bound['origin'],'BOUND_PLAN_REVISION_PROTOCOL')
        self.assertEqual(run['step'],1);self.assertEqual(run['artifacts'],{});self.assertEqual(run['source_effect'],'NONE')

    def test_model_supersession_rewires_graph_retains_history_and_requires_fresh_review(self):
        _,s,_,run=self.state();call=self.call(s,run);prior=deepcopy(run['goal_agenda'])
        op,_=self.compile(run,call,self.amendment());result=agenda.revise(run,op['arguments'])
        current=run['goal_agenda'];self.assertEqual(result['superseded_obligation_ids'],['original:work:1'])
        self.assertEqual([r['id'] for r in current['obligations']],['original:work:0','original:proof:0'])
        self.assertEqual(current['obligations'][1]['depends_on'],['original:work:0'])
        history=current['revision_history'][-1]
        self.assertEqual(history['superseded_rows'],[prior['obligations'][1]])
        self.assertTrue(history['rewired_rows']);self.assertEqual(current['obligation_revisions']['original:proof:0'],2)
        self.assertEqual(current['superseded_obligations']['original:work:1']['replaced_by'],['original:work:0'])
        self.assertTrue(model_plan_review_required(run));self.assertFalse(run['goal_verified'])
        self.assertEqual(run['goal'],'Change behavior, retain all requested outcomes.')
        self.assertEqual(run['criteria'],[]);self.assertEqual(run['source_effect'],'NONE')

    def test_retires_with_new_model_duty_in_one_atomic_transaction(self):
        _,s,_,run=self.state();call=self.call(s,run)
        value={'reason':'Use a distinct combined task','changes':[{'row':'r2','set':{'depends_on':['r0','n0']}}],
            'additions':[{'row':'n0','kind':'IMPLEMENTATION','description':'Complete replacement movement',
                'artifact_id':'implementation','paths':['b.js'],'depends_on':['r0']}],
            'supersedes':[{'row':'r1','replaced_by':['n0']}]}
        op,_=self.compile(run,call,value);agenda.revise(run,op['arguments'])
        new=call['plan_revision_contract']['new_rows']['n0']
        self.assertIn(new,[r['id'] for r in run['goal_agenda']['obligations']])
        self.assertEqual(next(r for r in run['goal_agenda']['obligations'] if r['kind']=='EVIDENCE')['depends_on'],['original:work:0',new])

    def test_unknown_stale_or_reused_addresses_cannot_be_reinterpreted(self):
        _,s,_,run=self.state();call=self.call(s,run);value=self.amendment()
        for handle in ('r4','work:4','original:work:0'):
            wrong=deepcopy(value);wrong['changes'][0]['row']=handle
            with self.subTest(handle=handle),self.assertRaises(ValueError):self.compile(run,call,wrong)
        stale=deepcopy(run);stale['goal_agenda']['obligations'][0]['description']='Another basis'
        with self.assertRaisesRegex(ValueError,'BASIS_CHANGED'):self.compile(stale,call,value)
        call['plan_revision_compilation']={'id':'already'}
        with self.assertRaisesRegex(ValueError,'ALREADY_COMPILED'):self.compile(run,call,value)

    def test_empty_unknown_or_ambiguous_fields_and_duplicate_json_are_rejected(self):
        _,s,_,run=self.state();call=self.call(s,run)
        values=[{'reason':'x'}, {'reason':'x','changes':[]}, {'reason':'x','changes':[{'row':'r0','set':{}}]},
            {'reason':'x','changes':[{'row':'r0','set':{'description':'x'},'unset':['description']}]},
            {'reason':'x','changes':[{'row':'r0','set':{'id':'wrong'}}]},
            {'reason':'x','changes':[{'row':'r0','set':{'description':'x'}},{'row':'r0','set':{'description':'y'}}]},
            {'reason':'x','changes':[{'row':'r0','set':{'paths':[]}}]},
            {'reason':'x','changes':[{'row':'r0','set':{'check':{'path':'/implementation/value','predicate':{'op':'equals','value':1}}}}]},
            {'reason':'x','changes':[{'row':'r0','set':{'description':'x'}}],
                'supersedes':[{'row':'r1','replaced_by':[]}]},
            {'source_read':{'path':'a.js'},'reason':'mixed branches'}]
        for value in values:
            before=deepcopy(run)
            with self.subTest(value=value),self.assertRaises(ValueError):self.compile(run,call,value)
            self.assertEqual(run,before)
        with self.assertRaisesRegex(ValueError,'DUPLICATE_KEY'):
            revision.compile_response(run,call,'{"reason":"x","reason":"y"}')

    def test_supersession_does_not_resurrect_ids_or_drop_result_scope(self):
        _,s,_,run=self.state();call=self.call(s,run);value=self.amendment()
        wrong=deepcopy(value);wrong['changes'][0]['set']['artifact_id']='another-result'
        with self.assertRaisesRegex(ValueError,'SCOPE'):self.compile(run,call,wrong)
        op,_=self.compile(run,call,value);agenda.revise(run,op['arguments'])
        old={'id':'original:work:1','kind':'IMPLEMENTATION','description':'Resurrect','artifact_id':'implementation','paths':['a.js']}
        with self.assertRaisesRegex(ValueError,'SUPERSEDED'):agenda.plan(run,{'obligations':[old]})

    def test_supersession_requires_negative_current_review_and_no_effect(self):
        _,s,_,run=self.state();call=self.call(s,run)
        op,_=self.compile(run,call,self.amendment())
        for change in ({'model_plan_reviews':{}},{'source_effect':'APPLIED_AND_READBACK_RECONCILED'}):
            other={**deepcopy(run),**change};before=deepcopy(other)
            with self.subTest(change=change),self.assertRaisesRegex(ValueError,'NEGATIVE_PLAN_REVIEW_REQUIRED'):
                agenda.revise(other,op['arguments'])
            self.assertEqual(other,before)

    def test_rewiring_cycle_is_atomic_failure(self):
        _,s,_,run=self.state();call=self.call(s,run);value=self.amendment()
        value['changes'][0]['set']['depends_on']=['r1']
        before=deepcopy(run)
        with self.assertRaisesRegex(ValueError,'CYCLE'):self.compile(run,call,value)
        self.assertEqual(run,before)

    def test_frozen_evidence_coverage_survives_merge(self):
        _,s,_,run=self.state()
        run['criteria']=[{'id':'frozen','description':'Must observe all outcomes','check':{
            'path':'/implementation/value/changes','predicate':{'op':'length_equals','value':1}}}]
        run.pop('goal_agenda');run['model_plan_reviews']={}
        rows=[{'id':'work','kind':'IMPLEMENTATION','description':'Requested work','artifact_id':'implementation','paths':['a.js']},
            {'id':'proof1','kind':'EVIDENCE','description':'Required proof','artifact_id':'implementation','criterion_ids':['frozen']},
            {'id':'proof2','kind':'EVIDENCE','description':'Other proof','artifact_id':'implementation'}]
        agenda.plan(run,{'obligations':rows});self.negative(s,run)
        args={'reason':'Merge proof','obligations':[{**rows[2],'description':'Combined proof','check':{
            'path':'/implementation/value/changes','predicate':{'op':'length_equals','value':1}}}],
            'supersedes':[{'id':'proof1','replaced_by':['proof2']}]}
        before=deepcopy(run)
        with self.assertRaisesRegex(ValueError,'FROZEN_CRITERIA'):agenda.revise(run,args)
        self.assertEqual(run,before)
        args['obligations'][0]['criterion_ids']=['frozen'];agenda.revise(run,args)
        self.assertEqual(run['criteria'],before['criteria'])

    def test_roles_use_small_ports_and_preserve_full_operator_context(self):
        _,s,models,run=self.state();call=self.call(s,run);data=prompt_data(call['prompt'])
        self.assertEqual(call['reasoning_effort'],'low')
        self.assertEqual(data['goal'],run['goal']);self.assertEqual(data['frozen_criteria'],run['criteria'])
        self.assertEqual(data['input_context']['operator_context'],run['context']['operator_context'])
        self.assertEqual(data['repair_control']['row_handles'],['r0','r1','r2'])
        self.assertNotIn('decision_port',data);self.assertNotIn('capability_registration',data)
        run['active_call']=None;run['model_plan_reviews']={}
        critic=s._prepare_call(run);self.assertEqual(critic['purpose'],'PLAN_REVIEW')
        self.assertNotIn('decision_port',prompt_data(critic['prompt']))
        self.assertEqual(models.calls,[]);self.assertEqual(run['source_effect'],'NONE')

    def test_reads_are_real_ports_and_excluded_fixture_is_lexically_rejected(self):
        _,s,_,run=self.state();call=self.call(s,run)
        for answer,name in (({'read':{'pointer':'/problem/goal_agenda'}},'context.read'),
            ({'source_read':{'path':'a.js','limit':1500}},'source.read')):
            op,_=self.compile(run,call,answer);self.assertEqual(op['capability'],name)
        critic_state=deepcopy(run);critic_state['active_call']=None;critic_state['model_plan_reviews']={};critic=s._prepare_call(critic_state)
        op,_=review.compile_response(critic_state,critic,json.dumps({'source_read':{'path':'a.js','limit':1500}}))
        self.assertEqual(op['capability'],'source.read')
        blocked={'source_read':{'path':'TESTS/Fixtures/AUTOMATIC_CONTEXT_R16_7_5.HTML'}}
        for handler,selected,state in ((revision.compile_response,call,run),(review.compile_response,critic,critic_state)):
            # Revision binding is unchanged by model-call metadata, so restore its exact plan review basis only.
            with self.subTest(handler=handler.__module__),self.assertRaisesRegex(ValueError,'EXCLUDED'):
                handler(state,selected,json.dumps(blocked))

    def test_changed_assessment_invalidates_the_in_flight_repair(self):
        _,s,_,run=self.state();call=self.call(s,run)
        run['model_plan_reviews'][run['goal_agenda']['plan_digest']]['assessment']='A different criticism'
        with self.assertRaisesRegex(ValueError,'BASIS_CHANGED'):self.compile(run,call,self.amendment())

    def test_typed_retirement_passes_real_owner_and_returns_to_separate_review(self):
        _,s,models,run=self.state();call=self.call(s,run);models.proposals=[self.amendment()]
        s._save(run);pending=s.advance(run['id'])['run']
        self.assertEqual(pending['pending']['capability'],'goal.revise')
        revised=s.advance(run['id'])['run']
        self.assertEqual(revised['observations'][-1]['result']['status'],'PLAN_REVISED')
        self.assertEqual(revised['observations'][-1]['epistemic_class'],'INFER')
        self.assertTrue(model_plan_review_required(revised));self.assertEqual(revised['source_effect'],'NONE')
        next_call=s._prepare_call(revised);self.assertEqual(next_call['purpose'],'PLAN_REVIEW')
        archived=s.o.registry.get(next(c['archive_ref'] for c in revised['calls'] if c['id']==call['id']))['artifact']['payload']
        self.assertEqual(json.loads(archived['result']['answer']),self.amendment())

    def test_runtime_measurement_and_generation_share_bound_repair_schema(self):
        import test_local_model_invocations_r16_9_2 as invocations
        f=invocations.LocalModelInvocationTests();f.setUp();self.addCleanup(f.doCleanups);f.context_tokens=8192
        _,s,_,run=self.state();call=self.call(s,run)
        f.response['choices']=[{'message':{'content':json.dumps(self.amendment())},'finish_reason':'stop'}]
        args=f.arguments('plan-repair-profile');args['message']=call['prompt']
        result=f.bridge.invoke_model({**args,'instruction_profile':'TIGER_PLAN_REPAIR_V1','reasoning_effort':'low'})
        self.assertEqual(result['status'],'COMPLETED')
        sent=f.generations()[0][2];measured=next(data for method,path,data in f.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        self.assertEqual(sent['response_format']['json_schema']['schema'],revision.schema(prompt_data(call['prompt'])['repair_control']))
        self.assertEqual(sent['messages'][0]['content'],revision.SYSTEM)

    def test_kind_errors_report_all_independent_rows_and_reach_the_next_model(self):
        _,s,models,run=self.state();call=self.call(s,run)
        bad={'reason':'Controlled invalid model proposal','changes':[{'row':'r0','set':{'target':'component'}}],
            'additions':[{'row':'n0','kind':'SOURCE','artifact_id':'implementation','paths':['a.js'],
                'description':'Acquire source inputs'}]}
        models.proposals=[bad];s._save(run);rejected=s.advance(run['id'])['run']
        reason=rejected['plan_repair_feedback']['reason']
        self.assertIn('"row":"r0"',reason);self.assertIn('"row":"n0"',reason)
        self.assertIn('"missing":["target"]',reason)
        self.assertEqual(rejected['plan_repair_feedback']['proposal'],bad)
        from lion_studio.problem_context import roots
        from lion_studio.communication_contracts import pointer
        again=s._prepare_call(rejected);data=prompt_data(again['prompt'])
        self.assertEqual(data['repair_feedback']['reason'],reason)
        retained=pointer(roots(rejected),data['repair_feedback']['rejected_proposal_read'])
        self.assertEqual(retained['proposal'],bad)
        self.assertEqual(again['plan_revision_contract']['rejection_digest'],digest(retained))
        self.assertEqual(rejected['source_effect'],'NONE');self.assertIsNone(rejected['pending'])

    def test_corrected_classification_can_merge_into_work_and_real_evidence(self):
        _,s,_,run=self.state();call=self.call(s,run)
        # A model may have incorrectly called duplicate implementation work
        # EVIDENCE. The replacement plan still has to be separately assessed.
        value={'reason':'Correct duplicate hypothesis and retain its real evidence',
            'changes':[{'row':'r0','set':{'description':'All construction duties'}},
                {'row':'r2','set':{'description':'Actual acceptance after all construction','depends_on':['r0']}}],
            'supersedes':[{'row':'r1','replaced_by':['r0','r2']}]}
        op,_=self.compile(run,call,value);agenda.revise(run,op['arguments'])
        self.assertTrue(model_plan_review_required(run))
        self.assertEqual(len(run['goal_agenda']['obligations']),2)
        self.assertFalse(run['goal_verified']);self.assertEqual(run['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
