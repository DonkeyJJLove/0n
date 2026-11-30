"""Actual transformed Node HTTP -> actual Python adapter, including old failure.

The loopback service is an isolated test child. No SaaS, session, or MC write.
"""
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import queue
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.request import urlopen, Request

from lion_studio.runtime_bridge import RuntimeBridge, _BrowserTurnPreparationRefusal, TURN_LOOKUP_REVISION
from lion_studio import canonical_runtime

ROOT=Path(__file__).resolve().parents[1]


class ComposedHttpContractTests(unittest.TestCase):
    def setUp(self):
        legacy=ROOT/'tests/fixtures/scoped_http_r16_6_3.cjs'
        self.assertEqual(hashlib.sha256(legacy.read_bytes()).hexdigest(),'d0303d8336e33bfb24c4a97406b50caa307f6a85ece9e40169259cf0acb9f03b')
        temp=tempfile.TemporaryDirectory(prefix='lion-http-contract-');self.addCleanup(temp.cleanup)
        self.base=Path(temp.name);self.generated=self.base/'browser';self.workspace=self.base/'workspace';self.workspace.mkdir()
        path=ROOT/'tools/browser_bridge/build_scoped_browser_r16_5_1.py'
        # Compile current source, without depending on a previous pyc timestamp.
        ns={'__file__':str(path),'__name__':'http_contract_builder'};exec(compile(path.read_bytes(),str(path),'exec'),ns)
        files={'src/'+name:(ROOT/'tests/fixtures/browser_upstream_pr432'/name).read_bytes()
               for name in ['main.cjs','canonical-conversation-consumer.cjs','browser.cjs']}
        for name,raw in ns['patch_sources'](files).items():
            dest=self.generated/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
        token=self.base/'inert-token';token.write_text('i'*64)
        self.config={'schema':'lion.studio-browser-bridge/v1','token_file':str(token),'profile_sha256':'a'*64}

    def node(self,mode):
        env={**os.environ,'LION_FIXTURE_LEGACY_HTTP':str(ROOT/'tests/fixtures/scoped_http_r16_6_3.cjs')}
        process=subprocess.Popen(['node',str(ROOT/'tests/fixtures/http_contract_r16_6_4.cjs'),str(self.generated),mode],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
        def stop():
            if process.poll() is None:
                process.stdin.close()
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
            for handle in [process.stdout,process.stderr]:handle.close()
        self.addCleanup(stop)
        result=queue.Queue()
        threading.Thread(target=lambda:result.put(process.stdout.readline()),daemon=True).start()
        line=result.get(timeout=8)
        self.assertTrue(line,process.stderr.read() if process.poll() is not None else 'No startup response')
        return json.loads(line)

    def adapter(self,info):
        origin='http://127.0.0.1:'+str(info['port'])
        (self.workspace/'browser_bridge.json').write_text(json.dumps({**self.config,'url':origin}))
        guard=patch('lion_studio.runtime_bridge.BROWSER_ORIGIN',origin);guard.start();self.addCleanup(guard.stop)
        return RuntimeBridge(self.workspace),origin

    def test_reproduces_r16_6_3_failure_through_its_actual_http_producer(self):
        bridge,_=self.adapter(self.node('legacy'))
        result=bridge.conversation_browser('browser-status',{})
        self.assertEqual(result['error'],'BROWSER_BRIDGE_TURN_RESOLUTION_REVISION_MISMATCH')
        self.assertEqual(result['status'],'UNAVAILABLE')
        with patch.object(canonical_runtime,'_listening',return_value=True):
            observed=canonical_runtime.observe_existing_stack(self.workspace,runtime=bridge)
        self.assertEqual(observed['status'],'BLOCKED')
        self.assertEqual(observed['cause_code'],result['error'])

    def test_current_producer_health_session_and_typed_refusal_agree_with_python(self):
        info=self.node('current');bridge,origin=self.adapter(info)
        with urlopen(origin+'/health',timeout=3) as response:health=json.load(response)
        self.assertEqual(info['revision'],TURN_LOOKUP_REVISION)
        self.assertEqual(health['turn_lookup_revision'],TURN_LOOKUP_REVISION)
        status=bridge.conversation_browser('browser-status',{})
        self.assertEqual(status['status'],'SCOPED_DISPATCH_READY',status)
        self.assertEqual(status['turn_lookup_revision'],TURN_LOOKUP_REVISION)
        session=bridge.browser_session('status',{})
        self.assertEqual(session['session_observed'],'COMPOSER_OBSERVED',session)
        self.assertFalse(session['panel_visible']);self.assertFalse(session['login_window_visible'])
        pins={'schema':'lion.canonical-saas-dispatch-once/v1','request_id':'saas-current','conversation_id':'conv-current',
              'request_message_id':'message-current','lane_id':'lane-current','binding_epoch':1,
              'context_digest':'1'*64,'shared_context_digest':'2'*64,'projection_digest':'3'*64}
        with self.assertRaises(_BrowserTurnPreparationRefusal) as caught:bridge._browser_request('/v1/canonical/dispatch',pins)
        proof=caught.exception.proof
        self.assertEqual(proof['turn_lookup_revision'],TURN_LOOKUP_REVISION)
        self.assertEqual(proof['external_send_count'],0);self.assertIs(proof['attempt_admitted'],False)

    def test_entrypoint_and_lookup_mismatch_fails_before_http_listener_is_created(self):
        result=self.node('mismatch')
        self.assertFalse(result['listening'])
        self.assertEqual(result['error'],'CONTROL_TURN_LOOKUP_REVISION_MISMATCH')


if __name__=='__main__':unittest.main()
