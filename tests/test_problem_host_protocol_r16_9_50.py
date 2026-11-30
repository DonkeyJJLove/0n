"""Actual I49 repair refusal stays strict and becomes actionable owner data."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from lion_studio import problem_agenda as agenda,problem_plan_revision as revision
from lion_studio import problem_host_protocol as host,problem_plan_review as review,problem_intake as intake
import test_problem_plan_repair_budget_r16_9_50 as budget


class HostProtocolTests(unittest.TestCase):
    def actual(self):
        x=json.loads((Path(__file__).with_name('fixtures')/'problem_plan_scope_i49.json').read_text(encoding='utf-8'))
        return deepcopy(x['state']),deepcopy(x['call'])

    def prepared(self):
        h=budget.PlanRepairBudgetTests('runTest');self.addCleanup(h.doCleanups)
        return h.fixture()

    def test_actual_cross_product_amendment_remains_rejected_and_names_exact_bindings(self):
        state,call=self.actual();before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'PROBLEM_GOAL_SUPERSESSION_RESULT_SCOPE') as observed:
            revision.compile_response(state,call,call['answer'])
        reason=str(observed.exception)
        self.assertIn('artifact_id=implementation',reason);self.assertIn('api_consumer_independent_review',reason)
        self.assertIn('unrelated result containers cannot replace this duty',reason)
        self.assertEqual(state,before)
        revision.retain_rejection(state,call,call['answer'],reason)
        feedback=state['plan_repair_feedback'];self.assertEqual(feedback['reason'],reason)
        diagnostic=feedback['bound_row_diagnostic']
        for handle in ('r2','r3','r4','r7','r8'):self.assertIn(handle,diagnostic)
        self.assertNotIn('plan:b45864',diagnostic)
        self.assertEqual(feedback['proposal'],json.loads(call['answer']))
        self.assertEqual(state['goal_agenda'],before['goal_agenda']);self.assertEqual(state['source_effect'],'NONE')

    def test_unknown_evidence_result_reports_its_producer_choices_without_adoption(self):
        state,_=self.actual();before=deepcopy(state)
        rows=[{'id':'work','kind':'IMPLEMENTATION','artifact_id':'code','description':'Build source','paths':['api.py']},
            {'id':'evidence-row','kind':'EVIDENCE','artifact_id':'evidence-row','description':'Check source','depends_on':['work']}]
        with self.assertRaisesRegex(ValueError,'PROBLEM_EVIDENCE_ARTIFACT_NOT_PLANNED') as error:
            agenda._check_evidence_targets(state,rows)
        self.assertIn('row=evidence-row',str(error.exception));self.assertIn("producer artifact_ids=['code']",str(error.exception))
        self.assertEqual(state,before)

    def test_planning_roles_share_future_host_facts_without_new_evidence_or_effect(self):
        _,models,state,supplied,_=self.prepared();before=deepcopy(state)
        critic={**supplied,'goal':state['goal'],'frozen_criteria':state['criteria'],
            'derived_plan':{'obligation_index':deepcopy(state['goal_agenda']['obligations'])},'plan_review_mode':'CRITIC',
            'allowed_action_ids':['goal.inspect','context.read','source.read'],'focus_ids':list(state['nodes'])}
        for provider in ('LOCAL','SAAS'):
            initial=deepcopy(state);initial['goal_agenda']=None
            packets=[intake.packet(initial,{},provider,8),review.packet(state,critic,provider)]
            repaired=revision.packet(state,supplied,revision.bind(state),provider,9)
            if provider=='LOCAL':packets.append(repaired)
            else:
                self.assertIn('problem.finish supplies final review(last_review)',revision.COMPACT_GENERATION_INSTRUCTION)
                self.assertIn('No proof/effects',revision.COMPACT_GENERATION_INSTRUCTION)
            for packet in packets:
                self.assertEqual(packet['host_protocol'],host.view(state))
                self.assertEqual(packet['goal'],state['goal'])
                self.assertIn('NOT_COMPLETED',packet['host_protocol']['scope'])
                self.assertIn('OTHER_REQUESTED_PRODUCTS_REMAIN',packet['host_protocol']['scope'])
        self.assertEqual(state,before);self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')
        # Exact I49 prefix before the first critic, excluding later repair
        # reads: new owner facts must not force an oversized SaaS envelope.
        actual,_=self.actual();actual['briefs']=[]
        end=next(i for i,o in enumerate(actual['observations']) if o['operation']['capability']=='goal.inspect')
        actual['observations']=actual['observations'][:end]
        supplied={'goal':actual['goal'],'frozen_criteria':actual['criteria'],
            'derived_plan':{'obligation_index':actual['goal_agenda']['obligations']},'plan_review_mode':'CRITIC',
            'plan_review_focus':{'plan_digest':actual['goal_agenda']['plan_digest']},
            'allowed_action_ids':['goal.inspect','context.read','source.read'],'focus_ids':['root']}
        from lion_studio.cognitive_prompt import cognitive_prompt
        from lion_studio.problem_solving import saas_preflight
        from lion_studio.store import digest
        data=review.packet(actual,supplied,'SAAS');identity='tiger-'+'a'*40
        prompt,contract=cognitive_prompt(review.GENERATION_INSTRUCTION,data,
            mission_id=actual['program']['mission_id'],call_id=identity,provider='SAAS',
            recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest('Recenzent planu')[:24],operator_goal=actual['goal'])
        measured=saas_preflight(actual,{'id':identity,'purpose':'PLAN_REVIEW','role':'Recenzent planu',
            'prompt':prompt,'context_digest':digest({'data':data,'contract':contract})})
        self.assertLessEqual(measured['characters'],measured['limit'])

    def test_indexed_repair_keeps_source_paths_and_targets_literal(self):
        _,_,state,supplied,_=self.prepared();data=revision.packet(state,supplied,revision.bind(state),'SAAS',9)
        self.assertNotIn('description',data['plan']['columns']);self.assertIn('paths',data['plan']['columns'])
        for original,encoded in zip(state['goal_agenda']['obligations'],data['plan']['rows']):
            projected=dict(zip(data['plan']['columns'],encoded))
            if 'paths' in original:self.assertEqual(projected['paths'],original['paths'])
            if 'target' in original:self.assertEqual(projected['target'],original['target'])
        self.assertIn('PATHS_TARGETS_LITERAL',data['plan']['qualification'])

    def test_bound_diagnostic_is_delivered_and_full_owner_reason_is_retained(self):
        _,_,state,supplied,_=self.prepared();binding=revision.bind(state)
        identity=binding['rows']['r0'];reason='PROBLEM_GOAL_SUPERSESSION_RESULT_SCOPE: row='+identity+'; artifact_id=implementation'
        revision.retain_rejection(state,{'id':'controlled-refusal','plan_revision_contract':binding},'{}',reason)
        data=revision.packet(state,supplied,revision.bind(state),'SAAS',9)
        self.assertIn('row=r0',data['repair_feedback']['reason'])
        self.assertEqual(state['plan_repair_feedback']['reason'],reason)
        self.assertEqual(state['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
