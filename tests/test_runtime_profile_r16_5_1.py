"""R16.5 exact hidden renderer pins and preservation of existing owner state."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import canonical_runtime, runtime_bootstrap

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools/browser_bridge"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class BackgroundProfilePins(unittest.TestCase):
    def test_visible_predecessor_is_not_background_ready_even_with_composer(self):
        def invoke(operation, arguments):
            return {"result": {"status": "SCOPED_DISPATCH_READY"}} if operation.endswith("browser-status") else {"result": {"session_observed": "COMPOSER_OBSERVED"}}
        with tempfile.TemporaryDirectory() as temp, patch.object(canonical_runtime, "_listening", return_value=True):
            result = canonical_runtime.observe_existing_stack(temp, invoke=invoke)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["reason"], "CANONICAL_BACKGROUND_PROFILE_REQUIRED")

    def test_exact_transformed_sources_match_entire_new_profile_and_runtime_pins(self):
        builder = load("background_profile_builder", TOOLS / "build_scoped_browser_r16_5_1.py")
        upstream = json.loads((TOOLS / "installed_source_pins.json").read_text())
        files = {"src/" + name: (ROOT / "tests/fixtures/browser_upstream_pr432" / name).read_bytes()
                 for name in ("main.cjs", "canonical-conversation-consumer.cjs")}
        for name, data in files.items():
            pin = next(item for item in upstream["files"] if item["path"] == name)
            self.assertEqual(builder.sha(data), pin["sha256"])
        patched = builder.patch_sources(files)
        expected = {item["path"]: item["sha256"] for item in upstream["files"]}
        expected.update({name: builder.sha(data) for name, data in patched.items()})
        profile_file = TOOLS / "scoped_profile_r16_5_1.json"
        profile = json.loads(profile_file.read_text())
        self.assertEqual(sha(profile_file), builder.PROFILE_PIN_SHA)
        self.assertEqual(profile["files"], expected)
        self.assertEqual(profile["file_count"], 45)
        self.assertEqual(profile["profile_digest"], builder.sha(builder.canonical({
            "schema": builder.SCHEMA, "source_pin_sha256": builder.PIN_SHA,
            "files": expected, "electron_sha256": builder.ELECTRON_SHA}).encode()))
        configuration = load("background_profile_configuration", ROOT / "tools/configure_browser_bridge_r16_5_1.py")
        self.assertEqual(configuration.EXPECTED_PROFILE, profile["profile_digest"])
        self.assertEqual(configuration.EXPECTED_MAIN, expected["src/main.cjs"])
        runtime = canonical_runtime._template(ROOT)
        self.assertEqual(runtime["profile_id"], "moon-pr456-r16_5_1")
        browser = next(item for item in runtime["services"] if item["id"] == "browser_bridge")
        self.assertEqual(browser["health_equals"]["source_sha256"], expected["src/main.cjs"])
        self.assertEqual(browser["health_equals"]["background_revision"], builder.BACKGROUND_REVISION)
        for service in runtime["services"]:
            for item in service.get("start", {}).get("source_manifest", []):
                self.assertEqual(item["sha256"], sha(ROOT / item["path"]), item["path"])
        old_path, old_sha = runtime_bootstrap.KNOWN_R16_2_PREDECESSOR
        self.assertEqual(sha(ROOT / old_path), old_sha)


class BackgroundBindingMigration(unittest.TestCase):
    def setUp(self):
        self.configuration = load("background_binding_configuration", ROOT / "tools/configure_browser_bridge_r16_5_1.py")
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name) / "workspace"
        self.workspace.mkdir()
        self.token = Path(temporary.name) / "existing-token"
        self.token.write_bytes(b"TEST_VALUE_NEVER_RETURNED")
        receipt = {"profile_digest": self.configuration.EXPECTED_PROFILE,
                   "main_sha256": self.configuration.EXPECTED_MAIN,
                   "automatic_queue_dispatch": False, "status": "ALREADY_PREPARED"}
        for patcher in (patch.object(self.configuration.preparation, "owner_guard"),
                        patch.object(self.configuration.preparation, "EXPECTED_WORKSPACE", self.workspace),
                        patch.object(self.configuration.preparation, "prepare", return_value=receipt),
                        patch.object(self.configuration, "TOKEN_FILE", self.token)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_r9_and_r16_1_bindings_upgrade_with_original_bytes_backed_up(self):
        config = self.configuration
        path = self.workspace / "browser_bridge.json"
        for main in config.KNOWN_PREVIOUS:
            with self.subTest(main=main):
                previous = {"schema": config.CONFIG_SCHEMA, "url": config.ORIGIN,
                            "token_file": str(self.token), "profile_sha256": main}
                raw = (json.dumps(previous, indent=2).replace("\n", "\r\n") + "\r\n").encode()
                path.write_bytes(raw)
                plan = config.configure(self.workspace, upgrade_known=True)
                self.assertEqual(plan["status"], "UPGRADE_KNOWN_PLANNED")
                self.assertEqual(path.read_bytes(), raw)
                result = config.configure(self.workspace, apply=True, upgrade_known=True)
                self.assertEqual(result["status"], "UPGRADED_KNOWN_PROFILE")
                self.assertEqual(Path(result["backup_path"]).read_bytes(), raw)
                self.assertTrue(Path(result["backup_path"]).name.startswith("browser_bridge.pre-r16_5_1."))
                self.assertEqual(json.loads(path.read_text())["profile_sha256"], config.EXPECTED_MAIN)
                self.assertEqual(config.configure(self.workspace, apply=True, upgrade_known=True)["status"], "ALREADY_CONFIGURED")
        custom = {"schema": config.CONFIG_SCHEMA, "url": config.ORIGIN, "token_file": str(self.token),
                  "profile_sha256": config.PREVIOUS_R9_3_MAIN, "custom": True}
        raw = json.dumps(custom).encode()
        path.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, "CONFIGURATION_CONFLICT"):
            config.configure(self.workspace, apply=True, upgrade_known=True)
        self.assertEqual(path.read_bytes(), raw)

    def test_known_r16_1_preparation_repoints_without_changing_old_immutable_copy(self):
        builder = load("background_prepared_builder", TOOLS / "build_scoped_browser_r16_5_1.py")
        source = self.workspace.parent / "source"
        source.mkdir()
        old_files = {"src/main.cjs": b"original main", **{f"fixture/{i}": str(i).encode() for i in range(44)}}
        hashes = {name: builder.sha(data) for name, data in old_files.items()}
        digest = builder.sha(builder.canonical({"schema": builder.SCHEMA, "source_pin_sha256": builder.PIN_SHA,
            "files": hashes, "electron_sha256": builder.ELECTRON_SHA}).encode())
        old_target = self.workspace / "runtime/browser_bridge" / digest[:24] / "browser_broker"
        for name, data in old_files.items():
            file = old_target / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        previous = {"schema": builder.SCHEMA, "profile_digest": digest, "main_sha256": hashes["src/main.cjs"],
            "source_pin_sha256": builder.PIN_SHA, "source_root": str(source), "electron_sha256": builder.ELECTRON_SHA,
            "copy_root": str(old_target), "file_count": 45, "files": hashes, "automatic_queue_dispatch": False}
        pointer = self.workspace / "runtime/browser_bridge/prepared.json"
        pointer.write_text(json.dumps(previous))
        new_target = self.workspace / "runtime/browser_bridge/new/browser_broker"
        new_files = {"src/main.cjs": b"new hidden main"}
        receipt = {"profile_digest": "new", "copy_root": str(new_target),
                   "files": {name: builder.sha(data) for name, data in new_files.items()}}
        with patch.object(builder, "owner_guard"), \
             patch.object(builder, "EXPECTED_WORKSPACE", self.workspace), \
             patch.object(builder, "EXPECTED_SOURCE", source), \
             patch.object(builder, "PREDECESSOR_R9_3_PROFILE", digest), \
             patch.object(builder, "PREDECESSOR_R9_3_MAIN", hashes["src/main.cjs"]), \
             patch.object(builder, "control_port_open", return_value=False), \
             patch.object(builder, "desired", return_value=(new_target, new_files, receipt)):
            result = builder.prepare(self.workspace, apply=True)
        self.assertEqual(result["status"], "UPDATED_PREPARED_FROM_R9_3_R16_1")
        self.assertEqual(json.loads(pointer.read_text()), receipt)
        builder.verify_copy(old_target, hashes)


if __name__ == "__main__":
    unittest.main()
