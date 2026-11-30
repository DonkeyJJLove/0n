"""Different output orders cannot overwrite siblings or hide small-file workers."""
from copy import deepcopy
import unittest
import test_problem_data_materialization_r16_9_29 as data_fixtures
import test_problem_decision_carrier_r16_9_33 as source_fixtures
import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_worker as worker
from lion_studio.cognitive_prompt import prompt_data


class ResultScopeTests(unittest.TestCase):
    def data(self):
        helper=data_fixtures.DataMaterializationTests('runTest');self.addCleanup(helper.doCleanups)
        f,s,m,r=helper.prepare()
        agenda.plan(r,{'obligations':helper.rows()+[
            {'id':'other-work','kind':'IMPLEMENTATION','artifact_id':'second','description':'Retain the other requested result'},
            {'id':'other-proof','kind':'EVIDENCE','artifact_id':'second','description':'Observe its declared value'}]})
        helper.observed(s,r)
        r['artifacts']['answer']={'id':'answer','kind':'DATA_RESULT','value':{'mean':10}}
        s._save(r)
        return f,s,m,r

    def test_missing_second_result_binds_generation_to_that_subject(self):
        _,service,models,run=self.data();before=deepcopy(run['artifacts'])
        call=service._artifact_call(run);data=prompt_data(call['prompt'])
        self.assertEqual(data['expected_artifact_ids'],['second'])
        self.assertEqual(data['operation_subjects']['data_artifact_ids'],['second'])
        self.assertEqual(data['interfaces']['artifact.propose']['id*'],['second'])
        self.assertEqual(call['artifact_materialization_contract']['artifact_ids'],['second'])
        self.assertEqual(run['artifacts'],before);self.assertEqual(models.calls,[])

    def test_unconstrained_response_cannot_overwrite_existing_sibling(self):
        _,service,_,run=self.data();before=deepcopy(run['artifacts'])
        call=service._artifact_call(run)
        wrong=fixtures.brief('artifact.propose',{'id':'answer','kind':'DATA_RESULT','value':{'mean':999}})
        self.assertIsNone(service._reserve_reasoning(run,call,wrong))
        self.assertIn('PROBLEM_DATA_BUILDER_SUBJECT_BLOCKED',run['observations'][-1]['result']['reason'])
        self.assertEqual(run['artifacts'],before);self.assertIsNone(run['pending'])

    def source(self):
        helper=source_fixtures.DecisionCarrierTests('runTest');self.addCleanup(helper.doCleanups)
        f,s,m,r=helper.start();helper.plan(r,reviewed=True)
        r['context']['source_index']=[{'path':'layout.css','bytes':40,'sha256':'a'*64}]
        return f,s,m,r

    def test_owner_byte_bound_exposes_small_whole_file_before_an_explicit_read(self):
        _,service,models,run=self.source();before=deepcopy(run)
        _,data,_=service._cognitive_input(run,purpose='REASON',provider='LOCAL',instruction='Choose the next action.',
            data={'goal':run['goal'],'focus_ids':['root']})
        choices=worker.selection_grammar(data)['oneOf']
        self.assertTrue(any(row['properties'].get('selection',{}).get('enum')==['CURRENT_FILE']
            and 'layout.css' in row['properties']['path'].get('enum',[]) for row in choices))
        self.assertEqual(run,before);self.assertEqual(run['source_pins'],{});self.assertEqual(models.calls,[])

    def test_stale_small_metadata_does_not_bypass_actual_capture_limit(self):
        fixture,service,_,run=self.source()
        (fixture.root/'layout.css').write_bytes(b'a'*10001)
        row=fixture.owner.source.read('layout.css');run['source_pins']['layout.css']=row['sha256']
        op={'capability':'source.worker','arguments':{'artifact_id':'implementation',
            'obligation_id':run['goal_agenda']['obligations'][0]['id'],'provider':'LOCAL',
            'task':'Perform the declared edit.','sources':[{'path':'layout.css','selection':'CURRENT_FILE'}]}}
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_FULL_FILE_BUDGET'):
            worker.capture(run,op,fixture.owner.source)
        self.assertEqual(run['artifacts'],{});self.assertEqual(run['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
