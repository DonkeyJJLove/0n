import tempfile,unittest,json
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from lion_studio.server import StudioHTTPServer
from lion_studio.communication_devices import ref
from lion_studio.holomosaic import sha
from lion_studio.store import ConflictError
from lion_studio.communication_contracts import schema_check,validate,render,parse_output,mapping
from legacy_native_fixture import use_legacy_native

class CommunicationDevicesTests(unittest.TestCase):
 def setUp(self):
  # Historical R11 worker-contract regression; production uses canonical Node.
  self.tmp=tempfile.TemporaryDirectory();self.s=StudioHTTPServer(('127.0.0.1',0),self.tmp.name);use_legacy_native(self.s);self.d=self.s.devices
 def tearDown(self):self.s.server_close();self.tmp.cleanup()
 def session(self,key='session-1',function='function-project-chat'):
  return self.d.create_session({'session_id':key,'function':ref(self.d.get('FUNCTION',function))})
 def plan(self,session=None,key='request-1',value=None,**kwargs):
  return self.d.plan({'request_id':key,'session_id':(session or self.session())['id'],'input':{'message':'Pytanie?'} if value is None else value,**kwargs})
 def mapper(self):
  dev=self.d.get('DEVICE','device-json-map');c=self.d.get('CONTRACT','contract-json')
  b=self.d.save('BINDING','bind-map','Mapa',{'device':ref(dev),'contract':ref(c),'scope':{'kind':'PROJECT','source':'NONE'},'transform':{'result':'/input/value'},'prompt_template':''})
  return self.d.save('FUNCTION','fn-map','Mapuj',{'binding':ref(b),'defaults':{},'deck':True})
 def deliver(self,p,text='Odpowiedź'):
  self.d.execute(p['id'],p['plan_digest']);h=self.s.holomosaic;job=h.claim(h.instance);self.assertEqual(job['id'],p['id'])
  for state in ['SUBMIT_INTENT','REPLY_OBSERVED']:h.event({'request_id':p['id'],'instance':h.instance,'state':state})
  h.complete({'request_id':p['id'],'instance':h.instance,'text':text,'native_url':'https://chatgpt.com/c/r11-native','native_thread_ref':'r11-native','evidence':{'method':'NATIVE_UI_REOPEN_READBACK','payload_digest':job['projection_digest'],'response_digest':sha(text),'user_marker':p['id'],'reopened':True,'project_url':job['project_url']}})
  return self.d.invocation(p['id'])
 def test_open_catalog_never_sends(self):
  self.d.catalog();self.d.catalog();self.assertEqual(self.s.holomosaic.snapshot()['exchanges'],[])
 def test_mapper_result_flows_into_next_function(self):
  self.mapper();s=self.session(function='fn-map');p=self.plan(s,value={'value':41});r=self.d.execute(p['id'],p['plan_digest']);self.assertEqual(r['output'],{'result':41})
  p2=self.plan(s,key='request-2',value={},from_invocation=p['id'],input_mapping={'value':'/output/result'})
  self.assertEqual(p2['input']['value'],41);self.assertEqual(self.d.execute(p2['id'],p2['plan_digest'])['output'],{'result':41})
 def test_revision_conflict_and_pinned_sessions(self):
  s=self.session();b=self.d.get('BINDING','bind-project-saas');data=b['data'];data['prompt_template']='Nowa: {{input.message}}';self.d.save('BINDING',b['id'],b['name'],data,b['revision'])
  with self.assertRaises(ConflictError):self.d.save('BINDING',b['id'],b['name'],data,b['revision'])
  p=self.plan(s);self.assertEqual(p['prompt'],'Pytanie?');self.assertEqual(p['binding']['revision'],1)
 def test_successor_freezes_predecessor_and_uses_new_conversation(self):
  old=self.session();self.deliver(self.plan(old));new=self.d.create_session({'session_id':'session-2','function':ref(self.d.get('FUNCTION','function-project-chat')),'predecessor':old['id']})
  self.assertNotEqual(new['conversation_id'],old['conversation_id']);self.assertEqual(new['binding_epoch'],2)
  with self.assertRaisesRegex(ValueError,'SESSION_FROZEN'):self.plan(old,key='request-old')
  self.assertIsNone(next(x for x in self.s.holomosaic.snapshot()['conversations'] if x['id']==new['conversation_id'])['native_thread_ref'])
 def test_complete_subtree_boundary_and_currentness(self):
  doc=self.s.store.get(self.s.store.list_projects()[0]['id']);doc['metadata']={};doc['artifacts']=[{'id':'root','parent_id':None},{'id':'a','parent_id':'root'},{'id':'b','parent_id':'a'},{'id':'outside','parent_id':None}];doc['relations']=[{'id':'in','source':{'artifact_id':'a'},'target':{'artifact_id':'b'}},{'id':'out','source':{'artifact_id':'b'},'target':{'artifact_id':'outside'}}];doc=self.s.store.save(doc,doc['revision']);scope={'kind':'MISSION','mission_id':'mission-1','source':'STUDIO','id':doc['project_id'],'revision':doc['revision'],'root_id':'root'}
  space=self.d.scope_preview(scope);self.assertEqual({x['id'] for x in space['nodes']},{'root','a','b'});self.assertEqual(len(space['boundary_relations']),1)
  base=self.d.get('BINDING','bind-project-saas');base['data']['scope']=scope;b=self.d.save('BINDING','subtree-bind','Subtree',base['data']);self.d.save('FUNCTION','fn-subtree','Subtree',{'binding':ref(b),'deck':True});s=self.session(function='fn-subtree');self.assertEqual(self.d.sync_registry()['errors'],[])
  sid='comm:space:'+s['space_id'];node=self.s.registry.get(sid+':node:'+sha('b')[:24])['artifact'];self.assertEqual(node['parent_id'],sid+':node:'+sha('a')[:24]);self.assertEqual(node['payload']['source_node_id'],'b')
  self.s.store.save(doc,doc['revision'])
  with self.assertRaises(ConflictError):self.d.scope_preview(scope)
 def test_input_validation_before_transport_plan(self):
  s=self.session()
  with self.assertRaisesRegex(ValueError,'PORT_TYPE'):self.plan(s,value={'message':42})
  self.assertEqual(self.s.holomosaic.snapshot()['exchanges'],[])
 def test_output_invalid_blocks_chain_retains_raw(self):
  dev=self.d.get('DEVICE','device-saas');c=self.d.get('CONTRACT','contract-json');b=self.d.save('BINDING','bind-json','JSON',{'device':ref(dev),'contract':ref(c),'scope':{'kind':'PROJECT','source':'NONE'},'prompt_template':'Odpowiedz JSON'});self.d.save('FUNCTION','fn-json','JSON',{'binding':ref(b),'defaults':{},'deck':True})
  s=self.session(function='fn-json');p=self.plan(s,value={'message':'test'});r=self.deliver(p,'to nie JSON');self.assertEqual(r['state'],'OUTPUT_INVALID');self.assertEqual(r['raw_response'],'to nie JSON')
  with self.assertRaisesRegex(ValueError,'UPSTREAM_NOT_VALIDATED'):self.plan(s,key='request-2',value={},from_invocation=p['id'],input_mapping={'value':'/output'})
 def test_drone_target_and_mission_envelope(self):
  b=self.d.get('BINDING','bind-project-saas');data=b['data'];data['scope']={'kind':'MISSION','mission_id':'mission-abc','source':'NONE'};data['participants']=[{'id':'drone:LD1','name':'Analityk','role':'Weryfikuj źródła'}];b=self.d.save('BINDING','bind-mission','Misja',data);self.d.save('FUNCTION','fn-mission','Misja',{'binding':ref(b),'defaults':{},'deck':True});s=self.session(function='fn-mission')
  p=self.plan(s,participant_id='drone:LD1');self.assertEqual(p['participant']['id'],'drone:LD1');h=self.s.holomosaic.get(p['id']);self.assertEqual(h['envelope']['mission_ref'],'mission-abc');self.assertIn('drone:LD1',h['payload'])
  with self.assertRaisesRegex(ValueError,'PARTICIPANT_OUTSIDE_BINDING'):self.plan(s,key='request-2',participant_id='drone:OTHER')
 def test_concurrent_execute_is_once_only(self):
  p=self.plan()
  with ThreadPoolExecutor(4) as pool:list(pool.map(lambda _:self.d.execute(p['id'],p['plan_digest']),range(4)))
  self.assertEqual(len(self.s.holomosaic.snapshot()['exchanges']),1);h=self.s.holomosaic;self.assertIsNotNone(h.claim(h.instance));self.assertIsNone(h.claim(h.instance))
 def test_registry_projection_has_result_and_relations(self):
  self.mapper();p=self.plan(self.session(function='fn-map'),value={'value':'x'});self.d.execute(p['id'],p['plan_digest']);self.assertEqual(self.d.sync_registry()['errors'],[])
  r=self.s.registry.get('comm:result:'+p['id'])['artifact'];self.assertEqual(r['payload']['output'],{'result':'x'});self.assertTrue(self.s.registry.neighbors('comm:invocation:'+p['id'])['items'])
 def test_variable_capture_provenance(self):
  self.mapper();p=self.plan(self.session(function='fn-map'),value={'value':7});self.d.execute(p['id'],p['plan_digest']);v=self.d.capture_output({'request_id':p['id'],'id':'var-7','name':'Siedem','pointer':'/result','value_schema':{'type':'integer'}});self.assertEqual(v['data']['value'],7);self.assertEqual(v['data']['provenance']['invocation_id'],p['id'])
 def test_archived_device_blocks_execution(self):
  p=self.plan();d=self.d.get('DEVICE','device-saas');self.d.save('DEVICE',d['id'],d['name'],d['data'],d['revision'],status='ARCHIVED')
  with self.assertRaisesRegex(ValueError,'REFERENCE_ARCHIVED'):self.d.execute(p['id'],p['plan_digest'])
  self.assertEqual(self.s.holomosaic.get(p['id'])['state'],'PLANNED')
 def test_request_idempotence(self):
  a=self.session();self.assertEqual(a,self.session());p=self.plan(a);self.assertEqual(p,self.plan(a))
  with self.assertRaisesRegex(ValueError,'INVOCATION_ID_CONFLICT'):self.plan(a,value={'message':'inna'})
 def test_unknown_schema_and_expression_rejected(self):
  with self.assertRaises(ValueError):schema_check({'type':'string','$ref':'https://arbitrary'})
  with self.assertRaises(ValueError):validate(True,{'type':'integer'})
  with self.assertRaises(ValueError):render('{{input.__class__}}',{'input':{}})

 def test_registry_subtree_pins_descendants_and_external_boundaries(self):
  registry=self.s.registry
  root=registry.put({'id':'r-root','name':'Root','kind':'mission'},0)['artifact']
  child=registry.put({'id':'r-child','name':'Child','kind':'drone','parent_id':'r-root'},0)['artifact']
  outside=registry.put({'id':'r-out','name':'Outside','kind':'external'},0)['artifact']
  registry.link({'id':'r-edge','source':'r-child','target':'r-out','kind':'references'},0)
  scope={'kind':'MISSION','mission_id':'mission-registry','source':'REGISTRY','id':'r-root','revision':root['revision'],'root_id':'r-root'}
  b=self.d.get('BINDING','bind-project-saas')['data'];b['scope']=scope
  saved=self.d.save('BINDING','registry-bind','Registry bind',b)
  snapshot=self.d.scope_preview(saved['data']['scope']);self.assertEqual(len(snapshot['nodes']),2);self.assertEqual(len(snapshot['boundary_relations']),1)
  registry.put({'id':'r-child','name':'Child changed'},child['revision'])
  with self.assertRaisesRegex(ConflictError,'SCOPE_SUBTREE_CHANGED'):self.d.scope_preview(saved['data']['scope'])

 def test_project_scope_cannot_retain_old_mission_id(self):
  b=self.d.get('BINDING','bind-project-saas')['data'];b['scope']['mission_id']='old-mission'
  saved=self.d.save('BINDING','project-clean','Project',b)
  self.assertNotIn('mission_id',saved['data']['scope'])

 def test_invalid_configuration_is_rejected_before_persistence(self):
  base=self.d.get('BINDING','bind-project-saas')['data']
  invalid=[('rag',[{'name':None,'content':'context'}],'RAG_TEXT_REQUIRED'),('participants',[{'id':'drone:A','name':{},'role':'Analyst'}],'PARTICIPANT_NAME')]
  for field,value,error in invalid:
   data=deepcopy(base);data[field]=value
   with self.subTest(field=field),self.assertRaisesRegex(ValueError,error):self.d.save('BINDING','invalid-bind','Invalid',data)
   self.assertEqual(self.d.history('BINDING','invalid-bind')['versions'],[])
  dev=self.d.get('DEVICE','device-json-map');contract=self.d.get('CONTRACT','contract-json')
  for path in ('/inputOther/value','/input/value~2'):
   data={'device':ref(dev),'contract':ref(contract),'transform':{'result':path},'prompt_template':''}
   with self.subTest(path=path),self.assertRaisesRegex(ValueError,'JSON_MAP_POINTER_REQUIRED'):self.d.save('BINDING','invalid-map','Invalid map',data)
  self.assertEqual(self.s.holomosaic.snapshot()['exchanges'],[])

 def test_frozen_session_and_completed_result_survive_device_restart(self):
  self.mapper();old=self.session(function='fn-map');p=self.plan(old,value={'value':17})
  result=self.d.execute(p['id'],p['plan_digest'])
  successor=self.d.create_session({'session_id':'session-next','function':ref(self.d.get('FUNCTION','fn-map')),'predecessor':old['id']})
  restored=type(self.d)(self.s.store.workspace,self.d.broker,self.d.store,self.d.catalogs,self.d.registry,self.d.invoke,self.d.publish_registry)
  self.assertEqual(restored.session(old['id'])['status'],'FROZEN');self.assertEqual(restored.session(successor['id'])['binding_epoch'],2)
  self.assertEqual(restored.invocation(p['id'])['output_digest'],result['output_digest'])
  self.assertEqual(restored.execute(p['id'],p['plan_digest'])['output'],{'result':17})
  self.assertEqual(restored.timeline(old['id'])['total'],1)

 def test_corrupt_frozen_space_is_rejected_before_transport_plan(self):
  session=self.session();original=self.d.space(session['space_id'])['snapshot'];snapshot=deepcopy(original);snapshot['nodes']=[{'id':'unbound-context'}]
  with self.d.db() as db:db.execute('UPDATE spaces SET body=? WHERE id=?',(json.dumps(snapshot),session['space_id']))
  with self.assertRaisesRegex(ValueError,'OPERATING_SPACE_DIGEST_MISMATCH'):self.plan(session)
  with self.d.db() as db:
   db.execute('UPDATE spaces SET body=? WHERE id=?',(json.dumps(original),session['space_id']))
   session['context_digest']='0'*64;db.execute('UPDATE sessions SET body=? WHERE id=?',(json.dumps(session),session['id']))
  with self.assertRaisesRegex(ValueError,'SESSION_CONTEXT_DIGEST_MISMATCH'):self.plan(session)
  self.assertEqual(self.s.holomosaic.snapshot()['exchanges'],[])

 def test_corrupt_configuration_record_reports_digest_mismatch(self):
  original=self.d.get('CONTRACT','contract-chat');original['name']='Unbound edit'
  with self.d.db() as db:db.execute('UPDATE objects SET body=? WHERE kind=? AND id=? AND revision=?',(json.dumps(original),original['kind'],original['id'],original['revision']))
  with self.assertRaisesRegex(ValueError,'COMMUNICATION_RECORD_DIGEST_MISMATCH'):self.d.get('CONTRACT','contract-chat')


class CommunicationContractValidationTests(unittest.TestCase):
 def test_invalid_schema_fields_report_value_error(self):
  for schema in ({'type':'object','properties':{'a':{'type':'string'}},'required':[['a']]},{'type':'object','properties':{1:{'type':'string'}}},{'type':'string','minLength':4,'maxLength':2},{'type':'number','minimum':10,'maximum':1}):
   with self.subTest(schema=schema),self.assertRaises(ValueError):schema_check(schema)

 def test_template_rejects_partial_placeholder_but_keeps_input_verbatim(self):
  context={'input':{'message':'literal {{not_an_instruction}}'}}
  self.assertEqual(render('{{input.message}}',context),context['input']['message'])
  with self.assertRaisesRegex(ValueError,'PROMPT_PLACEHOLDER_INVALID'):render('{{input.message}} {{unfinished',context)

 def test_json_pointer_escape_and_deep_untrusted_output_are_bounded_errors(self):
  self.assertEqual(mapping({'result':'/input/a~1b'},{'input':{'a/b':3}}),{'result':3})
  with self.assertRaisesRegex(ValueError,'MAPPING_JSON_POINTER_ESCAPE'):mapping({'result':'/input/a~2b'},{'input':{'a~2b':3}})
  with self.assertRaisesRegex(ValueError,'OUTPUT_JSON_DEPTH_LIMIT'):parse_output('{"nested":'+'['*80+'0'+']'*80+'}',{'type':'object','additionalProperties':True})
