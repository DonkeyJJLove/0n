"""Recorded I65 explicit references, compiled against fresh controlled bindings."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from lion_studio import problem_agenda as agenda,problem_plan_revision as revision
from lion_studio.problem_solving import ProblemSolving,model_plan_review_required
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as fixtures
import test_problem_bound_plan_revision_r16_9_47 as previous

FIXTURE=Path(__file__).with_name('fixtures')/'problem_supersession_references_i65.json'


class SupersessionReferenceTests(unittest.TestCase):
    def recorded(self):
        record=json.loads(FIXTURE.read_text(encoding='utf-8'))
        self.assertEqual(record['owner_refusal_reason'],'PROBLEM_GOAL_SUPERSESSION_REPLACEMENT_SCOPE')
        return record

    def scenario(self):
        record=self.recorded()
        helper=fixtures.ProblemLoopTests('runTest');helper.setUp();self.addCleanup(helper.doCleanups)
        service=ProblemSolving(helper.owner,models=fixtures.Models([]),background=False)
        state=service.prepare({'id':'fresh-explicit-plan-references','description':record['goal'],
            'criteria':record['criteria'],'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'review_provider':'LOCAL','budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        agenda.plan(state,{'obligations':record['recorded_obligations']})
        checker=previous.BoundPlanRevisionTests('runTest')
        checker.negative(service,state)
        call=checker.call(service,state)
        return service,state,call,json.loads(record['answer'])

    def compile(self,state,call,value):return revision.compile_response(state,call,json.dumps(value,ensure_ascii=False))

    def test_recorded_reference_expansion_copies_only_exact_unchanged_named_rows(self):
        service,state,call,value=self.scenario();before=deepcopy(state);answer=deepcopy(value)
        operation,receipt=self.compile(state,call,value)
        originals={row['id']:row for row in before['goal_agenda']['obligations']}
        copied=receipt['referenced_replacement_rows']
        self.assertEqual(copied,[call['plan_revision_contract']['rows'][r] for r in ('r0','r1')])
        actual={row['id']:row for row in operation['arguments']['obligations']}
        self.assertEqual({key:actual[key] for key in copied},{key:originals[key] for key in copied})
        self.assertEqual(len(actual),4);self.assertEqual(state,before);self.assertEqual(value,answer)
        self.assertEqual(receipt['authority_effect'],'NONE');self.assertEqual(state['source_effect'],'NONE')
        self.assertEqual(state['model_calls'],before['model_calls'])

    def test_real_owner_revises_graph_retains_retired_meanings_and_requires_fresh_review(self):
        service,state,call,value=self.scenario();before=deepcopy(state['goal_agenda'])
        operation,_=self.compile(state,call,value);result=agenda.revise(state,operation['arguments'])
        current=state['goal_agenda'];retired=[before['obligations'][i] for i in (2,5)]
        self.assertEqual(result['superseded_obligation_ids'],[r['id'] for r in retired])
        self.assertEqual(current['revision_history'][-1]['superseded_rows'],retired)
        self.assertEqual(current['obligations'][:2],before['obligations'][:2])
        self.assertEqual([r['id'] for r in current['obligations']],[before['obligations'][i]['id'] for i in (0,1,3,4)])
        for row in current['obligations'][2:]:
            self.assertEqual(row['depends_on'],[r['id'] for r in before['obligations'][:2]])
        self.assertTrue(model_plan_review_required(state));self.assertFalse(agenda.closure(state)['ready'])
        self.assertEqual(state['goal'],self.recorded()['goal']);self.assertEqual(state['criteria'],self.recorded()['criteria'])
        self.assertEqual(state['source_effect'],'NONE')

    def test_owner_port_itself_still_requires_explicit_replacement_records(self):
        _,state,call,value=self.scenario();operation,receipt=self.compile(state,call,value)
        arguments=deepcopy(operation['arguments'])
        arguments['obligations']=[r for r in arguments['obligations'] if r['id'] not in receipt['referenced_replacement_rows']]
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'REPLACEMENT_SCOPE'):agenda.revise(state,arguments)
        self.assertEqual(state,before)

    def test_supersession_only_resolves_explicit_existing_targets_without_invented_changes(self):
        _,state,call,value=self.scenario();value.pop('changes')
        operation,receipt=self.compile(state,call,value)
        original={r['id']:r for r in state['goal_agenda']['obligations']}
        self.assertEqual(operation['capability'],'goal.revise')
        self.assertEqual(operation['arguments']['obligations'],[original[k] for k in receipt['referenced_replacement_rows']])
        self.assertEqual(len(receipt['referenced_replacement_rows']),4)

    def test_target_already_explicitly_changed_is_not_overwritten_or_duplicated(self):
        _,state,call,value=self.scenario()
        value['changes'].append({'row':'r0','set':{'description':'Preserve every requested interaction and the main scene geometry.'}})
        operation,receipt=self.compile(state,call,value);rows=operation['arguments']['obligations']
        key=call['plan_revision_contract']['rows']['r0']
        self.assertEqual(sum(r['id']==key for r in rows),1)
        self.assertEqual(next(r for r in rows if r['id']==key)['description'],value['changes'][-1]['set']['description'])
        self.assertNotIn(key,receipt['referenced_replacement_rows'])

    def test_missing_fresh_target_is_not_materialized_from_an_unused_address(self):
        _,state,call,value=self.scenario();value['supersedes'][0]['replaced_by']=['n0'];before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'REPLACEMENT_SCOPE'):self.compile(state,call,value)
        self.assertEqual(state,before);self.assertEqual(state['artifacts'],{})

    def test_bound_plan_drift_refuses_before_expanding_references(self):
        _,state,call,value=self.scenario()
        state['goal_agenda']['obligations'][0]['description']+=' Concurrent revision.'
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'BASIS_CHANGED'):self.compile(state,call,value)
        self.assertEqual(state,before)

    def test_copied_reference_cannot_erase_result_scope_or_refer_to_another_retired_duty(self):
        _,original,call,value=self.scenario()
        wrong=deepcopy(value);wrong['changes'].append({'row':'r0','set':{'artifact_id':'foreign-product'}})
        with self.assertRaisesRegex(ValueError,'SCOPE'):self.compile(original,call,wrong)
        wrong=deepcopy(value);wrong['supersedes'][0]['replaced_by']=['r5']
        with self.assertRaisesRegex(ValueError,'REPLACEMENT_SCOPE'):self.compile(original,call,wrong)


if __name__=='__main__':unittest.main()

