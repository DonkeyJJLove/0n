"""Known old sends gate activation; expired projections cannot claim progress.

Production owners and mission activation are used with controlled availability
and model responses. No real provider, browser, shared database or source is used.
"""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import json,shutil,subprocess,time,unittest

from lion_studio.problem_solving import ProblemModels,ProblemSolving
from lion_studio.problem_provider_availability import saas_start_blockage
from lion_studio.store import ConflictError
import test_problem_loop_r16_9_24 as fixture


def observation():
    return {'schema':'lion.canonical-saas-dispatch-status/v1',
        'protocol':'lion.canonical-saas-dispatch-once/v1','status':'SCOPED_DISPATCH_READY',
        'source_sha256':'a'*64,'consumer_enabled':False,'automatic_queue_dispatch':False,
        'blocker_count':1,'unresolved_count':1,'blockers':[{'request_id':'saas-old',
            'conversation_id':'conv-old','request_message_id':'msg-old','binding_epoch':1,
            'lane_id':'lane-old','context_digest':'b'*64,'shared_context_digest':'c'*64,
            'projection_digest':'d'*64,'dispatch_digest':'e'*64,
            'state':'SEND_COMMITTED','admission_state':'FINISHED','recovery_eligible':True}]}


class StartGateTests(unittest.TestCase):
    def prepare(self,provider='SAAS'):
        f=fixture.ProblemLoopTests('runTest');f.setUp();self.addCleanup(f.doCleanups)
        models=fixture.Models([])
        service=ProblemSolving(f.owner,models=models,background=False,acceptance_policy='LEGACY_PROPOSAL_V1')
        run=service.prepare({'id':'old-wait-gated','description':'Preserve the exact operator objective.',
            'context':{'operator_literal':'Keep this input unchanged.'},'criteria':[],
            'coordinator':provider,'budget':{'max_steps':24}})['run']
        models.start_blockage=Mock(return_value=saas_start_blockage(observation()))
        return f,service,models,run

    def test_old_send_blocks_before_activation_conversation_or_any_cognitive_call(self):
        f,s,m,r=self.prepare();before=deepcopy(r)
        with patch.object(s.mission,'activate',wraps=s.mission.activate)as activate,patch.object(
                f.owner.devices.broker,'conversation',wraps=f.owner.devices.broker.conversation)as conversation:
            out=s.start({'id':r['id'],'expected_digest':r['digest']})['run']
        self.assertEqual(out['state'],'PREPARED');self.assertEqual(out['step'],0)
        self.assertEqual(out['model_calls'],0);self.assertEqual(out['calls'],[])
        self.assertEqual(out['execution_status']['presentation_state'],'START_BLOCKED')
        self.assertFalse(out['execution_status']['active']);self.assertFalse(out['execution_status']['waiting_for_model'])
        activate.assert_not_called();conversation.assert_not_called();self.assertEqual(m.calls,[])
        for key in ('goal','context','criteria','budget','artifacts','source_effect','goal_verified'):
            self.assertEqual(out[key],before[key])

    def test_recheck_same_fence_is_idempotent_and_ready_start_activates_once(self):
        f,s,m,r=self.prepare();out=s.start({'id':r['id'],'expected_digest':r['digest']})['run']
        again=s.start({'id':r['id'],'expected_digest':out['digest']})['run']
        self.assertEqual(again['revision'],out['revision']);self.assertEqual(again['digest'],out['digest'])
        m.start_blockage.return_value=None
        with patch.object(s.mission,'activate',wraps=s.mission.activate)as activate,patch.object(
                f.owner.devices.broker,'conversation',wraps=f.owner.devices.broker.conversation)as conversation:
            started=s.start({'id':r['id'],'expected_digest':again['digest']})['run']
            repeated=s.start({'id':r['id'],'expected_digest':again['digest']})['run']
        self.assertEqual(started['state'],'REASONING');self.assertEqual(repeated['digest'],started['digest'])
        self.assertEqual(activate.call_count,1);self.assertEqual(conversation.call_count,1)
        self.assertEqual(started['previous_start_blockage'],out['start_blockage'])
        self.assertNotIn('start_blockage',started);self.assertEqual(started['model_calls'],0)
        self.assertEqual(started['goal'],r['goal']);self.assertEqual(started['budget'],r['budget'])

    def test_old_preparation_digest_does_not_activate_after_fence_was_recorded(self):
        _,s,m,r=self.prepare();out=s.start({'id':r['id'],'expected_digest':r['digest']})['run']
        m.start_blockage.return_value=None
        with self.assertRaisesRegex(ConflictError,'PROBLEM_PREPARATION_CHANGED'):
            s.start({'id':r['id'],'expected_digest':r['digest']})
        self.assertEqual(s.get(r['id'])['run']['digest'],out['digest'])

    def test_local_coordination_is_not_gated_by_unrelated_saas_wait(self):
        _,s,m,r=self.prepare('LOCAL');out=s.start({'id':r['id'],'expected_digest':r['digest']})['run']
        m.start_blockage.assert_not_called();self.assertEqual(out['state'],'REASONING')

    def test_production_preflight_reads_only_the_existing_typed_owner(self):
        invoke=Mock(return_value={'result':observation()});ensure=Mock()
        model=ProblemModels(SimpleNamespace(invoke=invoke,ensure_provider=ensure))
        out=model.start_blockage();self.assertEqual(out['blocker_count'],1)
        invoke.assert_called_once_with('runtime.conversations.browser-status',{})
        ensure.assert_not_called();self.assertEqual(out['external_send_count'],0)
        self.assertEqual(out['blockers'][0]['request_id'],'saas-old')

    def test_malformed_unknown_and_clear_observations_do_not_attest_a_fence(self):
        for field,value in [('schema','foreign'),('source_sha256','bad'),('consumer_enabled',True),
                ('automatic_queue_dispatch',True),('blocker_count',True),('blocker_count',0)]:
            row=observation();row[field]=value
            self.assertIsNone(saas_start_blockage(row),field)
        model=ProblemModels(SimpleNamespace(invoke=Mock(side_effect=OSError('offline'))))
        self.assertIsNone(model.start_blockage())

    def test_a_diagnostic_unresolved_count_cannot_override_zero_owner_blockers(self):
        row=observation();row.update(blocker_count=0,unresolved_count=200)
        self.assertIsNone(saas_start_blockage(row))

    def test_concurrent_change_during_owner_read_cannot_activate_a_different_preparation(self):
        _,s,m,r=self.prepare()
        def changed():
            record=s._load(r['id']);x=deepcopy(record['payload']);x['operator_notice']='concurrent owner update';s._save(x)
            return saas_start_blockage(observation())
        m.start_blockage.side_effect=changed
        with self.assertRaisesRegex(ConflictError,'PROBLEM_PREPARATION_CHANGED'):
            s.start({'id':r['id'],'expected_digest':r['digest']})
        self.assertEqual(s.get(r['id'])['run']['state'],'PREPARED')

    def expired(self):
        f,s,m,r=self.prepare('LOCAL');out=s.start({'id':r['id'],'expected_digest':r['digest']})['run']
        record=s._load(r['id']);x=deepcopy(record['payload']);x['deadline_unix']=time.time()-10
        x['active_call']='owned-old-call';x['calls']=[{'id':'owned-old-call','provider':'SAAS',
            'purpose':'REASON','role':'Coordinator','status':'IN_PROGRESS','dispatch_started':True,
            'started_unix':time.time()-600,'last_observation':{'status':'IN_PROGRESS'}}]
        s._save(x);return f,s,x

    def test_expired_view_does_not_claim_activity_or_mutate_durable_history(self):
        _,s,x=self.expired();before=s._load(x['id']);out=s.get(x['id'])['run'];after=s._load(x['id'])
        self.assertEqual(before['digest'],after['digest']);self.assertEqual(before['revision'],after['revision'])
        self.assertEqual(out['state'],'REASONING')
        self.assertEqual(out['execution_status']['presentation_state'],'EXECUTION_DEADLINE_EXPIRED')
        self.assertFalse(out['execution_status']['active']);self.assertFalse(out['execution_status']['waiting_for_model'])
        self.assertEqual(out['execution_status']['unresolved_call'],'owned-old-call')
        self.assertFalse(out['goal_verified']);self.assertEqual(out['source_effect'],'NONE')

    def test_explicit_readback_expires_old_mission_without_resubmission(self):
        _,s,x=self.expired();out=s.readback({'id':x['id']})['run']
        self.assertEqual(out['state'],'TIMED_OUT');self.assertEqual(out['active_call'],'owned-old-call')
        self.assertEqual(s.models.calls,[]);self.assertEqual(s.models.reads,[])
        self.assertFalse(out['goal_verified']);self.assertEqual(out['source_effect'],'NONE')

    def test_material_publication_readback_is_not_hidden_by_cognitive_deadline_label(self):
        _,s,x=self.expired();x['state']='FINISHING';s._save(x)
        self.assertNotEqual(s.get(x['id'])['run']['execution_status'].get('presentation_state'),
            'EXECUTION_DEADLINE_EXPIRED')

    def test_production_ui_stops_expired_animation_and_distinguishes_unstarted_mission(self):
        root=Path(__file__).resolve().parents[1]
        script="""const fs=require('fs'),vm=require('vm'),c=vm.createContext({});
        vm.runInContext(fs.readFileSync(process.argv[1],'utf8').replace(/^export /gm,''),c);
        const a=c.problemExecution({state:'PREPARED',execution_status:{presentation_state:'START_BLOCKED'}});
        if(!a.stopped||a.waiting||!a.text.includes('Nie uruchomiono'))throw Error('activation');
        const r={state:'REASONING',active_call:'q',calls:[{id:'q',provider:'SAAS',purpose:'REASON',role:'Coordinator',status:'IN_PROGRESS'}],execution_status:{active:false,presentation_state:'EXECUTION_DEADLINE_EXPIRED'}};
        const b=c.problemExecution(r);if(!b.stopped||b.waiting||!b.text.includes('Upłynął'))throw Error('deadline');
        const scene=c.problemScene(r);if(scene.nodes.some(n=>n.active||n.waiting))throw Error('false animation');"""
        result=subprocess.run([shutil.which('node'),'-e',script,str(root/'src/lion_studio/web/problem-solving.js')],
            capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


if __name__=='__main__':unittest.main()
