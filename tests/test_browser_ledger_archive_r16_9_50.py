"""Bounded hot admission index, immutable closed history and exact 409 diagnosis."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
TOOLS=ROOT/'tools/browser_bridge'


def module(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    loaded=importlib.util.module_from_spec(spec);spec.loader.exec_module(loaded);return loaded


class ClosedLedgerTests(unittest.TestCase):
    def test_actual_node_owner_preserves_history_rollback_replay_gates_and_live_waits(self):
        result=subprocess.run(['node','--test','--test-reporter=tap',str(TOOLS/'test_read_waiting_r16_9_1.cjs')],
            capture_output=True,text=True,encoding='utf-8',timeout=40)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('full hot ledger archives only exact reconciled receipts',result.stdout)
        self.assertIn('archive and hot-index removal roll back together',result.stdout)
        self.assertIn('# fail 0',result.stdout)

    def test_new_profile_changes_runtime_currentness_and_recognizes_only_exact_r49_predecessor(self):
        builder=module('ledger_r50_builder',TOOLS/'build_scoped_browser_r16_5_1.py')
        helper=module('ledger_r50_configuration',ROOT/'tools/configure_browser_bridge_r16_5_1.py')
        old_raw=(TOOLS/'scoped_profile_r16_5_1.pre-r16_9_50.json').read_bytes();old=json.loads(old_raw)
        current=json.loads((TOOLS/'scoped_profile_r16_5_1.json').read_bytes())
        self.assertEqual(old['profile_digest'],'4f52e20635343a0cfa79e968be2946cf1e153419c62c1372d8e2058a13f8e032')
        self.assertEqual(current['background_revision'],'HIDDEN_SAAS_COUPLED_LEDGER_ARCHIVE_V1')
        self.assertNotEqual(old['main_sha256'],current['main_sha256'])
        self.assertEqual(helper.KNOWN_PREVIOUS[old['main_sha256']],old['profile_digest'])
        with tempfile.TemporaryDirectory() as directory:
            workspace=Path(directory);target=workspace/'runtime/browser_bridge'/old['profile_digest'][:24]/'browser_broker'
            value={**old,'schema':builder.SCHEMA,'source_root':str(builder.no_links(builder.EXPECTED_SOURCE.absolute())),
                'copy_root':str(target),'automatic_queue_dispatch':False}
            pointer=workspace/'prepared.json';pointer.write_text(json.dumps(value))
            with patch.object(builder,'verify_copy') as check:
                self.assertEqual(builder.predecessor(pointer,{},workspace),value)
                check.assert_called_once_with(target,old['files'])
            value['files']['src/scoped-dispatch.cjs']='0'*64;pointer.write_text(json.dumps(value))
            with patch.object(builder,'verify_copy') as check,self.assertRaisesRegex(ValueError,'POINTER_CONFLICT'):
                builder.predecessor(pointer,{},workspace)
            check.assert_not_called()


import test_studio_r8_2_conversations as runtime_fixture
class LedgerRefusalTests(unittest.TestCase):
    for _name in ['setUp','stop','configure_browser','dispatch_request','preparation_refusal','browser_posts','chat_posts']:
        locals()[_name]=getattr(runtime_fixture.CanonicalRuntimeTests,_name)
    pins=staticmethod(runtime_fixture.CanonicalRuntimeTests.pins)
    del _name

    def test_real_http_ledger_capacity_refusal_is_known_no_attempt_and_keeps_the_exact_code(self):
        self.configure_browser();self.browser_preparation_refusal={
            'error':'EXACT_LEDGER_BUDGET_REQUIRES_OPERATOR','authority_effect':'NONE','automatic_queue_dispatch':False}
        result=self.bridge.conversation_browser('dispatch',self.dispatch_request())
        self.assertEqual(result['state'],'PRE_DISPATCH_BLOCKED')
        self.assertFalse(result['attempt_admitted']);self.assertEqual(result['external_send_count'],0)
        self.assertEqual(result['reason'],'EXACT_LEDGER_BUDGET_REQUIRES_OPERATOR')
        self.assertEqual(len(self.browser_posts()),1);self.assertEqual(self.chat_posts(),[])


if __name__=='__main__':unittest.main()
