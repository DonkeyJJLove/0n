import json
from pathlib import Path
import tempfile
import unittest
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from lion_studio.holomosaic import HolomosaicBroker,sha

class HolomosaicTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.b=HolomosaicBroker(self.temp.name,Path(__file__).resolve().parents[1]);self.cv=self.b.conversation('test')
 def tearDown(self):self.temp.cleanup()
 def plan(self,rid='request-1',**extra):return self.b.plan({'request_id':rid,'conversation_id':self.cv['id'],'message':'Pytanie?',**extra})
 def active(self):
  p=self.plan();self.b.execute(p['id'],p['identity_digest']);return self.b.claim(self.b.instance)
 def event(self,p,state,**extra):return self.b.event({'request_id':p['id'],'instance':self.b.instance,'state':state,**extra})
 def completed_body(self,p):
  return {'request_id':p['id'],'instance':self.b.instance,'text':'Odpowiedź','native_url':'https://chatgpt.com/c/native-id','native_thread_ref':'native-id','evidence':{'method':'NATIVE_UI_REOPEN_READBACK','payload_digest':p['projection_digest'],'response_digest':sha('Odpowiedź'),'user_marker':p['id'],'reopened':True,'project_url':p['project_url']}}
 def test_idempotent_plan_and_collision(self):
  p=self.plan();self.assertEqual(self.plan(),p)
  with self.assertRaises(ValueError):self.plan(message='inna')
 def test_execute_and_claim_exactly_once_across_threads(self):
  p=self.plan();self.b.execute(p['id'],p['identity_digest'])
  with ThreadPoolExecutor(max_workers=5) as pool:claims=list(pool.map(lambda _:self.b.claim(self.b.instance),range(5)))
  self.assertEqual(sum(x is not None for x in claims),1);self.assertEqual(self.b.execute(p['id'],p['identity_digest'])['state'],'CLAIMED')
 def test_no_bridge_before_verified_reopen(self):
  p=self.active();self.event(p,'SUBMIT_INTENT')
  with self.assertRaises(ValueError):self.b.complete(self.completed_body(p))
  self.assertIsNone(self.b.snapshot()['conversations'][0]['native_thread_ref'])
 def test_native_reply_and_graph(self):
  p=self.active();self.event(p,'SUBMIT_INTENT');self.event(p,'REPLY_OBSERVED',native_url='https://chatgpt.com/c/native-id',native_thread_ref='native-id');done=self.b.complete(self.completed_body(p))
  self.assertEqual(done['state'],'DELIVERED');self.assertEqual(self.b.complete(self.completed_body(p))['response_digest'],done['response_digest'])
  snapshot=self.b.snapshot();self.assertEqual(snapshot['conversations'][0]['native_thread_ref'],'native-id');self.assertTrue(any(x['type']=='BOUND_TO' for x in snapshot['graph']['relations']));self.assertTrue(any(x['type']=='ANSWERS' for x in snapshot['graph']['relations']))
 def test_restart_never_resends(self):
  p=self.active();self.event(p,'SUBMIT_INTENT');restarted=HolomosaicBroker(self.temp.name,self.b.root)
  self.assertEqual(restarted.get(p['id'])['state'],'RECOVERY_REQUIRED');self.assertIsNone(restarted.claim(restarted.instance));self.assertEqual(restarted.get(p['id'])['send_count'],1)
 def test_recovery_is_readback_only(self):
  p=self.active();self.event(p,'SUBMIT_INTENT');self.event(p,'SEND_UNKNOWN');self.b.recover(p['id'],'https://chatgpt.com/c/native-id');job=self.b.claim(self.b.instance)
  self.assertTrue(job['recovery']);self.assertEqual(job['send_count'],1);self.assertEqual(job['native_url'],'https://chatgpt.com/c/native-id')
  with self.assertRaises(ValueError):self.event(job,'SUBMIT_INTENT')
  self.event(job,'REPLY_OBSERVED');self.assertEqual(self.b.complete(self.completed_body(job))['state'],'DELIVERED')
 def test_unknown_send_blocks_next_native_job(self):
  p=self.active();self.event(p,'SUBMIT_INTENT');self.event(p,'SEND_UNKNOWN')
  next_job=self.plan('next');self.b.execute(next_job['id'],next_job['identity_digest'])
  self.assertIsNone(self.b.claim(self.b.instance))
  self.b.recover(p['id'],'https://chatgpt.com/c/native-id')
  self.assertEqual(self.b.claim(self.b.instance)['id'],p['id'])
 def test_wrong_url_and_hash_denied(self):
  p=self.active();self.event(p,'SUBMIT_INTENT');self.event(p,'REPLY_OBSERVED');body=self.completed_body(p);body['evidence']['payload_digest']='0'*64
  with self.assertRaises(ValueError):self.b.complete(body)
  body=self.completed_body(p);body['native_url']='https://evil.example/c/native-id'
  with self.assertRaises(ValueError):self.b.complete(body)
 def test_worker_is_not_operator(self):
  p=self.active()
  with self.assertRaises(ValueError):self.b.event({'request_id':p['id'],'state':'SUBMIT_INTENT','instance':'foreign'})
 def test_text_artifacts_and_experience_are_first_class(self):
  self.plan(artifacts=[{'id':'input-a','content':'źródło'}]);snapshot=self.b.snapshot();self.assertTrue(any(x['kind']=='EXPERIENCE' for x in snapshot['graph']['artifacts']));self.assertTrue(any(x['type']=='INPUT_TO' for x in snapshot['graph']['relations']))
 def test_local_payload_names_its_actual_transport(self):
  local=self.plan('local-transport',route='LOCAL')
  self.assertIn('Transport: LOCAL_API.',local['payload']);self.assertEqual(local['response_transport'],'LOCAL_API')
  self.assertEqual(local['envelope']['recipient_refs'],['urn:0n:provider:LOCAL:MODEL'])
 def test_existing_bridge_used_for_next_message(self):
  p=self.active();self.event(p,'SUBMIT_INTENT');self.event(p,'REPLY_OBSERVED');self.b.complete(self.completed_body(p));p2=self.plan('next');self.b.execute(p2['id'],p2['identity_digest']);self.assertEqual(self.b.claim(self.b.instance)['native_thread_ref'],'native-id')
 def test_no_automatic_legacy_replay(self):self.assertEqual(self.b.snapshot()['exchanges'],[]);self.assertFalse(self.b.snapshot()['legacy_requests_replayed'])

 def test_recovery_queue_cannot_bypass_active_browser_job(self):
  # Persisted recovery backlog can contain more than one old browser attempt.
  # Admit one readback at a time, even when another readback remains queued.
  first=self.plan('recover-first');second=self.plan('recover-second')
  with self.b.db() as db:
   for item in (first,second):
    item.update(state='RECOVERY_QUEUED',recovery=True,send_count=1)
    self.b._save(db,item)
  claimed=self.b.claim(self.b.instance);self.assertEqual(claimed['id'],first['id'])
  with ThreadPoolExecutor(max_workers=4) as pool:
   self.assertEqual(list(pool.map(lambda _:self.b.claim(self.b.instance),range(4))),[None]*4)
  self.event(claimed,'REPLY_OBSERVED');self.b.complete(self.completed_body(claimed))
  self.assertEqual(self.b.claim(self.b.instance)['id'],second['id'])

 def test_restart_of_local_call_is_unknown_and_cannot_enter_native_queue(self):
  planned=self.plan('local-inflight',route='LOCAL')
  with patch('lion_studio.holomosaic.threading.Thread'):
   self.b.execute(planned['id'],planned['identity_digest'],lambda _:self.fail('No provider call expected'))
  restarted=HolomosaicBroker(self.temp.name,self.b.root)
  found=restarted.get(planned['id'])
  self.assertEqual(found['state'],'RECOVERY_REQUIRED');self.assertEqual(found['error'],'LOCAL_OUTCOME_UNKNOWN')
  self.assertEqual(restarted.execute(planned['id'],planned['identity_digest'])['state'],'RECOVERY_REQUIRED')
  with self.assertRaisesRegex(ValueError,'REQUIRES_SAAS'):
   restarted.recover(planned['id'],'https://chatgpt.com/c/native-id')
  self.assertIsNone(restarted.claim(restarted.instance));self.assertEqual(found['send_count'],0)

 def test_local_completion_checks_admission_and_is_idempotent(self):
  saas=self.plan('saas-planned')
  with self.assertRaisesRegex(ValueError,'HM_LOCAL_RESULT_ROUTE'):
   self.b.local_result(saas['id'],'answer',{})
  p=self.plan('local-planned',route='LOCAL')
  with self.assertRaisesRegex(ValueError,'HM_LOCAL_RESULT_NOT_READY'):
   self.b.local_result(p['id'],'answer',{})
  with patch('lion_studio.holomosaic.threading.Thread'):
   self.b.execute(p['id'],p['identity_digest'])
  delivered=self.b.local_result(p['id'],'answer',{'provider':'fixture'})
  self.assertEqual(self.b.local_result(p['id'],'answer',{'provider':'fixture'}),delivered)
  with self.assertRaisesRegex(ValueError,'HM_RESULT_CONFLICT'):
   self.b.local_result(p['id'],'different',{})
  self.assertEqual(self.b.get(p['id']),delivered)

 def test_browser_cannot_launch_or_heartbeat_after_close(self):
  self.b.close();self.b.close()
  with self.assertRaisesRegex(ValueError,'HM_BROWSER_CLOSED'):self.b.launch('http://127.0.0.1:1')
  with self.assertRaisesRegex(ValueError,'HM_BROWSER_CLOSED'):self.b.heartbeat({'instance':self.b.instance,'state':'READY'})
  self.assertEqual(self.b.snapshot()['runtime']['state'],'STOPPED')

 def test_close_waits_for_startup_and_stops_created_child(self):
  entered=threading.Event();release=threading.Event();closing=threading.Event()
  class Child:
   terminated=False
   def poll(self):return 0 if self.terminated else None
   def terminate(self):self.terminated=True
   def wait(self,timeout=None):return 0
  child=Child()
  def startup(url,show):
   entered.set()
   if not release.wait(5):raise AssertionError('startup fixture timed out')
   self.b.process=child
   return {'state':'STARTING'}
  def close():closing.set();self.b.close()
  with patch.object(self.b,'_launch',side_effect=startup),ThreadPoolExecutor(max_workers=2) as pool:
   start=pool.submit(self.b.launch,'http://127.0.0.1:1')
   self.assertTrue(entered.wait(2));stop=pool.submit(close)
   try:self.assertTrue(closing.wait(2));self.assertFalse(stop.done())
   finally:release.set()
   self.assertEqual(start.result(timeout=5)['state'],'STARTING');stop.result(timeout=5)
  self.assertTrue(child.terminated);self.assertEqual(self.b.snapshot()['runtime']['state'],'STOPPED')
