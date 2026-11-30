import json,tempfile,threading,unittest
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from lion_studio.server import StudioHTTPServer
from lion_studio.communication_devices import ref

class CommunicationHTTPTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.server=StudioHTTPServer(('127.0.0.1',0),cls.tmp.name);cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start();cls.url='http://127.0.0.1:'+str(cls.server.server_port)
 @classmethod
 def tearDownClass(cls):cls.server.shutdown();cls.thread.join();cls.server.server_close();cls.tmp.cleanup()
 def api(self,op,body=None,headers=None):
  h={'Content-Type':'application/json','X-Lion-Token':self.server.token} if body is not None else {}
  h.update(headers or {})
  with urlopen(Request(self.url+'/api/devices/'+op,data=None if body is None else json.dumps(body).encode(),headers=h),timeout=30) as r:return json.loads(r.read())
 def test_01_open_is_read_only_and_auth_is_not_worker_token(self):
  self.api('catalog');self.api('schema');self.assertEqual(self.server.holomosaic.snapshot()['exchanges'],[])
  for headers in ({'X-Lion-Token':'bad'},{'X-Lion-Token':'','X-Lion-Broker-Token':self.server.holomosaic.worker_token},{'Origin':'https://unrelated.invalid'}):
   with self.assertRaises(HTTPError) as e:self.api('session/create',{'session_id':'denied'},headers)
   self.assertEqual(e.exception.code,403)
 def test_02_full_http_mapper_pipeline_and_digest_guard(self):
  records=self.api('catalog')['records'];get=lambda k,i:next(x for x in records if x['kind']==k and x['id']==i)
  b=self.api('save',{'kind':'BINDING','id':'http-bind','name':'HTTP mapper','data':{'device':ref(get('DEVICE','device-json-map')),'contract':ref(get('CONTRACT','contract-json')),'scope':{'kind':'PROJECT','source':'NONE'},'transform':{'answer':'/input/source'},'prompt_template':''}})
  f=self.api('save',{'kind':'FUNCTION','id':'http-function','name':'HTTP function','data':{'binding':ref(b),'deck':True}})
  session=self.api('session/create',{'session_id':'http-session','function':ref(f)})
  p=self.api('plan',{'request_id':'http-request','session_id':session['id'],'input':{'source':{'count':7}}})
  self.assertEqual(p['state'],'PLANNED')
  with self.assertRaises(HTTPError) as e:self.api('execute',{'request_id':p['id'],'plan_digest':'wrong'})
  self.assertEqual(e.exception.code,400)
  body={'request_id':p['id'],'plan_digest':p['plan_digest']};a=self.api('execute',body);z=self.api('execute',body);self.assertEqual(a['output'],{'answer':{'count':7}});self.assertEqual(a['output_digest'],z['output_digest'])
  self.assertEqual(self.api('timeline?session_id=http-session')['total'],1)
  self.assertIsNone(self.server._registry,'Communication publication must not trigger full source indexing')
  self.assertEqual(self.server.holomosaic.snapshot()['exchanges'],[])
 def test_03_configuration_conflict_is_409(self):
  c=self.api('record?kind=CONTRACT&id=contract-chat');c['data']['description']='HTTP edited'
  body={'kind':c['kind'],'id':c['id'],'name':c['name'],'data':c['data'],'expected_revision':c['revision']}
  self.api('save',body)
  with self.assertRaises(HTTPError) as e:self.api('save',body)
  self.assertEqual(e.exception.code,409)

 def test_04_malformed_contract_is_400_and_does_not_create_record(self):
  body={'kind':'CONTRACT','id':'http-malformed','name':'Malformed','data':{'input_schema':{'type':'object','properties':{'message':{'type':'string'}},'required':[['message']]},'output_schema':{'type':'string'}}}
  with self.assertRaises(HTTPError) as error:self.api('save',body)
  self.assertEqual(error.exception.code,400)
  self.assertEqual(self.api('history?kind=CONTRACT&id=http-malformed')['versions'],[])
