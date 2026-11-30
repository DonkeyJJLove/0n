"""Exact response recovery and recipient input, without live model calls."""
from copy import deepcopy
from unittest.mock import patch
import json, unittest
from lion_studio import problem_transport_wait as wait, problem_generation as generation
from lion_studio import problem_provider_strategy as strategy, problem_retirement as retirement
from lion_studio import problem_worker as worker, problem_kernel as kernel, problem_agenda as agenda
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest
import test_transport_continuation_r81 as transport
import test_problem_retirement_r99 as retired
import test_provider_cooperation_r79 as cooperation


def read_receipt(ex,state='WAITING_TURN_COMPLETION'):
    return {'schema':'lion.canonical-saas-read-wait-result/v1',
        'readback_revision':'EXACT_ADMITTED_RESPONSE_READBACK_V1',
        **deepcopy(ex['canonical_leg']['dispatch_pins']),
        'dispatch_digest':ex['canonical_leg']['transport']['dispatch_digest'],
        'authority_effect':'NONE','automatic_queue_dispatch':False,
        'external_send_count':0,'prior_external_send_count':1,
        'state':state,'closed':state in {'RESPONDED','TERMINAL_NO_RESPONSE'},
        'response_observed':state=='RESPONDED','owner_status':state}


class ObservationWindowTests(unittest.TestCase):
    def state(self):
        run,call,ex=transport.ProjectionTests('runTest').state()
        call['dispatch_started']=True;ex.update(state='QUEUED',send_count=1)
        return run,call,ex
    def policy(self,r,c):
        r['context']['response_observation_policy']={'policy':wait.RESPONSE_POLICY,'max_seconds':600}
        c['response_observation_seconds']=600
    def test_saas_observation_is_separate_from_local_inference_timeout(self):
        r,c,e=self.state();self.policy(r,c)
        self.assertEqual(c['timeout_seconds'],300)
        self.assertIsNone(wait.response_pause(r,c,e,1301))
        self.assertEqual(wait.response_pause(r,c,e,1600)['deadline_unix'],1600)
    def test_original_global_deadline_remains_the_ceiling(self):
        r,c,e=self.state();self.policy(r,c);r['deadline_unix']=1450
        self.assertEqual(wait.response_pause(r,c,e,1450)['deadline_unix'],1450)
    def test_legacy_call_does_not_inherit_a_new_window(self):
        r,c,e=self.state();self.assertIsNotNone(wait.response_pause(r,c,e,1301))
        r['context']['response_observation_policy']={'policy':wait.RESPONSE_POLICY,'max_seconds':600}
        self.assertIsNotNone(wait.response_pause(r,c,e,1301))
    def test_boolean_unbounded_and_mismatched_windows_cannot_extend_a_call(self):
        for configured,selected in [(True,True),(601,601),(600,599),(float('inf'),600)]:
            r,c,e=self.state();r['context']['response_observation_policy']={'policy':wait.RESPONSE_POLICY,'max_seconds':configured}
            c['response_observation_seconds']=selected
            self.assertIsNotNone(wait.response_pause(r,c,e,1301))
    def test_local_does_not_inherit_saas_observation(self):
        r,c,e=self.state();self.policy(r,c);c['provider']='LOCAL'
        self.assertIsNone(wait.response_pause(r,c,e,1600));self.assertEqual(wait.response_deadline(r,c),1300)
    def test_owner_budget_is_captured_before_launch_and_frozen(self):
        helper=cooperation.CooperationTests('runTest');self.addCleanup(helper.doCleanups)
        h,s=helper.service();h.owner.devices.broker.max_watch_seconds=600
        r=s.prepare({'id':'owner-window','description':'Inspect artifact semantics','coordinator':'SAAS',
            'acceptance_policy':agenda.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1','coordination_policy':generation.POLICY})['run']
        r=s.start({'id':r['id'],'expected_digest':r['digest']})['run']
        self.assertEqual(r['context']['response_observation_policy']['max_seconds'],600)
        before=deepcopy(r['context']);h.owner.devices.broker.max_watch_seconds=5
        with patch.object(s,'_current'):
            call=s._new_call(r,purpose='REASON',provider='SAAS',role='Coordinator',instruction='Read the goal',data={})
        self.assertNotIn('admission_failure',call);self.assertEqual(call['response_observation_seconds'],600)
        self.assertEqual(r['context'],before)


class ExactReadbackTests(unittest.TestCase):
    def fixture(self):
        h=transport.ReducerTests('runTest');h.setUp();self.addCleanup(h.doCleanups);h.advance()
        state=h.service.get(h.run['id'])['run'];broker=retired.ExactBroker();broker.bind(state);h.ex=broker.ex
        self.owner_reads=[];self.answer=False;self.foreign=False;self.outage=False;self.deliver_projection=True
        def read(identifier,native):
            self.assertEqual((identifier,native),(h.ex['id'],h.ex['canonical_request_id']))
            self.owner_reads.append(identifier)
            if self.outage:raise OSError('Controlled owner outage')
            current=deepcopy(h.ex);owner=read_receipt(current,'RESPONDED'if self.answer else'WAITING_TURN_COMPLETION')
            if self.answer and self.deliver_projection:current.update(state='DELIVERED',response=json.dumps(transport.fixture.brief('context.read',{'pointer':'/operator_context/number'})))
            if self.foreign:owner['conversation_id']='foreign-conversation'
            return {'exchange':current,'owner_readback':owner}
        h.f.owner.devices.broker.read_waiting=read;h.clock+=301
        return h
    def test_final_exact_owner_read_recovers_answer_behind_stale_queued_projection(self):
        h=self.fixture();self.answer=True;r=h.advance()
        self.assertEqual(r['calls'][-1]['status'],'COMPLETED');self.assertIsNone(r['active_call'])
        self.assertEqual(r['pending']['capability'],'context.read');self.assertEqual(len(h.submits),1)
        self.assertEqual(len(self.owner_reads),1);self.assertEqual(h.resume,[])
    def test_pending_owner_is_paused_once_without_unbounded_poll_or_resend(self):
        h=self.fixture();r=h.advance();self.assertEqual(r['state'],'OUTCOME_UNKNOWN')
        self.assertEqual(r['calls'][-1]['last_observation']['response_wait']['owner_readback']['state'],'WAITING_TURN_COMPLETION')
        for _ in range(3):h.advance()
        self.assertEqual(len(self.owner_reads),1);self.assertEqual(len(h.submits),1)
        self.assertFalse(h.service._automatic_readback(r));self.assertFalse(r['goal_verified'])
    def test_explicit_readback_fetches_same_late_ingress_result_without_new_inference(self):
        h=self.fixture();r=h.advance();old=r['active_call'];self.answer=True
        r=h.service.readback({'id':r['id']})['run']
        self.assertEqual(r['calls'][-1]['id'],old);self.assertEqual(r['calls'][-1]['status'],'COMPLETED')
        self.assertEqual(len(self.owner_reads),2);self.assertEqual(len(h.submits),1);self.assertEqual(h.resume,[])
    def test_cancelled_exact_late_answer_remains_historical(self):
        h=self.fixture();r=h.advance();r=h.service.cancel({'id':r['id'],'expected_revision':r['revision']})['run']
        self.answer=True;r=h.service.readback({'id':r['id']})['run']
        self.assertEqual(r['state'],'CANCELLED');self.assertIsNone(r['pending']);self.assertFalse(r['goal_verified'])
        self.assertIn('HISTORICAL_ONLY',r['calls'][-1]['late_result_disposition']);self.assertEqual(len(h.submits),1)
    def test_foreign_receipt_cannot_adopt_an_answer(self):
        h=self.fixture();self.answer=True;self.foreign=True;r=h.advance()
        self.assertEqual(r['state'],'OUTCOME_UNKNOWN');self.assertIsNone(r['pending'])
        self.assertNotEqual(r['calls'][-1]['status'],'COMPLETED');self.assertFalse(r['goal_verified'])
    def test_owner_outage_preserves_unknown_and_original_send(self):
        h=self.fixture();self.outage=True;r=h.advance()
        self.assertEqual(r['state'],'OUTCOME_UNKNOWN')
        self.assertEqual(r['calls'][-1]['last_observation']['response_wait']['owner_readback']['state'],'READBACK_UNAVAILABLE')
        self.assertEqual(len(h.submits),1);self.assertEqual(h.ex['send_count'],1)
    def test_owner_answer_without_application_projection_is_not_reported_as_still_thinking_or_complete(self):
        h=self.fixture();self.answer=True;self.deliver_projection=False;r=h.advance()
        wait=r['calls'][-1]['last_observation']['response_wait']
        self.assertEqual(wait['owner_readback']['state'],'RESPONDED')
        self.assertEqual(wait['provider_progress']['stage'],'WAITING_RESPONSE_RELAY')
        self.assertEqual(r['state'],'OUTCOME_UNKNOWN');self.assertIsNone(r['pending'])
        self.assertFalse(r['goal_verified']);self.assertEqual(len(h.submits),1)
    def test_unadmitted_request_never_enters_answer_readback(self):
        h=self.fixture();h.ex['send_count']=0;h.advance()
        self.assertEqual(self.owner_reads,[]);self.assertEqual(len(h.submits),1)


class RetirementFinishTests(unittest.TestCase):
    def fixture(self):
        helper=retired.RetirementTests('runTest');self.addCleanup(helper.doCleanups)
        return helper.fixture()
    def test_operator_closure_finishes_after_one_independent_terminal_read(self):
        h,s,m,b,r=self.fixture();b.pending=True;reads=[]
        def read(*args):
            reads.append(args);b.pending=False
            return {'exchange':deepcopy(b.ex),'owner_readback':read_receipt(b.ex,'TERMINAL_NO_RESPONSE')}
        b.read_waiting=read
        r=s.cancel({'id':r['id'],'expected_revision':r['revision'],'close_waiting':True})['run']
        self.assertTrue(r['transport_retirement']['closed']);self.assertIsNone(r['active_call'])
        self.assertEqual(len(reads),1);self.assertEqual(len(b.closes),2)
        self.assertEqual(r['source_effect'],'NONE');self.assertFalse(r['goal_verified'])
    def test_pending_owner_never_causes_a_close_loop(self):
        h,s,m,b,r=self.fixture();b.pending=True;reads=[]
        b.read_waiting=lambda *args:(reads.append(args)or {'owner_readback':read_receipt(b.ex)})
        r=s.cancel({'id':r['id'],'expected_revision':r['revision'],'close_waiting':True})['run']
        self.assertFalse(r['transport_retirement']['closed']);self.assertEqual(len(reads),1);self.assertEqual(len(b.closes),1)
    def test_unavailable_terminal_observer_preserves_first_closure_receipt(self):
        h,s,m,b,r=self.fixture();b.pending=True
        def read(*args):raise OSError('Controlled canonical observer outage')
        b.read_waiting=read;r=s.cancel({'id':r['id'],'expected_revision':r['revision'],'close_waiting':True})['run']
        proof=r['transport_retirement'];self.assertFalse(proof['closed']);self.assertIn('owner_closure',proof)
        self.assertEqual(proof['terminal_readback']['state'],'READBACK_UNAVAILABLE');self.assertEqual(r['state'],'CANCELLED')


class RecipientContextTests(unittest.TestCase):
    def test_worker_gets_literal_policy_reference_and_only_selected_edit_scope(self):
        helper=cooperation.CooperationTests('runTest');self.addCleanup(helper.doCleanups);h,s=helper.service()
        (h.root/'target.css').write_bytes(b'.target{color:red}\n');(h.root/'reference.css').write_bytes(b'.reference{color:blue}\n')
        state=s.prepare({'id':'recipient-policy','description':'Match reference preserving target behavior','coordinator':'SAAS',
            'acceptance_policy':agenda.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1','coordination_policy':generation.POLICY,'publish_sources':False})['run']
        state=s.start({'id':state['id'],'expected_digest':state['digest']})['run']
        policy={'source_pin':{'path':'contract.json','sha256':'a'*64},'rules':['Retain target behavior. Łódź 🌌'],
            'modules':{'theme':'reference.css'},'qualification':'PINNED_SOURCE_RULES;NOT_PROOF'}
        state['context']['construction_contract']=deepcopy(policy)
        for name in ('target.css','reference.css'):
            op={'capability':'source.read','arguments':{'path':name}}
            kernel.observe(state,op,s.tools.run(state,op),observer='deterministic:source.read')
        source=state['observations'][-1];agenda.plan(state,{'obligations':[{'id':'work','kind':'IMPLEMENTATION',
            'description':'Match reference color','artifact_id':'implementation','paths':['target.css']}]})
        op={'capability':'source.worker','arguments':{'provider':'LOCAL','artifact_id':'implementation','obligation_id':'work',
            'task':'Adapt target to literal reference','sources':[{'path':'target.css','selection':'CURRENT_FILE'}],
            'context_refs':['/observations/'+source['id']+'/result/content'],'completion':'CONTINUE'}}
        binding=worker.capture(state,op,h.owner.source);data=worker.literal_packet(worker.task_data(state,op,binding),binding['files'])
        self.assertEqual(data['construction_contract'],policy);self.assertEqual(list(data['refs'].values()),['.reference{color:blue}\n'])
        self.assertEqual([row['path']for row in binding['files']],['target.css'])
        with patch.object(s,'_current'):
            call=s._new_call(state,purpose='SOURCE_WORKER',provider='LOCAL',role='Worker',instruction='Return bounded code edits',data=data)
        self.assertNotIn('admission_failure',call);self.assertEqual(prompt_data(call['prompt'])['construction_contract'],policy)
        self.assertEqual((h.root/'target.css').read_text(),'.target{color:red}\n')
    def test_provider_rows_supply_observed_counts_without_quality_or_capacity_claim(self):
        state={'calls':[{'provider':'SAAS','purpose':'REASON','status':'COMPLETED','duration_seconds':4},
            {'provider':'SAAS','purpose':'REASON','status':'OUTCOME_UNKNOWN'}]}
        before=deepcopy(state);packet=strategy.compact(state,light=True)
        self.assertEqual(packet['rows'][0],['SAAS',1,1,4]);self.assertEqual(state,before)
        self.assertNotIn('quality_score',packet);self.assertIn('NOT_CAPACITY',packet['qualification'])
    def test_nearby_names_are_exact_declarations_and_never_source_or_authority(self):
        from lion_studio.problem_component_context import pointer,SCHEMA
        index={'schema':SCHEMA,'nearby':'ui:a\tPanel A\nui:b\tPanel B'}
        state={'context':{'ui_component_index':index}};before=deepcopy(state)
        shown=pointer(state);self.assertEqual(shown['nearby_names'],index['nearby'])
        self.assertIn('SOURCE_CONTENT_UNREAD',shown['qualification']);self.assertEqual(state,before)
        state['goal_agenda']={'obligations':[{'id':'planned'}]};self.assertNotIn('nearby_names',pointer(state))
    def test_compact_read_port_keeps_line_coordinates_and_real_owner_limit(self):
        from lion_studio.problem_saas_context import intake,compact_intake
        from lion_studio.problem_solving import model_projection
        helper=cooperation.CooperationTests('runTest');self.addCleanup(helper.doCleanups);_,s=helper.service()
        run=s.prepare({'id':'read-port','description':'Assess actual function behavior','coordinator':'SAAS',
            'acceptance_policy':agenda.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1','coordination_policy':generation.POLICY})['run']
        from lion_studio import problem_plan
        supplied=model_projection(run)
        supplied['capability_registration']={'current_role_allowed_ids':['source.read','source.search','context.read','goal.plan']}
        supplied['decision_port']={'focus*':{'type':'string','enum':['root']}}
        value=compact_intake(run,intake(run,supplied,problem_plan.bind(run)))
        port=value['interfaces']['source.read'];self.assertIn('RELATIVE_TO_SELECTED_LINES',port['offset'])
        self.assertIn('start_line',port);self.assertIn('end_line',port);self.assertIn('10000',port['limit*'])


if __name__=='__main__':unittest.main()
