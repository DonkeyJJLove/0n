"""Reproduce the native pre-admission failure through real Studio owners."""
from copy import deepcopy
import unittest
from lion_studio.communication_hub import _lookup_recheckable, RECOVERABLE_LOOKUP_ERROR
import test_branch_canonical_r16_1 as fixture


class IngressRecoveryTests(unittest.TestCase):
    def setUp(self):
        fixture.BranchCanonicalR161Tests.setUp(self)
        self.hub.invoke = self.gateway
        self.broken_lookup = True
    prepare = fixture.BranchCanonicalR161Tests.prepare
    start = fixture.BranchCanonicalR161Tests.start
    wait_for = fixture.BranchCanonicalR161Tests.wait_for
    observe_until = fixture.BranchCanonicalR161Tests.observe_until

    invoke = fixture.BranchCanonicalR161Tests.invoke

    def gateway(self, operation, args):
        if operation == 'runtime.conversations.dispatch' and self.broken_lookup:
            self.owner.calls.append((operation, deepcopy(args)))
            keys = ('request_id', 'conversation_id', 'request_message_id', 'binding_epoch',
                    'lane_id', 'context_digest', 'shared_context_digest', 'projection_digest')
            pins = {key:args[key] for key in keys}
            proof = {'schema':'lion.canonical-saas-pre-dispatch-refusal/v1', **pins,
                'turn_lookup_revision':'EXACT_REQUEST_TURN_RESOLUTION_V1',
                'stage':'EXACT_TURN_PREPARATION', 'state':'PRE_DISPATCH_BLOCKED',
                'error':RECOVERABLE_LOOKUP_ERROR, 'attempt_admitted':False,
                'external_send_count':0, 'authority_effect':'NONE', 'automatic_queue_dispatch':False,
                'reply_effect':'NO_SEND_ATTEMPT_ADMITTED', 'retry_policy':'EXPLICIT_RECHECK_SAME_REQUEST_ONLY'}
            return {'schema':'lion.studio-browser-dispatch-observation/v1', **pins,
                'status':'PRE_DISPATCH_BLOCKED', 'attempt_admitted':False,
                'external_send_count':0, 'turn_preparation':proof}
        return self.owner(operation, args)

    def blocked(self):
        self.broken_lookup = True
        prepared = self.prepare()
        self.start(prepared)
        return prepared, self.observe_until(prepared['id'], 'BLOCKED')

    def test_proven_legacy_lookup_refusal_rechecks_same_request_only_after_explicit_start(self):
        prepared, blocked = self.blocked()
        self.assertTrue(blocked['transport']['canonical_can_dispatch'])
        self.assertEqual(blocked['transport']['send_count'], 0)
        for _ in range(3):self.service.advance_pending()
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'), 1)
        self.broken_lookup = False
        resumed = self.start(blocked)
        self.wait_for(lambda:self.owner.count('runtime.conversations.dispatch') == 2)
        self.assertEqual(resumed['digest'], prepared['digest'])
        dispatches=[args for op,args in self.owner.calls if op=='runtime.conversations.dispatch']
        for key in ('request_id','conversation_id','request_message_id','lane_id','binding_epoch','context_digest','shared_context_digest','projection_digest'):
            self.assertEqual(dispatches[0][key],dispatches[1][key])
        self.assertEqual(resumed['transport']['request_id'],blocked['transport']['request_id'])
        self.assertEqual(self.owner.count('runtime.conversations.create'), 1)
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 1)

    def test_changed_identity_unknown_send_and_content_refusals_cannot_reopen_terminal_leg(self):
        _, blocked = self.blocked()
        exchange = self.broker.get(blocked['transport']['request_id'])
        row = exchange['canonical_leg']
        self.assertTrue(_lookup_recheckable(row))
        cases = [('request_id','saas-foreign'), ('binding_epoch',True),
                 ('error','EXACT_RELAY_QUESTION_DIGEST_MISMATCH'),
                 ('external_send_count',False), ('attempt_admitted',True),
                 ('authority_effect','GRANTED')]
        for key,value in cases:
            bad = deepcopy(row);bad['transport']['turn_preparation'][key]=value
            self.assertFalse(_lookup_recheckable(bad), (key,value))
        bad=deepcopy(row);bad['transport_attempt_admitted']=True
        self.assertFalse(_lookup_recheckable(bad))
        bad=deepcopy(row);bad['transport']['external_send_count']='UNKNOWN'
        self.assertFalse(_lookup_recheckable(bad))

    def test_expired_execution_budget_is_not_silently_extended_by_upgrade(self):
        _, blocked = self.blocked()
        record=self.service._load(blocked['id']);run=deepcopy(record['payload'])
        run['deadline_unix']=0
        self.service._save(record,run)
        self.broken_lookup=False
        self.assertEqual(self.start(blocked)['state'],'TIMED_OUT')
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),1)


if __name__ == '__main__':unittest.main()
