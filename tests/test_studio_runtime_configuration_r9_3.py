"""R9.3 exact predecessor migration and browser transport readiness marker."""
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import json
from pathlib import Path
import shutil
import socket
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from lion_studio import runtime_bootstrap as bootstrap
from lion_studio.service_supervisor import ServiceSupervisor


ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class RuntimeConfigurationR93Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.source = Path(temporary.name) / "source"
        self.source.mkdir()
        self.workspace = Path(temporary.name) / "workspace"
        script = self.source / "fixture.py"
        script.write_text("# fixture only; never executed\n", encoding="utf-8")
        interpreter = self.source / ("python.exe" if sys.platform == "win32" else "python3")
        shutil.copyfile(Path(sys.executable).resolve(), interpreter)
        self.profile = {"schema": bootstrap.SCHEMA, "profile_id": "r9-3-fixture",
            "owner_identity": bootstrap.current_identity(), "host_name": socket.gethostname(),
            "enabled": True, "autostart": {"enabled": False, "service_ids": ["gateway"]},
            "attestation": {"studio_release": "R9.3"},
            "services": [{"id": "gateway", "health_url": "http://127.0.0.1:1/health",
                "start": {"kind": "external_python", "allowed_root": "${source_root}",
                    "script": "${source_root}/fixture.py", "script_sha256": sha(script),
                    "interpreter": str(interpreter), "interpreter_sha256": "CAPTURE_AT_CONFIGURE",
                    "source_manifest": [{"path": "fixture.py", "sha256": sha(script)}]}}]}
        self.previous = deepcopy(self.profile)
        self.previous["profile_id"] = "r9-2-fixture"
        self.previous["attestation"]["studio_release"] = "R9.2"
        old = self.source / "configs/runtime-services.moon-r9_2.json"
        old.parent.mkdir()
        old.write_text(json.dumps(self.previous), encoding="utf-8")
        pin = patch.object(bootstrap, "KNOWN_ADDITIONAL_PREDECESSORS", ((old.relative_to(self.source).as_posix(), sha(old)),))
        pin.start()
        self.addCleanup(pin.stop)
        bootstrap.configure_runtime(self.previous, self.workspace, self.source)

    def test_exact_r9_2_upgrade_is_readonly_plannable_backed_up_and_idempotent(self):
        destination = self.workspace / bootstrap.PROFILE_NAME
        before = destination.read_bytes()
        entries = set(self.workspace.iterdir())
        plan = bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True, plan_only=True)
        self.assertEqual(plan["status"], "UPGRADE_KNOWN_PLANNED")
        self.assertTrue(plan["read_only"])
        self.assertEqual(destination.read_bytes(), before)
        self.assertEqual(set(self.workspace.iterdir()), entries)
        result = bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True)
        self.assertEqual(result["status"], "UPGRADED_KNOWN_PROFILE")
        backup = Path(result["backup"])
        self.assertTrue(backup.name.startswith("runtime-services.pre-r9_3."))
        self.assertEqual(backup.read_bytes(), before)
        self.assertEqual(json.loads(destination.read_text())["profile_id"], "r9-3-fixture")
        self.assertEqual(bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True)["status"], "ALREADY_CONFIGURED")
        self.assertEqual(len(list(self.workspace.glob("runtime-services.pre-r9_3.*.json"))), 1)

    def test_modified_r9_2_settings_are_not_an_automatic_upgrade(self):
        destination = self.workspace / bootstrap.PROFILE_NAME
        custom = json.loads(destination.read_text())
        custom["autostart"]["enabled"] = True
        destination.write_text(json.dumps(custom), encoding="utf-8")
        before = destination.read_bytes()
        with self.assertRaisesRegex(bootstrap.RuntimeProfileError, "ALREADY_EXISTS"):
            bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True, plan_only=True)
        self.assertEqual(destination.read_bytes(), before)
        self.assertFalse(list(self.workspace.glob("runtime-services.pre-*")))

    def test_unknown_interpreter_capture_is_not_a_known_predecessor(self):
        destination = self.workspace / bootstrap.PROFILE_NAME
        modified = json.loads(destination.read_text())
        modified["services"][0]["start"]["interpreter_sha256"] = "0" * 64
        destination.write_text(json.dumps(modified), encoding="utf-8")
        with self.assertRaisesRegex(bootstrap.RuntimeProfileError, "ALREADY_EXISTS"):
            bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True)


class MoonR93ProfileTests(unittest.TestCase):
    def profile(self):
        return json.loads((ROOT / "configs/runtime-services.moon-r9_3.json").read_text(encoding="utf-8"))

    def test_new_profile_pins_all_external_start_files_and_preserves_old_templates(self):
        profile = self.profile()
        self.assertEqual(profile["profile_id"], "moon-pr456-r9_3")
        self.assertEqual(profile["attestation"]["studio_release"], "R9.3")
        browser = next(row for row in profile["services"] if row["id"] == "browser_bridge")
        self.assertTrue({"tools/browser_bridge/exact-turn-lookup.cjs", "tools/browser_bridge/exact-relay.cjs", "tools/browser_bridge/owner-secret.cjs", "tools/browser_bridge/owner-secret.py"}.issubset({item["path"] for item in browser["start"]["source_manifest"]}))
        for row in profile["services"]:
            start = row.get("start", {})
            if start.get("kind") != "external_python":
                continue
            self.assertEqual(start["interpreter_sha256"], "CAPTURE_AT_CONFIGURE")
            self.assertEqual(start["script_sha256"], sha(ROOT / start["script"].removeprefix("${source_root}/")))
            for item in start["source_manifest"]:
                with self.subTest(path=item["path"]):
                    if item["path"] == "src/lion_studio/runtime_bootstrap.py":
                        # The immutable R9.3 source manifest pins its published
                        # bootstrap; R16.1 has its own updated manifest.
                        self.assertEqual(item["sha256"], "a8c526761f050f70261014332de812d9a97cbe826a3b14a93a1f8b5b532b2ee0")
                    else:
                        self.assertEqual(item["sha256"], sha(ROOT / item["path"]))
        pins = (bootstrap.KNOWN_PREDECESSOR, *bootstrap.KNOWN_ADDITIONAL_PREDECESSORS)
        self.assertEqual({relative for relative, _ in pins}, {"configs/runtime-services.moon-r8_2.json", "configs/runtime-services.moon-r9.json", "configs/runtime-services.moon-r9_2.json"})
        for relative, expected in pins:
            self.assertEqual(sha(ROOT / relative), expected)
        relative, expected = bootstrap.KNOWN_R16_1_PREDECESSOR
        self.assertEqual(relative, "configs/runtime-services.moon-r9_3.json")
        self.assertEqual(sha(ROOT / relative), expected)

    def test_browser_http_200_without_exact_turn_resolution_revision_is_not_ready(self):
        browser = next(row for row in self.profile()["services"] if row["id"] == "browser_bridge")
        equal = browser["health_equals"]
        self.assertEqual(equal["turn_lookup_revision"], "EXACT_REQUEST_TURN_RESOLUTION_V1")
        self.assertLessEqual(len(equal), 8)
        current = dict(equal)

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                data = json.dumps(current).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        with tempfile.TemporaryDirectory() as temp, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http:
            thread = threading.Thread(target=http.serve_forever, daemon=True)
            thread.start()
            supervisor = ServiceSupervisor(Path(temp) / "workspace", ROOT)
            service = {"health_url": "http://127.0.0.1:%d/v1/canonical/status" % http.server_port, "health_equals": equal}
            try:
                self.assertTrue(supervisor._health(service)["connected"])
                current.pop("turn_lookup_revision")
                self.assertEqual(supervisor._health(service)["status"], "HEALTH_NOT_READY")
                current["turn_lookup_revision"] = "UNREVIEWED"
                self.assertFalse(supervisor._health(service)["connected"])
            finally:
                http.shutdown()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
