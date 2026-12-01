"""Simulate a selected, source-bound launcher through the shipped browser interface."""
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import shutil
from threading import Thread
import unittest

from lion_studio.seeds import new_project
from lion_studio.server import StudioHTTPServer
from test_studio_self_workspace_r7 import SourceFixture

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright unavailable")
class SourceProcessSimulationBrowserTests(SourceFixture):
    def test_selected_boundary_launcher_receipt_playback_and_export(self):
        launcher = Path(__file__).resolve().parents[1] / "run_studio.py"
        source = self.root / launcher.name
        source.write_bytes(launcher.read_bytes())
        expected_digest = sha256(source.read_bytes()).hexdigest()
        self.put("src/consumer.py", "import run_studio\n")
        server = StudioHTTPServer(("127.0.0.1", 0), self.workspace, source_root=self.root)
        demo = server.store.create(new_project("demo"))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        with sync_playwright() as driver:
            executable = os.environ.get("CHROMIUM_EXECUTABLE") or shutil.which("chromium") or driver.chromium.executable_path
            if not Path(executable).is_file():
                self.skipTest("Chromium unavailable")
            with driver.chromium.launch(executable_path=executable) as browser:
                page = browser.new_page(viewport={"width": 1800, "height": 1000}, reduced_motion="reduce")
                # The local test supplies startup qualification only. Source reads, routing,
                # simulation, export and browser playback all run their normal implementations.
                page.route("**/api/supervision/session", lambda r: r.fulfill(json={"token": server.token}))
                page.route("**/api/supervision", lambda r: r.fulfill(json={
                    "run_id": "simulation-test", "state": "READY", "components": [
                        {"id": "studio", "status": "PASS", "summary": "fixture", "evidence": {}}]}))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                expect(page.locator("#live-status")).to_have_attribute("data-generation", re.compile(r"^[1-9]\d*$"))
                file_node = page.locator("#tree .tree-node").filter(has_text=launcher.name)
                canonical_id = file_node.get_attribute("data-id")
                # Opening the importing directory creates a real graph boundary for
                # its external dependency. The selected display ID is not a file ID.
                page.get_by_role("button", name="Wejdź do src", exact=True).click()
                boundary = page.locator("button.scene-annotation").filter(has_text="↗ run_studio.py")
                boundary.click()
                selected = boundary.get_attribute("data-annotation-for")
                self.assertTrue(selected.startswith("scope-boundary:"))
                self.assertNotEqual(selected, canonical_id)
                self.assertEqual(page.evaluate("LionStudio.state.selection.id"), selected)
                project_id = page.evaluate("LionStudio.state.project.project_id")
                events = server.store.events(project_id)
                page.locator('[data-action="toggle-console"]').click()
                self.assertIn("console-collapsed", page.locator("#studio").get_attribute("class").split())

                with page.expect_response(lambda r: r.url.endswith("/api/simulate") and r.request.method == "POST") as request:
                    page.locator('.commandbar [data-action="simulate"]').click()
                response = request.value
                self.assertTrue(response.ok)
                self.assertEqual(response.request.post_data_json["selected_artifact_id"], selected)
                result = response.json()
                self.assertEqual(result["status"], "NO_EXECUTABLE_RELATIONS")
                self.assertEqual(result["routing_receipt"]["effects"], "NONE")
                process = result["source_process"]
                self.assertEqual((process["status"], process["qualification"]), ("MODELED", "STATIC_SOURCE"))
                self.assertFalse(process["runtime_observed"])
                self.assertEqual((process["artifact_id"], process["path"], process["sha256"]),
                                 (selected, launcher.name, expected_digest))
                self.check_playback(page, result)
                alternate = self.check_source_scenario(page, process)
                self.check_editor_target(page, expected_digest, alternate["scenario"]["steps"][0]["line"])
                self.check_stored_boundary_run(page, alternate["run_id"])
                self.assertEqual(server.store.events(project_id), events)
                self.assertEqual(sha256(source.read_bytes()).hexdigest(), expected_digest)

                # Project changes retire the launcher's completed timeline. The
                # existing parameter model still gets a real propagation result.
                page.locator("#project-select").select_option(demo["project_id"])
                expect(page.locator("#studio")).not_to_have_attribute("data-startup-focus", "")
                expect(page.locator("#simulation-scene")).not_to_be_visible()
                with page.expect_response(lambda r: r.url.endswith("/api/simulate") and r.request.method == "POST") as request:
                    page.locator('.commandbar [data-action="simulate"]').click()
                demo_result = request.value.json()
                self.assertEqual(demo_result["status"], "CONVERGED_WITH_BLOCKS")
                self.assertEqual({row["reason"] for row in demo_result["blocked"]}, {"GATE_FALSE", "GATE_UNKNOWN"})
                self.assertEqual(demo_result["values"]["demo:accepted"]["duration"]["value"], 8)
                expect(page.locator("#simulation-playback")).to_be_visible()
                expect(page.locator("#simulation-log")).not_to_contain_text(launcher.name)

    def check_playback(self, page, result):
        process = result["source_process"]
        steps = process["scenario"]["steps"]
        self.assertGreater(len(steps), 4)
        # The results must be reachable even if the operator had minimized the console.
        panel = page.locator("#simulation-playback")
        expect(panel).to_be_visible()
        # Reduced motion holds the first frame until the operator explicitly plays.
        expect(panel).to_have_attribute("data-state", "paused")
        expect(page.locator("#simulation-scene")).to_have_attribute("data-index", "0")
        expect(page.locator("#simulation-current")).to_be_visible()
        expect(page.locator("#simulation-scene")).to_be_visible()
        log = page.locator("#simulation-log [data-simulation-index]")
        expect(log.first).to_be_visible()
        # Seeking must advance both indications. Neither change executes launcher code.
        first, second = steps[:2]
        for index, step in enumerate((first, second)):
            log.nth(index).click()
            expect(page.locator("#simulation-current")).to_contain_text(step["label"])
            expect(page.locator("#simulation-scene")).to_contain_text(step["label"])
        page.locator('[data-action="simulation-play"]').click()
        expect(panel).to_have_attribute("data-state", "playing")
        expect(page.locator("#simulation-scene")).to_have_attribute("data-index", "2")
        page.locator('[data-action="simulation-pause"]').click()
        expect(panel).to_have_attribute("data-state", "paused")
        page.locator('[data-action="simulation-next"]').click()
        current = int(page.locator("#simulation-scene").get_attribute("data-index"))
        expect(page.locator("#simulation-current")).to_contain_text(steps[current]["label"])
        expect(log.nth(current)).to_have_attribute("aria-current", "step")
        with page.expect_download() as downloaded:
            page.locator('[data-action="simulation-export"]').click()
        self.assertEqual(downloaded.value.suggested_filename, "lion-simulation.json")
        saved = json.loads(downloaded.value.path().read_bytes())
        self.assertEqual(saved["source_process"], process)
        self.assertEqual(saved["routing_receipt"], result["routing_receipt"])

    def check_source_scenario(self, page, process):
        decision = next(d for d in process["scenario"]["decisions"] if "args or not same_studio" in d["label"])
        controls = page.locator("#simulation-assumptions")
        controls.locator("summary").click()
        alternative = not decision["value"]
        controls.locator(f'[data-simulation-decision="{decision["id"]}"]').select_option(str(alternative).lower())
        with page.expect_response(lambda r: r.url.endswith("/api/simulate") and r.request.method == "POST") as request:
            controls.get_by_role("button", name="Przelicz scenariusz").click()
        response = request.value
        self.assertTrue(response.ok)
        self.assertEqual(response.request.post_data_json["scenario_sha256"], process["sha256"])
        new_run = response.json()["source_process"]
        self.assertEqual(new_run["sha256"], process["sha256"])
        self.assertNotEqual(new_run["run_id"], process["run_id"])
        chosen = next(d for d in new_run["scenario"]["decisions"] if d["id"] == decision["id"])
        self.assertEqual((chosen["value"], chosen["origin"]), (alternative, "OPERATOR"))
        labels = {s["label"] for s in new_run["scenario"]["steps"]}
        original = {s["label"] for s in process["scenario"]["steps"]}
        self.assertIn("main", original)
        self.assertNotIn("webbrowser.open", original)
        self.assertIn("webbrowser.open", labels)
        self.assertNotIn("main", labels)
        return new_run

    def check_editor_target(self, page, expected_digest, line):
        # The line action must follow the exact source pin and the explorer's
        # own simulation command must then identify the file independently.
        page.locator('[data-action="simulation-line"]').click()
        dialog = page.locator("#source-file-dialog")
        expect(dialog).to_be_visible()
        expect(page.locator("#se-position")).to_contain_text(f"Wiersz {line},")
        self.assertEqual(page.evaluate("LionSourceExplorer.state.sha256"), expected_digest)
        with page.expect_response(lambda r: r.url.endswith("/api/simulate") and r.request.method == "POST") as request:
            dialog.get_by_role("button", name="Symuluj ten plik").click()
        response = request.value
        self.assertTrue(response.ok)
        selected = response.request.post_data_json["selected_file"]
        self.assertEqual((selected["path"], selected["sha256"]), ("run_studio.py", expected_digest))
        result = response.json()["source_process"]
        self.assertEqual((result["status"], result["path"], result["sha256"]),
                         ("MODELED", "run_studio.py", expected_digest))
        expect(page.locator("#simulation-current")).to_be_visible()

    def check_stored_boundary_run(self, page, expected_run):
        page.reload()
        expect(page.locator("#live-status")).to_have_attribute("data-generation", re.compile(r"^[1-9]\d*$"))
        page.get_by_role("button", name="Wejdź do src", exact=True).click()
        page.locator("button.scene-annotation").filter(has_text="↗ run_studio.py").click()
        page.locator('[data-console="simulation"]').click()
        with page.expect_response(lambda r: "/api/evolution/run?" in r.url) as read:
            page.get_by_role("button", name="Otwórz ostatni zapisany przebieg").click()
        self.assertTrue(read.value.ok)
        expect(page.locator("#simulation-playback")).to_contain_text("Zapisany przebieg historyczny")
        self.assertEqual(page.evaluate("LionStudio.state.simulation.source_process.run_id"), expected_run)
        expect(page.locator("#simulation-scene")).not_to_be_visible()
