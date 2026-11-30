"""Identity, freshness, observation and source-boundary behavior of self-modeling."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.model import normalize_workspace, validate_workspace
from lion_studio.self_model import (SelfModel, audit_component_coverage,
                                    definition_id, load_component_catalog)
from lion_studio.store import ConflictError, Store, digest
from lion_studio.workspace_db import connect_workspace


class SelfModelR13Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "source"
        self.workspace = Path(self.temp.name) / "workspace"
        self.root.mkdir()
        catalog = load_component_catalog()
        selected = {"ui:studio.shell", "ui:studio.scene", "ui:studio.inspector"}
        catalog["items"] = [item for item in catalog["items"] if item["component_id"] in selected]
        self.catalog_path = self.root / "ui_components.json"
        self.catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
        for item in catalog["items"]:
            for source in item["source_refs"]:
                path = self.root / source["path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("# bounded fixture source: " + source["path"] + "\n", encoding="utf-8")
        self.clock = [10.0]
        self.registry = ArtifactRegistry(self.workspace)
        self.store = Store(self.workspace)
        self.model = SelfModel(self.workspace, self.root, self.registry,
                               catalog_path=self.catalog_path, clock=lambda: self.clock[0], store=self.store)

    def report(self, *, project="p1", epoch="epoch-1", mount="scene-1", mounted=True, visible=True):
        return self.model.report_instances({"session_id": "browser-session-1", "project_id": project,
                                            "mount_epoch": epoch, "instances": [{"component_id": "ui:studio.scene",
                                            "mount_id": mount, "mounted": mounted, "visible": visible}]})["items"][0]

    def test_catalog_is_single_definition_and_labels_locators_do_not_define_identity(self):
        before = self.model.catalog()["items"]
        catalog = json.loads(self.catalog_path.read_text())
        scene = next(item for item in catalog["items"] if item["component_id"] == "ui:studio.scene")
        scene["name"] = "Scène traduite"
        scene["selectors"] = ["#scene-in-new-layout"]
        catalog["items"].reverse()
        self.catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
        after = self.model.catalog()["items"]
        self.assertEqual({item["component_id"]: item["definition_id"] for item in before},
                         {item["component_id"]: item["definition_id"] for item in after})
        # A visual task must see the actual shared presentation sources, and
        # a later source edit must refresh its pin without inventing a new UI.
        subject = self.model.subject("ui:studio.scene")
        theme_path = "src/lion_studio/web/studio-theme.css"
        pins = {source["path"]: source for source in subject["sources"]}
        self.assertEqual("SOURCE_SNAPSHOT", pins[theme_path]["status"])
        self.assertEqual("implementation", pins[theme_path]["role"])
        (self.root / theme_path).write_text(":root {--lion-accent: #6bd9dc;}\n")
        refreshed = self.model.subject("ui:studio.scene")
        new_pin = next(source for source in refreshed["sources"] if source["path"] == theme_path)
        self.assertNotEqual(pins[theme_path]["sha256"], new_pin["sha256"])
        self.assertEqual(subject["core"]["identity"], refreshed["core"]["identity"])

    def test_ten_projection_requests_reuse_ids_without_creating_or_saving_operator_projects(self):
        projects = self.store.list_projects()
        first = self.model.project("ui:studio.scene")
        ids = {item["id"] for item in first["project"]["artifacts"]}
        count = self.registry.summary()["total"]
        for _ in range(10):
            result = self.model.project("ui:studio.scene")
            self.assertEqual(ids, {item["id"] for item in result["project"]["artifacts"]})
            self.assertEqual(count, self.registry.summary()["total"])
            self.assertFalse(result["operator_project_modified"])
            self.assertTrue(result["project"]["metadata"]["self_model"]["transient"])
            self.assertFalse([issue for issue in validate_workspace(result["project"]) if issue["severity"] == "error"])
        self.assertEqual(projects, self.store.list_projects())

    def test_ui_element_focus_reaches_perception_and_projection_without_new_identity(self):
        from lion_studio.problem_selection import from_subject, perception
        revision = next(x for x in load_component_catalog(self.catalog_path)['items'] if x['component_id']=='ui:studio.scene')['definition_revision']
        element={'component_id':'ui:studio.scene','definition_revision':revision,'tag':'button','locator':'#one','label':'Pierwszy'}
        context={'project_id':'operator','ui_element':element}
        first=self.model.subject('ui:studio.scene',context)
        packet=from_subject(first,'CONFIGURATION')
        second=self.model.subject('ui:studio.scene',{'project_id':'operator','ui_element':{**element,'locator':'#two'}})
        self.assertEqual(first['identity_ref'],second['identity_ref'])
        self.assertNotEqual(first['context_digest'],second['context_digest'])
        self.assertEqual('#one',perception({'bound_subject':packet})['ui_element']['locator'])
        self.assertEqual('CLIENT_REPORTED_UI_ELEMENT',packet['core']['ui_element']['basis'])
        projected=self.model.project('ui:studio.scene',context)
        focus=next(x for x in projected['project']['artifacts'] if x['id']==projected['focus_id'])
        self.assertEqual('#one',focus['metadata']['self_model']['subject_context']['ui_element']['locator'])

    def test_ui_element_rejects_form_values_wrong_component_and_stale_definition(self):
        revision = next(x for x in load_component_catalog(self.catalog_path)['items'] if x['component_id']=='ui:studio.scene')['definition_revision']
        element={'component_id':'ui:studio.scene','definition_revision':revision,'tag':'input','locator':'#field'}
        for changes,error in [({'value':'FORM_VALUE_MUST_NOT_ENTER_CONTEXT'},'UI_ELEMENT_FIELDS'),
                              ({'component_id':'ui:studio.inspector'},'UI_ELEMENT_COMPONENT_MISMATCH'),
                              ({'definition_revision':revision+1},'UI_ELEMENT_STALE_REVISION')]:
            with self.subTest(changes=changes),self.assertRaisesRegex((ValueError,ConflictError),error):
                self.model.subject('ui:studio.scene',{'ui_element':{**element,**changes}})

    def test_two_projects_share_definition_but_have_distinct_instance_context(self):
        a, b = self.report(), self.report(project="p2")
        self.assertNotEqual(a["instance_id"], b["instance_id"])
        self.assertEqual(a["definition_id"], b["definition_id"])
        first = self.model.subject("ui:studio.scene", {"project_id": "p1"})
        second = self.model.subject("ui:studio.scene", {"project_id": "p2"})
        self.assertEqual([a["instance_id"]], [i["instance_id"] for i in first["instances"]])
        self.assertEqual([b["instance_id"]], [i["instance_id"] for i in second["instances"]])
        self.assertNotEqual(first["context_digest"], second["context_digest"])
        projected = self.model.project("ui:studio.scene", {"project_id": "p1", "instance_ref": a["instance_id"]})
        self.assertEqual(a["instance_id"], projected["focus_id"])
        self.assertEqual(1, sum(n["kind"] == "ui_component_instance" for n in projected["project"]["artifacts"]))
        self.assertTrue(any(e["metadata"].get("role") == "REPRESENTS" for e in projected["project"]["relations"]))

    def test_visibility_mount_evidence_and_execution_are_independent_and_expire(self):
        self.assertEqual("UNKNOWN", self.model.subject("ui:studio.scene")["core"]["execution"])
        item = self.report(visible=False)
        self.assertEqual("UNKNOWN", item["execution"])
        self.assertEqual("HIDDEN", item["visibility"])
        self.assertEqual("CLIENT_REPORTED_INSTANCE", item["materialization"])
        self.clock[0] += 46
        instance = self.model.subject("ui:studio.scene")["instances"][0]
        self.assertEqual("EXPIRED", instance["currentness"])
        self.assertEqual("UNKNOWN", instance["visibility"])
        self.assertEqual("UNKNOWN", instance["execution"])
        self.assertEqual("UNKNOWN", self.model.subject("ui:studio.scene")["core"]["visibility"])

    def test_unmount_new_epoch_and_restart_cannot_claim_old_instance_is_running(self):
        old = self.report()
        new = self.report(epoch="epoch-2", mount="scene-2")
        self.assertNotEqual(old["instance_id"], new["instance_id"])
        old_read = self.model.subject({"kind": "UI_INSTANCE", "id": old["instance_id"]})["instances"][0]
        self.assertEqual("UNMOUNTED", old_read["currentness"])
        model = SelfModel(self.workspace, self.root, self.registry, catalog_path=self.catalog_path, store=self.store)
        self.assertEqual([], model.subject("ui:studio.scene")["instances"])
        self.assertEqual("UNKNOWN", model.subject("ui:studio.scene")["core"]["execution"])

    def test_report_validation_is_atomic_and_does_not_accept_server_execution_claim(self):
        payload = {"session_id": "s", "project_id": "p", "mount_epoch": "e", "instances": [
            {"component_id": "ui:studio.scene", "mount_id": "a", "mounted": True, "visible": True},
            {"component_id": "ui:does-not-exist", "mount_id": "b", "mounted": True, "visible": True}]}
        with self.assertRaises(ValueError):
            self.model.report_instances(payload)
        self.assertEqual([], self.model.subject("ui:studio.scene")["instances"])
        payload["instances"] = [{"component_id": "ui:studio.scene", "mount_id": "a", "mounted": True, "visible": True, "execution": "RUNNING"}]
        with self.assertRaises(ValueError):
            self.model.report_instances(payload)

    def test_consumer_change_invalidates_help_context_without_changing_described_source(self):
        before = self.model.subject("ui:studio.scene")
        implementation = self.root / "src/lion_studio/web/index.html"
        original = implementation.read_bytes()
        consumer = self.root / "src/lion_studio/web/renderer.js"
        consumer.write_text("// changed consumer of the scene document\n", encoding="utf-8")
        after = self.model.fresh_subject("ui:studio.scene")
        self.assertEqual(original, implementation.read_bytes())
        self.assertNotEqual(before["context_digest"], after["context_digest"])
        self.assertNotEqual(before["projection_digest"], after["projection_digest"])

    def test_pure_freshness_read_works_inside_existing_cas_write_transaction(self):
        before = self.model.subject("ui:studio.scene")
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            after = self.model.fresh_subject("ui:studio.scene")
            self.assertEqual(before["context_digest"], after["context_digest"])
            self.assertEqual(0, db.total_changes)

    def test_implementation_definition_instance_and_representation_are_not_one_id(self):
        observation = self.report()
        result = self.model.project("ui:studio.scene", {"project_id": "p1"})
        ids = {node["id"] for node in result["project"]["artifacts"]}
        self.assertIn(definition_id("ui:studio.scene"), ids)
        self.assertIn(observation["instance_id"], ids)
        self.assertTrue(any(node["kind"] == "implementation_source" for node in result["project"]["artifacts"]))
        self.assertNotIn("#canvas-wrap", ids)
        self.assertEqual(len(ids), len(result["project"]["artifacts"]))

    def test_authored_registry_override_is_preserved_instead_of_resync_overwrite(self):
        subject = self.model.subject("ui:studio.scene")
        artifact = subject["artifact"]
        edited = self.registry.put({"id": artifact["id"], "description": "Operator's own override"}, artifact["revision"])["artifact"]
        with self.assertRaisesRegex(ConflictError, "AUTHORED_OVERRIDE_PRESERVED"):
            self.model.subject("ui:studio.scene")
        self.assertEqual(edited["description"], self.registry.get(artifact["id"])["artifact"]["description"])

    def test_mount_churn_evicts_ended_leases_before_refusing_fresh_observations(self):
        first = self.report()
        with patch("lion_studio.self_model.MAX_INSTANCES", 4):
            for index in range(10):
                latest = self.report(epoch="epoch-" + str(index + 2), mount="scene-" + str(index + 2))
        with self.assertRaises(KeyError):
            self.model.subject({"kind": "UI_INSTANCE", "id": first["instance_id"]})
        observed = self.model.subject({"kind": "UI_INSTANCE", "id": latest["instance_id"]})
        self.assertEqual("REPORTED_FRESH", observed["instances"][0]["currentness"])

    def test_excerpt_anchor_exposes_relevant_late_function_with_honest_line_range(self):
        path = self.root / "src/lion_studio/web/renderer.js"
        path.write_text("// prefatory source\n" * 2000 + "function renderActualComponent() { return 'the scoped body'; }\n", encoding="utf-8")
        source = self.model._source("src/lion_studio/web/renderer.js", anchor="function renderActualComponent")
        self.assertTrue(source["excerpt_anchor_found"])
        self.assertGreater(source["snippet_line_start"], 1900)
        self.assertIn("function renderActualComponent", source["snippet"])
        self.assertTrue(source["snippet_truncated"])

    def test_secret_paths_links_and_literals_never_enter_source_bundle(self):
        for name in ("credentials.json", "tokens.json", "api_keys.json", "secret.key", ".env", "workspace/state.json", "../private.py", "/etc/passwd", "src\\bad.py"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.model._source(name)
        source = self.root / "src/lion_studio/web/renderer.js"
        source.write_text('password="private-password"\nrefresh_token="private-refresh"\napi_key="sk-proj-1234567890123456789"\n', encoding="utf-8")
        result = self.model._source("src/lion_studio/web/renderer.js")
        self.assertNotIn("private-password", result["snippet"])
        self.assertNotIn("private-refresh", result["snippet"])
        self.assertNotIn("sk-proj-1234567890123456789", result["snippet"])
        if hasattr(Path, "symlink_to"):
            outside = Path(self.temp.name) / "private.py"
            outside.write_text("private outside bytes", encoding="utf-8")
            link = self.root / "src/lion_studio/leak.py"
            link.symlink_to(outside)
            self.assertEqual("LINK_NOT_READ", self.model._source("src/lion_studio/leak.py")["status"])

    def _project(self):
        return normalize_workspace({"project_id": "operator-project", "name": "Operator", "revision": 1,
                 "artifacts": [{"id": "a", "name": "Producer", "revision": 1, "position": [0, 0, 0],
                                "sources": [{"path": "src/lion_studio/web/index.html"}]},
                               {"id": "b", "name": "Consumer", "revision": 1, "position": [0, 3, 0],
                                "sources": [{"path": "src/lion_studio/web/renderer.js"}]}],
                 "relations": [{"id": "ab", "kind": "related_to", "source": {"artifact_id": "a"}, "target": {"artifact_id": "b"}}]})

    def test_project_subject_includes_consumers_outside_containment_and_bounds_draft(self):
        project = self._project()
        ref = {"kind": "ARTIFACT", "id": "a", "revision": 1, "project_id": project["project_id"]}
        context = {"project": project}
        result = self.model.subject(ref, context)
        self.assertEqual("CLIENT_DRAFT_NOT_PERSISTED", result["coverage"]["scope"])
        self.assertEqual(["b"], [item["id"] for item in result["dependencies"]])
        self.assertIn("src/lion_studio/web/renderer.js", [source["path"] for source in result["sources"]])
        self.assertEqual([], self.store.list_projects())
        ref["revision"] = 7
        with self.assertRaises(ConflictError):
            self.model.subject(ref, context)

    def test_pure_visual_move_and_render_context_do_not_invalidate_function_digest(self):
        project = self._project()
        ref = {"kind": "ARTIFACT", "id": "a", "project_id": project["project_id"]}
        before = self.model.subject(ref, {"project": project, "position": [1, 2, 3]})
        moved = deepcopy(project)
        moved["artifacts"][1].update(position=[100, 20, 0], revision=2)
        moved["artifacts"][0].update(position=[200, 30, 1], revision=2)
        after = self.model.subject(ref, {"project": moved, "position": [9, 4, 1]})
        self.assertEqual(before["context_digest"], after["context_digest"])
        moved["artifacts"][1]["description"] = "A semantically changed consumer contract"
        self.assertNotEqual(after["context_digest"], self.model.subject(ref, {"project": moved})["context_digest"])

    def test_registry_help_uses_existing_artifact_and_real_neighbor_sources(self):
        a = self.registry.put({"id": "registry-a", "name": "A", "kind": "component", "sources": [{"path": "src/lion_studio/web/index.html"}]})["artifact"]
        b = self.registry.put({"id": "registry-b", "name": "B", "kind": "component", "sources": [{"path": "src/lion_studio/web/renderer.js"}]})["artifact"]
        self.registry.link({"id": "registry-ab", "source": a["id"], "target": b["id"], "kind": "related_to"})
        subject = self.model.subject("registry-a")
        self.assertEqual(a["id"], subject["artifact"]["id"])
        self.assertEqual(2, len(subject["sources"]))
        self.assertEqual(1, len(subject["relations"]))

    def _data_folder(self):
        folder = self.root / "src/lion_studio/data"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "one.json").write_text('{"meaning":"safe data"}', encoding="utf-8")
        (self.root / "src/lion_studio/reader.py").write_text('DATA_NAME = "one.json"\ndef load_data():\n    return DATA_NAME\n', encoding="utf-8")
        return folder

    def test_source_file_reuses_implementation_identity_and_projects_real_context_relations(self):
        self.model.subject("ui:studio.scene")
        ref = {"kind": "SOURCE_FILE", "id": "src/lion_studio/web/index.html"}
        source = self.model.subject(ref)
        scene = self.model.subject("ui:studio.scene")
        view = self.model.project(ref)
        implementation = next(node for node in self.model.project("ui:studio.scene")["project"]["artifacts"] if node["kind"] == "implementation_source" and node["name"] == "index.html")
        self.assertEqual(implementation["id"], source["artifact"]["id"])
        self.assertNotEqual(scene["artifact"]["id"], source["artifact"]["id"])
        self.assertGreater(len(view["project"]["relations"]), 0)
        self.assertEqual("UNKNOWN", source["core"]["execution"])
        self.assertEqual([], self.store.list_projects())

    def test_directory_help_omits_secrets_links_and_pins_safe_manifest_only(self):
        folder = self._data_folder()
        (folder / "tokens.json").write_text('{"token":"private-token-bytes"}')
        outside = Path(self.temp.name) / "outside.py"
        outside.write_text("private-outside-bytes")
        (folder / "outside.py").symlink_to(outside)
        os.link(outside, folder / "hardlinked.py")
        subject = self.model.subject({"kind": "SOURCE_DIRECTORY", "id": "src/lion_studio/data"})
        manifest = subject["artifact"]["payload"]["manifest"]
        self.assertEqual(["src/lion_studio/data/one.json"], [entry["path"] for entry in manifest["entries"] if entry["kind"] == "file"])
        serialized = json.dumps(subject)
        self.assertNotIn("private-token-bytes", serialized)
        self.assertNotIn("private-outside-bytes", serialized)
        self.assertEqual(3, len(manifest["omissions"]))
        self.assertEqual("PARTIAL", subject["coverage"]["status"])
        self.assertEqual("BOUNDED_MANIFEST_SHA256", subject["sources"][0]["digest_kind"])
        for ref in ({"kind": "SOURCE_FILE", "id": "src/lion_studio/data/tokens.json"},
                    {"kind": "SOURCE_DIRECTORY", "id": "../outside"},
                    {"kind": "SOURCE_FILE", "id": "src/lion_studio/data/outside.py"},
                    {"kind": "SOURCE_FILE", "id": "src/lion_studio/data/hardlinked.py"}):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                self.model.subject(ref)

    def test_data_consumer_change_invalidates_context_without_mutating_data_and_pure_cas_read(self):
        folder = self._data_folder()
        ref = {"kind": "SOURCE_DIRECTORY", "id": "src/lion_studio/data"}
        before = self.model.subject(ref)
        self.assertTrue(any(source["path"] == "src/lion_studio/reader.py" for source in before["sources"]))
        original = (folder / "one.json").read_bytes()
        (self.root / "src/lion_studio/reader.py").write_text('DATA_NAME = "one.json"\ndef load_data():\n    return {"wrapped": DATA_NAME}\n')
        with connect_workspace(self.workspace) as db:
            db.execute("BEGIN IMMEDIATE")
            after = self.model.fresh_subject(ref)
            self.assertEqual(0, db.total_changes)
        self.assertEqual(original, (folder / "one.json").read_bytes())
        self.assertEqual(before["ref"]["digest"], after["ref"]["digest"])
        self.assertNotEqual(before["context_digest"], after["context_digest"])
        with connect_workspace(self.workspace) as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertFalse(any(name.startswith("source_workspace_") for name in tables))

    def test_directory_snapshot_is_bounded_and_repeated_projection_has_stable_identity(self):
        folder = self._data_folder()
        for index in range(70):
            (folder / f"safe-{index:03}.json").write_text('{"value":1}')
        ref = {"kind": "SOURCE_DIRECTORY", "id": "src/lion_studio/data"}
        first = self.model.project(ref)
        second = self.model.project(ref)
        self.assertEqual(first["focus_id"], second["focus_id"])
        self.assertEqual(first["project"]["project_id"], second["project"]["project_id"])
        self.assertLessEqual(first["subject"]["coverage"]["files_read"], 64)
        self.assertTrue(first["subject"]["coverage"]["truncated"])
        self.assertTrue(first["project"]["metadata"]["self_model"]["transient"])

    def test_source_root_directory_has_nonempty_typed_reference(self):
        self._data_folder()
        subject = self.model.subject({"kind": "SOURCE_DIRECTORY", "id": ""})
        self.assertEqual(".", subject["ref"]["id"])
        self.assertEqual("SOURCE_DIRECTORY", subject["ref"]["kind"])

    def test_source_projection_help_roundtrip_preserves_typed_subject_and_context(self):
        self._data_folder()
        for kind, path in (("SOURCE_FILE", "src/lion_studio/data/one.json"),
                           ("SOURCE_DIRECTORY", "src/lion_studio/data")):
            with self.subTest(kind=kind):
                context = {"project_id": "operator-project"}
                before = self.model.subject({"kind": kind, "id": path}, context)
                projection = self.model.project({"kind": kind, "id": path}, context)
                node = next(n for n in projection["project"]["artifacts"] if n["id"] == projection["focus_id"])
                pin = node["metadata"]["self_model"]
                self.assertEqual({"kind": kind, "id": path}, pin["source_ref"])
                self.assertEqual(context, pin["subject_context"])
                # This is what a pointed scene object supplies. Resolution must
                # reach the source owner, not treat a manifest as an old draft.
                roundtrip = self.model.subject({"kind": "ARTIFACT", "id": node["id"], "revision": node["revision"], "project_id": projection["project"]["project_id"]},
                                               {**context, "project": projection["project"]})
                self.assertEqual(before["ref"]["kind"], roundtrip["ref"]["kind"])
                self.assertEqual(before["identity_ref"], roundtrip["identity_ref"])
                self.assertEqual(before["context_digest"], roundtrip["context_digest"])


class CatalogCoverageR13Tests(unittest.TestCase):
    def test_current_significant_boundaries_and_known_tabs_have_one_catalog(self):
        root = Path(__file__).resolve().parents[1]
        result = audit_component_coverage(root)
        self.assertEqual([], result["unmapped"])
        catalog = load_component_catalog()
        ids = {item["component_id"] for item in catalog["items"]}
        self.assertGreaterEqual(len(ids), 140)
        required = {"ui:self.help", "ui:self.actions", "ui:self.localizer", "ui:source.history",
                    "ui:deck.lpcl", "ui:backend.function.editor", "ui:backend.binding.rag",
                    "ui:registry.detail.versions", "ui:architecture.process-output"}
        self.assertTrue(required <= ids)

    def test_controlled_new_section_and_deck_tab_omission_is_detected(self):
        with tempfile.TemporaryDirectory() as name:
            web = Path(name) / "src/lion_studio/web"
            web.mkdir(parents=True)
            (web / "index.html").write_text('<section id="new-semantic-section"></section>')
            (web / "new.js").write_text("el('section', {id: 'new-dynamic-panel'});\nconst el = {'data-lion-component': 'ui:omitted-section'};")
            (web / "control-deck.js").write_text("const tabs = [['holomosaic','Broker'],['new-capability','New']];")
            result = audit_component_coverage(Path(name))
            self.assertEqual("FAIL", result["status"])
            self.assertEqual({"SEMANTIC_HTML_SECTION_WITHOUT_BINDING", "SEMANTIC_JS_SECTION_WITHOUT_BINDING", "ANNOTATION_WITHOUT_DEFINITION", "TAB_WITHOUT_DEFINITION"}, {x["reason"] for x in result["unmapped"]})


if __name__ == "__main__":
    unittest.main()
