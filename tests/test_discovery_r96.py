"""General lexical discovery and repair-input prerequisites; no live model."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
from lion_studio import problem_ranges as ranges, problem_plan_acquisition as acquisition
from lion_studio import problem_plan_revision as revision, problem_agenda as agenda
from lion_studio import problem_generation as generation, problem_kernel as kernel
from lion_studio.cognitive_prompt import prompt_data
import test_problem_bound_plan_revision_r16_9_47 as plans
import test_cognitive_mission_r86 as cycle
from lion_studio.problem_solving import ProblemSolving


class DiscoveryTests(unittest.TestCase):
    def test_literal_semantics_and_unicode_coordinates_are_preserved(self):
        text='😀 ŻÓŁĆ i İstanbul\n'+'x'*900+' NAWIGATOR 3D\n'
        for query,literal in [('nawigator','NAWIGATOR'),('żółć','ŻÓŁĆ'),('istanbul','İstanbul')]:
            result=ranges.search(text,{'path':'module.js','needle':query})
            self.assertEqual(result['matches'],[])
            row=result['case_variants']['items'][0]
            self.assertEqual(text[row['match_offset']:row['match_offset']+len(row['literal'])],literal)
            page=ranges.select(text,row['read']);self.assertIn(literal,page['content'])
        self.assertEqual(ranges.search(text,{'path':'module.js','needle':'NIE_MA'})['matches'],[])
        exact=ranges.search(text,{'path':'module.js','needle':'NAWIGATOR'})
        self.assertEqual(len(exact['matches']),1);self.assertNotIn('case_variants',exact)

    def test_hints_are_bounded_literal_and_preserve_draft_identity(self):
        result=ranges.search(('a [LABEL] b\n'*9),{'path':'draft.js','needle':'[label]','artifact_id':'candidate'})
        self.assertEqual(len(result['case_variants']['items']),4)
        self.assertTrue(all(r['read']['artifact_id']=='candidate' for r in result['case_variants']['items']))
        self.assertEqual(result['matches'],[]);self.assertIsNone(result['next_offset'])
        self.assertIn('NAVIGATION_ONLY',result['case_variants']['qualification'])

    def state(self):
        h=plans.BoundPlanRevisionTests('runTest');self.addCleanup(h.doCleanups)
        host,service,models,state=h.state();state['coordination_policy']=generation.POLICY
        self.stamp(state)
        return h,host,service,state

    def stamp(self,state):
        state['model_plan_reviews'][state['goal_agenda']['plan_digest']]['repair_acquisition_basis']=acquisition.basis(state)

    def twice(self):
        h,host,service,state=self.state()
        rows=deepcopy(state['goal_agenda']['obligations']);rows[0]['description']+=' Complete preserved work.'
        agenda.revise(state,{'reason':'Structural repair','obligations':[rows[0]]})
        h.negative(service,state);self.stamp(state)
        self.assertTrue(acquisition.required(state));return h,host,service,state

    def test_one_structural_repair_is_allowed_but_second_rejection_requires_input(self):
        _,_,_,state=self.state();self.assertFalse(acquisition.required(state))
        _,_,_,state=self.twice();call={'plan_revision_contract':revision.bind(state)}
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'INPUT_REQUIRED'):
            revision.compile_response(state,call,json.dumps({'reason':'More prose','changes':[{'row':'r0','set':{'description':'Rephrased'}}]}))
        self.assertEqual(state,before);self.assertFalse(state['goal_verified']);self.assertEqual(state['source_effect'],'NONE')
        grammar=revision.generation_schema(revision.controls(call['plan_revision_contract']))
        self.assertEqual({next(iter(row['properties'])) for row in grammar['oneOf']},{'read','source_read','source_search'})

    def test_plan_schema_and_negative_query_rereads_do_not_release_gate(self):
        _,host,service,state=self.twice();before=acquisition.basis(state)
        (host.root/'a.js').write_text('Existing code without the queried labels.\n')
        for query in ['WIDGET','button','menu','unrelated']:
            op={'capability':'source.search','arguments':{'path':'a.js','needle':query}}
            kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.search')
        for ref in ['/problem/goal_agenda','/problem/goal_agenda/obligations/0/description','/problem/initial_plan_port/schema']:
            try:
                op={'capability':'context.read','arguments':{'pointer':ref}}
                kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:context.read')
            except ValueError:pass
        self.assertEqual(before,acquisition.basis(state));self.assertTrue(acquisition.required(state))
        state=json.loads(json.dumps(state));self.assertTrue(acquisition.required(state))

    def test_real_source_acquisition_releases_gate_once_and_preserves_review(self):
        h,host,service,state=self.twice();(host.root/'a.js').write_text('const LABEL="WIDGET";\n',encoding='utf-8')
        call={'plan_revision_contract':revision.bind(state)}
        op,_=revision.compile_response(state,call,json.dumps({'source_search':{'path':'a.js','needle':'widget'}}))
        found=service.tools.run(state,op);self.assertFalse(found['matches']);self.assertTrue(acquisition.required(state))
        kernel.observe(state,op,found,observer='deterministic:source.search')
        from lion_studio.problem_prompt_view import selected_delivery
        from lion_studio.problem_saas_context import source_delivery
        delivered=source_delivery(selected_delivery(state),state)
        self.assertEqual(delivered['result']['case_variants'],found['case_variants'])
        read=found['case_variants']['items'][0]['read']
        read_call={'plan_revision_contract':revision.bind(state)}
        read_op,_=revision.compile_response(state,read_call,json.dumps({'source_read':read}))
        result=service.tools.run(state,read_op)
        kernel.observe(state,read_op,result,observer='deterministic:source.read')
        self.assertFalse(acquisition.required(state));before=acquisition.basis(state)
        kernel.observe(state,read_op,result,observer='deterministic:source.read')
        self.assertEqual(before,acquisition.basis(state))
        from lion_studio.problem_solving import model_plan_review_required
        self.assertTrue(model_plan_review_required(state));self.assertFalse(state['goal_verified'])

    def test_literal_owner_context_can_release_gate_for_non_code_tasks(self):
        _,_,service,state=self.twice()
        op={'capability':'context.read','arguments':{'pointer':'/input_context/operator_context/operator_literal'}}
        result=service.tools.run(state,op);kernel.observe(state,op,result,observer='deterministic:context.read')
        self.assertFalse(acquisition.required(state))

    def test_acquisition_then_full_controlled_saas_local_checks_and_git(self):
        h=cycle.CognitiveMissionTests('runTest');self.addCleanup(h.doCleanups)
        original=cycle.CognitiveBoundary.submit;prepare=ProblemSolving.prepare;steps=[]
        def configured(service,body):return prepare(service,{**body,'version_control':'GIT_REVIEW_V1'})
        def submit(boundary,state,call):
            if call['purpose']=='PLAN_REVIEW' and state['goal_agenda']['revision']==2:
                # A second independent rejection must not be bypassed by a
                # reworded plan. The next call sees the actual acquisition port.
                answer={'verdict':'NEEDS_INPUT','assessment':'Read the actual consumer module before further planning.'}
            elif call['purpose']=='PLAN_REPAIR' and acquisition.required(state):
                data=prompt_data(call['prompt']);self.assertIn('acquisition_required',data)
                steps.append('acquire');answer={'source_read':{'path':'owner-notes.md','limit':1500}}
            elif call['purpose']=='PLAN_REPAIR' and state['goal_agenda']['revision']==2:
                steps.append('revise');answer={'reason':'Actual consumer read; retain full requested work and evidence.',
                    'changes':[{'row':'r0','set':{'description':'Implement both consumers against the actual Compass reference without changing reference behavior.'}}]}
            else:return original(boundary,state,call)
            boundary.calls.append(deepcopy(call));value={'status':'COMPLETED','answer':json.dumps(answer)}
            boundary.results[call['id']]=deepcopy(value);return value
        with patch.object(ProblemSolving,'prepare',configured),patch.object(cycle.CognitiveBoundary,'submit',submit):
            host,service,models,start=h.fixture(coordinator='SAAS')
            (host.root/'owner-notes.md').write_text('Both requested consumer modules expose appearance(); retain the Compass reference.\n')
            state,_=h.drive(service,start)
        self.assertEqual(state['state'],'RESULT_READY',str(state.get('defer')))
        self.assertEqual(steps,['acquire','revise']);self.assertEqual(models.worker_turns,2)
        self.assertEqual(state['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(state['git_finalization']['state'],'COMPLETE')
        self.assertFalse(state['git_finalization']['automatic_push'])
        checks=[r['result']['status'] for r in state['observations'] if r['operation']['capability']=='source.check']
        self.assertIn('FAIL',checks);self.assertIn('PASS',checks)
