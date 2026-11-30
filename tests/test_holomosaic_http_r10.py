from legacy_native_fixture import use_legacy_native
import json
import tempfile
import threading
import unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from lion_studio.server import StudioHTTPServer
from lion_studio.holomosaic import sha
class HolomosaicHTTPTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.s=StudioHTTPServer(('127.0.0.1',0),self.tmp.name);use_legacy_native(self.s);self.thread=threading.Thread(target=self.s.serve_forever,daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.s.server_port)
 def tearDown(self):self.s.shutdown();self.s.server_close();self.thread.join();self.tmp.cleanup()
 def api(self,op,body=None,worker=False,bad=False):
  headers={}
  if body is not None:headers={'Content-Type':'application/json',('X-Lion-Broker-Token' if worker else 'X-Lion-Token'):'bad' if bad else self.s.holomosaic.worker_token if worker else self.s.token}
  req=Request(self.url+'/api/holomosaic/'+op,data=None if body is None else json.dumps(body).encode(),headers=headers)
  with urlopen(req,timeout=10) as r:return json.loads(r.read())
 def test_actual_http_flow_is_bound_and_visible(self):
  cv=self.api('conversation',{'name':'HTTP integration'});p=self.api('plan',{'request_id':'http-exact','conversation_id':cv['id'],'message':'hello'});self.api('execute',{'request_id':p['id'],'identity_digest':p['identity_digest']})
  self.assertEqual(self.api('status')['exchanges'][0]['state'],'QUEUED')
  instance=self.s.holomosaic.instance;job=self.api('worker/claim',{'instance':instance},worker=True)['job']
  self.api('worker/event',{'instance':instance,'request_id':p['id'],'state':'SUBMIT_INTENT'},worker=True)
  self.api('worker/event',{'instance':instance,'request_id':p['id'],'state':'REPLY_OBSERVED'},worker=True)
  result=self.api('worker/complete',{'instance':instance,'request_id':p['id'],'native_url':'https://chatgpt.com/c/test-native','native_thread_ref':'test-native','text':'answer','evidence':{'method':'NATIVE_UI_REOPEN_READBACK','payload_digest':job['projection_digest'],'response_digest':sha('answer'),'user_marker':p['id'],'reopened':True,'project_url':p['project_url']}},worker=True)
  self.assertEqual(result['state'],'DELIVERED');self.assertEqual(self.api('status')['exchanges'][0]['response'],'answer')
 def test_operator_cannot_forge_browser_completion(self):
  with self.assertRaises(HTTPError) as e:self.api('worker/complete',{'request_id':'forged'})
  self.assertEqual(e.exception.code,403)
  with self.assertRaises(HTTPError):self.api('conversation',{},bad=True)
 def test_ui_is_served_from_studio_and_links_new_subsystem(self):
  with urlopen(self.url+'/broker.html') as r:html=r.read().decode()
  self.assertIn('Broker holomozaikowy',html);self.assertIn('/broker-page.js',html)
  with urlopen(self.url+'/control-deck.js') as r:script=r.read().decode()
  self.assertIn("'holomosaic', 'Broker 0!n'",script)
