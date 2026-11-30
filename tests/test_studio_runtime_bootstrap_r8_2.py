from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from lion_studio.runtime_bootstrap import (SCHEMA, RuntimeOwnerMismatch, RuntimeProfileError,
    bootstrap_status, configure_runtime, current_identity, load_runtime_profile, run_bootstrap,
    start_runtime_bootstrap, validate_profile, verify_git_tree, WSL_LEASE_CODE)
from lion_studio.service_supervisor import ServiceSupervisor


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class RuntimeBootstrapR82Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.source, self.external, self.workspace = (self.base / name for name in ("source", "external", "workspace"))
        for folder in (self.source, self.external, self.workspace):
            folder.mkdir()
        self.script = self.external / "service.py"
        self.script.write_text('print("fixture-only")\n', encoding="utf-8")
        self.interpreter = Path(sys.executable).resolve()
        self.profile = {"schema": SCHEMA, "profile_id": "fixture", "owner_identity": current_identity(),
            "host_name": socket.gethostname(), "enabled": True, "autostart": {"enabled": True, "service_ids": ["gateway"]},
            "services": [{"id": "gateway", "health_url": "http://127.0.0.1:1/health", "dependencies": [], "startup_timeout": .3,
                "start": {"kind": "external_python", "allowed_root": str(self.external), "script": str(self.script),
                    "script_sha256": sha(self.script), "interpreter": str(self.interpreter), "interpreter_sha256": sha(self.interpreter),
                    "cwd": str(self.external), "arguments": [], "source_manifest": [{"path": "service.py", "sha256": sha(self.script)}]}}]}

    def test_configure_is_reviewable_idempotent_and_preserves_different_profile(self):
        configured = configure_runtime(self.profile, self.workspace, self.source)
        self.assertEqual(configured["runtime_effect"], "CONFIGURATION_ONLY")
        self.assertEqual(configured["status"], "CONFIGURED")
        self.assertEqual(configure_runtime(self.profile, self.workspace, self.source)["status"], "ALREADY_CONFIGURED")
        before = (self.workspace / "runtime-services.json").read_bytes()
        changed = deepcopy(self.profile); changed["profile_id"] = "different"
        with self.assertRaisesRegex(RuntimeProfileError, "ALREADY_EXISTS"):
            configure_runtime(changed, self.workspace, self.source)
        self.assertEqual((self.workspace / "runtime-services.json").read_bytes(), before)
        self.assertEqual(configure_runtime(changed, self.workspace, self.source, replace_existing=True)["status"], "CONFIGURED")

    def test_interpreter_capture_is_only_explicit_configure_then_pin_drift_is_rejected(self):
        captured = deepcopy(self.profile)
        owned = self.external / 'python3'
        owned.write_bytes(self.interpreter.read_bytes())
        owned.chmod(0o700)
        captured["services"][0]["start"]["interpreter"] = str(owned)
        captured["services"][0]["start"]["interpreter_sha256"] = "CAPTURE_AT_CONFIGURE"
        configure_runtime(captured, self.workspace, self.source)
        normalized = load_runtime_profile(self.workspace, self.source)
        self.assertEqual(normalized["services"][0]["start"]["interpreter_sha256"], sha(self.interpreter))
        self.script.write_text('# drift\n', encoding="utf-8")
        with self.assertRaisesRegex(RuntimeProfileError, "FILE_PIN_CHANGED"):
            load_runtime_profile(self.workspace, self.source)

    def test_owner_mismatch_precedes_external_file_and_credential_reads(self):
        bad = deepcopy(self.profile); bad["owner_identity"] = {"kind": "WINDOWS_SID", "id": "S-1-5-21-user"}
        bad["services"][0]["token_file"] = str(self.external / "private.dpapi")
        with patch('lion_studio.runtime_bootstrap.current_identity', return_value={"kind": "WINDOWS_SID", "id": "S-1-5-18"}), \
                patch('lion_studio.runtime_bootstrap._path', side_effect=AssertionError('owner check must run first')):
            with self.assertRaises(RuntimeOwnerMismatch):
                validate_profile(bad, self.workspace, self.source)
        (self.workspace / 'runtime-services.json').write_text(json.dumps(bad))
        dispatched = Mock()
        with patch('lion_studio.runtime_bootstrap.current_identity', return_value={"kind": "WINDOWS_SID", "id": "S-1-5-18"}):
            record = run_bootstrap(self.workspace, self.source, dispatched)
        self.assertEqual(record["status"], "OWNER_MISMATCH")
        dispatched.assert_not_called()

    def test_http_command_shapes_and_remote_health_are_not_profile_contracts(self):
        for mutation in ('command', 'remote', 'unknown_kind', 'cycle', 'bad_ids'):
            profile = deepcopy(self.profile)
            if mutation == 'command': profile['services'][0]['start']['command'] = 'powershell.exe malicious'
            if mutation == 'remote': profile['services'][0]['health_url'] = 'https://outside.invalid/health'
            if mutation == 'unknown_kind': profile['services'][0]['start']['kind'] = 'shell'
            if mutation == 'cycle': profile['services'][0]['dependencies'] = ['gateway']
            if mutation == 'bad_ids': profile['autostart']['service_ids'] = [{}]
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                validate_profile(profile, self.workspace, self.source)
        owner = ServiceSupervisor(self.workspace, self.source)
        with self.assertRaisesRegex(ValueError, 'ONLY_SERVICE_IDS'):
            owner.dispatch('ensure', {'service_ids':['gateway'], 'command':'unaccepted'})

    def test_source_manifest_drift_blocks_launch_even_when_entry_script_pin_is_unchanged(self):
        imported = self.external / 'dependency.py'; imported.write_text('VALUE=1\n')
        profile = deepcopy(self.profile)
        profile['services'][0]['start']['source_manifest'].append({'path':'dependency.py','sha256':sha(imported)})
        configure_runtime(profile, self.workspace, self.source)
        imported.write_text('VALUE=2\n')
        owner = ServiceSupervisor(self.workspace, self.source)
        with patch('lion_studio.service_supervisor.subprocess.Popen') as launched:
            result = owner.dispatch('ensure', {'service_ids':['gateway']})
        launched.assert_not_called()
        self.assertEqual(result['items'][0]['status'],'START_FAILED')
        self.assertEqual(result['items'][0]['diagnostic'],'RUNTIME_IMPORT_MANIFEST_CHANGED')

    def test_prepared_browser_requirement_does_not_start_unprepared_copy(self):
        profile=deepcopy(self.profile)
        profile['services'][0]['start']['require_prepared_file']=str(self.workspace/'runtime/browser_bridge/prepared.json')
        configure_runtime(profile,self.workspace,self.source)
        with patch('lion_studio.service_supervisor.subprocess.Popen') as launched:
            result=ServiceSupervisor(self.workspace,self.source).dispatch('ensure',{'service_ids':['gateway']})
        launched.assert_not_called()
        self.assertEqual(result['items'][0]['status'],'START_PREREQUISITE_MISSING')

    def test_bounded_background_bootstrap_dispatches_once_and_records_receipt(self):
        configure_runtime(self.profile,self.workspace,self.source)
        dispatch=Mock(return_value={'result':{'status':'READY','items':[]},'receipt':{'provider_ref':'services.ensure','effects':'SERVICE_START'}})
        record=run_bootstrap(self.workspace,self.source,dispatch)
        dispatch.assert_called_once_with('services.ensure',{'service_ids':['gateway']})
        self.assertEqual(record['status'],'READY')
        self.assertEqual(record['attempt_budget'],1)
        self.assertFalse(record['automatic_restart'])
        self.assertEqual(bootstrap_status(self.workspace)['routing_receipt']['effects'],'SERVICE_START')
        server=Mock();server.store.workspace=self.workspace;server.self_workspace.root=self.source
        with patch('lion_studio.runtime_bootstrap.run_bootstrap') as run:
            started=start_runtime_bootstrap(server);started.join(timeout=3)
        self.assertFalse(started.is_alive());run.assert_called_once()

    def test_disabled_profile_never_dispatches_and_no_profile_creates_no_thread(self):
        server=Mock();server.store.workspace=self.workspace;server.self_workspace.root=self.source
        self.assertIsNone(start_runtime_bootstrap(server))
        disabled=deepcopy(self.profile);disabled['autostart']['enabled']=False
        configure_runtime(disabled,self.workspace,self.source)
        dispatch=Mock();result=run_bootstrap(self.workspace,self.source,dispatch)
        self.assertEqual(result['status'],'DISABLED');dispatch.assert_not_called()

    def test_browser_health_credential_requires_explicit_owner_bound_root(self):
        credentials=self.base/'credentials';credentials.mkdir();token=credentials/'mcp-local-token';token.write_text('private-do-not-display')
        profile=deepcopy(self.profile);row=profile['services'][0]
        row['token_file']=str(token);row['token_header']='X-LION-Token'
        with self.assertRaisesRegex(RuntimeProfileError,'OUTSIDE_DECLARED_ROOT'):
            validate_profile(profile,self.workspace,self.source)
        row['credential_root']=str(credentials)
        configured=configure_runtime(profile,self.workspace,self.source)
        self.assertNotIn('private-do-not-display',json.dumps(configured))
        self.assertEqual(load_runtime_profile(self.workspace,self.source)['services'][0]['token_file'],str(token))

    def test_wsl_live_lease_waits_for_service_health(self):
        profile=deepcopy(self.profile);row=profile['services'][0]
        row['start']={'kind':'wsl_distro','distribution':'LION-AUTH-LAB'}
        configure_runtime(profile,self.workspace,self.source)
        owner=ServiceSupervisor(self.workspace,self.source)
        process=Mock(pid=12345,returncode=None);process.poll.return_value=None
        with patch.object(owner,'_launch',return_value=process),patch.object(owner,'_health',side_effect=[{'connected':False},{'connected':False},{'connected':True}]):
            result=owner.dispatch('ensure',{'service_ids':['gateway']})
        self.assertEqual(result['items'][0]['status'],'STARTED_READY')
        self.assertEqual(result['status'],'READY')

    def test_wsl_healthy_service_still_acquires_one_owned_lease_and_eof_releases_it(self):
        profile=deepcopy(self.profile);row=profile['services'][0]
        row['start']={'kind':'wsl_distro','distribution':'LION-AUTH-LAB'}
        row['startup_timeout']=90
        configure_runtime(profile,self.workspace,self.source)
        owner=ServiceSupervisor(self.workspace,self.source)
        fixed=[sys.executable,'-u','-c',WSL_LEASE_CODE]
        try:
            with patch('lion_studio.runtime_bootstrap.wsl_command',return_value=fixed) as command,patch.object(owner,'_health',return_value={'connected':True}):
                first=owner.dispatch('ensure',{'service_ids':['gateway']})
                self.assertEqual(first['items'][0]['status'],'LEASE_ACQUIRED_READY')
                process=owner.processes['gateway'];time.sleep(.05)
                self.assertIsNone(process.poll())
                second=owner.dispatch('ensure',{'service_ids':['gateway']})
                self.assertEqual(second['items'][0]['status'],'ALREADY_READY')
                command.assert_called_once_with('LION-AUTH-LAB')
                self.assertEqual(len(owner._owned_wsl_leases),1)
            # Release only our stdin. No terminate, distro shutdown or unit stop.
            owner.close_owned_leases();process.wait(timeout=2)
            self.assertEqual(process.returncode,0)
            self.assertTrue(process.stdin.closed)
            owner.close_owned_leases()
        finally:
            owner.close_owned_leases()

    def test_runtime_ninety_second_wait_does_not_expand_legacy_service_contract(self):
        profile=deepcopy(self.profile);profile['services'][0]['startup_timeout']=90
        self.assertEqual(validate_profile(profile,self.workspace,self.source)['services'][0]['startup_timeout'],90)
        profile['services'][0]['startup_timeout']=91
        with self.assertRaisesRegex(RuntimeProfileError,'0_2_TO_90'):validate_profile(profile,self.workspace,self.source)
        legacy={'schema':'lion.studio-services/v1','services':[{'id':'legacy','health_url':'http://127.0.0.1:1/health','startup_timeout':90}]}
        (self.workspace/'services.json').write_text(json.dumps(legacy))
        with self.assertRaisesRegex(ValueError,'0_2_TO_5'):ServiceSupervisor(self.workspace,self.source)._config()

    def test_real_external_python_starts_only_pinned_service_and_does_not_duplicate(self):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        self.script.write_text('from http.server import BaseHTTPRequestHandler,HTTPServer\nclass H(BaseHTTPRequestHandler):\n def do_GET(self):\n  self.send_response(200);self.end_headers();self.wfile.write(b\'{"ok":true}\')\n def log_message(self,*args):pass\nHTTPServer(("127.0.0.1",'+str(port)+'),H).serve_forever()\n')
        profile=deepcopy(self.profile);profile['services'][0]['health_url']=f'http://127.0.0.1:{port}/health';profile['services'][0]['startup_timeout']=2
        profile['services'][0]['start']['script_sha256']=sha(self.script);profile['services'][0]['start']['source_manifest'][0]['sha256']=sha(self.script)
        configure_runtime(profile,self.workspace,self.source)
        owner=ServiceSupervisor(self.workspace,self.source)
        try:
            first=owner.dispatch('ensure',{'service_ids':['gateway']})
            self.assertEqual(first['status'],'READY',first)
            second=owner.dispatch('ensure',{'service_ids':['gateway']})
            self.assertEqual(second['items'][0]['status'],'ALREADY_READY')
            self.assertEqual(len(owner.processes),1)
        finally:
            for process in owner.processes.values():
                if process.poll() is None:process.terminate()
                process.wait(timeout=5)

    @unittest.skipUnless(shutil.which('git'),'Git unavailable')
    def test_whole_tracked_git_pin_rejects_import_drift_and_accepts_only_crlf_text_transform(self):
        def git(*arguments):
            return subprocess.check_output([shutil.which('git'),'-C',str(self.external),*arguments],stderr=subprocess.DEVNULL).decode().strip()
        git('init');git('config','user.name','Fixture');git('config','user.email','fixture@example.invalid');git('config','core.autocrlf','false')
        imported=self.external/'dependency.py';imported.write_text('VALUE=1\n')
        git('add','.');git('commit','-m','fixture')
        pins={'head':git('rev-parse','HEAD'),'tree':git('rev-parse','HEAD^{tree}')}
        clean=verify_git_tree(self.external,pins)
        self.assertEqual(clean['tracked_files'],2)
        self.assertFalse(clean['untracked_files_attested'])
        self.script.write_bytes(self.script.read_bytes().replace(b'\n',b'\r\n'))
        self.assertEqual(verify_git_tree(self.external,pins)['crlf_text_files'],1)
        imported.write_text('VALUE=2\n')
        with self.assertRaisesRegex(RuntimeProfileError,'TRACKED_BYTES_CHANGED'):
            verify_git_tree(self.external,pins)


if __name__=='__main__':unittest.main()
