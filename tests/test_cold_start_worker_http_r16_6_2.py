"""Public navigation + mission HTTP, production canonical/LOCAL/source adapters.

SaaS boundary is controlled; LOCAL is an actual HTTP fixture, not a claimed SaaS
roundtrip. No generated source is imported or executed.
"""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import threading
import time
import unittest
from unittest.mock import patch
from lion_studio.communication_hub import CommunicationHub
from lion_studio.runtime_bridge import RuntimeBridge
from lion_studio.development_worker import intent_digest
from fleet_fixture_r16_7 import FleetOwner as CanonicalOwner
import test_branch_catalog_r16_2 as fixture
import test_navigation_producer_r16_5_1 as navigation

class ColdStartWorkerHTTPTests(unittest.TestCase):
    setUp=fixture.BranchCatalogR162Tests.setUp
    body=fixture.BranchCatalogR162Tests.body
    navigate=navigation.NavigationProducerTests.navigate
    start_http=navigation.NavigationProducerTests.start_http
    post=navigation.NavigationProducerTests.post

    def test_single_http_start_waits_for_cold_node_then_reaches_source_postimage(self):
        calls=[]
        class Model(BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def out(self,value):
                raw=json.dumps(value).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
            def do_GET(self):self.out({'data':[{'id':'fixture-local'}]})
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers['Content-Length'])));calls.append(body)
                from lion_studio.cognitive_prompt import prompt_data
                message=body['messages'][-1]['content']
                data=prompt_data(message) if message.startswith('RUN=cognitive-') else json.loads(message.split('\nDATA:\n',1)[1]);f=data['files'][0]
                first=f['content'].splitlines(keepends=True)[0]
                edits={'schema':'lion.source-worker-edits/v1','order_digest':data['order_digest'],'changes':[
                    {'path':f['path'],'expected_sha256':f['sha256'],'old_text':first,'new_text':'# Cześć\n'+first}]}
                self.out({'id':'local-http-request','model':'fixture-local','choices':[{'message':{'content':json.dumps(edits)}}]})
        local=ThreadingHTTPServer(('127.0.0.1',0),Model);t=threading.Thread(target=local.serve_forever,daemon=True);t.start()
        self.addCleanup(local.server_close);self.addCleanup(t.join,3);self.addCleanup(local.shutdown)
        runtime=RuntimeBridge(self.base/'workspace');runtime.configure({'local_model_url':'http://127.0.0.1:%d'%local.server_port})
        owner=CanonicalOwner();hub=CommunicationHub(self.base/'workspace',lambda op,args:control.dispatch(op,args)['result'])
        root_server=self.server
        class Control:
            routing=None
            def dispatch(self,op,args):
                if op=='services.ensure':
                    self_outer.startup_calls.append(args);time.sleep(.05);value={'status':'READY'}
                elif op=='runtime.binding':value=runtime.binding()
                elif op=='runtime.model.invoke':
                    body=deepcopy(args);expected=body.pop('_expected_runtime_binding_digest')
                    with runtime.bound_configuration(expected):value=runtime.invoke_model(body)
                elif op=='communication.plan':
                    root_server._test_hub_body=deepcopy(args);value=hub.plan(args)
                elif op=='communication.execute':value=hub.execute(args['request_id'],args['plan_digest'])
                elif op=='communication.status':value=hub.status(args['request_id'],args.get('refresh',False))
                elif op=='communication.transport':value=hub.transport(args['request_id'],args['plan_digest'],args['leg_id'])
                else:value=owner(op,args)
                return {'result':value}
        self_outer=self;self.startup_calls=[]
        control=Control();self.server._control=control;self.server.holomosaic.invoke=control.dispatch
        self.service.invoke=control.dispatch;self.service.ensure_provider=self.server.ensure_native_browser
        self.server.holomosaic.poll_interval=.02;self.server.holomosaic.max_watch_seconds=10
        self.start_http();catalog=self.catalogs.get(self.catalog_id);target=next(n for n in catalog['nodes'] if n['name']=='run_studio.py')
        self.navigate(target['id']);body=self.body('development-public-worker')
        body.update(description='Dodaj w kodzie komentarz: "Cześć".',execution_mode='IMPLEMENT')
        run=self.post('/api/development/prepare',body)['run'];self.assertEqual(len(calls),0)
        self.assertEqual(run['source_pins'][0]['path'],'run_studio.py')
        ready={'status':'READY','session':{'session_observed':'COMPOSER_OBSERVED'},'external_send_count':0,'live_saas_roundtrip':'NOT_VERIFIED'}
        with patch('lion_studio.canonical_runtime.prepare_existing_stack',return_value={'status':'ALREADY_PREPARED'}), \
                patch('lion_studio.canonical_runtime.observe_existing_stack',side_effect=lambda *a,**k: ready if self.startup_calls else {'status':'BLOCKED'}):
            response=self.post('/api/development/start',{'id':run['id'],'expected_digest':run['digest']})['run']
            self.assertEqual(response['state'],'SUBMITTED',response.get('reason'))
        self.assertEqual(len(self.startup_calls),1)
        self.assertEqual(response['id'],run['id'])
        self.assertEqual(response['operator_activation']['request_digest'],run['digest'])
        deadline=time.monotonic()+10
        while owner.count('runtime.conversations.dispatch')!=1 and time.monotonic()<deadline:time.sleep(.02)
        order={'schema':'lion.source-worker-order/v1','request_id':run['id'],'intent_digest':intent_digest(run),
            'worker_ref':'worker.source.local','instruction':'Dodaj komentarz Cześć do run_studio.py.', 'source_refs':['run_studio.py'],'verification':['Komentarz istnieje; logika Python bez zmian.']}
        owner.answer=json.dumps({'schema':'lion.branch-development-plan/v1','title':'Komentarz','summary':'Komentarz w wybranym pliku.',
            'steps':[{'id':'s1','title':'Komentarz','description':'Zleć workerowi LOCAL dodanie komentarza.',
                'target_refs':[run['branch']['root_id']],'source_refs':['run_studio.py'],'depends_on':[],'verification':['Komentarz istnieje.']}],
            'unknowns':[],'changes':[],'worker_task':order})
        while time.monotonic()<deadline:
            result=self.post('/api/development/observe',{'id':run['id']})['run']
            if result['state'] in {'CHANGES_APPLIED','REJECTED','WORKER_FAILED','OUTCOME_UNKNOWN'}:break
            time.sleep(.05)
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(len(calls),1);self.assertEqual(calls[0]['model'],'fixture-local')
        self.assertTrue((self.root/'run_studio.py').read_text().startswith('# Cześć\n'))
        self.assertEqual(result['tasks']['task1']['result']['generated']['runtime_model_receipt']['upstream_model'],'fixture-local')
        self.assertEqual(result['change_bundle']['status'],'APPLIED')
        self.assertGreaterEqual(owner.count('runtime.conversations.chat'),2)
        self.assertEqual(owner.count('runtime.conversations.dispatch'),owner.count('runtime.conversations.chat'))
