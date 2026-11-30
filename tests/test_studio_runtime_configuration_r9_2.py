"""R9.2 runtime migration and transport capability gate; no upstream calls."""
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


class RuntimeConfigurationR92Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.workspace = self.root / "workspace"
        script = self.source / "service.py"
        script.write_text('print("fixture, never executed")\n', encoding="utf-8")
        # Interpreter capture requires the real file owner. The host Python may
        # belong to root; this fixture is owned by the current test identity.
        interpreter = self.source / ("python.exe" if sys.platform == "win32" else "python3")
        shutil.copyfile(Path(sys.executable).resolve(), interpreter)
        self.profile = {"schema": bootstrap.SCHEMA, "profile_id": "r9-2-fixture",
            "owner_identity": bootstrap.current_identity(), "host_name": socket.gethostname(),
            "enabled": True, "autostart": {"enabled": False, "service_ids": ["gateway"]},
            "attestation": {"studio_release": "R9.2"},
            "services": [{"id": "gateway", "health_url": "http://127.0.0.1:1/health",
                "start": {"kind": "external_python", "allowed_root": "${source_root}",
                    "script": "${source_root}/service.py", "script_sha256": sha(script),
                    "interpreter": str(interpreter), "interpreter_sha256": "CAPTURE_AT_CONFIGURE",
                    "source_manifest": [{"path": "service.py", "sha256": sha(script)}]}}]}

    def install_predecessor(self, release):
        previous = deepcopy(self.profile)
        previous["profile_id"] = release + "-fixture"
        previous["attestation"]["studio_release"] = release
        file = self.source / ("configs/runtime-services." + release + ".json")
        file.parent.mkdir(exist_ok=True)
        file.write_text(json.dumps(previous), encoding="utf-8")
        bootstrap.configure_runtime(previous, self.workspace, self.source)
        pin = (file.relative_to(self.source).as_posix(), sha(file))
        # Exercise the original single-pin seam and the R9 additional-pin seam.
        pins = {"KNOWN_PREDECESSOR": pin if release == "r8-2" else ("absent.json", "0" * 64),
                "KNOWN_ADDITIONAL_PREDECESSORS": (pin,) if release == "r9" else ()}
        patched = patch.multiple(bootstrap, **pins)
        patched.start()
        self.addCleanup(patched.stop)
        return previous, file

    def assert_known_upgrade(self, release):
        self.install_predecessor(release)
        destination = self.workspace / bootstrap.PROFILE_NAME
        original = destination.read_bytes()
        before = {p.relative_to(self.workspace): p.read_bytes() for p in self.workspace.rglob("*") if p.is_file()}
        plan = bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True, plan_only=True)
        self.assertEqual(plan["status"], "UPGRADE_KNOWN_PLANNED")
        self.assertTrue(plan["read_only"])
        self.assertEqual(plan["runtime_effect"], "NONE")
        self.assertEqual(before, {p.relative_to(self.workspace): p.read_bytes() for p in self.workspace.rglob("*") if p.is_file()})
        result = bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True)
        self.assertEqual(result["status"], "UPGRADED_KNOWN_PROFILE")
        self.assertEqual(result["runtime_effect"], "CONFIGURATION_ONLY")
        self.assertEqual(Path(result["backup"]).read_bytes(), original)
        self.assertTrue(Path(result["backup"]).name.startswith("runtime-services.pre-r9_2."))
        stored = json.loads(destination.read_text())
        self.assertEqual(stored["profile_id"], "r9-2-fixture")
        self.assertEqual(stored["services"][0]["start"]["interpreter_sha256"], sha(Path(sys.executable).resolve()))
        again = bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True)
        self.assertEqual(again["status"], "ALREADY_CONFIGURED")
        self.assertEqual(len(list(self.workspace.glob("runtime-services.pre-r9_2.*.json"))), 1)

    def test_r9_exact_captured_profile_upgrades_with_readonly_plan_backup_and_repeat(self):
        self.assert_known_upgrade("r9")

    def test_r8_2_exact_captured_profile_still_upgrades(self):
        self.assert_known_upgrade("r8-2")

    def test_custom_local_profile_is_not_silently_migrated(self):
        self.install_predecessor("r9")
        destination = self.workspace / bootstrap.PROFILE_NAME
        value = json.loads(destination.read_text())
        value["autostart"]["enabled"] = True
        destination.write_text(json.dumps(value), encoding="utf-8")
        before = destination.read_bytes()
        for plan_only in (True, False):
            with self.subTest(plan_only=plan_only), self.assertRaisesRegex(bootstrap.RuntimeProfileError, "ALREADY_EXISTS"):
                bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True, plan_only=plan_only)
        self.assertEqual(destination.read_bytes(), before)
        self.assertFalse(list(self.workspace.glob("runtime-services.pre-*")))

    def test_changed_predecessor_template_is_rejected(self):
        _, template = self.install_predecessor("r9")
        template.write_text(template.read_text() + "\n", encoding="utf-8")
        with self.assertRaisesRegex(bootstrap.RuntimeProfileError, "ALREADY_EXISTS"):
            bootstrap.configure_runtime(self.profile, self.workspace, self.source, upgrade_known=True, plan_only=True)

    def test_owner_check_precedes_paths_and_writes(self):
        profile = deepcopy(self.profile)
        profile["owner_identity"] = {"kind": "WINDOWS_SID", "id": "S-1-5-18"}
        with patch.object(bootstrap, "_path", side_effect=AssertionError("external path access")):
            with self.assertRaises(bootstrap.RuntimeOwnerMismatch):
                bootstrap.configure_runtime(profile, self.workspace, self.source, upgrade_known=True, plan_only=True)
        self.assertFalse(self.workspace.exists())

    def test_candidate_source_manifest_drift_blocks_known_upgrade_before_backup(self):
        self.install_predecessor("r9")
        dependency = self.source / "dependency.py"
        dependency.write_text("VALUE = 1\n", encoding="utf-8")
        profile = deepcopy(self.profile)
        profile["services"][0]["start"]["source_manifest"].append({"path": "dependency.py", "sha256": sha(dependency)})
        dependency.write_text("VALUE = 2\n", encoding="utf-8")
        before = (self.workspace / bootstrap.PROFILE_NAME).read_bytes()
        with self.assertRaisesRegex(bootstrap.RuntimeProfileError, "IMPORT_MANIFEST_CHANGED"):
            bootstrap.configure_runtime(profile, self.workspace, self.source, upgrade_known=True, plan_only=True)
        self.assertEqual((self.workspace / bootstrap.PROFILE_NAME).read_bytes(), before)
        self.assertFalse(list(self.workspace.glob("runtime-services.pre-*")))


class MoonR92ProfileTests(unittest.TestCase):
    def profile(self):
        return json.loads((ROOT / "configs/runtime-services.moon-r9_2.json").read_text(encoding="utf-8"))

    def test_old_templates_remain_exact_release_artifacts(self):
        self.assertEqual(sha(ROOT / "configs/runtime-services.moon-r8_2.json"), "4634b3b7874e094adbfc66c90936116ee649f0b1f0ec897f4bec0efe872ca4db")
        self.assertEqual(sha(ROOT / "configs/runtime-services.moon-r9.json"), "8343e5d7053a58585322a28b75c2f8876776687bafd69de5c941b115f4d27c07")
        pins = (bootstrap.KNOWN_PREDECESSOR, *bootstrap.KNOWN_ADDITIONAL_PREDECESSORS)
        self.assertEqual({item[0] for item in pins}, {"configs/runtime-services.moon-r8_2.json", "configs/runtime-services.moon-r9.json", "configs/runtime-services.moon-r9_2.json"})
        for relative, expected in pins:
            self.assertEqual(sha(ROOT / relative), expected)

    def test_r9_2_profile_keeps_immutable_release_pins_and_original_browser(self):
        profile = self.profile()
        self.assertEqual(sha(ROOT / "configs/runtime-services.moon-r9_2.json"), "1d9c45e26c500365215f469d297aae8212c3a54c7d10a1ec5c9b6747492fa17a")
        self.assertEqual(profile["profile_id"], "moon-pr456-r9_2")
        self.assertEqual(profile["attestation"]["studio_release"], "R9.2")
        gateway = next(row for row in profile["services"] if row["id"] == "gateway")
        start = gateway["start"]
        self.assertEqual(start["script_sha256"], "8b66fcdbd73069e2264942e75d6cf0cead44776b83c70b9771d270bd75cc9f57")
        self.assertEqual(start["interpreter_sha256"], "CAPTURE_AT_CONFIGURE")
        self.assertEqual({item["path"] for item in start["source_manifest"]}, {"tools/runtime_gateway.py", "src/lion_studio/__init__.py", "src/lion_studio/runtime_bootstrap.py", "src/lion_studio/workspace_db.py", "src/lion_studio/repositories.py"})
        old = json.loads((ROOT / "configs/runtime-services.moon-r9.json").read_text())
        self.assertEqual(next(row for row in profile["services"] if row["id"] == "browser_bridge"),
                         next(row for row in old["services"] if row["id"] == "browser_bridge"))

    def test_http_200_old_marker_cannot_satisfy_new_transport_capability_gate(self):
        gateway = next(row for row in self.profile()["services"] if row["id"] == "gateway")
        equal = gateway["health_equals"]
        self.assertEqual(len(equal), 8)
        self.assertEqual(equal["adapter_revision"], "CANONICAL_HTTP_HEADER_V2")
        self.assertEqual(equal["request_header"], "X-LION-Studio-SaaS-Transport")
        current = dict(equal)

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                data = json.dumps(current).encode("utf-8")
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
            service = {"health_url": "http://127.0.0.1:%d/api/studio/transport" % http.server_port,
                       "health_equals": equal, "health_timeout": 2}
            try:
                self.assertTrue(supervisor._health(service)["connected"])
                for missing in ("adapter_revision", "request_header"):
                    current.clear()
                    current.update({key: value for key, value in equal.items() if key != missing})
                    with self.subTest(missing=missing):
                        self.assertEqual(supervisor._health(service)["status"], "HEALTH_NOT_READY")
                current.clear()
                current.update(equal)
                current["adapter_revision"] = "CANONICAL_HTTP_HEADER_V1"
                self.assertFalse(supervisor._health(service)["connected"])
            finally:
                http.shutdown()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
