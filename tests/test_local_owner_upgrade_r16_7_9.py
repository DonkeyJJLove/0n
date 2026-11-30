"""Pure plan, source transaction and identity tests; no process starts or stops."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import json

ENTRY=Path(__file__).parents[1]/'tools/r16_7_9_local_model/configure_local_worker.py'
spec=importlib.util.spec_from_file_location('local_owner_upgrade',ENTRY)
helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)

class LocalOwnerUpgradeTests(unittest.TestCase):
    def test_exact_native_source_produces_isolated_model_entry(self):
        old=helper.baseline();new=helper.patched_source(old);text=new.decode()
        self.assertEqual(helper.sha(old),helper.BEFORE_SHA)
        self.assertIn('[switch]$ModelOnly',text)
        self.assertIn('$ModelContextSize = 8192',text)
        self.assertIn('$ModelReasoningBudget = -1',text)
        model_entry=text.split('if ($ModelOnly) {',1)[1].split('if ($Once)',1)[0]
        for effect in ('Ensure-MatFleet','Ensure-Panel','Ensure-MissionControl','One-Pass'):
            self.assertNotIn(effect,model_entry)
        self.assertIn('Read-ModelProfile',model_entry)
        self.assertIn("'--reasoning-effort','medium'",text)
        self.assertIn("'-n','384'",text)
        self.assertIn('MODEL_PROFILE_RESTART_REQUIRED',text)
        self.assertIn("--reasoning-effort\\s+medium",text)
    def test_unknown_source_is_never_patched(self):
        with self.assertRaisesRegex(ValueError,'SOURCE_CHANGED'):helper.patched_source(helper.baseline()+b'# user change')
    def state(self):
        return {'owner_sid':helper.OWNER_SID,'supervisors':[],'model':{'owner_sid':helper.OWNER_SID,'exe':str(helper.MODEL_EXE),'pid':9632,'start_ticks':'639278328573342675'}}
    @patch.object(helper, "OWNER_SID", "fixture-owner")
    def test_owner_identity_and_exact_arguments_are_required(self):
        value=self.state();helper.validate_state(value,helper.expected_argv(0));helper.validate_state(value,helper.expected_argv(-1))
        for mutate in (lambda s:s.update(owner_sid='S-1-5-18'),lambda s:s.update(supervisors=[99]),lambda s:s['model'].update(owner_sid='S-1-5-18'),lambda s:s['model'].update(exe='foreign.exe')):
            value=self.state();mutate(value)
            with self.assertRaises(ValueError):helper.validate_state(value,helper.expected_argv(0))
        with self.assertRaisesRegex(ValueError,'COMMAND_LINE'):helper.validate_state(self.state(),helper.expected_argv(0)+['--foreign-flag'])
    def test_source_write_readback_and_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);target=root/'supervisor';target.write_bytes(b'before')
            result=helper.source_transaction(target,b'before',b'after',root/'backup',lambda:{'status':'CONTROLLED_SUCCESS'})
            self.assertEqual(result['status'],'CONTROLLED_SUCCESS');self.assertEqual(target.read_bytes(),b'after')
            self.assertEqual((root/'backup/supervisor.before').read_bytes(),b'before')
            self.assertFalse(target.with_name('supervisor.r16_7_9.lock').exists())
    def test_action_failure_restores_source_without_retrying_runtime(self):
        calls=[]
        def fail():calls.append('runtime');raise RuntimeError('CONTROLLED_START_FAILURE')
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);target=root/'supervisor';target.write_bytes(b'before')
            with self.assertRaisesRegex(RuntimeError,'START_FAILURE'):helper.source_transaction(target,b'before',b'after',root/'backup',fail)
            self.assertEqual(calls,['runtime']);self.assertEqual(target.read_bytes(),b'before')
    def test_idempotent_backup_journal_identifies_actual_postimage(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);target=root/'supervisor';target.write_bytes(b'after')
            helper.source_transaction(target,b'before',b'after',root/'backup',lambda:{'status':'READBACK'})
            journal=json.loads((root/'backup/restore.json').read_text())
            self.assertEqual(journal['before_sha256'],helper.sha(b'after'))
            self.assertEqual((root/'backup/supervisor.before').read_bytes(),b'after')
    def test_backup_link_is_refused_before_target_change(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);target=root/'supervisor';target.write_bytes(b'before');other=root/'other';other.mkdir()
            link=root/'linked'
            try:link.symlink_to(other,target_is_directory=True)
            except OSError:self.skipTest('symlink creation unavailable in this test session')
            with self.assertRaisesRegex(ValueError,'LINK_REFUSED'):helper.source_transaction(target,b'before',b'after',link/'backup',lambda:{})
            self.assertEqual(target.read_bytes(),b'before')
    def test_concurrent_source_change_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);target=root/'supervisor';target.write_bytes(b'before')
            def fail():target.write_bytes(b'concurrent user content');raise RuntimeError('startup failed')
            with self.assertRaisesRegex(RuntimeError,'CONCURRENT_SOURCE_CHANGE'):helper.source_transaction(target,b'before',b'after',root/'backup',fail)
            self.assertEqual(target.read_bytes(),b'concurrent user content')

if __name__=='__main__':unittest.main()
