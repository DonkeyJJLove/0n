"""Existing unchanged sources remain distinct from newly proposed file bytes.

Controlled model decisions traverse actual mission, source and agenda owners.
No model quality, external transport or native execution is claimed.
"""
from copy import deepcopy
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.communication_contracts import pointer
from lion_studio.problem_context import roots
from lion_studio.problem_solving import ProblemSolving, compact_agenda
from lion_studio.store import digest


class SourceCoverageTests(unittest.TestCase):
    def fixture(self):
        fixture=fixtures.ProblemLoopTests('runTest');fixture.setUp();self.addCleanup(fixture.doCleanups)
        readme='Project documentation remains unchanged.\n'
        (fixture.root/'README.md').write_bytes(readme.encode('utf-8'))
        service=ProblemSolving(fixture.owner,models=fixtures.Models([]),background=False)
        run=service.prepare({'id':'unchanged-source-coverage',
            'work_dispatch_policy':'COORDINATOR_WORK_V1',
            'description':'Create utils/numbers.py with double(value), inspect README.md and preserve its existing documentation.',
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','review_provider':'LOCAL','criteria':[],
            'context':{'instance_ref':'ui-current','project_id':'project-current'}})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        agenda.plan(run,{'obligations':[
            {'id':'read-doc','kind':'IMPLEMENTATION','description':'Read README.md and confirm the existing documentation stays unchanged',
                'artifact_id':'code','paths':['README.md']},
            {'id':'build','kind':'IMPLEMENTATION','description':'Create the requested double(value) function',
                'artifact_id':'code','paths':['utils/numbers.py']},
            {'id':'proof','kind':'EVIDENCE','description':'Observe the public function and unchanged documentation after completion',
                'artifact_id':'code','depends_on':['read-doc','build']}]})
        service.tools.run(run,{'capability':'source.read','arguments':{'path':'utils/numbers.py'}})
        service.tools.run(run,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'utils/numbers.py',
            'old_text':'','new_text':'def double(value):\n    return value * 2\n'}})
        self.assertIsNotNone(kernel.reserve(run,fixtures.brief('goal.inspect',{
            'plan_digest':run['goal_agenda']['plan_digest'],
            'assessment':'Controlled plan assessment; execution and real acceptance evidence remain separate.'})))
        run=service._operate(run)['run']
        return fixture,service,run,readme

    def obligation(self,run,key='read-doc'):
        return next(row for row in agenda.view(run)['obligations'] if row['id']==key)

    def read(self,service,run,path='README.md'):
        self.assertIsNotNone(kernel.reserve(run,fixtures.brief('source.read',{'path':path})))
        return service._operate(run)['run']

    def test_current_candidate_lists_missing_unchanged_path_and_actual_read_covers_it(self):
        fixture,service,run,readme=self.fixture();candidate=deepcopy(run['artifacts']['code'])
        self.assertEqual(self.obligation(run)['status'],'UNKNOWN')
        self.assertEqual(self.obligation(run,'build')['status'],'PROPOSED')
        coverage=self.obligation(run)['source_coverage']
        self.assertEqual(coverage['uncovered_paths'],['README.md'])
        self.assertEqual(coverage['candidate_paths'],[]);self.assertEqual(coverage['unchanged_paths'],[])
        self.assertEqual(coverage['read_options'],[{'capability':'source.read','arguments':{'path':'README.md'}}])
        call=service._prepare_call(deepcopy(run));data=prompt_data(call['prompt'])
        self.assertEqual(call['role'],'Koordynator problemu')
        self.assertIn('goal.revise',data['interfaces'])
        self.assertNotIn('source.snapshot',data['allowed_action_ids'])
        visible=next(row for row in data['goal_agenda']['obligation_index'] if row['id']=='read-doc')['source_coverage']
        self.assertEqual(visible['uncovered_count'],1)
        self.assertEqual(visible['read_options'],coverage['read_options'])
        self.assertEqual(pointer(roots(run),visible['required_paths_read']),['README.md'])
        self.assertTrue(visible['complete'])
        service.models=fixtures.Models([fixtures.brief('source.read',{'path':'README.md'})])
        pending=service.advance(run['id'])['run']
        self.assertEqual(pending['pending']['capability'],'source.read')
        run=service.advance(run['id'])['run']
        read=next(row for row in run['observations'] if row['operation']['capability']=='source.read')
        self.assertTrue(read['result']['file_complete'])
        self.assertEqual(read['result']['content'],readme)
        row=self.obligation(run)
        self.assertEqual(row['status'],'PROPOSED')
        self.assertEqual(row['kind'],'IMPLEMENTATION','Availability does not silently rewrite a model obligation')
        self.assertEqual(row['unchanged_source_basis'],{'README.md':read['result']['sha256']})
        self.assertEqual(row['source_coverage']['uncovered_paths'],[])
        self.assertEqual(row['source_coverage']['read_options'],[])
        self.assertEqual(row['source_coverage']['unchanged_paths'],['README.md'])
        self.assertEqual(run['artifacts']['code'],candidate)
        self.assertEqual([row['path'] for row in candidate['value']['changes']],['utils/numbers.py'])
        self.assertEqual((fixture.root/'README.md').read_text(encoding='utf-8'),readme)
        self.assertFalse((fixture.root/'utils/numbers.py').exists())
        self.assertEqual(run['source_effect'],'NONE')
        self.assertFalse(agenda.closure(run)['ready'],'Source availability is not runtime evidence')

    def test_bounded_coverage_keeps_exact_full_paths_and_indexes_long_names(self):
        _,service,run,_=self.fixture()
        long_path='docs/'+'a'*170+'.md'
        paths=['README.md',long_path,'extra.md']
        row=deepcopy(next(row for row in run['goal_agenda']['obligations'] if row['id']=='read-doc'))
        row['paths']=paths
        agenda.revise(run,{'reason':'Controlled larger source inspection scope','obligations':[row]})
        full=self.obligation(run)['source_coverage']
        self.assertEqual(full['uncovered_paths'],sorted(paths))
        compact=compact_agenda(run,transport_minimum=True)
        visible=next(row for row in compact['obligation_index'] if row['id']=='read-doc')['source_coverage']
        self.assertEqual(visible['uncovered_count'],3)
        self.assertFalse(visible['complete']);self.assertEqual(len(visible['read_options']),2)
        self.assertEqual(pointer(roots(run),visible['required_paths_read']),paths)
        indexed=next(choice for choice in visible['read_options'] if 'required_path_read' in choice)
        self.assertEqual(pointer(roots(run),indexed['required_path_read']),long_path)
        self.assertEqual(run['source_effect'],'NONE')
        self.assertEqual([row['path'] for row in run['artifacts']['code']['value']['changes']],['utils/numbers.py'])
        self.assertFalse(agenda.closure(run)['ready'],'Source availability is not runtime evidence')

    def test_partial_candidate_metadata_and_stale_pin_cannot_cover_an_unread_path(self):
        _,service,run,_=self.fixture()
        pin=service.tools.source.read('README.md')['sha256']
        run['source_pins']['README.md']=pin
        self.assertEqual(self.obligation(run)['status'],'UNKNOWN','A pin alone is not an owner source observation')
        run=self.read(service,run)
        self.assertEqual(self.obligation(run)['status'],'PROPOSED')
        run['source_pins']['README.md']='f'*64
        self.assertEqual(self.obligation(run)['status'],'UNKNOWN')
        run['source_pins']['README.md']=None
        self.assertEqual(self.obligation(run)['status'],'UNKNOWN')
        self.assertEqual([row['path'] for row in run['artifacts']['code']['value']['changes']],['utils/numbers.py'])

    def test_only_explicit_model_revision_reclassifies_the_read_as_source(self):
        _,service,run,_=self.fixture();goal=run['goal'];criteria=deepcopy(run['criteria']);candidate=deepcopy(run['artifacts'])
        model_revision=fixtures.brief('goal.revise',{'reason':'Reading existing documentation is an input obligation, not a requirement to manufacture a README change',
            'obligations':[{'id':'read-doc','kind':'SOURCE','description':'Read the current existing README.md',
                'target':'README.md'}]})
        service.models=fixtures.Models([model_revision])
        run=service.advance(run['id'])['run']
        self.assertEqual(run['pending']['capability'],'goal.revise')
        self.assertEqual(self.obligation(run)['kind'],'IMPLEMENTATION','Representation remains unchanged until model proposal settles')
        run=service.advance(run['id'])['run']
        row=self.obligation(run)
        self.assertEqual(row['kind'],'SOURCE');self.assertEqual(row['target'],'README.md')
        self.assertEqual(row['status'],'UNKNOWN')
        self.assertTrue(run['goal_agenda']['revision_history'])
        self.assertEqual(run['artifacts'],candidate)
        self.assertEqual(run['goal'],goal);self.assertEqual(run['criteria'],criteria)
        self.assertEqual(run['source_effect'],'NONE')

    def test_snapshot_does_not_overwrite_the_changed_shared_candidate(self):
        _,service,run,_=self.fixture();run=self.read(service,run)
        before=deepcopy(run['artifacts']);candidate_digest=digest(before['code'])
        with self.assertRaisesRegex(ValueError,'SNAPSHOT_MUST_NOT_REPLACE_A_CHANGED_CANDIDATE'):
            service.tools.run(run,{'capability':'source.snapshot','arguments':{'artifact_id':'code','paths':['README.md']}})
        self.assertEqual(run['artifacts'],before)
        self.assertEqual(digest(run['artifacts']['code']),candidate_digest)
        self.assertEqual(run['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
