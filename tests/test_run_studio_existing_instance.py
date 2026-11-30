"""Loopback fixtures for the regular PyCharm entry point."""
from contextlib import contextmanager
import errno
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import Thread
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

if not (Path(__file__).resolve().parent / "run_studio.py").exists():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_studio as launcher


@contextmanager
def studio(*, root=launcher.ROOT, database=None, server_name="LION-Studio/test",
           status=200, schema="lion.studio-workspace/v1", bad_body=None, mode="LOCAL_DESIGN"):
    seen = []
    class Fixture(BaseHTTPRequestHandler):
        server_version = server_name

        def log_message(self, *args):
            pass

        def do_GET(self):
            seen.append(self.path)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            if self.path == "/api/health":
                payload = {"ok": True, "mode": mode}
            else:
                payload = {"schema":schema,"root":str(root),
                           "database":str(database or (root/"workspace"/"studio.sqlite3"))}
            self.wfile.write(bad_body if bad_body is not None else json.dumps(payload).encode())
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as httpd:
        thread = Thread(target=httpd.serve_forever, kwargs={"poll_interval":0.01})
        thread.start()
        try:
            yield httpd.server_port, seen
        finally:
            httpd.shutdown()
            thread.join(timeout=2)


class ReuseTests(unittest.TestCase):
    def setUp(self):
        module = ModuleType("lion_studio.server")
        module.main = self.main = Mock()
        self.enterContext(patch.dict(sys.modules, {"lion_studio.server":module}))
        self.browser = self.enterContext(patch.object(launcher.webbrowser, "open"))

    def test_bare_launch_reuses_exact_project(self):
        with studio() as (port, seen), patch.object(launcher, "PORT", port):
            launcher.launch([])
            self.browser.assert_called_once_with(f"http://127.0.0.1:{port}/")
            self.main.assert_not_called()
            self.assertEqual(seen, ["/api/health","/api/registry/workspace"])

    def test_mismatches_delegate_without_opening_browser(self):
        for kwargs in ({"server_name":"Other/1"},{"database":Path("/another/db")},
                       {"root":Path("/another/studio")},{"schema":"v99"},
                       {"mode":"OTHER"},{"bad_body":b"{"},{"status":302}):
            with self.subTest(kwargs=kwargs), studio(**kwargs) as (port,_), patch.object(launcher, "PORT", port):
                launcher.launch([])
                self.main.assert_called_once_with(["--port",str(port)])
                self.main.reset_mock()
                self.browser.assert_not_called()

    def test_quiet_owner_and_explicit_options_delegate_without_probes(self):
        with studio() as (port, seen), patch.object(launcher, "PORT", port):
            for args in (["--no-browser"], ["--workspace","somewhere"], ["--port","43212"],
                         ["--no-runtime"], ["--no-native-browser"], ["--broker-url","abc"],
                         ["--help"], ["--bad-option"]):
                launcher.launch(args)
                self.main.assert_called_once_with(["--port",str(port),*args])
                self.main.reset_mock()
            self.assertEqual(seen,[])
            self.browser.assert_not_called()

    def test_genuine_failure_is_visible(self):
        def fail(*args):
            try:
                raise OSError(errno.EACCES, "permission denied")
            except OSError:
                raise SystemExit(1)
        self.main.side_effect = fail
        with patch.object(launcher, "same_studio", side_effect=[False, True]) as probe:
            with self.assertRaises(SystemExit) as caught:
                launcher.launch([])
        self.assertEqual(caught.exception.code, 1)
        self.assertEqual(probe.call_count, 1)
        self.browser.assert_not_called()

    def test_concurrent_claim_requires_new_exact_identity(self):
        def raced(*args):
            try:
                raise OSError(errno.EADDRINUSE, "port in use")
            except OSError:
                raise SystemExit(1)
        self.main.side_effect = raced
        with patch.object(launcher, "same_studio", side_effect=[False, True]):
            launcher.launch([])
        self.browser.assert_called_once()
        self.browser.reset_mock()
        with patch.object(launcher, "same_studio", side_effect=[False, False]):
            with self.assertRaises(SystemExit):
                launcher.launch([])
        self.browser.assert_not_called()


if __name__ == "__main__":
    unittest.main()
