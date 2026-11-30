"""Drill into a real Studio scene and return through its Navigator in Chromium."""
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest

from lion_studio.model import normalize_workspace
from lion_studio.server import StudioHTTPServer

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright unavailable")
class NavigatorBrowserTests(unittest.TestCase):
    def test_return_from_nested_artifacts(self):
        with sync_playwright() as driver:
            executable = (os.environ.get("CHROMIUM_EXECUTABLE") or shutil.which("chromium")
                          or driver.chromium.executable_path)
            if not Path(executable).is_file():
                self.skipTest("Chromium unavailable")
            browser = driver.chromium.launch(executable_path=executable)
            try:
                self.check_studio(browser)
            finally:
                browser.close()

    def check_studio(self, browser):
        with tempfile.TemporaryDirectory() as workspace:
            server = StudioHTTPServer(("127.0.0.1", 0), workspace)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                project = server.store.create(normalize_workspace({
                    "project_id": "nav-return-fixture", "name": "Projekt testu powrotu",
                    "artifacts": [
                        {"id": "outer", "name": "Warstwa zewnętrzna"},
                        {"id": "inner", "parent_id": "outer", "name": "Warstwa wewnętrzna"},
                    ],
                    "relations": [],
                }))
                server.self_workspace.set_default(project["project_id"])
                page = browser.new_page(viewport={"width": 1600, "height": 1000})
                # Isolate Navigator behavior from the machine's live service topology.
                page.route("**/api/supervision/session", lambda route: route.fulfill(json={"token":server.token}))
                page.route("**/api/supervision", lambda route: route.fulfill(json={
                    "run_id": "navigator-fixture", "state": "READY", "components": [
                        {"id": "studio", "status": "PASS", "summary": "fixture", "evidence": {}}
                    ]
                }))
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.wait_for_function("() => !!window.LionStudio?.state.project")
                title = page.locator("#scope-title")
                back = page.locator("#cad-back")
                expect(title).to_have_text(project["name"])
                for identity, name in (("outer", "Warstwa zewnętrzna"), ("inner", "Warstwa wewnętrzna")):
                    page.locator(f'.tree-node[data-id="{identity}"]').click()
                    page.locator("#abstract-compass-inside").click()
                    expect(title).to_have_text(name)
                    expect(back).to_be_visible()
                    expect(back).to_be_enabled()
                back.click()
                expect(title).to_have_text("Warstwa zewnętrzna")
                back.click()
                expect(title).to_have_text(project["name"])
                expect(back).to_be_disabled()
                self.assertEqual(page.locator("#project-select").input_value(), project["project_id"])
                self.assertEqual(server.store.get(project["project_id"])["revision"], project["revision"])
                page.close()
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
