"""Production mission/runtime owners with controlled model boundaries."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from lion_studio import development_task_interpretation as ti
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_worker import intent_digest
from lion_studio.store import digest,ConflictError
import test_outline_full_chain_r16_9_2 as base
from test_task_interpretation_r16_9_17 import INCIDENTS


class TaskInterpretationFlowTests(unittest.TestCase):
    for _method in ('setUp','invoke','wait_for','base_setup','finish_jobs','local','provider','start',
                    'read_until','worker_plan','route_invocations','reopen_real','outline_until_stopped'):
        locals()[_method]=getattr(base.OutlineFullChainTests,_method)
    del _method

    def prepare_subject(self,identifier,answer=0,small=False):
        self.paths=INCIDENTS[0]['source_baseline'];self.before={}
        for path,text in self.paths.items():
            if small:text='.cad-panel{width:166px}\n' if path.endswith('.css') else '// controlled dependency\n'
            file=self.root/path;file.parent.mkdir(parents=True,exist_ok=True);file.write_bytes(text.encode());self.before[path]=text
        self.outline_finish=['stop'];self.worker_inputs=[]
        def response(result,body):
            data=prompt_data(body['messages'][-1]['content'])
            if 'files' in data:
                self.worker_inputs.append(deepcopy(data))
                value={'changes':[{'source_index':0,'old_text':'width:166px','new_text':'width:332px'}],'more':False}
                result['choices'][0]['message']['content']=json.dumps(value)
            else:result['choices'][0]['message']['content']=INCIDENTS[0]['local_outputs'][answer]['answer']
        self.model_response_hook=response
        return self.service.prepare({'id':identifier,'execution_mode':'IMPLEMENT','description':INCIDENTS[0]['description'],
            'ref':'ui:scene.controls','context':{},
            'source_selection':[{'path':p,'sha256':sha256(text.encode()).hexdigest()} for p,text in self.before.items()]})['run']

    def assert_ready(self,answer):
        prepared=self.prepare_subject('interpretation-extra-'+str(answer),answer)
        self.start(prepared);ready=self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'));self.assertEqual(len(self.http_model_calls),1)
        self.assertEqual(ready['task_outline']['raw_response'],INCIDENTS[0]['local_outputs'][answer]['answer'])
        profile=ready['subject_profile'];self.assertEqual(profile['name'],'Manipulator sceny')
        self.assertEqual(profile['reference'],prepared['subject_ref']);self.assertEqual(self.provider_calls,[])
        self.assertEqual(ready['planning_data']['subject_profile'],profile)
        sent=prompt_data(self.http_model_calls[0]['messages'][-1]['content']);self.assertEqual(sent['subject_profile'],profile)
        self.assertEqual(sent['description'],prepared['description']);self.assertEqual(ready['task_outline']['normalized_needs'],[])
        self.assertEqual(ready['planning_data']['local_task_outline']['interpretation_evidence'],ready['task_outline']['interpretation_evidence'])
        for path,text in self.before.items():self.assertEqual((self.root/path).read_bytes(),text.encode())
        return ready

    def test_exact_step_summaries_pass_production_http_journal_without_a_second_inference(self):
        ready=self.assert_ready(0);self.assertEqual(len(ready['task_outline']['interpretation_evidence']['annotations']),3)
        self.reopen_real();self.assertEqual(self.service.observe(ready['id'])['run']['task_outline'],ready['task_outline'])
        self.assertEqual(len(self.http_model_calls),1)

    def test_exact_root_source_refs_pass_production_http_journal_without_scope_promotion(self):
        ready=self.assert_ready(1);self.assertEqual(len(ready['task_outline']['interpretation_evidence']['annotations']),1)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_goal_subject_and_design_policy_reach_saas_worker_and_independent_review(self):
        prepared=self.prepare_subject('interpretation-full-owner-flow',answer=0,small=True)
        self.start(prepared);ready=self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'));self.assertEqual(self.provider_calls,[])
        css=next(p for p in self.before if p.endswith('.css'));plans=[];reviews=[]
        def plan(data):
            plans.append(deepcopy(data))
            return {'schema':'lion.fleet-implementation-plan/v2','title':'Jawne wymaganie szerokości',
                'summary':'Operator wymaga podwojenia: 166 * 2 = 332; dodatkowe funkcje wymagają oceny UI.',
                'steps':[{'id':'s1','title':'Podwojenie szerokości','description':'CSS 166 -> 332; bez zastępowania wymagań poradą LOCAL.',
                    'target_refs':['source:'+css],'source_refs':[css],'depends_on':[], 'verification':['Sprawdzić szerokość 332px i cały cel w UI.']}],
                'changes':[],'unknowns':['Rozsądny wariant responsive jest założeniem projektu, nie nową zgodą.'],
                'needs':[{'kind':'VERIFICATION','reason':'Potrzebna ocena pełnego celu UI.','predicate':'Szerokość, pasek opcji i przesuwanie działają.'}],
                'worker_tasks':[{'id':'w1','drone_id':'drone:builder-01','depends_on':[],
                    'order':{'schema':'lion.source-worker-order/v1','request_id':prepared['id'],'intent_digest':intent_digest(prepared),
                        'worker_ref':'worker.source.local','instruction':'Podwój szerokość .cad-panel 166 -> 332. Pozostały cel wymaga osobnego dowodu UI.',
                        'source_refs':[css],'verification':['CSS pozostaje poprawny; pełny cel UI nadal wymaga dowodu.']},
                    'source_requirements':[{'kind':'INPUT_FILE','path':css,'sha256':sha256(self.before[css].encode()).hexdigest(),'reason':'Kompletny mały stylesheet.'}]}]}
        self.owner.plan_factory=plan
        def review(data,pin):
            reviews.append(deepcopy(data))
            return {'schema':'lion.source-worker-review/v1','request_id':data['request_id'],'review_digest':pin,
                'verdict':'NEEDS_EVIDENCE','summary':'Kandydat podwaja szerokość; pełny cel UI nie jest potwierdzony.',
                'findings':[],'unverified':['Potrzebny dowód paska opcji i przesuwania.']}
        self.owner.review_factory=review
        self.service.ensure_provider=lambda:self.provider_calls.append('EXPLICIT_SAAS_START') or {'state':'CANONICAL_NODE_READY'}
        self.start(ready);stopped=self.read_until(ready['id'],{'NEEDS_VERIFICATION','WORKER_FAILED','REJECTED','NEEDS_DECISION','NEEDS_CAPABILITY'})
        self.assertEqual(stopped['state'],'NEEDS_VERIFICATION',stopped.get('reason'))
        self.assertIn('dwa razy',plans[-1]['description']);self.assertEqual(plans[-1]['subject_profile'],ready['subject_profile'])
        self.assertIn('INTENT_AMBIGUITY',plans[-1]['task_interpretation_rules'])
        self.assertEqual(self.worker_inputs[0]['operator_instruction'],prepared['description'])
        self.assertEqual(self.worker_inputs[0]['task_subject']['reference'],prepared['subject_ref'])
        self.assertEqual(reviews[-1]['subject_profile'],prepared['subject_profile'])
        self.assertEqual(reviews[-1]['operator_instruction'],prepared['description'])
        self.assertIn('332px',stopped['candidate_changes'][0]['content']);self.assertEqual((self.root/css).read_text(),self.before[css])
        self.assertEqual(self.provider_calls,['EXPLICIT_SAAS_START']);self.assertEqual(len(self.http_model_calls),2)

    def test_old_known_extra_failure_can_prepare_one_new_interpretation_without_inference(self):
        with patch('lion_studio.development_task_interpretation.contract',return_value=None):
            prepared=self.prepare_subject('legacy-interpretation-extra',answer=1)
        self.start(prepared);old=self.outline_until_stopped(prepared)
        self.assertEqual(old['state'],'OUTLINE_BLOCKED');self.assertTrue(old['outline_control']['successor']['allowed'])
        self.wait_for(lambda:old['id'] not in self.service.fleet.outline_jobs)
        original=deepcopy(self.service._load(old['id'])['payload']);calls=len(self.http_model_calls)
        body={'id':'new-interpretation-program','description':old['description'],'execution_mode':'IMPLEMENT',
            'ref':old['reference'],'predecessor_id':old['id'],'source_selection':[{'path':p['path'],'sha256':p['sha256']} for p in old['source_pins']]}
        new=self.service.prepare(body)['run'];self.assertEqual(new['state'],'PREPARED',new.get('reason'))
        self.assertEqual(new['interpretation_contract'],ti.contract());self.assertEqual(new['source_pins'],old['source_pins'])
        self.assertEqual(len(self.http_model_calls),calls);self.assertEqual(self.service._load(old['id'])['payload'],original)
        duplicate=self.service.prepare({**body,'id':'duplicate-interpretation-program'})['run']
        self.assertEqual(duplicate['state'],'DEFERRED');self.assertEqual(duplicate['defer']['reason'],'NO_NEW_EVIDENCE')

    def test_owner_subject_profile_tamper_blocks_before_model_start(self):
        prepared=self.prepare_subject('interpretation-profile-tamper');record=self.service._load(prepared['id'])
        run=deepcopy(record['payload']);run['subject_profile']['name']='Other object'
        self.service.registry.put({**record,'payload':run},record['revision'])
        with self.assertRaises(ConflictError):self.start(prepared)
        self.assertEqual(self.http_model_calls,[]);self.assertEqual(self.provider_calls,[])

    def test_archived_design_question_gets_one_unlaunched_successor_with_new_context(self):
        with patch('lion_studio.development_task_interpretation.contract',return_value=None):
            prepared=self.prepare_subject('old-design-question',answer=0)
        def valid_outline(result,body):
            result['choices'][0]['message']['content']=INCIDENTS[1]['local_outputs'][0]['answer']
        self.model_response_hook=valid_outline;self.start(prepared);ready=self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'))
        self.owner.plan_factory=lambda data:{'schema':'lion.fleet-implementation-plan/v2','title':'Pytanie',
            'summary':'Jaki dokładnie wariant wymiaru?', 'steps':[], 'changes':[], 'unknowns':[], 'worker_tasks':[],
            'needs':[{'kind':'INTENT_AMBIGUITY','reason':'Brak dokładnego parametru projektu.'}]}
        self.service.ensure_provider=lambda:{'state':'CANONICAL_NODE_READY'}
        self.start(ready);old=self.read_until(ready['id'],{'NEEDS_DECISION','REJECTED'})
        self.assertEqual(old['state'],'NEEDS_DECISION',old.get('reason'))
        self.assertTrue(old['outline_control']['successor']['allowed'])
        original=deepcopy(self.service._load(old['id'])['payload']);calls=len(self.http_model_calls);sends=len(self.owner.chats)
        body={'id':'design-question-successor','description':old['description'],'execution_mode':'IMPLEMENT','ref':old['reference'],
            'predecessor_id':old['id'],'source_selection':[{'path':p['path'],'sha256':p['sha256']} for p in old['source_pins']]}
        new=self.service.prepare(body)['run'];self.assertEqual(new['state'],'PREPARED',new.get('reason'))
        self.assertEqual(new['interpretation_contract'],ti.contract());self.assertEqual(new['subject_profile']['reference'],old['subject_ref'])
        self.assertEqual(self.service._load(old['id'])['payload'],original)
        self.assertEqual(len(self.http_model_calls),calls);self.assertEqual(len(self.owner.chats),sends)
        duplicate=self.service.prepare({**body,'id':'design-question-duplicate'})['run']
        self.assertEqual(duplicate['state'],'DEFERRED');self.assertEqual(duplicate['defer']['reason'],'NO_NEW_EVIDENCE')


if __name__=='__main__':unittest.main()
