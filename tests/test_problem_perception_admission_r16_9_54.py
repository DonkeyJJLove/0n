"""The actual R53 cache conflict through real prepare/start/advance owners.

Model choices are controlled; native acquisition is independently measured.
These tests never replay or reactivate the user's failed mission.
"""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from lion_studio import problem_semantics,problem_kernel as kernel
from lion_studio.store import ConflictError,digest
import test_problem_loop_r16_9_24 as f

PATH='src/lion_studio/web/communication-devices.js'


class PerceptionAdmissionTests(unittest.TestCase):
    def fixture(self, observed='UNAVAILABLE'):
        h=f.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        target=h.root/PATH;target.parent.mkdir(parents=True)
        target.write_bytes((Path(__file__).resolve().parents[1]/PATH).read_bytes())
        service=h.service([f.brief('source.read',{'path':PATH,'start_line':1,'end_line':3}),
            f.brief('data.aggregate',{'values':[1,2],'operation':'sum'}),
            f.brief('data.aggregate',{'values':[2,3],'operation':'sum'})])
        run=service.prepare({'id':'r54-perception-admission','description':
            'Chciałbym aby napis w nagłówku (Panel Główny) zniknął. Nie podoba mi się to wizualnie.',
            'perception_policy':'SOURCE_BOUND_UI_V1'})['run']
        service.start({'id':run['id'],'expected_digest':run['digest']})
        service.advance(run['id']);service.advance(run['id'])
        run=deepcopy(service._load(run['id'])['payload'])
        self.assertEqual(run['source_pins'][PATH],h.owner.source.read(PATH)['sha256'])
        self.assertEqual(len(service.models.calls),1);self.assertIsNone(run['pending'])
        surface={'items':[{'selector':'#cm-title','tag':'h1','label':'Panel Główny','visible':True}]} if observed=='OBSERVED' else None
        verifier=patch('lion_studio.problem_ui_verification.verify',return_value={
            'status':'PASS' if surface else 'UNAVAILABLE','surface_observation':surface,'findings':[]})
        return h,service,run,verifier

    def test_observation_is_saved_and_reprojected_before_the_second_model_call(self):
        h,service,run,verifier=self.fixture('OBSERVED');before=digest(run['program']['binding'])
        with verifier:result=service.advance(run['id'])['run']
        self.assertEqual(len(service.models.calls),2);self.assertNotEqual(result['state'],'OUTCOME_UNKNOWN')
        self.assertEqual(result['semantic_cloud'],problem_semantics.build(result))
        observations=[o for o in result['observations'] if o['operation']['capability']=='source.perception']
        self.assertEqual(len(observations),1);self.assertEqual(observations[0]['result']['status'],'OBSERVED')
        self.assertEqual(digest(result['program']['binding']),before);self.assertEqual(result['source_effect'],'NONE')
        self.assertFalse(result['goal_verified']);self.assertEqual(result['artifacts'],{})

    def test_unavailable_engine_is_retained_once_and_does_not_block_admission(self):
        h,service,run,verifier=self.fixture()
        with verifier as probe:
            service.advance(run['id']);service.advance(run['id']);result=service.advance(run['id'])['run']
        self.assertEqual(probe.call_count,1);self.assertEqual(len(service.models.calls),3)
        self.assertEqual(len([o for o in result['observations'] if o['operation']['capability']=='source.perception']),1)

    def test_preexisting_semantic_tampering_is_refused_before_acquisition(self):
        h,service,run,verifier=self.fixture();run['semantic_cloud']['qualification']='tampered'
        with verifier as probe,self.assertRaisesRegex(ConflictError,'SEMANTIC_CONTEXT_CHANGED'):
            service._prepare_call(run)
        probe.assert_not_called();self.assertNotIn('perception_attempts',run)

    def test_bound_input_tampering_is_not_healed_by_rebuilding_projection(self):
        h,service,run,verifier=self.fixture();run['context']['operator_context']['foreign']='changed'
        with verifier as probe,self.assertRaisesRegex(ConflictError,'BOUND_INPUT_CHANGED'):
            service._prepare_call(run)
        probe.assert_not_called();self.assertEqual(len(service.models.calls),1)

    def test_observation_survives_a_later_unknown_model_delivery(self):
        h,service,run,verifier=self.fixture('OBSERVED')
        with verifier,patch.object(service.models,'submit',side_effect=TimeoutError('controlled delivery timeout')):
            result=service.advance(run['id'])['run']
        self.assertEqual(result['state'],'OUTCOME_UNKNOWN');self.assertIsNotNone(result['active_call'])
        self.assertTrue(any(o['operation']['capability']=='source.perception' for o in result['observations']))
        self.assertEqual(result['semantic_cloud'],problem_semantics.build(result))
        self.assertFalse(result['execution_status']['context_blocked_without_operation'])

    def test_history_without_an_unknown_call_explains_the_context_stop(self):
        h,service,run,verifier=self.fixture()
        run.update(state='OUTCOME_UNKNOWN',reason='PROBLEM_SEMANTIC_CONTEXT_CHANGED')
        value=service.view(service._save(run))['run']
        self.assertTrue(value['execution_status']['context_blocked_without_operation'])
        self.assertFalse(value['execution_status']['waiting_for_model'])
        self.assertIn('Brak wywołania do odczytu',value['next_action'])


if __name__=='__main__':unittest.main()
