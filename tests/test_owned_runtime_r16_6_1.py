"""Execute real process trees; never use port health as stop ownership."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from lion_studio.service_supervisor import ServiceSupervisor


def wait_for(predicate, timeout=8):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.04)
    raise AssertionError('process observation deadline')


def running(pid):
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class OwnedRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / 'source'; self.source.mkdir()
        self.workspace = self.root / 'workspace'; self.workspace.mkdir()
        self.ready = self.root / 'pids.json'
        self.script = self.source / 'service.py'
        self.script.write_text(
            'import json,os,subprocess,sys,time\nfrom pathlib import Path\n'
            'child=subprocess.Popen([sys.executable,"-c","import time; time.sleep(60)"],stdin=subprocess.DEVNULL)\n'
            'Path(sys.argv[1]).write_text(json.dumps([os.getpid(),child.pid]))\n'
            'time.sleep(60)\n', encoding='utf-8')
        self.start = {'script':str(self.script),'cwd':str(self.source),'arguments':[str(self.ready)]}
        self.owner = ServiceSupervisor(self.workspace, self.source)
        self.addCleanup(self.owner.close_owned_leases)

    def observed(self):
        wait_for(lambda: self.ready.exists())
        return json.loads(self.ready.read_text())

    def test_close_removes_real_wrapper_and_descendants_and_is_idempotent(self):
        guardian = self.owner._launch(self.start)
        pids = self.observed()
        self.assertTrue(all(running(pid) for pid in pids))
        self.owner.close_owned_leases()
        wait_for(lambda: all(not running(pid) for pid in pids))
        self.assertIsNotNone(guardian.poll())
        self.assertTrue(guardian.stdin.closed)
        self.owner.close_owned_leases()
        with self.assertRaisesRegex(ValueError, 'SUPERVISOR_CLOSED'):
            self.owner._launch(self.start)

    def test_forced_studio_death_closes_pipe_without_finally(self):
        parent = self.root / 'studio_fixture.py'
        parent.write_text(
            'import json,sys,time\nfrom lion_studio.service_supervisor import ServiceSupervisor\n'
            'owner=ServiceSupervisor(sys.argv[1],sys.argv[2])\n'
            'p=owner._launch(json.loads(sys.argv[3]))\n'
            'print(p.pid,flush=True)\n'
            'time.sleep(60)\n')
        process = subprocess.Popen([sys.executable,str(parent),str(self.workspace),str(self.source),json.dumps(self.start)],
                                   stdout=subprocess.PIPE, text=True)
        try:
            guardian_pid = int(process.stdout.readline())
            pids = self.observed()
            process.kill(); process.wait(timeout=5)  # bypass every finally
            wait_for(lambda: all(not running(pid) for pid in [guardian_pid,*pids]))
        finally:
            if process.poll() is None: process.kill()
            process.wait(timeout=5)
            process.stdout.close()

    def test_already_ready_external_service_and_saved_pid_are_not_stop_targets(self):
        external = subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)'])
        try:
            # Same service id / health does not transfer process ownership.
            config={'configured':True,'services':[{'id':'gateway','name':'fixture','health_url':'http://127.0.0.1:1/health',
                    'dependencies':[],'startup_timeout':.2,'start':self.start}]}
            from lion_studio.workspace_db import connect_workspace
            with connect_workspace(self.workspace) as db:
                db.execute('INSERT INTO service_supervisor_processes VALUES(?,?,?,?)',('gateway',external.pid,'historical','old'))
            with patch.object(self.owner,'_config',return_value=config),patch.object(self.owner,'_health',return_value={'connected':True}):
                result=self.owner.dispatch('ensure',{'service_ids':['gateway']})
            self.assertEqual(result['items'][0]['status'],'ALREADY_READY')
            self.owner.close_owned_leases()
            self.assertIsNone(external.poll())
        finally:
            external.terminate(); external.wait(timeout=5)

    def test_server_close_releases_service_started_through_control_plane(self):
        from lion_studio.server import StudioHTTPServer
        service = {'id':'gateway','health_url':'http://127.0.0.1:1/health',
                   'dependencies':[],'startup_timeout':.2,'start':self.start}
        (self.workspace/'services.json').write_text(json.dumps({'schema':'lion.studio-services/v1','services':[service]}))
        server = StudioHTTPServer(('127.0.0.1',0),self.workspace,source_root=self.source)
        try:
            result = server.control.dispatch('services.ensure',{'service_ids':['gateway']})
            pids = self.observed()
            self.assertEqual(result['result']['items'][0]['status'],'STARTED_NOT_READY')
            server.server_close()
            wait_for(lambda: all(not running(pid) for pid in pids))
        finally:
            server.server_close()

    @unittest.skipIf(os.name == 'nt', 'POSIX signal fixture')
    def test_term_ignoring_grandchild_is_removed_with_private_group(self):
        self.script.write_text(self.script.read_text().replace('import time; time.sleep(60)',
            'import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); time.sleep(60)'))
        self.owner._launch(self.start)
        pids = self.observed()
        time.sleep(.1)
        self.owner.close_owned_leases()
        wait_for(lambda: all(not running(pid) for pid in pids))


if __name__ == '__main__':
    unittest.main()
