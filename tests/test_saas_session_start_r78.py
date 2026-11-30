"""Cold session readiness, exact pre-admission boundary and visible waiting."""
from copy import deepcopy
from pathlib import Path
from threading import Event,RLock
from types import SimpleNamespace
from unittest.mock import patch
import json,shutil,subprocess,time,unittest

from lion_studio import canonical_runtime as runtime
from lion_studio.server import StudioHTTPServer
from lion_studio import problem_solving as solving
from lion_studio.problem_provider_availability import saas_connection_blockage
import test_problem_loop_r16_9_24 as fixture


PENDING={'status':'BLOCKED','reason':'CANONICAL_SESSION_NOT_OBSERVED',
    'session':{'session_observed':'AUTH_OR_UI_REQUIRED','surface':'PROJECT','navigation_in_progress':False}}
READY={'status':'READY','session':{'session_observed':'COMPOSER_OBSERVED'}}


class SessionStartTests(unittest.TestCase):
    def server(self):
        events=[]
        return SimpleNamespace(_closing=Event(),diagnostics=SimpleNamespace(record=lambda *a,**kw:events.append((a,kw))),
            canonical_status=lambda:deepcopy(READY),start_canonical_connection=lambda **kw:None),events

    def test_first_project_observation_is_pending_without_assuming_login_or_readiness(self):
        before=deepcopy(PENDING)
        self.assertEqual(runtime.connection_phase(PENDING),'SESSION_STARTING')
        self.assertEqual(PENDING,before)
        self.assertNotEqual(PENDING['status'],'READY')

    def test_login_provider_work_mode_and_unknown_owner_failures_do_not_become_ready(self):
        for surface in ['LOGIN','AUTH_PROVIDER']:
            self.assertEqual(runtime.connection_phase({**PENDING,'session':{'surface':surface}}),'LOGIN_REQUIRED')
        self.assertEqual(runtime.connection_phase({**PENDING,'session':{'session_observed':'WORK_MODE_FORBIDDEN'}}),'BLOCKED')
        self.assertEqual(runtime.connection_phase({'status':'BLOCKED','reason':'RUNTIME_OWNER_MISMATCH'}),'BLOCKED')
        self.assertEqual(runtime.connection_phase({'status':'BLOCKED','reason':'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'}),'EXACT_READBACK_REQUIRED')

    def test_same_start_waits_through_a_finished_service_start_and_then_observes_composer(self):
        owner,events=self.server();states=iter([PENDING,PENDING,PENDING,READY]);starts=[]
        owner.canonical_status=lambda:deepcopy(next(states))
        owner.start_canonical_connection=lambda **kw:starts.append(kw)
        with patch.object(owner._closing,'wait',return_value=False):
            result=StudioHTTPServer.ensure_native_browser(owner)
        self.assertEqual(result,READY);self.assertEqual(starts,[{'show':False}])
        self.assertEqual([e[0][1]for e in events],['MISSION_AWAITING_CONNECTION','MISSION_CONNECTION_READY'])

    def test_authentication_wall_is_not_polled_as_loading_or_bypassed(self):
        owner,_=self.server();login={**PENDING,'session':{'surface':'LOGIN','session_observed':'AUTH_OR_UI_REQUIRED'}}
        owner.canonical_status=lambda:deepcopy(login)
        with patch.object(owner._closing,'wait')as wait,self.assertRaisesRegex(ValueError,'CANONICAL_SESSION_NOT_OBSERVED'):
            StudioHTTPServer.ensure_native_browser(owner)
        wait.assert_not_called()

    def test_unresolved_old_send_is_not_waited_through_or_replayed(self):
        owner,_=self.server();owner.canonical_status=lambda:{'status':'BLOCKED','reason':'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'}
        with patch.object(owner._closing,'wait')as wait,self.assertRaisesRegex(ValueError,'EXACT_UNRESOLVED_SEND_REQUIRES_READBACK'):
            StudioHTTPServer.ensure_native_browser(owner)
        wait.assert_not_called()

    def test_pending_session_has_bounded_deadline_and_shutdown_cancellation(self):
        owner,_=self.server();owner.canonical_status=lambda:deepcopy(PENDING)
        with patch('lion_studio.server.CANONICAL_STARTUP_WAIT_SECONDS',.02):
            start=time.monotonic()
            with self.assertRaisesRegex(ValueError,'CANONICAL_CONNECTION_TIMEOUT'):StudioHTTPServer.ensure_native_browser(owner)
            self.assertLess(time.monotonic()-start,1)
        owner._closing.set()
        with self.assertRaisesRegex(ValueError,'CANONICAL_CONNECTION_CANCELLED'):StudioHTTPServer.ensure_native_browser(owner)

    def test_recovery_thread_does_not_cache_an_initial_negative_session_observation(self):
        owner,_=self.server();owner._canonical_lock=RLock()
        owner._canonical_start_thread=SimpleNamespace(is_alive=lambda:True)
        owner._canonical_start_state=deepcopy(PENDING);owner._canonical_login_state={'status':'NOT_REQUESTED'}
        owner.store=SimpleNamespace(workspace=Path('/private/fixture'))
        owner.self_workspace=SimpleNamespace(root=Path('/private/source'));owner.control=SimpleNamespace(dispatch=lambda *a:None)
        with patch('lion_studio.canonical_runtime.observe_existing_stack',return_value=deepcopy(READY))as observe:
            current=StudioHTTPServer.canonical_status(owner)
        self.assertEqual(current['status'],'READY');observe.assert_called_once()

    def prepared_call(self):
        f=fixture.ProblemLoopTests('runTest');f.setUp();self.addCleanup(f.doCleanups)
        service=f.service([]);f.owner._problem_service=service
        run=service.prepare({'id':'session-start','description':'Change the selected control','coordinator':'SAAS','criteria':[]})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        call=service._prepare_call(run);call['dispatch_started']=True;service._save(run)
        return f,service,run,call

    def test_real_model_adapter_waits_without_planning_then_executes_exactly_once(self):
        f,service,run,call=self.prepared_call();actions=[]
        broker=SimpleNamespace(plan=lambda request:(actions.append(('plan',request['request_id']))or{
            'id':call['id'],'projection_digest':'p','identity_digest':'i',
            'canonical_sent_message_sha256':call['transport_preflight']['compiled_sha256']}),
            execute=lambda identifier,pin:actions.append(('execute',identifier)))
        f.owner.devices.broker=broker
        owner,_=self.server();states=iter([PENDING,PENDING,READY]);owner.canonical_status=lambda:deepcopy(next(states))
        def waiting(*args):
            self.assertEqual(actions,[])
            view=service.view(service._load(run['id']))['run']
            self.assertEqual(view['execution_status']['presentation_state'],'PREPARING_PROVIDER')
            self.assertFalse(view['execution_status']['waiting_for_model'])
            self.assertEqual(view['step'],0);self.assertEqual(view['model_calls'],1)
            self.assertEqual(view['active_call'],call['id'])
            return False
        f.owner.ensure_provider=lambda:StudioHTTPServer.ensure_native_browser(owner)
        model=solving.ProblemModels(f.owner);model.read=lambda *args:{'status':'IN_PROGRESS'}
        with patch.object(owner._closing,'wait',side_effect=waiting):value=model.submit(run,call)
        self.assertEqual(value['status'],'IN_PROGRESS')
        self.assertEqual(actions,[('plan',call['id']),('execute',call['id'])])
        retained=service._load(run['id'])['payload']
        self.assertEqual(retained['model_calls'],1);self.assertEqual(retained['step'],0)
        self.assertEqual(retained['observations'],run['observations'])

    def test_retired_mission_cannot_admit_after_the_session_becomes_ready(self):
        f,service,run,call=self.prepared_call();actions=[]
        f.owner.devices.broker=SimpleNamespace(get=lambda _:(_ for _ in ()).throw(KeyError('absent')),
            plan=lambda *args:actions.append('plan'),execute=lambda *args:actions.append('execute'))
        def wake():
            current=service._load(run['id'])
            service.cancel({'id':run['id'],'expected_revision':current['revision']})
        f.owner.ensure_provider=wake
        value=solving.ProblemModels(f.owner).submit(run,call)
        self.assertEqual(actions,[]);self.assertNotEqual(value['status'],'COMPLETED')
        self.assertEqual(service._load(run['id'])['payload']['state'],'CANCELLED')

    def test_preparation_does_not_change_subject_context_or_create_logical_progress(self):
        _,service,run,call=self.prepared_call();before=deepcopy(service._load(run['id'])['payload'])
        service.record_provider_preparation(run['id'],call['id'],'PREPARING_CONNECTION')
        service.record_provider_preparation(run['id'],call['id'],'PREPARING_CONNECTION')
        after=service._load(run['id'])['payload']
        for key in ['goal','context','source_pins','artifacts','step','model_calls','active_call','observations']:
            self.assertEqual(after[key],before[key])
        self.assertEqual(sum(e.get('preparation_phase')=='PREPARING_CONNECTION'for e in after['events']),1)

    def test_timeout_is_zero_send_only_with_exact_context_bound_absence_proof(self):
        call={'id':'exact','provider':'SAAS','context_digest':'a'*64}
        value={'status':'REJECTED','reason':'CANONICAL_CONNECTION_TIMEOUT: session did not become ready',
            'inference_count':0,'qualification':'THIS_REQUEST_PREPARATION_FAILED_BEFORE_EXECUTE;NO_TRANSPORT_REPLAY',
            'receipt':{'request_id':'exact','state':'FAILED','send_count':0,'canonical_request_id':None,
                'canonical_status':'PREPARATION_BLOCKED','preparation_refusal':{
                    'schema':'lion.problem-saas-preparation-refusal/v1','request_id':'exact',
                    'invocation_context_digest':'a'*64,'broker_state':'NOT_FOUND','execute_called':False,
                    'external_send_count':0,'authority_effect':'NONE'}}}
        self.assertEqual(saas_connection_blockage(call,value)['status'],'PROVIDER_CONNECTION_BLOCKED')
        for change in ['send','other_context','unknown']:
            bad=deepcopy(value)
            if change=='send':bad['receipt']['send_count']=1
            elif change=='other_context':bad['receipt']['preparation_refusal']['invocation_context_digest']='b'*64
            else:bad['status']='OUTCOME_UNKNOWN'
            self.assertIsNone(saas_connection_blockage(call,bad))

    def test_ui_distinguishes_preparation_from_waiting_for_an_answer(self):
        root=Path(__file__).resolve().parents[1]/'src/lion_studio/web'
        script="""const fs=require('fs'),vm=require('vm'),assert=require('assert');
const c=vm.createContext({});vm.runInContext(fs.readFileSync(process.argv[1]+'/problem-solving.js','utf8').replace(/^export /gm,''),c);
const run={state:'REASONING',active_call:'call',calls:[{id:'call',provider:'SAAS',status:'ADMISSION_PENDING'}],execution_status:{presentation_state:'PREPARING_PROVIDER',wait:{call_id:'call'}}};
const value=c.problemExecution(run);assert(value.text.includes('Przygotowanie połączenia SaaS'));assert(value.text.includes('nie zostało jeszcze wysłane'));assert(!value.text.includes('Oczekiwanie na odpowiedź'));
const d=vm.createContext({});vm.runInContext(fs.readFileSync(process.argv[1]+'/canonical-connection.js','utf8').replace(/^export /gm,''),d);
const pending=d.connectionView({status:'BLOCKED',readiness_phase:'SESSION_STARTING',reason:'CANONICAL_SESSION_NOT_OBSERVED'});assert(!pending.ready);assert(pending.summary.includes('przygotowanie sesji'));
console.log('PASS');"""
        value=subprocess.run([shutil.which('node'),'-e',script,str(root)],capture_output=True,text=True,timeout=20)
        self.assertEqual(value.returncode,0,value.stdout+value.stderr)


if __name__=='__main__':unittest.main()
