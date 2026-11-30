"""Operator fixes a live UI condition; the same unsent request can continue."""
from copy import deepcopy
from pathlib import Path
import tempfile,unittest
from lion_studio.communication_hub import CommunicationHub,_lookup_recheckable
import test_communication_hub as fixture

class ReadinessRecheckTests(unittest.TestCase):
    def case(self,error):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        owner=fixture.Owner();blocked={'value':True}
        def invoke(operation,args):
            value=owner(operation,args)
            if operation=='runtime.conversations.dispatch' and blocked['value']:
                fields=('request_id','conversation_id','request_message_id','binding_epoch','lane_id','context_digest','shared_context_digest','projection_digest')
                proof={'schema':'lion.canonical-saas-pre-dispatch-refusal/v1','turn_lookup_revision':'EXACT_REQUEST_TURN_RESOLUTION_V2',
                    **{k:args[k] for k in fields},'stage':'EXACT_TURN_PREPARATION','state':'PRE_DISPATCH_BLOCKED',
                    'error':error,'attempt_admitted':False,'external_send_count':0,'authority_effect':'NONE',
                    'automatic_queue_dispatch':False,'reply_effect':'NO_SEND_ATTEMPT_ADMITTED',
                    'retry_policy':'EXPLICIT_RECHECK_SAME_REQUEST_ONLY'}
                return {'status':'PRE_DISPATCH_BLOCKED','state':'PRE_DISPATCH_BLOCKED','attempt_admitted':False,
                    'external_send_count':0,'turn_preparation':proof}
            return value
        hub=CommunicationHub(Path(tmp.name),invoke)
        body=fixture.CommunicationHubTests.body(None,route='SAAS')
        plan=hub.plan(body);run=hub.execute(plan['request_id'],plan['plan_digest'])
        return hub,owner,blocked,invoke,plan,run

    def test_cleared_draft_or_work_selection_resumes_after_restart_without_reposting_question(self):
        for error in ['EXACT_BROWSER_DRAFT_PRESENT_NO_ATTEMPT_ADMITTED','EXACT_BROWSER_WORK_MODE_NO_ATTEMPT_ADMITTED']:
            with self.subTest(error=error):
                hub,owner,blocked,invoke,plan,run=self.case(error)
                row=run['legs'][0];self.assertTrue(row['can_dispatch']);self.assertFalse(row['transport_attempt_admitted'])
                self.assertEqual(owner.count('runtime.conversations.chat'),1)
                for _ in range(2):hub.status(plan['request_id'],refresh=True)
                self.assertEqual(owner.count('runtime.conversations.dispatch'),1)
                blocked['value']=False
                restored=CommunicationHub(hub.workspace,invoke)
                result=restored.transport(plan['request_id'],plan['plan_digest'],row['leg_id'])
                self.assertEqual(result['legs'][0]['status'],'TRANSPORT_ATTEMPTED')
                self.assertEqual(owner.count('runtime.conversations.chat'),1)
                calls=[args for op,args in owner.calls if op=='runtime.conversations.dispatch']
                self.assertEqual(len(calls),2)
                for key in row['dispatch_pins']:self.assertEqual(calls[0][key],calls[1][key])
                restored.execute(plan['request_id'],plan['plan_digest'])
                self.assertEqual(owner.count('runtime.conversations.dispatch'),2)

    def test_unpinned_readiness_and_structural_refusals_do_not_gain_recheck_permission(self):
        hub,owner,blocked,invoke,plan,run=self.case('EXACT_BROWSER_DRAFT_PRESENT_NO_ATTEMPT_ADMITTED')
        row=run['legs'][0]
        for kind in ['identity','admitted','count','missing-proof','structural']:
            copy=deepcopy(row)
            if kind=='identity':copy['transport']['turn_preparation']['request_id']='foreign'
            if kind=='admitted':copy['transport_attempt_admitted']=True
            if kind=='count':copy['transport']['external_send_count']=1
            if kind=='missing-proof':copy['transport'].pop('turn_preparation')
            if kind=='structural':copy['transport']['turn_preparation']['error']='CANONICAL_BROKER_SCOPE_MISMATCH'
            self.assertFalse(_lookup_recheckable(copy),kind)

if __name__=='__main__':unittest.main()
