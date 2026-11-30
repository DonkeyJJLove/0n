"""Full local outline recovery through real app owners and controlled HTTP.

No external model, SaaS session or native owner is contacted. The HTTP fixture
is the provider boundary; ControlPlane/Routing/Runtime journals, mission state,
canonical envelopes and SourceWorkspace use their production implementations.
"""
from copy import deepcopy
from contextlib import closing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import sqlite3
import threading
import unittest
from unittest.mock import patch

import test_local_outline_integration_r16_9 as outline_fixture
from lion_studio.branch_development import BranchDevelopment
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.control_plane import ControlPlane
from lion_studio.routing_broker import RoutingBroker
from lion_studio.runtime_bridge import RuntimeBridge
from lion_studio.store import ConflictError


class OutlineFullChainTests(unittest.TestCase):
    invoke=outline_fixture.LocalOutlineIntegrationTests.invoke
    wait_for=outline_fixture.LocalOutlineIntegrationTests.wait_for
    base_setup=outline_fixture.LocalOutlineIntegrationTests.setUp
    finish_jobs=outline_fixture.LocalOutlineIntegrationTests.finish_jobs
    local=outline_fixture.LocalOutlineIntegrationTests.local
    provider=outline_fixture.LocalOutlineIntegrationTests.provider
    prepare=outline_fixture.LocalOutlineIntegrationTests.prepare_current
    start=outline_fixture.LocalOutlineIntegrationTests.start
    read_until=outline_fixture.LocalOutlineIntegrationTests.read_until
    worker_plan=outline_fixture.LocalOutlineIntegrationTests.worker_plan

    def setUp(self):
        self.base_setup()
        self.http_requests=[];self.http_model_calls=[];self.outline_finish=['length','stop']
        self.force_raw=None;self.model_response_hook=None;self.disconnect_model=False
        owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def reply(self,value):
                raw=value if isinstance(value,bytes) else json.dumps(value,ensure_ascii=False).encode()
                self.send_response(200);self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
            def do_GET(self):
                owner.http_requests.append(('GET',self.path,None))
                if self.path=='/v1/models':return self.reply({'data':[{'id':'controlled-local-model','owned_by':'llamacpp','meta':{'n_ctx':8192}}]})
                return self.reply({'status':'ok'})
            def do_POST(self):
                body=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                owner.http_requests.append(('POST',self.path,deepcopy(body)))
                if self.path=='/apply-template':return self.reply({'prompt':json.dumps(body['messages'])})
                if self.path=='/tokenize':return self.reply({'tokens':[1]*1100})
                if self.path!='/v1/chat/completions':raise AssertionError(self.path)
                owner.http_model_calls.append(deepcopy(body))
                if owner.disconnect_model:
                    self.close_connection=True;return
                if owner.force_raw is not None:
                    raw=owner.force_raw;owner.force_raw=None;return self.reply(raw)
                data=prompt_data(body['messages'][-1]['content'])
                worker='files' in data
                if worker:
                    content=data['files'][0]['content'];value={'changes':[{'source_index':0,'old_text':content,'new_text':'# outline integration\n'+content}]};finish='stop'
                else:
                    value={'schema':'lion.local-task-outline/v1','title':'Szkic zadania','summary':'Kontrolowana propozycja przed niezależnym planem SaaS.',
                        'steps':[{'id':'o1','description':'Dodaj komentarz w wybranym pliku.','source_refs':['core.py'],'verification':['Komentarz obecny, dotychczasowe AST zachowane.']}],
                        'needs':[],'unknowns':[]}
                    count=sum('files' not in prompt_data(x['messages'][-1]['content']) for x in owner.http_model_calls)
                    finish=owner.outline_finish[min(count-1,len(owner.outline_finish)-1)]
                result={'id':'chatcmpl-controlled-'+str(len(owner.http_model_calls)),'model':'controlled-local-model',
                    'choices':[{'index':0,'message':{'role':'assistant','content':json.dumps(value,ensure_ascii=False)},'finish_reason':finish}],
                    'usage':{'prompt_tokens':1100,'completion_tokens':body['max_tokens'] if finish=='length' else 350,'total_tokens':1100+(body['max_tokens'] if finish=='length' else 350)}}
                if owner.model_response_hook:owner.model_response_hook(result,body)
                return self.reply(result)
        self.http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.http_thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.http_thread.start()
        def stop_http():self.http.shutdown();self.http.server_close();self.http_thread.join(timeout=2)
        self.addCleanup(stop_http)
        self.runtime=RuntimeBridge(self.workspace)
        origin='http://127.0.0.1:'+str(self.http.server_port)
        self.runtime.configure({key+'_url':origin for key in ['local_model','gateway','mission_control']})
        self.routing=RoutingBroker(self.workspace);self.routing._runtime_owner=self.runtime
        self.routing._communication_owner=self.hub
        self.control=ControlPlane(self.workspace,routing=self.routing)
        self.service.invoke=self.control.dispatch;self.broker.invoke=self.control.dispatch
        self.binding=self.runtime.binding();self.owner.plan_factory=self.worker_plan

    def route_invocations(self):
        with closing(sqlite3.connect(self.workspace/'studio.sqlite3')) as db:
            rows=db.execute("SELECT request_json,record_json FROM routing_runs WHERE json_extract(request_json,'$.operation')='runtime.model.invoke' ORDER BY rowid").fetchall()
        return [(json.loads(request),json.loads(record)) for request,record in rows]

    def reopen_real(self):
        self.runtime=RuntimeBridge(self.workspace);self.routing._runtime_owner=self.runtime
        self.service=BranchDevelopment(self.workspace,self.model,self.devices,self.registry,
            source_root=self.root,ensure_provider=self.provider,invoke=self.control.dispatch)
        self.services.append(self.service)

    def check_no_source_effect(self):
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),0)

    def outline_until_stopped(self,prepared):
        return self.read_until(prepared['id'],{'OUTLINE_READY','OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN','OUTLINE_REPAIR_READY'})

    def test_length_repair_then_separate_saas_worker_review_and_actual_apply(self):
        prepared=self.prepare('full-runtime-chain',description='Dodaj komentarz: outline integration')
        self.start(prepared);ready=self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'))
        self.assertEqual(len(self.http_model_calls),2)
        self.assertEqual([call['max_tokens'] for call in self.http_model_calls],[2048,4096])
        attempts=ready['outline_attempts'];self.assertEqual([a['outcome']['status'] for a in attempts],['REJECTED','VALID'])
        self.assertNotEqual(attempts[0]['id'],attempts[1]['id'])
        self.assertEqual(attempts[0]['outcome']['failure']['reason'],'LOCAL_OUTLINE_TRUNCATED')
        self.assertEqual(attempts[0]['deadline_unix'],attempts[1]['deadline_unix'])
        routed=self.route_invocations();first=routed[0][1]
        self.assertEqual(first['status'],'FAILED');self.assertEqual(first['provider_outcome'],'TRUNCATED')
        self.assertEqual(first['receipt']['routing_status'],'DELIVERED')
        self.assertEqual(first['result']['finish_reason'],'length')
        self.assertEqual(first['result']['usage']['completion_tokens'],2048)
        self.assertTrue(first['result']['local_invocation']['provider_response_observed'])
        self.assertEqual(first['result']['local_invocation']['inference_attempt_count'],1)
        self.check_no_source_effect();deadline=ready['deadline_unix']
        self.service.ensure_provider=lambda:self.provider_calls.append('EXPLICIT_SAAS_START') or {'state':'CANONICAL_NODE_READY'}
        self.start(ready)
        result=self.read_until(prepared['id'],{'CHANGES_APPLIED','REJECTED','WORKER_FAILED','BLOCKED','OUTCOME_UNKNOWN','NEEDS_SOURCE','NEEDS_CAPABILITY','NEEDS_VERIFICATION','NEEDS_DECISION'})
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(len(self.http_model_calls),3)
        self.assertEqual(result['deadline_unix'],deadline);self.assertEqual(len(self.provider_calls),1)
        self.assertEqual((self.root/'core.py').read_bytes(),b'# outline integration\n'+self.original)
        self.assertEqual(result['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(result['completion_evidence']['goal_verified']);self.assertEqual(result['goal_status'],'NOT_VERIFIED')
        self.assertEqual(result['saas_review']['verdict'],'APPROVE')
        self.assertEqual(result['review_package']['checks']['syntax'],'PASS')
        self.assertEqual(result['review_package']['checks']['source_pins'],'PASS')
        phases={row['phase_id']:row['result'] for row in self.service.fleet.mission_for(result).snapshot(result['id'])['phases']}
        for phase in ['LOCAL_OUTLINE','LOCAL_OUTLINE_REPAIR','VERIFY_CHANGES','SAAS_REVIEW']:
            self.assertEqual(phases[phase]['state'],'PASS')

    def test_duplicate_invocation_key_and_changed_preimage_never_repeat_http(self):
        prepared=self.prepare('runtime-idempotency-chain');self.start(prepared)
        ready=self.outline_until_stopped(prepared);self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'))
        original=deepcopy(self.route_invocations()[0][0]['arguments']);before=len(self.http_requests)
        again=self.control.dispatch('runtime.model.invoke',original)
        self.assertEqual(again['status'],'FAILED');self.assertEqual(again['result']['status'],'TRUNCATED')
        self.assertEqual(len(self.http_requests),before)
        changed={**original,'message':original['message']+' changed'}
        with self.assertRaisesRegex(ValueError,'REQUEST_REUSED'):
            self.control.dispatch('runtime.model.invoke',changed)
        self.assertEqual(len(self.http_requests),before);self.check_no_source_effect()

    def test_malformed_http_envelope_is_durable_known_rejection_then_bounded_repair(self):
        # A last-key-wins parser would silently hide the length rejection and
        # accept this otherwise valid proposal. The local owner must reject the
        # contradictory envelope before considering its final-text JSON.
        proposal={'schema':'lion.local-task-outline/v1','title':'Ambiguous envelope',
            'summary':'Controlled final JSON must not hide contradictory finish reasons.',
            'steps':[{'id':'o1','description':'Add a comment.','source_refs':['core.py'],
                'verification':['Original AST retained.']}],'needs':[],'unknowns':[]}
        envelope=json.dumps({'model':'controlled-local-model','choices':[{
            'message':{'role':'assistant','content':json.dumps(proposal)},'finish_reason':'stop'}]})
        self.force_raw=envelope.replace('"finish_reason": "stop"',
            '"finish_reason":"length","finish_reason":"stop"').encode()
        self.outline_finish=['stop','stop']
        prepared=self.prepare('malformed-runtime-envelope');self.start(prepared)
        ready=self.outline_until_stopped(prepared);self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'))
        self.assertEqual(len(self.http_model_calls),2)
        first=self.route_invocations()[0][1]
        self.assertEqual(first['result']['status'],'INVALID_FINAL')
        self.assertTrue(first['result']['local_invocation']['provider_response_observed'])
        self.assertEqual(first['result']['local_invocation']['inference_attempt_count'],1)
        self.assertEqual(ready['outline_attempts'][0]['outcome']['status'],'REJECTED')
        self.check_no_source_effect()

    def test_crash_after_raw_http_commit_recovers_without_provider_calls(self):
        from lion_studio.local_model_invocations import LocalModelInvocations
        class SimulatedProcessDeath(BaseException):pass
        entered=threading.Event();death_handled=threading.Event();original=LocalModelInvocations.observe
        def commit_then_die(journal,selected,raw,status,*args,**kwargs):
            result=original(journal,selected,raw,status,*args,**kwargs)
            if not kwargs.get('parsed') and not kwargs.get('parse_error'):
                entered.set();raise SimulatedProcessDeath('controlled gap after exact raw commit')
            return result
        hook=threading.excepthook
        def expected_thread_death(args):
            if args.exc_type is SimulatedProcessDeath:death_handled.set()
            else:hook(args)
        with patch.object(LocalModelInvocations,'observe',commit_then_die),patch('threading.excepthook',expected_thread_death):
            prepared=self.prepare('raw-commit-restart');self.start(prepared)
            self.assertTrue(entered.wait(5));self.wait_for(lambda:not self.service.fleet.outline_jobs)
            self.assertTrue(death_handled.wait(2))
        with closing(sqlite3.connect(self.workspace/'studio.sqlite3')) as db:
            row=db.execute('SELECT document,response_bytes FROM runtime_local_model_invocations').fetchone()
        doc=json.loads(row[0]);self.assertTrue(row[1]);self.assertTrue(doc['provider_response_observed'])
        self.assertIsNone(doc['result']);self.assertNotIn('response_parse_state',doc)
        deadline=self.service._load(prepared['id'])['payload']['deadline_unix']
        self.reopen_real();unknown=self.service.observe(prepared['id'])['run']
        self.assertEqual(unknown['state'],'OUTLINE_OUTCOME_UNKNOWN')
        attempt=unknown['outline_attempt'];before=len(self.http_requests)
        with self.assertRaisesRegex(ConflictError,'LOCAL_OUTLINE_READBACK_IDENTITY_CHANGED'):
            self.service.post_api('outline-readback',{'id':unknown['id'],'expected_revision':unknown['revision'],
                'invocation_id':attempt['id'],'invocation_context_digest':'0'*64})
        self.assertEqual(len(self.http_requests),before)
        recovered=self.service.post_api('outline-readback',{'id':unknown['id'],'expected_revision':unknown['revision'],
            'invocation_id':attempt['id'],'invocation_context_digest':attempt['invocation_context_digest']})['run']
        self.assertEqual(recovered['state'],'OUTLINE_REPAIR_READY',recovered.get('reason'))
        self.assertEqual(len(self.http_requests),before);self.assertEqual(len(self.http_model_calls),1)
        self.assertEqual(recovered['deadline_unix'],deadline);self.check_no_source_effect()
        self.start(recovered);ready=self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'))
        self.assertEqual(len(self.http_model_calls),2);self.assertEqual(ready['deadline_unix'],deadline)

    def test_stale_attempt_identity_cannot_validate_a_later_proposal(self):
        from lion_studio.development_outline import prepare_attempt,validate_outline_result,OutlineError
        prepared=self.prepare('stale-attempt-result');self.start(prepared)
        ready=self.outline_until_stopped(prepared);self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'))
        before=len(self.http_requests);latest=ready['outline_attempt'];current=prepare_attempt(ready,latest)
        altered=deepcopy(ready['task_outline'])
        altered['local_invocation']=deepcopy(self.route_invocations()[0][1]['result']['local_invocation'])
        with self.assertRaises(OutlineError):validate_outline_result(ready,current,altered)
        changed_generation=deepcopy(ready)
        changed_generation['coordination']['generation']+=1
        with self.assertRaisesRegex(ValueError,'LOCAL_OUTLINE_ATTEMPT_CONTEXT_CHANGED'):
            prepare_attempt(changed_generation,latest)
        self.assertEqual(len(self.http_requests),before);self.check_no_source_effect()

    def test_two_known_truncations_stop_without_third_inference_or_saas(self):
        self.outline_finish=['length','length']
        prepared=self.prepare('bounded-known-rejection');self.start(prepared)
        stopped=self.outline_until_stopped(prepared)
        self.assertEqual(stopped['state'],'OUTLINE_BLOCKED',stopped.get('reason'))
        self.assertEqual(len(stopped['outline_attempts']),2)
        self.assertEqual([a['outcome']['status'] for a in stopped['outline_attempts']],['REJECTED','REJECTED'])
        self.assertEqual(len(self.http_model_calls),2);before=len(self.http_requests)
        self.start(stopped);self.service.observe(stopped['id'])
        self.assertEqual(len(self.http_requests),before);self.check_no_source_effect()
        self.assertFalse(stopped.get('task_outline'))

    def test_unknown_http_outcome_only_reads_journal_and_never_repairs_or_replays(self):
        self.disconnect_model=True
        prepared=self.prepare('unknown-http-result');self.start(prepared)
        unknown=self.outline_until_stopped(prepared)
        self.assertEqual(unknown['state'],'OUTLINE_OUTCOME_UNKNOWN',unknown.get('reason'))
        self.assertEqual(len(unknown['outline_attempts']),1);self.assertEqual(len(self.http_model_calls),1)
        before=len(self.http_requests);attempt=unknown['outline_attempt']
        observed=self.service.post_api('outline-readback',{'id':unknown['id'],'expected_revision':unknown['revision'],
            'invocation_id':attempt['id'],'invocation_context_digest':attempt['invocation_context_digest']})['run']
        self.assertEqual(observed['state'],'OUTLINE_OUTCOME_UNKNOWN')
        self.start(observed);self.service.observe(observed['id'])
        self.assertEqual(len(self.http_requests),before);self.assertEqual(len(self.http_model_calls),1)
        self.assertFalse(observed.get('task_outline'));self.check_no_source_effect()


if __name__=='__main__':unittest.main()
