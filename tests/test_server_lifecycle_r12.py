"""Real isolated CLI startup and late lazy initialization after server closure."""
from pathlib import Path
from contextlib import closing
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from urllib.request import ProxyHandler, build_opener

from lion_studio.server import StudioHTTPServer, VERSION
from lion_studio.store import Store
from lion_studio.self_workspace import SelfWorkspace

ROOT = Path(__file__).resolve().parents[1]


class ServerLifecycleR12Tests(unittest.TestCase):
    def test_closed_server_refuses_late_broker_or_runtime_initialization(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            source.mkdir()
            (source / "run_studio.py").write_text("# isolated source\n", encoding="utf-8")
            server = StudioHTTPServer(("127.0.0.1", 0), Path(tmp) / "workspace", source_root=source)
            server.server_close()
            for property_name in ("holomosaic", "control"):
                with self.assertRaisesRegex(ValueError, "STUDIO_CLOSED"):
                    getattr(server, property_name)
            self.assertIsNone(server._holomosaic)
            self.assertIsNone(server._control)

    def test_isolated_cli_reopens_workspace_without_native_browser_or_runtime_bootstrap(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / "workspace"
            workspace.mkdir()
            # This test observes reopening and runtime opt-outs. Do not turn
            # it into a scan/AST parse of the whole checkout before HTTP binds.
            store = Store(workspace)
            from lion_studio.seeds import new_project
            project = new_project('studio')
            saved = store.save(project, 0, 'test', 'Isolated restart fixture', create=True)
            own = SelfWorkspace(store, ROOT)
            own._set('self_project_id', saved['project_id'])
            own._set('default_project_id', saved['project_id'])
            # If bootstrap is accidentally invoked, this invalid profile records
            # a BLOCKED attempt. Isolation requires not attempting it at all.
            (workspace / "runtime-services.json").write_text('{"not_a_runtime_profile":true}', encoding="utf-8")
            log_path = Path(tmp) / "server.log"
            with log_path.open("wb") as log:
                process = subprocess.Popen(
                    [sys.executable, "-B", str(ROOT / "run_studio.py"), "--workspace", str(workspace),
                     "--port", "0", "--no-browser", "--no-native-browser", "--no-runtime"],
                    cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                    env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
                )
                try:
                    deadline = time.monotonic() + 15
                    address = None
                    while time.monotonic() < deadline:
                        text = log_path.read_text(encoding="utf-8", errors="replace")
                        match = re.search(r"http://127\.0\.0\.1:\d+/", text)
                        if match:
                            address = match[0]
                            break
                        if process.poll() is not None:
                            self.fail("CLI exited before HTTP readiness: " + text)
                        time.sleep(0.05)
                    self.assertIsNotNone(address, log_path.read_text(errors="replace"))
                    opener = build_opener(ProxyHandler({}))
                    with opener.open(address + "api/health", timeout=5) as response:
                        self.assertEqual(json.load(response)["version"], VERSION)
                        self.assertIn("LION-Studio/" + VERSION, response.headers["Server"])
                    self.assertFalse((workspace / "holomosaic").exists())
                    database = workspace / "studio.sqlite3"
                    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
                        self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='runtime_bootstrap_runs'").fetchone())
                finally:
                    if process.poll() is None:
                        process.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
                        try:
                            process.wait(timeout=8)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
