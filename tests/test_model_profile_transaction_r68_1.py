"""Recovery/concurrency/rollback tests; only private files and child processes."""
from pathlib import Path
from contextlib import redirect_stdout
from types import SimpleNamespace
import importlib.util,sys,json,os,tempfile,subprocess,time,unittest,io
from unittest.mock import patch,MagicMock
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools/local_model'))
import profile_transaction as transaction
spec=importlib.util.spec_from_file_location('r68_1_upgrade',ROOT/'tools/local_model/upgrade_context.py')
upgrade=importlib.util.module_from_spec(spec);spec.loader.exec_module(upgrade)

class ProfileLockTests(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name)
  self.lock=self.root/'profile.lock';self.backup=self.root/'backup';self.backup.mkdir()
 def atomic(self,path,raw):path.write_bytes(raw)
 def test_absent_legacy_pid_is_archived_and_marker_removed(self):
  self.lock.write_bytes(b'50428')
  with patch.object(transaction,'process_state',side_effect=lambda pid:{'running':pid==os.getpid()}):
   with transaction.profile_lock(self.lock,self.backup,self.atomic)as recovered:
    self.assertEqual(recovered['previous_marker']['pid'],50428)
    self.assertEqual((self.backup/'lock.before').read_bytes(),b'50428')
  self.assertFalse(self.lock.exists())
 def test_live_legacy_pid_is_preserved(self):
  raw=str(os.getpid()).encode();self.lock.write_bytes(raw)
  with self.assertRaisesRegex(ValueError,'STILL_RUNNING'):
   with transaction.profile_lock(self.lock,self.backup,self.atomic):self.fail('entered active transaction')
  self.assertEqual(self.lock.read_bytes(),raw)
 def test_unobservable_pid_is_not_treated_as_absent(self):
  self.lock.write_bytes(b'123')
  with patch.object(transaction,'process_state',side_effect=ValueError('UNOBSERVABLE')):
   with self.assertRaisesRegex(ValueError,'UNOBSERVABLE'):
    with transaction.profile_lock(self.lock,self.backup,self.atomic):self.fail()
  self.assertEqual(self.lock.read_bytes(),b'123')
 def test_exception_releases_os_lock(self):
  with self.assertRaisesRegex(RuntimeError,'fault'):
   with transaction.profile_lock(self.lock,self.backup,self.atomic):raise RuntimeError('fault')
  self.assertFalse(self.lock.exists())
  with transaction.profile_lock(self.lock,self.backup,self.atomic):pass
 def test_invalid_marker_is_preserved(self):
  self.lock.write_bytes(b'operator text')
  with self.assertRaisesRegex(ValueError,'INVALID_MARKER'):
   with transaction.profile_lock(self.lock,self.backup,self.atomic):self.fail()
  self.assertEqual(self.lock.read_bytes(),b'operator text')
 def test_second_process_cannot_enter_active_transaction(self):
  code="import sys;from pathlib import Path;sys.path.insert(0,sys.argv[1]);from profile_transaction import profile_lock\nwith profile_lock(Path(sys.argv[2]),Path(sys.argv[3]),lambda p,b:p.write_bytes(b)):pass"
  with transaction.profile_lock(self.lock,self.backup,self.atomic):
   child=subprocess.run([sys.executable,'-B','-c',code,str(ROOT/'tools/local_model'),str(self.lock),str(self.backup)],capture_output=True,text=True,timeout=10)
   self.assertNotEqual(child.returncode,0);self.assertIn('LOCK_HELD_OR_UNAVAILABLE',child.stderr)
 @unittest.skipUnless(os.name=='nt','Native Windows delete-on-close lifetime')
 def test_forced_child_termination_does_not_leave_marker(self):
  ready=self.root/'ready'
  code="import sys,time,os;from pathlib import Path;sys.path.insert(0,sys.argv[1]);from profile_transaction import profile_lock\nwith profile_lock(Path(sys.argv[2]),Path(sys.argv[3]),lambda p,b:p.write_bytes(b)):\n Path(sys.argv[4]).write_text(str(os.getpid()));time.sleep(30)"
  # Windows venv python.exe is a redirector. Stop the actual interpreter
  # holding the lock, not just that interpreter's launcher parent.
  child=subprocess.Popen([getattr(sys,'_base_executable',sys.executable),'-B','-c',code,str(ROOT/'tools/local_model'),str(self.lock),str(self.backup),str(ready)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  try:
   deadline=time.monotonic()+8
   while not ready.exists()and child.poll()is None and time.monotonic()<deadline:time.sleep(.05)
   self.assertTrue(ready.exists());self.assertEqual(int(ready.read_text()),child.pid)
   child.terminate();child.wait(timeout=5)
   self.assertFalse(self.lock.exists())
  finally:
   if child.poll()is None:child.kill();child.wait(timeout=5)
   child.communicate(timeout=3)

class ProfileTransactionTests(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name);self.source=self.root/'owner.ps1';self.source.write_bytes(b'before')
  self.legacy=SimpleNamespace(SUPERVISOR=self.source,reject_links=lambda p:None,atomic_write=lambda p,b:p.write_bytes(b),sha=lambda b:__import__('hashlib').sha256(b).hexdigest())
 def test_failure_restores_source_and_records_error_without_restarting(self):
  backup=self.root/'b';events=[]
  with self.assertRaisesRegex(TimeoutError,'specific socket'):
   transaction.source_transaction(self.legacy,b'before',b'after',backup,lambda:(_ for _ in()).throw(TimeoutError('specific socket')),events.append)
  self.assertEqual(self.source.read_bytes(),b'before');self.assertIn('specific socket',(backup/'failure.json').read_text())
  self.assertFalse(self.source.with_name(self.source.name+'.r16_7_9.lock').exists())
 def test_success_has_exact_preimage_and_result(self):
  backup=self.root/'b';out=transaction.source_transaction(self.legacy,b'before',b'after',backup,lambda:{'status':'READY'},lambda s:None)
  self.assertEqual(out['status'],'READY');self.assertEqual(self.source.read_bytes(),b'after')
  receipt=json.loads((backup/'restore.json').read_bytes())
  self.assertEqual(transaction.read_preimage(self.legacy,backup,receipt),b'before')
  self.assertFalse((backup/'supervisor.before').exists())
  self.assertEqual(json.loads((backup/'result.json').read_bytes()),out)
 def test_repeat_source_retains_one_blob_and_separate_operation_receipts(self):
  receipts=[]
  for run in ['one','two','three']:
   backup=self.root/run
   transaction.source_transaction(self.legacy,b'before',b'before',backup,lambda:{'status':'READY'},lambda s:None)
   receipts.append(json.loads((backup/'restore.json').read_bytes()))
  files=[path for path in (self.root/'objects').rglob('*') if path.is_file()]
  self.assertEqual(len(files),1)
  self.assertEqual(files[0].read_bytes(),b'before')
  self.assertEqual(len({receipt['object_sha256'] for receipt in receipts}),1)
  self.assertFalse(any(self.root.rglob('supervisor.before')))
 def test_recover_new_and_legacy_source_preserving_concurrent_edits(self):
  backup=self.root/'operation'
  transaction.source_transaction(self.legacy,b'before',b'after',backup,lambda:{},lambda s:None)
  self.assertEqual(transaction.restore_source(self.legacy,backup)['status'],'SOURCE_RESTORE_PLANNED')
  self.assertEqual(self.source.read_bytes(),b'after')
  self.source.write_bytes(b'local edits')
  with self.assertRaisesRegex(ValueError,'CONCURRENT'):
   transaction.restore_source(self.legacy,backup,True)
  self.assertEqual(self.source.read_bytes(),b'local edits')
  self.source.write_bytes(b'after')
  self.assertEqual(transaction.restore_source(self.legacy,backup,True)['runtime_state'],'UNCONFIRMED')
  self.assertEqual(self.source.read_bytes(),b'before')
  self.assertEqual(transaction.restore_source(self.legacy,backup,True)['status'],'SOURCE_ALREADY_RESTORED')
  legacy=self.root/'legacy'
  legacy.mkdir()
  (legacy/'supervisor.before').write_bytes(b'earlier')
  (legacy/'restore.json').write_text(json.dumps({'target':str(self.source),'before_sha256':self.legacy.sha(b'earlier'),'after_sha256':self.legacy.sha(b'before')}))
  self.assertEqual(transaction.restore_source(self.legacy,legacy,True)['status'],'SOURCE_RESTORED')
  self.assertEqual(self.source.read_bytes(),b'earlier')
 def test_corrupt_content_is_rejected_before_source_mutation(self):
  backup=self.root/'operation'
  transaction.source_transaction(self.legacy,b'before',b'before',backup,lambda:{},lambda s:None)
  receipt=json.loads((backup/'restore.json').read_bytes())
  transaction.object_path(self.legacy,backup,receipt['object_sha256']).write_bytes(b'corrupt')
  with self.assertRaisesRegex(ValueError,'OBJECT_READBACK'):
   transaction.source_transaction(self.legacy,b'before',b'after',self.root/'next',lambda:self.fail('unexpected action'),lambda s:None)
  self.assertEqual(self.source.read_bytes(),b'before')
 def test_failed_outcome_journal_does_not_prevent_source_recovery(self):
  def write(path,raw):
   if path.name in {'result.json','failure.json'}:raise OSError('outcome volume full')
   path.write_bytes(raw)
  self.legacy.atomic_write=write
  with self.assertRaisesRegex(OSError,'volume full'):
   transaction.source_transaction(self.legacy,b'before',b'after',self.root/'transaction',lambda:{},lambda stage:None)
  self.assertEqual(self.source.read_bytes(),b'before')
 def test_concurrent_edit_survives_failure(self):
  def action():self.source.write_bytes(b'user change');raise TimeoutError('fault')
  with self.assertRaisesRegex(RuntimeError,'CONCURRENT_SOURCE_CHANGE'):
   transaction.source_transaction(self.legacy,b'before',b'after',self.root/'b',action,lambda s:None)
  self.assertEqual(self.source.read_bytes(),b'user change')

class LocalReadTests(unittest.TestCase):
 def test_timeout_has_two_read_attempts_and_names_endpoint(self):
  opener=MagicMock();opener.open.side_effect=TimeoutError('socket expired')
  with patch.object(upgrade,'build_opener',return_value=opener),redirect_stdout(io.StringIO()):
   with self.assertRaisesRegex(ValueError,'/slots; TimeoutError'):upgrade.local_json('/slots')
  self.assertEqual(opener.open.call_count,2)
 def test_transient_timeout_can_recover_without_model_generation(self):
  response=MagicMock();response.__enter__.return_value.read.return_value=b'[{"is_processing":false}]'
  opener=MagicMock();opener.open.side_effect=[TimeoutError(),response]
  with patch.object(upgrade,'build_opener',return_value=opener),redirect_stdout(io.StringIO()):
   self.assertEqual(upgrade.local_json('/slots'),[{'is_processing':False}])
 def test_busy_slot_is_a_refusal(self):
  with patch.object(upgrade,'local_json',return_value=[{'is_processing':True}]),redirect_stdout(io.StringIO()):
   with self.assertRaisesRegex(ValueError,'BUSY'):upgrade.slots_idle()

if __name__=='__main__':unittest.main()
