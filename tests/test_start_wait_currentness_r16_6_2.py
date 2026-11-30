import threading
import unittest
from lion_studio.store import ConflictError
import test_branch_canonical_r16_1 as fixture


class StartWaitCurrentnessTests(unittest.TestCase):
    setUp=fixture.BranchCanonicalR161Tests.setUp
    prepare=fixture.BranchCanonicalR161Tests.prepare
    start=fixture.BranchCanonicalR161Tests.start
    invoke=fixture.BranchCanonicalR161Tests.invoke
    wait_for=fixture.BranchCanonicalR161Tests.wait_for

    def test_source_edit_during_startup_prevents_all_canonical_creation_and_send(self):
        run=self.prepare()
        def ready_after_edit():
            (self.root/'core.py').write_bytes(b'# concurrent user edit\n'+self.original)
            return {'status':'READY'}
        self.service.ensure_provider=ready_after_edit
        with self.assertRaises(ConflictError):self.start(run)
        self.assertEqual(self.owner.count('runtime.conversations.create'),0)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),0)
        saved=self.service.get(run['id'])['run']
        self.assertIsNone(saved['transport'])
        self.assertIsNone(saved.get('operator_activation'))

    def test_concurrent_clicks_share_exact_run_and_only_one_provider_admission(self):
        run=self.prepare();entered=threading.Event();release=threading.Event();calls=[];results=[];errors=[]
        def ready():
            calls.append('start');entered.set()
            if not release.wait(2):raise ValueError('fixture timeout')
            return {'status':'READY'}
        self.service.ensure_provider=ready
        def start():
            try:results.append(self.start(run))
            except Exception as error:errors.append(error)
        threads=[threading.Thread(target=start) for _ in range(2)]
        for thread in threads:thread.start()
        self.assertTrue(entered.wait(2));release.set()
        for thread in threads:thread.join(4)
        self.assertFalse(errors,errors)
        self.assertEqual(calls,['start'])
        self.assertEqual([r['id'] for r in results],[run['id'],run['id']])
        self.wait_for(lambda:self.owner.count('runtime.conversations.dispatch')==1)
        self.assertEqual(self.owner.count('runtime.conversations.create'),1)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),1)

    def test_failed_startup_is_not_converted_into_delegation(self):
        run=self.prepare()
        def failure():raise ValueError('CANONICAL_CONNECTION_TIMEOUT: bounded fixture')
        self.service.ensure_provider=failure
        saved=self.start(run)
        self.assertEqual(saved['state'],'BLOCKED')
        self.assertIsNone(saved['transport'])
        self.assertIsNone(saved.get('operator_activation'))
        self.assertEqual(self.owner.count('runtime.conversations.create'),0)
        # One explicit resume consumes exactly the same prepared identity.
        self.service.ensure_provider=lambda:{'status':'READY'}
        resumed=self.start(saved)
        self.assertEqual(resumed['id'],run['id'])
        self.assertEqual(resumed['digest'],run['digest'])
        self.wait_for(lambda:self.owner.count('runtime.conversations.dispatch')==1)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),1)
