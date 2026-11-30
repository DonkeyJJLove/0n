"""The source discovery owner must expose the actual bounded worker port."""
from copy import deepcopy
import unittest

import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_worker as worker, problem_workspace as workspace
from lion_studio.problem_solving import ProblemSolving, model_projection
from lion_studio.cognitive_prompt import prompt_data


class DiscoveredWorkerTests(unittest.TestCase):
    def start(self):
        fixture=fixtures.ProblemLoopTests('runTest');fixture.setUp();self.addCleanup(fixture.doCleanups)
        (fixture.root/'api.py').write_text('def scale(value):\n    return value * 2\n',encoding='utf-8')
        (fixture.root/'consumer.py').write_text('from api import scale\n\ndef result(value):\n    return scale(value)\n',encoding='utf-8')
        models=fixtures.Models([]);service=ProblemSolving(fixture.owner,models=models,background=False)
        run=service.prepare({'id':'discovered-inputs','description':'Change the API and its caller coherently.',
            'context':{'instance_ref':'scope','project_id':'project'},'criteria':[],
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        agenda.plan(run,{'obligations':[
            {'id':'api-work','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['api.py'],'description':'Update the API'},
            {'id':'caller-work','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['consumer.py'],'description':'Update the caller'},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'implementation','description':'Observe coherent behavior'}]})
        pin=run['goal_agenda']['plan_digest'];run['model_plan_reviews']={pin:{'plan_digest':pin,'verdict':'ACCEPT',
            'epistemic_class':'INFER','authority_effect':'NONE','execution_effect':'NONE'}}
        op={'capability':'source.discover','arguments':{'path':''}}
        observation=kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:source.discover')
        return fixture,service,models,run,observation

    def test_actual_discovery_exposes_worker_before_explicit_source_read(self):
        _,service,models,run,_=self.start();before=deepcopy(run)
        _,data,_=service._cognitive_input(run,purpose='REASON',provider='LOCAL',instruction='Choose one operation.',data=model_projection(run))
        self.assertIn('source.worker',data['interfaces'],'Registered construction must also be selectable')
        interface=data['interfaces']['source.worker']
        variants=[selection for option in interface.get('oneOf',[interface])
            for selection in option['sources*']['items']['oneOf']]
        eligible={path for row in variants for path in row.get('path*',[])}
        self.assertEqual(eligible,{'api.py','consumer.py'})
        self.assertIsNone(data['source_workspace']['artifact_id'])
        self.assertEqual(data['source_workspace']['planned_artifact_id'],'implementation')
        self.assertEqual(data['source_workspace']['state'],'PLANNED_UNMATERIALIZED')
        self.assertEqual(run,before);self.assertEqual(run['source_pins'],{});self.assertEqual(run['artifacts'],{})
        self.assertEqual(models.calls,[])

    def test_worker_still_captures_actual_current_bytes_and_pins_before_inference(self):
        fixture,service,models,run,_=self.start()
        run['pending']={'capability':'source.worker','arguments':{'provider':'LOCAL','artifact_id':'implementation',
            'obligation_id':'api-work','task':'Propose the bounded API change.',
            'sources':[{'path':'api.py','selection':'CURRENT_FILE'}]},'id':'pending-worker','focus':'root'}
        service._save(run)  # Bind owner-acquired fixture observations before preparation.
        call=service._prepare_call(run)
        self.assertEqual(call['purpose'],'SOURCE_WORKER')
        self.assertEqual(call['worker_binding']['files'][0]['content'],(fixture.root/'api.py').read_bytes().decode('utf-8'))
        self.assertIn('api.py',run['source_pins']);self.assertEqual(models.calls,[])
        self.assertEqual(run['source_effect'],'NONE')

    def test_mutated_model_or_readonly_inventory_cannot_supply_owner_size_bound(self):
        _,_,_,run,observation=self.start();observation['result']['items'][0]['bytes']=0
        self.assertEqual(worker.discovered_inventory(run),[])
        forged=deepcopy(observation);forged['observer']='model:LOCAL';run['observations']=[forged]
        self.assertEqual(worker.discovered_inventory(run),[])

    def test_large_discovered_file_requires_an_actual_bounded_window(self):
        fixture,service,_,run,_=self.start();(fixture.root/'api.py').write_text('x'*10001,encoding='utf-8')
        op={'capability':'source.discover','arguments':{'path':''}}
        kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:source.discover')
        _,data,_=service._cognitive_input(run,purpose='REASON',provider='LOCAL',instruction='Choose.',data=model_projection(run))
        interface=data['interfaces']['source.worker']
        variants=[selection for option in interface.get('oneOf',[interface])
            for selection in option['sources*']['items']['oneOf']]
        eligible={path for row in variants for path in row.get('path*',[])}
        self.assertNotIn('api.py',eligible);self.assertIn('consumer.py',eligible)

    def test_multiple_planned_candidates_do_not_silently_choose_one(self):
        _,_,_,run,_=self.start()
        run['goal_agenda']['obligations'][1]['artifact_id']='other'
        value=workspace.view(run)
        self.assertIsNone(value['artifact_id']);self.assertEqual(value['planned_artifact_ids'],['implementation','other'])
        self.assertEqual(run['artifacts'],{})


if __name__=='__main__':unittest.main()
