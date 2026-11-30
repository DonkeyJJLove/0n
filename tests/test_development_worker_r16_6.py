from copy import deepcopy
import json
import threading
import time
import unittest

from lion_studio.branch_development import BranchDevelopment
from lion_studio.development_worker import intent_digest, verify_edits, validate_order
from lion_studio.store import digest
import test_branch_canonical_r16_1 as fixture


class WorkerMissionTests(unittest.TestCase):
    setUp = fixture.BranchCanonicalR161Tests.setUp
    wait_for = fixture.BranchCanonicalR161Tests.wait_for
    proposal = fixture.BranchCanonicalR161Tests.proposal
    def start(self, run):
        result = fixture.BranchCanonicalR161Tests.start(self, run)
        if self.owner.answer is None:
            self.wait_for(lambda: self.owner.count('runtime.conversations.dispatch') == 1)
            self.owner.answer = json.dumps(self.candidate)
        return result
    observe_until = fixture.BranchCanonicalR161Tests.observe_until
    invoke = fixture.BranchCanonicalR161Tests.invoke

    def ready(self):
        from review_fixture_r16_6_5 import ReviewOwner
        self.owner = ReviewOwner()
        self.hub.invoke = self.owner
        self.local_calls = []
        self.local_transform = lambda value: value
        def local(operation, args):
            if operation == 'runtime.binding':
                return {'enabled':True, 'binding_digest':'a'*64, 'local_model_url':'http://127.0.0.1:8772'}
            self.assertEqual(operation, 'runtime.model.invoke')
            self.assertEqual(args['provider'],'local_model')
            self.assertEqual(args['_expected_runtime_binding_digest'],'a'*64)
            from lion_studio.cognitive_prompt import prompt_data
            data = prompt_data(args['message']) if args['message'].startswith('RUN=cognitive-') else json.loads(args['message'].split('\nDATA:\n',1)[1])
            self.assertEqual(data['files'][0]['content'],self.original.decode())
            self.local_calls.append(deepcopy(data))
            output = {'schema':'lion.source-worker-edits/v1','order_digest':data['order_digest'], 'changes':[
                {'path':'core.py','expected_sha256':data['files'][0]['sha256'],
                 'old_text':'def value():','new_text':'# Coś tam\ndef value():'}]}
            return self.local_transform({'status':'COMPLETED','provider':'local_model','answer':json.dumps(output),
                'runtime_model_receipt':{'requested_recipient':'local_model','endpoint':'http://127.0.0.1:8772/v1/chat/completions',
                    'model_inference_observed':True,'request_payload_sha256':'b'*64,'upstream_model':'local-fixture'}})
        self.service.invoke=local
        self.broker.on_readback=lambda request_id:self.service.advance_pending(request_id=request_id)
        self.broker.max_watch_seconds = 10
        run=self.service.prepare({'id':'development-worker', 'execution_mode':'IMPLEMENT',
            'description':'Dodaj komentarz: Coś tam', 'ref':{'kind':'SOURCE_FILE','id':'core.py'},'context':{}}, _legacy=True)['run']
        candidate=self.proposal(run)
        candidate['worker_task']={'schema':'lion.source-worker-order/v1','request_id':run['id'],
            'intent_digest':intent_digest(run),'worker_ref':'worker.source.local', 'instruction':'Dodaj komentarz Coś tam do core.py.',
            'source_refs':['core.py'], 'verification':['Kod Python zachowuje poprawną składnię; komentarz istnieje.']}
        self.candidate=candidate
        return run,candidate

    def terminal(self, id):
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            run=self.service.observe(id)['run']
            if run['state'] in {'CHANGES_APPLIED','WORKER_FAILED','REJECTED','OUTCOME_UNKNOWN'}:return run
            time.sleep(.02)
        self.fail('Worker did not terminate: '+str(run.get('reason'))+' '+run['state'])

    def test_comment_runs_saas_then_local_worker_then_real_source_owner_and_restore(self):
        run,candidate=self.ready()
        self.assertEqual(self.local_calls,[])
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)
        self.start(run);result=self.terminal(run['id'])
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(len(self.local_calls),1)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),2)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),2)
        self.assertEqual((self.root/'core.py').read_text(),'# Coś tam\n'+self.original.decode())
        self.assertEqual(result['change_bundle']['status'],'APPLIED')
        self.assertTrue(result['change_bundle']['receipts'])
        self.assertEqual(result['progress']['driver']['state'],'COMPLETE')
        for _ in range(3):self.start(run);self.service.observe(run['id'])
        self.assertEqual(len(self.local_calls),1)
        from lion_studio.functional_changes import FunctionalChanges
        owner=FunctionalChanges(self.workspace,self.root);bundle=result['change_bundle']
        restored=owner.dispatch('changes.restore',{'id':bundle['id'],'expected_revision':bundle['revision']})
        self.assertEqual(restored['bundle']['status'],'RESTORED')
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_saas_cannot_substitute_worker_or_unpinned_path(self):
        run,candidate=self.ready();candidate['worker_task']['source_refs']=['outside.py'];self.candidate=candidate
        self.start(run);result=self.terminal(run['id'])
        self.assertEqual(result['state'],'REJECTED',result.get('reason'));self.assertEqual(self.local_calls,[])
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_quoted_polish_comment_order_checks_comment_and_unchanged_program(self):
        run,candidate=self.ready()
        for description in ['Dodaj w kodzie komentarz: "Cześć".', 'Dodaj komentarz do kodu: „Cześć”.', 'Dodaj komentarz: “Cześć”']:
            with self.subTest(description=description):
                current=deepcopy(run);current['description']=description
                order=deepcopy(candidate['worker_task']);order['intent_digest']=intent_digest(current)
                output={'schema':'lion.source-worker-edits/v1','order_digest':digest(order),'changes':[
                    {'path':'core.py','expected_sha256':run['source_pins'][0]['sha256'],
                     'old_text':self.original.decode(),'new_text':'# Cześć\n'+self.original.decode()}]}
                self.assertTrue(verify_edits(self.service.source,current,order,output)[0]['content'].startswith('# Cześć\n'))
                output['changes'][0]['new_text']=output['changes'][0]['new_text'].replace('return 1','return 2')
                with self.assertRaisesRegex(ValueError,'COMMENT_POSTCONDITION_FAILED'):
                    verify_edits(self.service.source,current,order,output)

    def test_local_model_receipt_is_required_and_no_replay_on_failure(self):
        run,_=self.ready();self.local_transform=lambda value:{**value,'provider':'gateway'}
        self.start(run);result=self.terminal(run['id'])
        self.assertEqual(result['state'],'WORKER_FAILED',result.get('reason'))
        self.start(run);self.service.observe(run['id'])
        self.assertEqual(len(self.local_calls),1);self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_stale_source_after_local_inference_cannot_be_written(self):
        run,_=self.ready()
        def drift(value):
            (self.root/'core.py').write_text('# user edit\n'+self.original.decode());return value
        self.local_transform=drift;self.start(run);result=self.terminal(run['id'])
        self.assertEqual(result['state'],'WORKER_FAILED',result.get('reason'))
        self.assertEqual((self.root/'core.py').read_text(),'# user edit\n'+self.original.decode())

    def test_invalid_python_and_ambiguous_anchor_have_no_file_effects(self):
        run,plan=self.ready();order=plan['worker_task']
        for old,new in [('def value():','def broken('),('not present','new')]:
            output={'schema':'lion.source-worker-edits/v1','order_digest':digest(order),'changes':[
                {'path':'core.py','expected_sha256':run['source_pins'][0]['sha256'],'old_text':old,'new_text':new}]}
            with self.assertRaises((ValueError,SyntaxError)):verify_edits(self.service.source,run,order,output)
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_inference_in_progress_can_be_read_without_waiting_for_model(self):
        run,_=self.ready();entered=threading.Event();release=threading.Event()
        def paused(value):entered.set();release.wait(4);return value
        self.local_transform=paused;self.start(run)
        self.wait_for(entered.is_set)
        start=time.monotonic();observed=self.service.get(run['id'])['run']
        self.assertLess(time.monotonic()-start,.5);self.assertEqual(observed['state'],'WORKER_RUNNING')
        release.set();self.assertEqual(self.terminal(run['id'])['state'],'CHANGES_APPLIED')

    def test_comment_request_cannot_change_executable_python_semantics(self):
        run,plan=self.ready();order=plan['worker_task']
        output={'schema':'lion.source-worker-edits/v1','order_digest':digest(order),'changes':[
            {'path':'core.py','expected_sha256':run['source_pins'][0]['sha256'],
             'old_text':self.original.decode(),'new_text':'# Coś tam\ndef value():\n    return 2\n'}]}
        with self.assertRaisesRegex(ValueError,'COMMENT_POSTCONDITION'):
            verify_edits(self.service.source,run,order,output)
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def test_one_embedded_json_layer_is_accepted_only_with_unique_pinned_anchor(self):
        run,plan=self.ready();order=plan['worker_task']
        output={'schema':'lion.source-worker-edits/v1','order_digest':digest(order),'changes':[
            {'path':'core.py','expected_sha256':run['source_pins'][0]['sha256'],
             'old_text':json.dumps(self.original.decode(),ensure_ascii=False)[1:-1],
             'new_text':json.dumps('# Coś tam\n'+self.original.decode(),ensure_ascii=False)[1:-1]}]}
        changes=verify_edits(self.service.source,run,order,output)
        self.assertEqual(changes[0]['content'],'# Coś tam\n'+self.original.decode())

    def test_lost_source_apply_ack_is_reconciled_from_receipt_without_another_model_call(self):
        from unittest.mock import patch
        from lion_studio.functional_changes import FunctionalChanges
        run,_=self.ready();original=FunctionalChanges.dispatch
        def lose(owner, operation, args):
            result=original(owner,operation,args)
            if operation=='changes.execute':raise OSError('lost local acknowledgement')
            return result
        with patch.object(FunctionalChanges,'dispatch',lose):
            self.start(run);observed=self.terminal(run['id'])
        self.assertEqual(observed['state'],'OUTCOME_UNKNOWN')
        self.assertEqual(observed['change_bundle']['status'],'APPLIED')
        self.assertEqual((self.root/'core.py').read_text().count('# Coś tam'),1)
        result=self.service.reconcile_worker({'id':run['id'],'expected_revision':observed['revision']})['run']
        self.assertEqual(result['state'],'CHANGES_APPLIED')
        self.assertEqual(result['progress']['driver']['state'],'COMPLETE')
        self.assertEqual(len(self.local_calls),1)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),2)
        self.assertEqual((self.root/'core.py').read_text().count('# Coś tam'),1)
