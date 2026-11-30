"""Exact retired-run recovery, never new-source admission or real transport."""
from contextlib import contextmanager,closing
from copy import deepcopy
from datetime import datetime,timezone,timedelta
from pathlib import Path
from types import SimpleNamespace
from threading import RLock
import json,sqlite3,tempfile,unittest
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from lion_studio.canonical_saas import CanonicalSaaSBroker,ADAPTER
from lion_studio.development_recovery import recovery_status,close_waiting
from lion_studio.runtime_bridge import RuntimeBridge,RuntimeBridgeError
from lion_studio.store import ConflictError,digest


def pins():
    return dict(request_id='saas-old',conversation_id='conv-old',request_message_id='msg-old',binding_epoch=1,
        lane_id='lane-old',context_digest='a'*64,shared_context_digest='b'*64,projection_digest='c'*64)


def receipt(state='ABANDONED_NO_RESPONSE'):
    return dict(schema='lion.canonical-saas-close-wait-result/v1',**pins(),dispatch_digest='d'*64,
        state=state,closed=state!='WAITING_CANONICAL_TERMINAL_READBACK',external_send_count=0,
        prior_external_send_count=1,automatic_queue_dispatch=False,authority_effect='NONE',
        terminal_closure={'broker_status':'CANCELLED','response_observed':False})


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root=Path('/isolated-source')
        self.original={'id':'old','description':'Old task','state':'TIMED_OUT','reason':'FLEET_STAGE_TIME_BUDGET_EXHAUSTED',
            'source_root_binding':digest(str(self.root)),'fleet_active_transport':{'request_id':'exchange-old'},
            'source_baseline':{'core.py':'original\n'}}
        self.draft={'id':'new','description':'Dodaj na końcu podsumowanie działania aplikacji.',
            'state':'PREPARED','source_root_binding':digest(str(self.root)),'source_pins':[{'path':'core.py'}]}
        self.records={'old':{'id':'old','revision':7,'payload':deepcopy(self.original)},
            'new':{'id':'new','revision':1,'payload':deepcopy(self.draft)}}
        self.ex={'id':'exchange-old','canonical_request_id':'saas-old','send_count':1,
            'canonical_leg':{'dispatch_pins':pins(),'transport':{'dispatch_digest':'d'*64,'external_send_count':1}}}
        self.blockers=[{**pins(),'state':'SEND_COMMITTED','dispatch_digest':'d'*64,'recovery_eligible':True}]
        self.calls=[];self.result=receipt()
        def invoke(op,args):
            self.assertEqual((op,args),('runtime.conversations.browser-status',{}))
            return {'status':'SCOPED_DISPATCH_READY','blockers':deepcopy(self.blockers),'blocker_count':len(self.blockers)}
        def close(rid,canonical):
            self.assertEqual((rid,canonical),('exchange-old','saas-old'));self.calls.append((rid,canonical))
            if self.result['closed']:self.blockers=[]
            return deepcopy(self.result)
        def save(row,run):
            value={**row,'revision':row['revision']+1,'payload':deepcopy(run)};self.records[row['id']]=value;return value
        def put(document,revision):
            record=self.records[document['id']]
            if record['revision']!=revision:raise ConflictError('REGISTRY_STALE_REVISION')
            return {'artifact':save(record,document['payload'])}
        def query(**kwargs):
            ids=list(self.records);offset=kwargs.get('offset',0);limit=kwargs.get('limit',100)
            return {'items':[{'id':key} for key in ids[offset:offset+limit]],'has_more':offset+limit<len(ids)}
        self.owner=SimpleNamespace(root=self.root,lock=RLock(),invoke=invoke,
            registry=SimpleNamespace(query=query,get=lambda key:{'artifact':deepcopy(self.records[key])},put=put),
            _load=lambda key:deepcopy(self.records[key]),_save=save,_result=lambda r:{'run':{**deepcopy(r['payload']),'id':r['id'],'revision':r['revision']}},
            devices=SimpleNamespace(broker=SimpleNamespace(get=lambda key:deepcopy(self.ex),_raw=lambda key:deepcopy(self.ex),close_waiting=close)),
            observations=SimpleNamespace(event=lambda *args,**kw:None))

    def body(self):return {'id':'old','expected_revision':7,'expected_canonical_request_id':'saas-old'}

    def test_old_blocker_is_identified_without_replacing_new_draft(self):
        before=deepcopy(self.records);result=recovery_status(self.owner)
        self.assertEqual(result['items'][0]['run_id'],'old');self.assertTrue(result['items'][0]['can_close_waiting'])
        self.assertEqual(self.records,before);self.assertEqual(self.calls,[])

    def test_explicit_close_preserves_timeout_history_and_new_draft(self):
        draft=deepcopy(self.records['new']);result=close_waiting(self.owner,self.body())
        self.assertTrue(result['closed']);self.assertEqual(self.records['new'],draft)
        old=self.records['old']['payload']
        for key in ('state','reason','description','source_baseline'):self.assertEqual(old[key],self.original[key])
        self.assertEqual(old['waiting_closure']['state'],'ABANDONED_NO_RESPONSE')
        self.assertEqual(result['external_send_count'],0);self.assertEqual(len(self.calls),1)
        self.assertEqual(result['recovery']['items'],[])

    def test_pending_canonical_readback_retains_both_histories_and_gate(self):
        self.result=receipt('WAITING_CANONICAL_TERMINAL_READBACK')
        result=close_waiting(self.owner,self.body())
        self.assertFalse(result['closed']);self.assertEqual(len(self.blockers),1)
        self.assertEqual(self.records['new']['payload'],self.draft)
        self.assertEqual(self.records['old']['payload']['state'],'TIMED_OUT')

    def test_status_failure_after_durable_closure_does_not_lose_ack(self):
        self.owner.invoke=lambda *args:(_ for _ in ()).throw(RuntimeError('unavailable'))
        result=close_waiting(self.owner,self.body())
        self.assertTrue(result['closed']);self.assertEqual(result['recovery']['status'],'UNAVAILABLE')
        self.assertEqual(self.records['old']['payload']['waiting_closure']['state'],'ABANDONED_NO_RESPONSE')
        self.assertEqual(self.records['new']['payload'],self.draft);self.assertEqual(len(self.calls),1)

    def test_partial_pins_digest_or_send_count_never_offer_close(self):
        original=deepcopy(self.ex)
        for change in [lambda ex:ex['canonical_leg'].update(dispatch_pins={'request_id':'saas-old'}),
                lambda ex:ex['canonical_leg']['transport'].update(dispatch_digest='e'*64),
                lambda ex:ex['canonical_leg']['transport'].update(external_send_count='UNKNOWN'),
                lambda ex:ex.update(send_count=True),
                lambda ex:ex['canonical_leg']['dispatch_pins'].update(binding_epoch=True)]:
            self.ex=deepcopy(original);change(self.ex)
            result=recovery_status(self.owner)
            self.assertEqual(len(result['items']),1);self.assertFalse(result['items'][0]['can_close_waiting'])
        self.assertFalse(self.calls)

    def test_older_blocker_is_found_after_first_hundred_records_without_network_refresh(self):
        older=deepcopy(self.records)
        self.records={f'other-{i}':{'id':f'other-{i}','revision':1,'payload':deepcopy(self.draft)} for i in range(115)}
        self.records.update(older)
        self.owner.devices.broker.get=lambda key:(_ for _ in ()).throw(AssertionError('historical scan must not refresh transport'))
        self.owner._load=lambda key:(_ for _ in ()).throw(AssertionError('historical scan must not use source-asserting load'))
        result=recovery_status(self.owner)
        self.assertEqual(result['items'][0]['run_id'],'old');self.assertGreater(result['records_scanned'],100)
        self.assertEqual(result['unmatched_blocker_count'],0);self.assertFalse(result['scan_truncated']);self.assertFalse(self.calls)

    def test_foreign_root_is_skipped_without_hiding_the_owned_old_run(self):
        foreign=deepcopy(self.records['old']);foreign['id']='foreign';foreign['payload']['id']='foreign'
        foreign['payload']['source_root_binding']='foreign-root'
        self.records={'foreign':foreign,**self.records}
        result=recovery_status(self.owner)
        self.assertEqual([item['run_id'] for item in result['items']],['old']);self.assertFalse(self.calls)

    def test_scan_limit_is_reported_and_does_not_claim_unmatched_blocker_was_checked(self):
        self.records={f'other-{i}':{'id':f'other-{i}','revision':1,'payload':deepcopy(self.draft)} for i in range(10001)}
        result=recovery_status(self.owner)
        self.assertEqual(result['items'],[]);self.assertEqual(result['records_scanned'],10000)
        self.assertTrue(result['scan_truncated']);self.assertEqual(result['unmatched_blocker_count'],1)

    def test_event_and_projection_failure_after_commit_preserve_durable_ack_and_real_revision(self):
        self.owner.observations.event=lambda *args,**kwargs:(_ for _ in ()).throw(sqlite3.OperationalError('fixture event failed'))
        self.owner._result=lambda record:(_ for _ in ()).throw(RuntimeError('fixture projection failed'))
        self.owner._save=lambda *args:(_ for _ in ()).throw(AssertionError('recovery must not mutate timing snapshot'))
        result=close_waiting(self.owner,self.body())
        self.assertTrue(result['closed']);self.assertEqual(result['annotation']['status'],'SAVED')
        self.assertEqual(result['run']['revision'],8);self.assertEqual(self.records['old']['revision'],8)
        self.assertEqual(result['run']['waiting_closure']['state'],'ABANDONED_NO_RESPONSE')
        self.assertEqual(set(result['diagnostics']),{'DEVELOPMENT_RECOVERY_EVENT_UNAVAILABLE','DEVELOPMENT_RECOVERY_PROJECTION_UNAVAILABLE'})
        self.assertEqual(len(self.calls),1);self.assertEqual(self.records['new']['payload'],self.draft)

    def test_registry_postcommit_read_failure_recovers_exact_annotation_without_fake_revision(self):
        put=self.owner.registry.put
        def interrupted(*args):
            put(*args)
            raise sqlite3.OperationalError('fixture committed but ack failed')
        self.owner.registry.put=interrupted
        result=close_waiting(self.owner,self.body())
        self.assertTrue(result['closed']);self.assertEqual(result['annotation']['status'],'CONFIRMED_BY_READBACK')
        self.assertEqual(result['run']['revision'],8);self.assertEqual(self.records['old']['revision'],8)
        self.assertEqual(len(self.calls),1)

    def test_annotation_cas_failure_reports_remote_ack_without_claiming_unsaved_revision(self):
        self.owner.registry.put=lambda *args:(_ for _ in ()).throw(ConflictError('fixture stale annotation'))
        result=close_waiting(self.owner,self.body())
        self.assertTrue(result['closed']);self.assertEqual(result['retirement']['state'],'ABANDONED_NO_RESPONSE')
        self.assertEqual(result['annotation']['status'],'PENDING');self.assertEqual(result['run']['revision'],7)
        self.assertNotIn('waiting_closure',self.records['old']['payload']);self.assertEqual(len(self.calls),1)

    def test_active_wrong_source_and_stale_revision_refuse_before_owner_effect(self):
        for change in ['active','source','revision']:
            self.records['old']['payload']=deepcopy(self.original)
            body=self.body()
            if change=='active':self.records['old']['payload']['state']='SUBMITTED'
            elif change=='source':self.records['old']['payload']['source_root_binding']='other'
            else:body['expected_revision']=6
            with self.assertRaises(ConflictError):close_waiting(self.owner,body)
        self.assertEqual(self.calls,[])


class CloseBridgeTests(unittest.TestCase):
    def body(self):
        return dict(schema='lion.canonical-saas-close-wait/v1',**pins(),dispatch_digest='d'*64,
            expires_at=(datetime.now(timezone.utc)+timedelta(seconds=60)).isoformat(timespec='milliseconds').replace('+00:00','Z'))

    def test_close_route_returns_only_exact_no_send_owner_observation(self):
        owner=object.__new__(RuntimeBridge);calls=[]
        owner._browser_request=lambda path,body:(calls.append((path,deepcopy(body))) or (receipt(),{}))
        result=owner.conversation_browser('close-waiting',self.body())
        self.assertTrue(result['closed']);self.assertEqual(calls[0][0],'/v1/canonical/close-wait')
        self.assertEqual(len(calls),1);self.assertEqual(result['external_send_count'],0)

    def test_registered_broker_operation_reaches_exact_owner_without_send(self):
        from lion_studio.routing_broker import RoutingBroker
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        broker=RoutingBroker(Path(temp.name));calls=[]
        broker._runtime_owner=SimpleNamespace(conversation_browser=lambda op,body:(calls.append((op,deepcopy(body))) or receipt()))
        body=self.body()
        result=broker.dispatch({'operation':'runtime.conversations.close-waiting','arguments':body})
        self.assertEqual(result['status'],'COMPLETED',result)
        self.assertEqual(calls,[('close-waiting',body)])
        self.assertEqual(result['result']['external_send_count'],0)

    def test_foreign_reply_fake_completion_and_new_send_are_rejected(self):
        for key,value in [('request_id','saas-other'),('state','COMPLETED'),('external_send_count',1),('closed',1),('prior_external_send_count',0)]:
            response=receipt();response[key]=value;owner=object.__new__(RuntimeBridge)
            owner._browser_request=lambda path,body:(response,{})
            with self.assertRaises(RuntimeBridgeError,msg=key):owner.conversation_browser('close-waiting',self.body())

    def test_expired_or_extra_body_is_rejected_before_transport(self):
        owner=object.__new__(RuntimeBridge);owner._browser_request=lambda *a:(_ for _ in ()).throw(AssertionError('no transport'))
        for body in [{**self.body(),'unexpected':'all'},{**self.body(),'expires_at':'2020-01-01T00:00:00.000Z'}]:
            with self.assertRaises(ValueError):owner.conversation_browser('close-waiting',body)

    def test_close_http_refusal_preserves_bounded_typed_diagnostic(self):
        owner=object.__new__(RuntimeBridge)
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);owner.workspace=Path(temp.name)
        owner._configuration_snapshot=lambda:None
        owner._browser_configuration=lambda:({},'private-test-token')
        for value,expected in [
            ({'error':'EXACT_CLOSE_WAIT_OWNER_READBACK_REQUIRED','authority_effect':'NONE','automatic_queue_dispatch':False},'EXACT_CLOSE_WAIT_OWNER_READBACK_REQUIRED'),
            ({'error':'unsafe text/private-test-token','authority_effect':'NONE','automatic_queue_dispatch':False},'BROWSER_BRIDGE_HTTP_409')]:
            error=HTTPError('http://127.0.0.1:8794/v1/canonical/close-wait',409,'conflict',{},BytesIO(json.dumps(value).encode()))
            opener=SimpleNamespace(open=lambda *a,**kw:(_ for _ in ()).throw(error))
            with patch('lion_studio.runtime_bridge.build_opener',return_value=opener):
                with self.assertRaisesRegex(RuntimeBridgeError,'^'+expected+'$'):
                    owner._browser_request('/v1/canonical/close-wait',self.body())


class CanonicalCloseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.path=Path(self.temp.name)/'ledger.db'
        self.doc=dict(id='exchange-old',route='SAAS',canonical_adapter=ADAPTER,canonical_request_id='saas-old',
            state='QUEUED',send_count=1,response=None,response_digest=None,
            canonical_leg={'dispatch_pins':pins(),'transport':{'dispatch_digest':'d'*64,'external_send_count':1}})
        with closing(sqlite3.connect(self.path)) as db:
            with db:
                db.execute('CREATE TABLE hm_exchanges(id TEXT PRIMARY KEY,body TEXT)');db.execute('INSERT INTO hm_exchanges VALUES(?,?)',('exchange-old',json.dumps(self.doc)))
        self.calls=[];self.result=receipt();self.owner=object.__new__(CanonicalSaaSBroker)
        @contextmanager
        def database():
            with closing(sqlite3.connect(self.path)) as db:
                with db:yield db
        self.owner.db=database;self.owner.get=lambda rid:deepcopy(self.doc)
        self.owner._save=lambda db,value:db.execute('UPDATE hm_exchanges SET body=? WHERE id=?',(json.dumps(value),value['id']))
        def call(op,body):self.calls.append((op,body));return deepcopy(self.result)
        self.owner._call=call

    def stored(self):
        with closing(sqlite3.connect(self.path)) as db:
            return json.loads(db.execute('SELECT body FROM hm_exchanges').fetchone()[0])

    def test_closure_preserves_send_evidence_and_never_creates_response(self):
        self.owner.close_waiting('exchange-old','saas-old');stored=self.stored()
        self.assertEqual(stored['state'],'CANCELLED');self.assertEqual(stored['send_count'],1)
        self.assertIsNone(stored['response']);self.assertIsNone(stored['response_digest'])
        self.assertEqual(stored['canonical_leg'],self.doc['canonical_leg'])
        self.assertEqual(self.calls[0][0],'runtime.conversations.close-waiting')

    def test_pending_projection_is_not_written_as_cancelled(self):
        self.result=receipt('WAITING_CANONICAL_TERMINAL_READBACK')
        result=self.owner.close_waiting('exchange-old','saas-old')
        self.assertFalse(result['closed']);self.assertEqual(self.stored(),self.doc)

    def test_wrong_request_cannot_close_another_turn(self):
        with self.assertRaisesRegex(ValueError,'REQUEST_MISMATCH'):self.owner.close_waiting('exchange-old','saas-new')
        self.assertFalse(self.calls);self.assertEqual(self.stored(),self.doc)


if __name__=='__main__':unittest.main()
