"""Asynchronous admission is observed; it never authorizes a duplicate send."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json,shutil,subprocess,threading,time,unittest
from lion_studio import problem_transport_wait as wait
from lion_studio.problem_solving import ProblemModels
import test_transport_continuation_r81 as previous
import test_canonical_saas_r16_1 as canonical


def pending(run,call,phase='CANONICAL_SUBMITTING'):
    ex=previous.exchange(run,call)
    ex.update(canonical_request_id=None,canonical_hub_request_id='hub-exact',
        canonical_hub_plan_digest='f'*64,canonical_can_dispatch=False,canonical_status=phase,
        canonical_leg={'status':phase,'route':'SAAS','leg_id':'saas'})
    return ex


class AdmissionTests(unittest.TestCase):
    def state(self):
        run={'context':{'transport_continuation_policy':wait.POLICY},'deadline_unix':2000,
            'conversation':{'id':'local'}}
        call={'id':'call','provider':'SAAS','dispatch_started':True,'started_unix':1000,
            'timeout_seconds':300,'transport_preflight':{'compiled_sha256':'e'*64}}
        return run,call,pending(run,call)

    def test_initial_handoff_without_native_request_id_keeps_observing_only(self):
        for phase in wait.ADMISSION_PHASES:
            run,call,ex=self.state();ex=pending(run,call,phase)
            before=deepcopy(ex);v=wait.inspect(run,call,ex,1001)
            self.assertEqual(ex,before);self.assertFalse(v['paused']);self.assertFalse(v['automatic_continuation'])
            self.assertTrue(v['observation_only']);self.assertFalse(v['can_resume'])
            self.assertEqual(v['reason'],'EXACT_ADMISSION_IN_PROGRESS');self.assertIsNone(v['request_id'])
            self.assertIsNone(v['external_send_count'])

    def test_initial_unprojected_broker_intent_is_not_missing_readback(self):
        run,call,ex=self.state();ex.update(state='CANONICAL_SUBMITTING',canonical_leg=None,
            canonical_status=None,canonical_readback_status=None)
        self.assertFalse(wait.inspect(run,call,ex,1001)['paused'])

    def test_missing_native_pins_never_buy_a_first_send_or_resume(self):
        run,call,ex=self.state();call['transport_continuation']={'checks':0,'next_check_unix':1000}
        v={'transport_wait':wait.inspect(run,call,ex,1001)}
        self.assertFalse(wait.due(run,call,v,1001))

    def test_real_outage_unknown_boundary_and_foreign_binding_stay_paused(self):
        for fault in ['read_error','wire','conversation','hub','uncertain','unknown_phase','proof']:
            run,call,ex=self.state()
            if fault=='read_error':ex['canonical_observation_error']={'code':'RUNTIME_UNAVAILABLE'}
            elif fault=='wire':ex['canonical_sent_message_sha256']='0'*64
            elif fault=='conversation':ex['conversation_id']='foreign'
            elif fault=='hub':ex['canonical_hub_plan_digest']=None
            elif fault=='uncertain':call['transport_continuation']={'uncertain':True}
            elif fault=='unknown_phase':ex['canonical_leg']['status']='OTHER_UNKNOWN'
            else:ex['canonical_leg']['transport']={'turn_preparation':{'error':'UNKNOWN'}}
            self.assertTrue(wait.inspect(run,call,ex,1001)['paused'],fault)

    def test_original_call_deadline_bounds_handoff_observation(self):
        run,call,ex=self.state();v=wait.inspect(run,call,ex,1300)
        self.assertTrue(v['paused']);self.assertEqual(v['reason'],'EXACT_ADMISSION_OBSERVATION_TIMEOUT')
        self.assertFalse(v['can_resume']);self.assertEqual(v['deadline_unix'],1300)

    def test_historical_policy_and_unstarted_call_cannot_enter_new_handoff(self):
        for fault in ['policy','dispatch']:
            run,call,ex=self.state()
            if fault=='policy':run['context'].clear()
            else:call['dispatch_started']=False
            self.assertTrue(wait.inspect(run,call,ex,1001)['paused'])

    def test_reducer_observes_pending_then_consumes_answer_on_same_call(self):
        f=previous.ReducerTests();f.setUp();self.addCleanup(f.doCleanups)
        original=f.submit
        def submit(run,call):
            original(run,call);f.ex=pending(run,call)
            return f.models.read(run,call)
        f.models.submit=submit
        first=f.advance();self.assertFalse(first['execution_status']['wait']['paused'])
        self.assertTrue(first['execution_status']['active']);self.assertFalse(first['execution_status']['waiting_for_model'])
        for _ in range(3):f.clock+=6;current=f.advance()
        self.assertEqual(f.resume,[]);self.assertEqual(len(f.submits),1);self.assertEqual(current['model_calls'],1)
        f.ex.update(state='DELIVERED',send_count=1,response=json.dumps(previous.fixture.brief('context.read',{'pointer':'/operator_context/number'})))
        out=f.advance();self.assertEqual(out['pending']['capability'],'context.read')
        observed=f.advance();self.assertEqual(observed['observations'][-1]['result']['value'],42)
        self.assertEqual(out['goal'],first['goal']);self.assertEqual(out['budget'],first['budget'])

    def test_real_broker_and_hub_delayed_creation_delivers_after_first_read_without_resume(self):
        f=canonical.CanonicalSaaSR16_1Tests();f.setUp();self.addCleanup(f.doCleanups)
        entered=threading.Event();release=threading.Event();self.addCleanup(release.set)
        def upstream(operation,args):
            if operation=='runtime.conversations.create':
                entered.set();release.wait(3)
            if operation=='runtime.conversations.dispatch':f.owner.answer='Controlled delayed admission answer'
            return f.owner(operation,args)
        f.hub.invoke=upstream;planned=f.plan();f.broker.execute(planned['id'],planned['identity_digest'])
        self.assertTrue(entered.wait(2))
        run={'id':'owned-program','active_call':planned['id'],'state':'REASONING',
            'deadline_unix':time.time()+600,'conversation':f.cv,
            'context':{'transport_continuation_policy':wait.POLICY}}
        call={'id':planned['id'],'provider':'SAAS','dispatch_started':True,'started_unix':time.time(),
            'timeout_seconds':300,'transport_preflight':{'compiled_sha256':planned['canonical_sent_message_sha256']}}
        owner=SimpleNamespace(devices=SimpleNamespace(broker=f.broker))
        models=ProblemModels(owner)
        for _ in range(3):
            out=models.read(run,call);self.assertEqual(out['status'],'WAITING_TRANSPORT')
            self.assertFalse(out['transport_wait']['paused']);self.assertIsNone(out['transport_wait']['request_id'])
        self.assertEqual(f.owner.count('runtime.conversations.dispatch'),0)
        release.set()
        answer=f.wait(lambda:(x if (x:=models.read(run,call))['status']=='COMPLETED' else None))
        self.assertEqual(answer['answer'],'Controlled delayed admission answer')
        self.assertEqual(f.owner.count('runtime.conversations.create'),1)
        self.assertEqual(f.owner.count('runtime.conversations.chat'),1)
        self.assertEqual(f.owner.count('runtime.conversations.dispatch'),1)
        self.assertEqual(sum(op=='communication.transport'for op,_ in f.calls),0)

    def test_ui_describes_initial_admission_as_handoff(self):
        root=Path(__file__).resolve().parents[1]
        script="""const fs=require('fs'),vm=require('vm');const c=vm.createContext({});
        vm.runInContext(fs.readFileSync(process.argv[1],'utf8').replace(/^export /gm,''),c);
        const r={state:'REASONING',active_call:'q',calls:[{id:'q',provider:'SAAS',status:'WAITING_TRANSPORT'}],
        execution_status:{presentation_state:'WAITING_TRANSPORT',wait:{call_id:'q',send_admission:'ADMISSION_PENDING',paused:false,reason:'EXACT_ADMISSION_IN_PROGRESS'}}};
        const x=c.problemExecution(r);if(!x.text.includes('Przekazywanie żądania')||x.text.includes('nie można potwierdzić')||x.waiting)process.exit(1);"""
        p=subprocess.run([shutil.which('node'),'-e',script,str(root/'src/lion_studio/web/problem-solving.js')],capture_output=True,text=True,timeout=20)
        self.assertEqual(p.returncode,0,p.stdout+p.stderr)


if __name__=='__main__':unittest.main()
