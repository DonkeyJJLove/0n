"""Exact profile migration guards, with no production process mutation."""
from pathlib import Path
import importlib.util,unittest
from unittest.mock import patch,MagicMock

spec=importlib.util.spec_from_file_location('r68_context_upgrade',Path(__file__).resolve().parents[1]/'tools/local_model/upgrade_context.py')
upgrade=importlib.util.module_from_spec(spec);spec.loader.exec_module(upgrade)

class ModelUpgradeTests(unittest.TestCase):
 def test_supervisor_transform_has_exact_preimage_and_dynamic_device(self):
  before,after=upgrade.source_pair()
  self.assertEqual(upgrade.legacy.sha(before),upgrade.BEFORE_SHA)
  self.assertIn(b'$ModelContextSize = 16384',after)
  self.assertIn(b"'--device',(Select-LionModelDevice)",after)
  self.assertIn(b'NVIDIA GeForce RTX 5090',after)
  self.assertNotIn(b"'--device','Vulkan0'",after)
 @patch.object(upgrade.legacy, "OWNER_SID", "fixture-owner")
 def observe(self,*,owner=None,foreign=False,connections=False,unobservable=False):
  ids=list(range(100,109));rows=[{'pid':i,'executable':str(upgrade.legacy.MODEL_EXE),
   'command_line':'bound'}for i in ids]
  if foreign:rows[0]['executable']='unrelated.exe'
  probe=MagicMock();probe.__enter__.return_value.connect_ex.return_value=0
  with patch.object(upgrade,'processes',return_value=rows),patch.object(upgrade,'listener_pids',return_value=[]if unobservable else ids),\
    patch('socket.socket',return_value=probe),patch.object(upgrade,'process_identity',return_value={
     'owner_sid':owner or upgrade.legacy.OWNER_SID,'start_ticks':'123'}),\
    patch.object(upgrade.legacy,'windows_argv',return_value=upgrade.legacy.expected_argv(0)),\
    patch.object(upgrade,'slots_idle'),patch.object(upgrade,'endpoint_profile',return_value={'context_tokens':4096}),\
    patch.object(upgrade,'active_connections',return_value=[['active']]if connections else[])as connection_check:
   value=upgrade.observe('Vulkan1');connection_check.assert_called_once_with(8772,ids);return value
 def test_all_nine_listener_identities_are_retained_before_reconciliation(self):
  result=self.observe();self.assertEqual(len(result['models']),9)
  self.assertEqual([r['pid']for r in result['models']],list(range(100,109)))
 def test_foreign_executable_is_never_eligible(self):
  with self.assertRaisesRegex(ValueError,'FOREIGN_PROCESS'):self.observe(foreign=True)
 def test_foreign_owner_is_never_eligible(self):
  with self.assertRaisesRegex(ValueError,'FOREIGN_PROCESS'):self.observe(owner='SYSTEM')
 def test_existing_model_connections_prevent_migration(self):
  with self.assertRaisesRegex(ValueError,'OPEN_CONNECTIONS'):self.observe(connections=True)
 def test_reachable_unidentified_endpoint_is_not_a_missing_server(self):
  with self.assertRaisesRegex(ValueError,'OBSERVATION_INCOMPLETE'):self.observe(unobservable=True)

if __name__=='__main__':unittest.main()
