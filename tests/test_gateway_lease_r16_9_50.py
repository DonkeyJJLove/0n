"""Readback recovery never claims another owner or retries a chat operation."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, closing
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
from types import SimpleNamespace
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('gateway_lease_r50',ROOT/'tools/runtime_gateway.py')
gateway=importlib.util.module_from_spec(spec);spec.loader.exec_module(gateway)


@contextmanager
def database(path):
    with closing(sqlite3.connect(path)) as db:
        with db:yield db


class Store:
    def __init__(self,path):
        self.path=path;self.runtime_owner='controlled-owner';self.lock=threading.RLock()
        self._lease_lost='OperationalError:database is locked';self._lease_thread=None
        self._lease_stop=threading.Event();self.renewals=[];self.operations=[]
        with database(path) as db:db.execute('create table lease(owner text)');db.execute('insert into lease values(?)',(self.runtime_owner,))
    def _lease_write(self,*,claim):
        self.renewals.append(claim)
        if claim:raise AssertionError('a readback must never claim a lease')
        with database(self.path) as db:
            cur=db.execute('update lease set owner=owner where owner=?',(self.runtime_owner,))
            if cur.rowcount!=1:raise RuntimeError('canonical thread store runtime lease lost')
    def _lease_loop(self):pass
    def __call__(self,operation,arguments):
        if self._lease_lost:raise RuntimeError('canonical thread store runtime lease unavailable: '+self._lease_lost)
        self.operations.append((operation,arguments));return {'operation':operation}


class LeaseRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.store=Store(Path(temp.name)/'threads.db');self.provider=gateway._LeaseAwareThreadProvider(self.store)
    def test_same_owner_transient_lock_recovers_once_without_replaying_parallel_operations(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            values=list(pool.map(lambda i:self.provider('transcript',{'id':i}),range(4)))
        self.assertEqual(len(values),4);self.assertEqual(self.store.renewals,[False])
        self.assertEqual(len(self.store.operations),4);self.assertEqual(self.provider.recoveries,1)
        self.assertIsNone(self.store._lease_lost)
    def test_changed_or_missing_owner_cannot_be_reclaimed(self):
        for owner in ('another-owner',None):
            with self.subTest(owner=owner),database(self.store.path) as db:
                db.execute('delete from lease')
                if owner:db.execute('insert into lease values(?)',(owner,))
            with self.assertRaisesRegex(RuntimeError,'RENEWAL_FAILED'):self.provider('chat',{})
            self.assertTrue(self.store._lease_lost);self.assertEqual(self.store.operations,[])
            with database(self.store.path) as db:
                self.assertEqual(db.execute('select owner from lease').fetchall(),[(owner,)] if owner else [])
    def test_non_transient_failure_and_closing_are_not_recovered(self):
        for lost,closing in [('OperationalError:disk I/O error',False),('OperationalError:database is locked',True)]:
            self.store._lease_lost=lost
            if closing:self.store._lease_stop.set()
            with self.assertRaisesRegex(RuntimeError,'UNAVAILABLE'):self.provider('chat',{})
        self.assertEqual(self.store.renewals,[]);self.assertEqual(self.store.operations,[])
    def test_operation_failure_after_lease_check_is_never_retried(self):
        self.store._lease_lost=None
        def operation(op,args):
            self.store.operations.append((op,args));raise OSError('possibly accepted')
        self.provider.store=SimpleNamespace(_lease_lost=None)
        # A callable wrapper supplies the actual once-only operation boundary.
        class Accepted:
            _lease_lost=None
            def __call__(self,op,args):return operation(op,args)
        self.provider.store=Accepted()
        with self.assertRaisesRegex(OSError,'possibly accepted'):self.provider('chat',{})
        self.assertEqual(self.store.operations,[('chat',{})])
    def test_health_observation_is_read_only_and_does_not_recover_or_send(self):
        observed=self.provider.observation()
        self.assertEqual(observed['status'],'READBACK_REQUIRED')
        self.assertTrue(observed['recoverable_same_owner_lock'])
        self.assertEqual(self.store.renewals,[]);self.assertEqual(self.store.operations,[])


class GatewayHTTPFailureTests(unittest.TestCase):
    def test_store_error_returns_safe_503_instead_of_disconnected_socket(self):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def out(self,value,code=200):
                data=json.dumps(value).encode();self.send_response(code);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
            def do_GET(self):raise RuntimeError('canonical thread store runtime lease unavailable: SECRET_CONTROLLED')
            do_POST=do_GET
        module=SimpleNamespace(submit_chat=lambda *a:None,make_handler=lambda g:Handler)
        gateway.install(module)
        server=ThreadingHTTPServer(('127.0.0.1',0),module.make_handler(SimpleNamespace()))
        self.addCleanup(server.server_close);self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        for method,path in [('GET','/api/conversations/cv/messages'),('POST','/api/conversations/cv/chat')]:
            with self.subTest(method=method):
                connection=http.client.HTTPConnection(*server.server_address,timeout=3)
                try:
                    connection.request(method,path);response=connection.getresponse();raw=response.read()
                finally:connection.close()
                self.assertEqual(response.status,503);value=json.loads(raw)
                self.assertEqual(value['error'],'STUDIO_CANONICAL_THREAD_STORE_UNAVAILABLE')
                self.assertEqual(value['retry_policy'],'READ_EXACT_REQUEST;NO_AUTOMATIC_RESEND')
                self.assertNotIn(b'SECRET_CONTROLLED',raw)


if __name__=='__main__':unittest.main()
