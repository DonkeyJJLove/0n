"""One real Studio server and two independent browser surfaces over the same files."""
import os
from pathlib import Path
import shutil
import threading
import unittest

from lion_studio.server import StudioHTTPServer
from test_studio_self_workspace_r7 import SourceFixture

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright unavailable")
class LiveSourceBrowserTests(SourceFixture):
    def test_live_views_history_and_dirty_editor(self):
        with sync_playwright() as driver:
            executable = os.environ.get("CHROMIUM_EXECUTABLE") or shutil.which("chromium") or driver.chromium.executable_path
            if not Path(executable).is_file():
                self.skipTest("Chromium unavailable")
            browser = driver.chromium.launch(executable_path=executable)
            try:
                self.check_tabs(browser)
            finally:
                browser.close()

    def check_tabs(self, browser):
        probe = self.put("initial_ui.py", "VALUE = 1\n")
        server = StudioHTTPServer(("127.0.0.1", 0), self.workspace, source_root=self.root)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        context = browser.new_context(viewport={"width": 1800, "height": 1000})
        context.route("**/api/supervision/session", lambda route: route.fulfill(json={"token": server.token}))
        context.route("**/api/supervision", lambda route: route.fulfill(json={
            "run_id": "ui-fixture", "state": "READY", "components": [
                {"id": "studio", "status": "PASS", "summary": "fixture", "evidence": {}}]}))
        def page():
            tab = context.new_page()
            tab.goto(f"http://127.0.0.1:{server.server_port}/")
            tab.wait_for_function("() => Number(document.querySelector('#live-status').dataset.generation)>0")
            tab.locator("#se-tab-files").click()
            return tab

        def visible(tab, name):
            tab.wait_for_function("""name => ['#tree .tree-node .label', '.scene-annotation strong',
                '#se-results .se-file-label'].every(s => [...document.querySelectorAll(s)].some(n=>n.textContent===name))
                && document.querySelector('#se-results').dataset.generation===document.querySelector('#live-status').dataset.generation""", arg=name)

        def action(tab, name):
            tab.locator("#live-status").click()
            tab.locator(name).click()
            tab.locator("#live-close").click()

        a, b = page(), page()
        for tab in (a, b):
            visible(tab, probe.name)
        initial = a.locator("#live-status").get_attribute("data-generation")
        root_navigations = []
        a.on("request", lambda request: root_navigations.append(request.url) if "/api/architecture/navigate" in request.url else None)
        action(b, "#live-pin")
        b.wait_for_function("() => document.querySelector('#live-status').dataset.mode==='HISTORY'")
        renamed = probe.rename(self.root / "current_ui.py")
        visible(a, renamed.name)
        self.assertEqual(root_navigations, [], "Precomputed root navigation must apply in one generation read")
        b.wait_for_function("n=>Number(document.querySelector('#live-status').dataset.latestGeneration)>Number(n)", arg=initial)
        b.locator("#live-status").focus()
        b.keyboard.press("Enter")
        proof = b.locator("#live-proof").evaluate("(node)=>JSON.parse(node.textContent)")
        self.assertEqual(proof["generacja"], int(initial))
        self.assertGreater(proof["najnowsza"], proof["generacja"])
        classified = b.locator("#live-fidelity tr").filter(has_text="wszystkie sklasyfikowane").locator("td").last.inner_text()
        self.assertRegex(classified, r"^\d+ / \d+$")
        b.locator("#live-close").click()
        action(a, "#live-legacy")
        visible(a, probe.name)
        self.assertTrue(a.locator("#save-btn").is_disabled())
        action(a, "#live-return")
        visible(a, renamed.name)
        visible(b, probe.name)
        self.assertEqual(b.locator("#live-status").get_attribute("data-generation"), initial)
        b.locator(f'#se-results [data-se-path="{probe.name}"] .se-file-name').click()
        b.wait_for_function("() => document.querySelector('#source-file-dialog').open && document.querySelector('#se-file-body').textContent.includes('Brak potwierdzonych bajtów')")
        b.locator("#source-file-dialog").press("Escape")
        action(b, "#live-return")
        visible(b, renamed.name)

        # A dirty text draft stays pinned while the other tab can follow the source.
        b.locator(f'#se-results [data-se-path="{renamed.name}"] .se-file-name').click()
        b.locator("#se-edit").click()
        b.locator("#se-editor").fill("VALUE = 345\n")
        dirty_generation = b.locator("#live-status").get_attribute("data-generation")
        renamed.write_text("VALUE = 2\n", encoding="utf-8")
        a.wait_for_function("n=>Number(document.querySelector('#live-status').dataset.generation)>Number(n)", arg=dirty_generation)
        b.wait_for_function("() => document.querySelector('#live-status').textContent.includes('nowa baza')")
        self.assertEqual(b.locator("#se-editor").input_value(), "VALUE = 345\n")
        self.assertEqual(b.locator("#live-status").get_attribute("data-generation"), dirty_generation)
        self.assertTrue(b.evaluate("window.LionSourceExplorer.state.dirty"))
        a.reload()
        a.locator("#se-tab-files").click()
        visible(a, renamed.name)
        # Protect an operator model edit if the published generation advances before save.
        a.evaluate("""name=>{
            const studio=window.LionStudio;
            const artifact=studio.state.project.artifacts.find(x=>x.name===name);
            studio.transformArtifact(artifact.id,{size:artifact.size+0.125});
        }""", renamed.name)
        self.assertTrue(a.evaluate("window.LionStudio.state.dirty"))
        self.put("additional_ui.py","VALUE = 1\n")
        a.wait_for_function("() => document.querySelector('#live-status').textContent.includes('nowa baza')")
        a.locator("#save-btn").click()
        a.wait_for_function("() => document.querySelector('#live-panel').open && !document.querySelector('#live-draft-actions').hidden")
        self.assertTrue(a.evaluate("window.LionStudio.state.dirty"))
        self.assertEqual(a.locator("#live-status").get_attribute("data-state"),"CONFLICT")
        with a.expect_download() as downloaded:
            a.locator("#live-download-draft").click()
        self.assertEqual(downloaded.value.suggested_filename,"lion-szkic-lokalny.json")
