"""The real owners at controlled IO boundaries; no model or SaaS dispatch."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import shutil
import subprocess
import unittest

from lion_studio.control_plane import ControlPlane
from lion_studio.problem_provider_availability import saas_connection_blockage
from lion_studio.problem_role_context import indexed_owner_context, planned_source_basis
from lion_studio.store import digest

ROOT=Path(__file__).resolve().parents[1]


class ExactConnectionTests(unittest.TestCase):
    def refusal(self):
        call={'id':'tiger-new','provider':'SAAS','context_digest':'d'*64}
        value={'status':'REJECTED','reason':'CANONICAL_CONNECTION_BLOCKED: EXACT_UNRESOLVED_SEND_REQUIRES_READBACK',
            'qualification':'THIS_REQUEST_PREPARATION_FAILED_BEFORE_EXECUTE;NO_TRANSPORT_REPLAY','inference_count':0,
            'receipt':{'request_id':call['id'],'state':'FAILED','send_count':0,
                'canonical_status':'PREPARATION_BLOCKED','canonical_request_id':None,
                'preparation_refusal':{'schema':'lion.problem-saas-preparation-refusal/v1','request_id':call['id'],
                    'invocation_context_digest':call['context_digest'],'broker_state':'NOT_FOUND',
                    'execute_called':False,'external_send_count':0,'authority_effect':'NONE'}}}
        return call,value

    def test_new_call_absence_reports_connection_boundary_without_closing_old_send(self):
        call,value=self.refusal();before=deepcopy(value)
        result=saas_connection_blockage(call,value)
        self.assertEqual(result['status'],'PROVIDER_CONNECTION_BLOCKED')
        self.assertEqual(result['external_send_count'],0)
        self.assertIn('OLDER_SEND_REMAINS_UNRESOLVED',result['qualification'])
        self.assertEqual(value,before)

    def test_login_boundary_uses_same_exact_owner_absence_proof(self):
        call,value=self.refusal();value['reason']='CANONICAL_CONNECTION_BLOCKED: CANONICAL_SESSION_NOT_OBSERVED'
        self.assertEqual(saas_connection_blockage(call,value)['reason'],value['reason'])

    def test_error_text_alone_and_ambiguous_outcomes_are_never_zero_send_proof(self):
        for mutation in ['no_receipt','other_call','other_context','send','execute','unknown','text','dict']:
            with self.subTest(mutation=mutation):
                call,value=self.refusal();proof=value['receipt']['preparation_refusal']
                if mutation=='no_receipt':value.pop('receipt')
                elif mutation=='other_call':proof['request_id']='other'
                elif mutation=='other_context':proof['invocation_context_digest']='other'
                elif mutation=='send':value['receipt']['send_count']=1
                elif mutation=='execute':proof['execute_called']=True
                elif mutation=='unknown':value['status']='OUTCOME_UNKNOWN'
                elif mutation=='text':value['reason']='timed out'
                else:value['reason']={'code':'UNKNOWN'}
                self.assertIsNone(saas_connection_blockage(call,value))

    def test_public_read_waiting_route_calls_existing_typed_owner_once(self):
        calls=[];control=object.__new__(ControlPlane)
        control.dispatch=lambda op,body:(calls.append((op,deepcopy(body))) or {'result':{'state':'WAITING_TURN_COMPLETION'},'receipt':{'id':'routing'}})
        body={'schema':'lion.canonical-saas-read-wait/v1','request_id':'saas-exact'}
        result=control.post('/api/runtime/conversations/read-waiting',body)
        self.assertEqual(calls,[('runtime.conversations.read-waiting',body)])
        self.assertEqual(result['state'],'WAITING_TURN_COMPLETION')

    def test_current_observation_keeps_current_reason_and_only_archives_old_start(self):
        from lion_studio.server import StudioHTTPServer
        from threading import RLock
        from unittest.mock import patch
        service=SimpleNamespace()
        service._canonical_lock=RLock();service._canonical_start_thread=None
        service._canonical_start_state={'status':'BLOCKED','reason':'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'}
        service._canonical_login_state={'status':'NOT_REQUESTED'}
        service.store=SimpleNamespace(workspace=Path('/private/workspace'))
        service.self_workspace=SimpleNamespace(root=Path('/private/source'))
        service.control=SimpleNamespace(dispatch=lambda *args:None)
        with patch('lion_studio.canonical_runtime.observe_existing_stack',return_value={'status':'BLOCKED','reason':'CANONICAL_SESSION_NOT_OBSERVED'}):
            value=StudioHTTPServer.canonical_status(service)
        self.assertEqual(value['reason'],'CANONICAL_SESSION_NOT_OBSERVED')
        self.assertEqual(value['last_start']['reason'],'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK')


class RoleContextTests(unittest.TestCase):
    def test_index_keeps_literal_operator_data_and_exact_original_address(self):
        context={'operator_context':{'note':'literal\nEND\nkeep all'},'selected_text':'source literal\n'*300,
            'construction_contract':{'source_pin':{'path':'workspace.json','sha256':'a'*64},'rules':['automatic rule']*100}}
        before=deepcopy(context);value=indexed_owner_context(context)
        self.assertEqual(context,before)
        self.assertEqual(value['operator_context'],context['operator_context'])
        self.assertEqual(value['selected_text'],context['selected_text'])
        self.assertEqual(value['construction_contract']['digest'],digest(context['construction_contract']))
        self.assertEqual(value['construction_contract']['read'],'/input_context/construction_contract')
        self.assertIn('UNREAD',value['construction_contract']['delivery'])

    def test_unpinned_literal_contract_is_not_replaced(self):
        value={'construction_contract':{'literal':'operator text'}}
        self.assertEqual(indexed_owner_context(value),value)

    def test_future_plan_paths_cannot_become_observed_existing_or_missing_sources(self):
        state={'context':{'source_index':[{'path':'real.js'}]},'source_pins':{'real.js':'a'*64},
               'goal_agenda':{'obligations':[{'paths':['real.js','imagined.js']}]}}
        value=planned_source_basis(state)
        self.assertEqual(value['columns'],['path','known_address','content_acquired'])
        self.assertEqual(value['rows'],[['imagined.js',False,False],['real.js',True,True]])
        self.assertIn('UNOBSERVED_NOT_MISSING',value['qualification'])

    def test_local_function_is_usable_without_rebinding_existing_saas_sessions(self):
        from lion_studio.server import StudioHTTPServer
        from lion_studio.communication_devices import ref
        with TemporaryDirectory() as folder:
            server=StudioHTTPServer(('127.0.0.1',0),folder)
            try:
                from legacy_native_fixture import use_legacy_native
                use_legacy_native(server)
                devices=server.devices
                saas=devices.create_session({'session_id':'session-saas','function':ref(devices.get('FUNCTION','function-project-chat'))})
                local=devices.create_session({'session_id':'session-local','function':ref(devices.get('FUNCTION','function-project-local-chat'))})
                def plan(session,key):return devices.plan({'request_id':key,'session_id':session['id'],'input':{'message':'Test szkicu'},'participant_id':None})
                self.assertEqual(plan(local,'request-local')['driver'],'LOCAL')
                self.assertEqual(plan(saas,'request-saas')['driver'],'SAAS')
                self.assertEqual(devices.session(saas['id'])['binding'],saas['binding'])
            finally:server.server_close()


class NativeSessionTests(unittest.TestCase):
    def node(self,source):
        process=subprocess.run([shutil.which('node'),'-e',source,str(ROOT)],capture_output=True,text=True,encoding='utf-8',timeout=20)
        self.assertEqual(process.returncode,0,process.stdout+process.stderr)
        return json.loads(process.stdout)

    def test_reveal_existing_owned_login_preserves_unresolved_send_without_navigation(self):
        result=self.node(r'''
const assert=require('node:assert/strict'),path=require('node:path');
const {createSessionControl}=require(path.join(process.argv[1],'tools/browser_bridge/session-control-r16_5.cjs'));
let url='https://chatgpt.com/auth/login',loads=[],shown=0,hidden=0,inspect=async()=>({state:'AUTH_OR_UI_REQUIRED'});
const consumer={enabled:false,running:false,dispatchMap:{old:{state:'SEND_COMMITTED',request_id:'saas-old'}}};
const before=JSON.stringify(consumer.dispatchMap);
const contents={isDestroyed:()=>false,getURL:()=>url,loadURL:next=>{loads.push(next);url=next;return Promise.resolve();}};
const control=createSessionControl({browser:{inspect:()=>inspect()},contents,
 window:{isDestroyed:()=>false,isVisible:()=>false},projectUrl:'https://chatgpt.com/g/g-p-test/project',consumer,
 presentLogin:()=>shown++,hideLogin:()=>hidden++,loginVisible:()=>shown>0});
(async()=>{
 const value=await control.open({target:'login'});assert.equal(value.existing_renderer_revealed,true);
 assert.equal(value.navigation_performed,false);assert.equal(value.unresolved_send_preserved,true);
 assert.equal(value.external_send_count,0);assert.equal(shown,1);assert.deepEqual(loads,[]);
 assert.equal(JSON.stringify(consumer.dispatchMap),before);assert.equal(consumer.running,false);
 await assert.rejects(control.open({target:'project'}),/PAUSED_NO_UNRESOLVED/);
 url='https://chatgpt.com/c/old';await assert.rejects(control.open({target:'login'}),/PAUSED_NO_UNRESOLVED/);
 url='https://auth.openai.com/log-in';await control.open({target:'login'});assert.equal(shown,2);assert.deepEqual(loads,[]);
 consumer.running=true;await assert.rejects(control.open({target:'login'}),/PAUSED_NO_UNRESOLVED/);
 consumer.running=false;let release;inspect=()=>new Promise(resolve=>{release=resolve});
 const opening=control.open({target:'login'});consumer.running=true;release({state:'AUTH_OR_UI_REQUIRED'});
 await assert.rejects(opening,/PAUSED_NO_UNRESOLVED/);assert.equal(shown,2);assert.deepEqual(loads,[]);
 console.log(JSON.stringify({status:'PASS',shown,navigation:loads.length,external_send_count:0}));
})().catch(error=>{console.error(error);process.exitCode=1;});''')
        self.assertEqual(result['navigation'],0)

    def test_shared_view_requires_full_exact_wait_pins_and_uses_owner_status(self):
        result=self.node(r'''
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 const text=fs.readFileSync(path.join(process.argv[1],'src/lion_studio/web/canonical-connection.js'),'utf8');
 const module=await import('data:text/javascript;base64,'+Buffer.from(text).toString('base64'));
 const row={recovery_eligible:true,request_id:'saas-exact',conversation_id:'conv-exact',request_message_id:'msg-exact',binding_epoch:7,lane_id:'lane-exact',context_digest:'a'.repeat(64),shared_context_digest:'b'.repeat(64),projection_digest:'c'.repeat(64),dispatch_digest:'d'.repeat(64)};
 const body=module.waitingActionBody(row,'read',0);assert.equal(body.schema,'lion.canonical-saas-read-wait/v1');
 assert.equal(body.binding_epoch,7);assert.equal(body.dispatch_digest,row.dispatch_digest);assert.equal(body.expires_at,'1970-01-01T00:01:00.000Z');
 for(const key of ['request_id','conversation_id','dispatch_digest','binding_epoch']){const broken={...row};delete broken[key];assert.throws(()=>module.waitingActionBody(broken,'close'));}
 assert.throws(()=>module.waitingActionBody({...row,recovery_eligible:false},'read'));
 const view=module.connectionView({status:'BLOCKED',reason:'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK',browser:{unresolved_count:1,blockers:[row]},session:{surface:'LOGIN',session_observed:'AUTH_OR_UI_REQUIRED'}},{services:{local_model:{status:'CONNECTED',models:[{id:'owned'}]}}});
 assert.equal(view.ready,false);assert.equal(view.localConnected,true);assert.equal(view.blockers[0].request_id,row.request_id);
 assert(view.summary.includes('LOCAL: dostępny'));assert.equal(globalThis.LionCanonicalConnection.read,module.readConnection);
 console.log(JSON.stringify({status:'PASS',external_send_count:0}));
})().catch(error=>{console.error(error);process.exitCode=1;});''')
        self.assertEqual(result['status'],'PASS')

    def test_shared_panel_drives_explicit_read_close_login_and_local_actions(self):
        result=self.node(r'''
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
class E {
 constructor(tag){this.tagName=tag;this.children=[];this.attrs={};this.events={};this.textContent='';this.isConnected=true;}
 setAttribute(k,v){this.attrs[k]=v;} append(...nodes){this.children.push(...nodes);} replaceChildren(...nodes){this.children=nodes;}
 addEventListener(k,v){this.events[k]=v;} closest(){return null;} remove(){this.isConnected=false;}
}
const row={recovery_eligible:true,request_id:'saas-old',conversation_id:'conv-old',request_message_id:'msg-old',binding_epoch:1,lane_id:'lane-old',context_digest:'a'.repeat(64),shared_context_digest:'b'.repeat(64),projection_digest:'c'.repeat(64),dispatch_digest:'d'.repeat(64),state:'SEND_COMMITTED'};
let blockers=[row],posted=[];
const window={confirm:text=>{assert(text.includes(row.request_id));return true;},LionStudio:{apiWorkbench:async(p,body)=>{
 if(body===undefined){if(p==='/api/canonical/status')return {status:'BLOCKED',reason:blockers.length?'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK':'CANONICAL_SESSION_NOT_OBSERVED',browser:{blockers,unresolved_count:blockers.length},session:{surface:'LOGIN',session_observed:'AUTH_OR_UI_REQUIRED',login_window_visible:false}};
  if(p==='/api/runtime/status')return {services:{local_model:{status:'CONNECTED'}}};throw Error('UNEXPECTED_READ '+p);}
 posted.push([p,body]);
 if(p.endsWith('/read-waiting'))return {state:'WAITING_TURN_COMPLETION',closed:false,external_send_count:0};
 if(p.endsWith('/close-waiting')){blockers=[];return {state:'ABANDONED_NO_RESPONSE',closed:true,external_send_count:0};}
 if(p==='/api/canonical/login')return {status:'STARTING'};
 if(p==='/api/services/ensure'){assert.deepEqual(Array.from(body.service_ids),['local_model']);return {status:'RUNNING'};}
 throw Error('UNEXPECTED_EFFECT '+p);
}}};
const document={createElement:tag=>new E(tag)},context=vm.createContext({document,window,setInterval:()=>1,clearInterval:()=>{}});
const source=fs.readFileSync(path.join(process.argv[1],'src/lion_studio/web/canonical-connection.js'),'utf8');
vm.runInContext(source.replace(/^export /gm,''),context);
const host=new E('section'),walk=n=>[n,...n.children.flatMap(walk)],find=label=>walk(host).find(n=>n.tagName==='button'&&n.textContent===label);
const settle=async()=>{for(let i=0;i<60;i++)await Promise.resolve();};
(async()=>{
 context.mountConnection(host);await settle();assert.equal(posted.length,0);
 assert.equal(find('Zakończ to oczekiwanie').disabled,true);
 await find('Odczytaj wynik tej wysyłki').events.click();await settle();
 assert.equal(posted.length,1);assert.equal(posted[0][1].request_id,row.request_id);assert.equal(find('Zakończ to oczekiwanie').disabled,false);
 await find('Zakończ to oczekiwanie').events.click();await settle();
 assert.equal(posted.length,2);assert(posted[1][0].endsWith('/close-waiting'));
 assert(walk(host).some(n=>n.textContent.includes('CANONICAL_SESSION_NOT_OBSERVED')));
 await find('Zaloguj do SaaS').events.click();await settle();assert.equal(posted.at(-1)[0],'/api/canonical/login');
 await find('Uruchom LOCAL').events.click();await settle();assert.equal(posted.at(-1)[0],'/api/services/ensure');
 assert(posted.every(([p])=>!p.includes('/execute')&&!p.includes('/chat')&&!p.includes('/dispatch')));
 console.log(JSON.stringify({status:'PASS',explicit_actions:posted.length,automatic_posts:0,external_send_count:0}));
})().catch(error=>{console.error(error);process.exitCode=1;});''')
        self.assertEqual(result['explicit_actions'],4)


if __name__=='__main__':unittest.main()
