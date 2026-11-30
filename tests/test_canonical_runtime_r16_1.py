"""Existing configuration owners composed behind a controlled browser boundary."""
from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lion_studio import canonical_runtime as runtime
from lion_studio import runtime_bootstrap as bootstrap
from lion_studio.service_supervisor import ServiceSupervisor

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ExistingRuntimePreparationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="canonical-prepare-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.source, self.workspace = self.base / "source", self.base / "workspace"
        self.source.mkdir()
        script = self.source / "fixture.py"
        script.write_text("# source only; never executed\n", encoding="utf-8")
        interpreter = self.source / ("python.exe" if sys.platform == "win32" else "python")
        shutil.copyfile(Path(sys.executable).resolve(), interpreter)
        services = [{"id": name, "health_url": "http://127.0.0.1:%d/health" % (index + 1)}
                    for index, name in enumerate(runtime.ORIGINS)]
        services[2]["start"] = {"kind": "external_python", "allowed_root": "${source_root}",
            "script": "${source_root}/fixture.py", "script_sha256": sha(script),
            "interpreter": str(interpreter), "interpreter_sha256": "CAPTURE_AT_CONFIGURE",
            "source_manifest": [{"path": "fixture.py", "sha256": sha(script)}]}
        self.profile = {"schema": bootstrap.SCHEMA, "profile_id": "moon-pr456-r16_9_1",
            "owner_identity": bootstrap.current_identity(), "host_name": socket.gethostname(), "enabled": True,
            "autostart": {"enabled": False, "service_ids": list(runtime.ORIGINS)},
            "attestation": {"studio_release": "R16.9.1"}, "services": services}
        old = deepcopy(self.profile)
        old["profile_id"] = "moon-pr456-r9_2"
        old["attestation"]["studio_release"] = "R9.2"
        folder = self.source / "configs"
        folder.mkdir()
        old_file, new_file = folder / "old.json", self.source / runtime.TEMPLATE
        old_file.write_text(json.dumps(old), encoding="utf-8")
        new_file.write_text(json.dumps(self.profile), encoding="utf-8")
        self.patchers = [patch.object(runtime, "TEMPLATE_SHA256", sha(new_file)),
            patch.object(bootstrap, "KNOWN_ADDITIONAL_PREDECESSORS", (("configs/old.json", sha(old_file)),))]
        # This fixture models one owner. A fresh file created by SYSTEM can
        # inherit the Administrators owner on Windows, unlike a POSIX temp
        # file. Keep the metadata double confined to this generated fixture;
        # production files and the actual process identity remain untouched.
        fixture_owner = deepcopy(self.profile["owner_identity"])
        real_file_owner = bootstrap._file_owner_identity
        def fixture_file_owner(path):
            if Path(path).resolve().is_relative_to(self.base):
                return deepcopy(fixture_owner)
            return real_file_owner(path)
        self.patchers.append(patch.object(bootstrap, "_file_owner_identity", side_effect=fixture_file_owner))
        for item in self.patchers:
            item.start(); self.addCleanup(item.stop)
        bootstrap.configure_runtime(old, self.workspace, self.source)
        spec = importlib.util.spec_from_file_location("canonical_runtime_test_browser_configuration", ROOT / "tools/configure_browser_bridge_r16_5_1.py")
        self.helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.helper)
        self.token = self.base / "existing-token"
        self.token.write_text("TEST_PRIVATE_VALUE_MUST_NOT_BE_READ", encoding="utf-8")
        self.prepared, self.prepare_calls = False, []
        def prepare(workspace, apply=False):
            self.assertEqual(Path(workspace), self.workspace)
            self.prepare_calls.append(apply)
            status = "ALREADY_PREPARED" if self.prepared else "UPDATE_PREPARED_FROM_R9"
            if apply:
                self.prepared = True
                status = "UPDATED_PREPARED_FROM_R9"
            return {"profile_digest": self.helper.EXPECTED_PROFILE,
                "main_sha256": self.helper.EXPECTED_MAIN, "automatic_queue_dispatch": False, "status": status}
        self.browser_patches = [patch.object(runtime, "_browser_configuration", return_value=self.helper),
            patch.object(self.helper.preparation, "owner_guard"),
            patch.object(self.helper.preparation, "EXPECTED_WORKSPACE", self.workspace),
            patch.object(self.helper.preparation, "prepare", side_effect=prepare),
            patch.object(self.helper, "TOKEN_FILE", self.token)]
        for item in self.browser_patches:
            item.start(); self.addCleanup(item.stop)
        self.browser_path = self.workspace / "browser_bridge.json"
        self.browser_path.write_bytes((json.dumps({"schema": self.helper.CONFIG_SCHEMA,
            "url": self.helper.ORIGIN, "token_file": str(self.token),
            "profile_sha256": self.helper.PREVIOUS_MAIN}, indent=2).replace("\n", "\r\n") + "\r\n").encode())

    def snapshot(self):
        return {path.relative_to(self.workspace).as_posix(): path.read_bytes()
                for path in self.workspace.rglob("*") if path.is_file()}

    def test_preflight_is_readonly_and_does_not_prepare_or_launch(self):
        before = self.snapshot()
        result = runtime.prepare_existing_stack(self.workspace, self.source)
        self.assertEqual(result["status"], "PLANNED", result)
        self.assertFalse(result["ready_to_start"])
        self.assertFalse(result["launch_performed"])
        self.assertEqual(result["external_send_count"], 0)
        self.assertEqual(result["applied_steps"], [])
        self.assertNotIn(True, self.prepare_calls)
        self.assertEqual(self.snapshot(), before)

    def test_exact_known_profiles_upgrade_with_original_backups_and_repeat_noop(self):
        before = self.snapshot()
        result = runtime.prepare_existing_stack(self.workspace, self.source, apply=True)
        self.assertEqual(result["status"], "PREPARED", result)
        self.assertEqual([step["step"] for step in result["applied_steps"]],
            ["browser_preparation", "browser_configuration", "runtime_configuration"])
        self.assertEqual(json.loads(self.browser_path.read_text())["profile_sha256"], self.helper.EXPECTED_MAIN)
        self.assertEqual(json.loads((self.workspace / bootstrap.PROFILE_NAME).read_text())["profile_id"], "moon-pr456-r16_9_1")
        backups = [path.read_bytes() for path in self.workspace.glob("*.pre-*.json")]
        self.assertIn(before["browser_bridge.json"], backups)
        self.assertIn(before[bootstrap.PROFILE_NAME], backups)
        after = self.snapshot()
        self.prepare_calls.clear()
        again = runtime.prepare_existing_stack(self.workspace, self.source, apply=True)
        self.assertEqual(again["status"], "ALREADY_PREPARED", again)
        self.assertNotIn(True, self.prepare_calls)
        self.assertEqual(self.snapshot(), after)

    def test_custom_runtime_profile_blocks_every_mutation(self):
        path = self.workspace / bootstrap.PROFILE_NAME
        value = json.loads(path.read_text()); value["autostart"]["enabled"] = True
        path.write_text(json.dumps(value), encoding="utf-8")
        before = self.snapshot()
        result = runtime.prepare_existing_stack(self.workspace, self.source, apply=True)
        self.assertEqual(result["status"], "BLOCKED", result)
        self.assertEqual(result["stage"], "runtime_configuration_plan")
        self.assertEqual(self.prepare_calls, [])
        self.assertEqual(self.snapshot(), before)

    def test_each_exact_r9_owner_profile_migrates_to_current_release_with_named_backup(self):
        for release in ("R9", "R9.2", "R9.3", "R16.1", "R16.6.4", "R16.7"):
            with self.subTest(release=release):
                predecessor = deepcopy(self.profile)
                predecessor["profile_id"] = "known-" + release.lower().replace(".", "_")
                predecessor["attestation"]["studio_release"] = release
                path = self.source / "configs/predecessor.json"
                path.write_text(json.dumps(predecessor), encoding="utf-8")
                pin = ("configs/predecessor.json", sha(path))
                bootstrap.configure_runtime(predecessor, self.workspace, self.source, replace_existing=True)
                destination = self.workspace / bootstrap.PROFILE_NAME
                before = destination.read_bytes()
                missing = ("configs/not-this-predecessor.json", "0" * 64)
                with patch.object(bootstrap, "KNOWN_ADDITIONAL_PREDECESSORS", (pin,) if release in ("R9", "R9.2") else ()), \
                     patch.object(bootstrap, "KNOWN_R16_1_PREDECESSOR", pin if release == "R9.3" else missing), \
                     patch.object(bootstrap, "KNOWN_R16_2_PREDECESSOR", pin if release == "R16.1" else missing), \
                     patch.object(bootstrap, "KNOWN_R16_7_PREDECESSOR", pin if release == "R16.6.4" else missing), \
                     patch.object(bootstrap, "KNOWN_R16_7_3_PREDECESSOR", pin if release == "R16.7" else missing):
                    result = runtime.prepare_existing_stack(self.workspace, self.source, apply=True)
                self.assertEqual(result["status"], "PREPARED", result)
                self.assertEqual(json.loads(destination.read_text())["profile_id"], "moon-pr456-r16_9_1")
                backup = self.workspace / ("runtime-services.pre-r16_9_1." + hashlib.sha256(before).hexdigest() + ".json")
                self.assertEqual(backup.read_bytes(), before)

    def test_exact_r16_7_7_template_is_a_known_predecessor_but_modified_copy_is_not(self):
        relative='configs/runtime-services.moon-r16_7_7.json'
        raw=(ROOT/relative).read_bytes();path=self.source/relative
        path.write_bytes(raw);existing=json.loads(raw)
        with patch.object(bootstrap,'_captured_profile',side_effect=lambda value,*args:value):
            self.assertTrue(bootstrap._known_predecessor_matches(existing,self.workspace,self.source,self.profile))
            changed=json.loads(raw);changed['enabled']=False;path.write_text(json.dumps(changed),encoding='utf-8')
            self.assertFalse(bootstrap._known_predecessor_matches(changed,self.workspace,self.source,self.profile))

    def test_r8_layout_is_not_silently_adopted_by_current_release(self):
        predecessor = deepcopy(self.profile)
        predecessor["profile_id"] = "r8-fixture"
        predecessor["attestation"]["studio_release"] = "R8.2"
        path = self.source / "configs/r8.json"
        path.write_text(json.dumps(predecessor), encoding="utf-8")
        bootstrap.configure_runtime(predecessor, self.workspace, self.source, replace_existing=True)
        before = self.snapshot()
        with patch.object(bootstrap, "KNOWN_PREDECESSOR", ("configs/r8.json", sha(path))):
            result = runtime.prepare_existing_stack(self.workspace, self.source, apply=True)
        self.assertEqual(result["status"], "BLOCKED", result)
        self.assertEqual(result["stage"], "runtime_configuration_plan")
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.prepare_calls, [])

    def test_custom_browser_binding_blocks_before_preparation(self):
        value = json.loads(self.browser_path.read_text()); value["url"] = "http://127.0.0.1:1"
        self.browser_path.write_text(json.dumps(value), encoding="utf-8")
        before = self.snapshot()
        result = runtime.prepare_existing_stack(self.workspace, self.source, apply=True)
        self.assertEqual(result["status"], "BLOCKED", result)
        self.assertEqual(result["error"], "BROWSER_CONFIGURATION_CONFLICT")
        self.assertNotIn(True, self.prepare_calls)
        self.assertEqual(self.snapshot(), before)

    def test_template_edit_never_becomes_an_automatic_profile(self):
        path = self.source / runtime.TEMPLATE
        path.write_bytes(path.read_bytes() + b"\n")
        before = self.snapshot()
        result = runtime.prepare_existing_stack(self.workspace, self.source, apply=True)
        self.assertEqual(result["error"], "RUNTIME_TEMPLATE_PIN_CHANGED")
        self.assertEqual(self.prepare_calls, [])
        self.assertEqual(self.snapshot(), before)

    def test_concurrent_custom_runtime_edit_is_preserved_after_other_owner_effects(self):
        original = self.helper.preparation.prepare
        foreign = b'{"user":"foreign concurrent setting"}\n'
        def changed(workspace, apply=False):
            value = original(workspace, apply=apply)
            if apply:
                (self.workspace / bootstrap.PROFILE_NAME).write_bytes(foreign)
            return value
        with patch.object(self.helper.preparation, "prepare", side_effect=changed):
            result = runtime.prepare_existing_stack(self.workspace, self.source, apply=True)
        self.assertEqual(result["status"], "PARTIAL_BLOCKED", result)
        self.assertEqual(result["stage"], "runtime_configuration")
        self.assertEqual(len(result["applied_steps"]), 2)
        self.assertEqual((self.workspace / bootstrap.PROFILE_NAME).read_bytes(), foreign)
        self.assertFalse(result["ready_to_start"])
        self.assertEqual(result["external_send_count"], 0)

    def test_credential_is_checked_by_metadata_only(self):
        original = Path.open
        def guarded(path, *args, **kwargs):
            if path == self.token:
                raise AssertionError("credential contents read")
            return original(path, *args, **kwargs)
        with patch.object(Path, "open", guarded):
            result = runtime.prepare_existing_stack(self.workspace, self.source, apply=True)
        self.assertEqual(result["status"], "PREPARED", result)
        self.assertNotIn("TEST_PRIVATE_VALUE", json.dumps(result))
        self.assertNotIn(str(self.token), json.dumps(result))

    def test_missing_host_profile_does_not_create_one(self):
        missing = self.base / "missing-workspace"
        result = runtime.prepare_existing_stack(missing, self.source, apply=True)
        self.assertEqual(result["error"], "RUNTIME_EXISTING_PROFILE_REQUIRED")
        self.assertFalse(missing.exists())
        self.assertEqual(self.prepare_calls, [])

    def test_owner_mismatch_is_blocked_before_browser_preparation(self):
        before = self.snapshot()
        with patch.object(bootstrap, "current_identity", return_value={"kind": "POSIX_UID", "id": "foreign"}):
            result = runtime.prepare_existing_stack(self.workspace, self.source, apply=True)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["error"], "RUNTIME_OWNER_MISMATCH")
        self.assertEqual(self.prepare_calls, [])
        self.assertEqual(self.snapshot(), before)


class CanonicalSaasColdStartTests(unittest.TestCase):
    def test_versioned_profile_has_current_start_pins_and_preserves_r9_3(self):
        profile = runtime._template(ROOT)
        self.assertEqual(profile["profile_id"], "moon-pr456-r16_9_1")
        self.assertEqual(profile["attestation"]["studio_release"], "R16.9.1")
        self.assertEqual(sha(ROOT / bootstrap.KNOWN_R16_1_PREDECESSOR[0]), bootstrap.KNOWN_R16_1_PREDECESSOR[1])
        for service in profile["services"]:
            start = service.get("start", {})
            if start.get("kind") != "external_python":
                continue
            with self.subTest(service=service["id"]):
                self.assertEqual(start["script_sha256"], sha(ROOT / start["script"].removeprefix("${source_root}/")))
                for item in start["source_manifest"]:
                    self.assertEqual(item["sha256"], sha(ROOT / item["path"]))

    def test_cold_saas_start_does_not_check_or_start_local_model(self):
        profile = runtime._template(ROOT)
        services = {item["id"]: item for item in profile["services"]}
        self.assertEqual(services["gateway"]["dependencies"], ["mission_control"])
        self.assertEqual(services["local_model"]["dependencies"], [])
        self.assertEqual(services["local_model"]["health_url"], "http://127.0.0.1:8772/health")
        old = json.loads((ROOT / bootstrap.KNOWN_R16_1_PREDECESSOR[0]).read_text())
        old_order = ServiceSupervisor._order({item["id"]: item for item in old["services"]}, list(runtime.ORIGINS))
        self.assertIn("local_model", old_order)  # the previous cold-start blocker
        healthy, checked, launched = set(), [], []
        def health(service):
            checked.append(service["id"])
            return {"connected": service["id"] in healthy, "status": "OBSERVED"}
        def launch(start):
            sid = next(key for key, service in services.items() if service.get("start") == start)
            launched.append(sid)
            healthy.add(sid)
            return SimpleNamespace(pid=90000 + len(launched), poll=lambda: None)
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "workspace"
            prepared = Path(temp) / "prepared.json"
            prepared.write_text("{}", encoding="utf-8")
            services["browser_bridge"]["start"]["require_prepared_file"] = str(prepared)
            supervisor = ServiceSupervisor(workspace, ROOT)
            with patch.object(supervisor, "_config", return_value={"services": list(services.values()), "runtime_enabled": True}), \
                 patch.object(supervisor, "_health", side_effect=health), \
                 patch.object(supervisor, "_launch", side_effect=launch):
                result = supervisor.dispatch("ensure", {"service_ids": list(runtime.ORIGINS)})
        self.assertEqual(result["status"], "READY", result)
        self.assertEqual(launched, list(runtime.ORIGINS))
        self.assertEqual([item["status"] for item in result["items"]], ["STARTED_READY"] * 4)
        self.assertNotIn("local_model", checked)
        self.assertNotIn("local_model", launched)


class CanonicalRuntimeObservationTests(unittest.TestCase):
    def test_missing_ports_are_distinguished_without_inventing_saas_readiness(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(runtime, "_listening", side_effect=lambda host, port: port == 8780):
            result = runtime.observe_existing_stack(temp)
            self.assertEqual(result["status"], "BLOCKED")
            self.assertEqual(result["missing_components"], ["mission_control", "ingress", "browser_bridge"])
            self.assertEqual(result["mcp_return_transport"]["online"], "UNKNOWN")
            self.assertEqual(result["mcp_return_transport"]["host_id"], runtime.LINUX_SENTINELX_HOST)
            self.assertEqual(list(Path(temp).iterdir()), [])

    def test_real_adapter_call_contract_and_safe_composer_observation(self):
        calls = []
        def invoke(operation, arguments):
            calls.append((operation, arguments))
            if operation == "runtime.conversations.browser-status":
                return {"result": {"status": "SCOPED_DISPATCH_READY", "protocol": "lion.canonical-saas-dispatch-once/v1",
                    "background_revision": runtime.BACKGROUND_REVISION, "readback_revision": runtime.READBACK_REVISION,
                    "source_sha256": "a" * 64, "automatic_queue_dispatch": False, "consumer_enabled": False,
                    "private_token": "TEST_PRIVATE_VALUE"}}
            return {"result": {"session_observed": "COMPOSER_OBSERVED", "transport_ready": True,
                "session_attestation": "NOT_ASSERTED", "private_cookie": "TEST_PRIVATE_VALUE"}}
        with tempfile.TemporaryDirectory() as temp, patch.object(runtime, "_listening", return_value=True):
            result = runtime.observe_existing_stack(temp, ROOT, invoke=invoke)
        self.assertEqual(result["status"], "READY", result)
        self.assertEqual(calls, [("runtime.conversations.browser-status", {}), ("runtime.browser.session.status", {})])
        self.assertEqual(result["live_saas_roundtrip"], "NOT_VERIFIED")
        self.assertNotIn("TEST_PRIVATE_VALUE", json.dumps(result))
        self.assertEqual(result["external_send_count"], 0)

    def test_listening_ports_with_login_page_are_blocked(self):
        class Adapter:
            def conversation_browser(self, operation, body):
                return {"status": "SCOPED_DISPATCH_READY", "background_revision": runtime.BACKGROUND_REVISION, "readback_revision": runtime.READBACK_REVISION}
            def browser_session(self, operation, body):
                return {"session_observed": "AUTH_OR_UI_REQUIRED", "transport_ready": True}
        with tempfile.TemporaryDirectory() as temp, patch.object(runtime, "_listening", return_value=True):
            result = runtime.observe_existing_stack(temp, runtime=Adapter())
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["reason"], "CANONICAL_SESSION_NOT_OBSERVED")


if __name__ == "__main__":
    unittest.main()

class CurrentRuntimeMigrationTests(unittest.TestCase):
    def test_current_predecessor_template_remains_immutable_and_pinned(self):
        relative,expected=bootstrap.KNOWN_R16_7_3_PREDECESSOR
        self.assertEqual(sha(ROOT/relative),expected)
        self.assertEqual(json.loads((ROOT/relative).read_text())['profile_id'],'moon-pr456-r16_7')
        self.assertNotEqual(relative,runtime.TEMPLATE)
