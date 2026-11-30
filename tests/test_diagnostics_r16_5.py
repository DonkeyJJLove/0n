from pathlib import Path
import importlib.util
import json
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from lion_studio.diagnostics import FlightRecorder, TRACE, background, span, recorder
from lion_studio.server import StudioHTTPServer
from lion_studio import canonical_runtime

class RecorderTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name);self.log=FlightRecorder(self.root)
    def test_persists_without_payloads_headers_or_exception_messages(self):
        self.log.record('http','REQUEST',route='/api/state',authorization='Bearer PRIVATE',prompt='SECRET_PROMPT',source='SECRET_CODE',headers={'Cookie':'SECRET_COOKIE'})
        try: raise ValueError('PRIVATE_CREDENTIAL\nCookie: TOP_SECRET')
        except ValueError as error:self.log.exception('http',error)
        data=json.dumps(FlightRecorder(self.root).events())
        for value in ['PRIVATE','SECRET_PROMPT','SECRET_CODE','SECRET_COOKIE','TOP_SECRET']:
            self.assertNotIn(value,data)
        self.assertIn('test_diagnostics_r16_5.py',data)
        self.assertIn('VALUEERROR',data)
    def test_trace_is_preserved_in_background_and_isolated_between_requests(self):
        trace='a'*32;key=TRACE.set(trace)
        try:
            thread=threading.Thread(target=background(lambda:self.log.record('runtime','BACKGROUND')))
            thread.start();thread.join(3)
        finally:TRACE.reset(key)
        self.assertEqual(self.log.events()['items'][0]['trace_id'],trace)
        self.assertIsNone(TRACE.get())
    def test_pause_resumes_without_removing_old_events(self):
        self.log.record('http','BEFORE');self.log.configure(False);self.log.record('http','IGNORED')
        self.log.configure(True);self.log.record('http','AFTER')
        values={i['event'] for i in self.log.events()['items']}
        self.assertNotIn('IGNORED',values);self.assertTrue({'BEFORE','AFTER'}<=values)
    def test_browser_ring_import_is_deduplicated_and_drops_extra_content(self):
        event={'event_id':'boot.1','event':'PANEL_SHOW_BLOCKED','panel_visible':True,'prompt':'SECRET'}
        self.log.ingest_browser([event]);self.log.ingest_browser([event])
        events=self.log.events()['items'];self.assertEqual(len(events),1)
        self.assertEqual(events[0]['component'],'browser');self.assertEqual(events[0]['level'],'WARN')
        self.assertNotIn('SECRET',json.dumps(events))
    def test_event_count_and_age_are_bounded(self):
        with self.log.connect() as db:
            db.executemany('INSERT INTO events(created,trace,component,level,event,document) VALUES (?,?,?,?,?,?)',
                [(1,'old','http','INFO','OLD','{}')]*10010)
        self.log.record('http','NEW');self.assertEqual(self.log.status()['events'],1)
    def test_storage_failure_is_visible_and_does_not_raise_from_logging(self):
        with patch.object(self.log,'connect',side_effect=sqlite3.OperationalError('PRIVATE_PATH')):
            self.log.record('http','REQUEST')
            self.assertEqual(self.log.status()['storage_error'],'DEBUG_STORAGE_UNAVAILABLE')
            self.assertEqual(self.log.events()['storage_error'],'DEBUG_STORAGE_UNAVAILABLE')
        self.assertEqual(self.log.dropped,1);self.assertEqual(self.log.last_error,'DEBUG_STORAGE_UNAVAILABLE')
    def test_log_filter_validation_and_trace_lookup(self):
        self.log.record('http','REQUEST',trace_id='abc')
        self.assertEqual(len(self.log.events(trace_id='abc')['items']),1)
        with self.assertRaises(ValueError):self.log.events(limit=10000)
        with self.assertRaises(ValueError):self.log.events(component='unsafe query')

class HTTPDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);base=Path(temp.name)
        source=base/'source';source.mkdir();(source/'run_studio.py').write_text('# fixture\n')
        self.server=StudioHTTPServer(('127.0.0.1',0),base/'workspace',source_root=source)
        self.addCleanup(self.server.server_close)
        t=threading.Thread(target=self.server.serve_forever,daemon=True);t.start()
        self.addCleanup(t.join,3);self.addCleanup(self.server.shutdown)
        self.url='http://127.0.0.1:%d'%self.server.server_port
    def request(self,path,body=None,token=True,trace=None):
        headers={'Content-Type':'application/json'}
        if token:headers['X-Lion-Token']=self.server.token
        if trace:headers['X-Lion-Trace']=trace
        return urlopen(Request(self.url+path,data=None if body is None else json.dumps(body).encode(),headers=headers),timeout=5)
    def test_global_http_failures_have_trace_and_safe_frames(self):
        with self.assertRaises(HTTPError) as response:
            self.request('/api/development/prepare',{'description':'SECRET_PROMPT','ref':{}},trace='b'*32)
        self.assertEqual(response.exception.headers['X-Lion-Trace'],'b'*32)
        events=self.server.diagnostics.events(trace_id='b'*32)['items']
        self.assertTrue(any(e['event']=='EXCEPTION' for e in events))
        self.assertNotIn('SECRET_PROMPT',json.dumps(events))
    def test_debug_requires_token_and_report_does_not_start_or_send(self):
        with self.assertRaises(HTTPError) as response:self.request('/api/debug/status',token=False)
        self.assertEqual(response.exception.code,403)
        with patch.object(self.server,'canonical_status',return_value={'status':'BLOCKED','components':{}}), \
             patch.object(self.server,'start_canonical_connection',side_effect=AssertionError('unexpected start')):
            with self.request('/api/debug/report') as response:doc=json.load(response)
        self.assertEqual(doc['live_saas_roundtrip'],'NOT_VERIFIED');self.assertFalse(doc['external_send_performed'])
    def test_debug_control_and_client_event_are_bounded(self):
        with self.request('/api/debug/client',{'events':[{'event':'UI_ERROR','message':'SECRET','error_code':'UI_FAILED'}]}) as response:self.assertEqual(response.status,200)
        self.assertNotIn('SECRET',json.dumps(self.server.diagnostics.events()))
        with self.request('/api/debug/control',{'enabled':False}) as response:self.assertFalse(json.load(response)['enabled'])

class LoginGuardTests(HTTPDiagnosticsTests):
    def gate(self,browser,session):
        self.server._canonical_start_thread=None
        with patch.object(self.server,'canonical_status',return_value={'browser':browser,'session':session}), \
             patch('lion_studio.canonical_runtime._template',return_value={'services':[{'id':'browser_bridge','health_equals':{'source_sha256':'a'*64}}]}), \
             patch.object(type(self.server),'control',new_callable=unittest.mock.PropertyMock) as control:
            control.return_value.dispatch.return_value={'result':{'status':'OPEN_REQUESTED'}}
            self.server._open_canonical_login()
            return control.return_value.dispatch.call_count
    def test_old_scoped_ready_never_opens_old_full_panel(self):
        count=self.gate({'status':'SCOPED_DISPATCH_READY','background_revision':'HIDDEN_REAL_ELECTRON_RENDERER_V1','source_sha256':'old'},{'session_observed':'COMPOSER_OBSERVED'})
        self.assertEqual(count,0);self.assertEqual(self.server._canonical_login_state['reason'],'CANONICAL_LOGIN_PROFILE_MISMATCH')
    def test_existing_session_never_navigates_to_login(self):
        count=self.gate({'status':'SCOPED_DISPATCH_READY','background_revision':canonical_runtime.BACKGROUND_REVISION,'source_sha256':'a'*64},{'session_observed':'COMPOSER_OBSERVED'})
        self.assertEqual(count,0);self.assertEqual(self.server._canonical_login_state['status'],'SESSION_ALREADY_OBSERVED')
    def test_current_renderer_without_session_opens_only_explicit_login(self):
        count=self.gate({'status':'SCOPED_DISPATCH_READY','background_revision':canonical_runtime.BACKGROUND_REVISION,'source_sha256':'a'*64},{'session_observed':'AUTH_OR_UI_REQUIRED'})
        self.assertEqual(count,1)
