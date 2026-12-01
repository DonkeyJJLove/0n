"""Existing tabs recover their own observed mounts after a Studio process restart."""
from contextlib import contextmanager, ExitStack
import os
from pathlib import Path
import shutil
from threading import Thread
import unittest
from urllib.parse import urlparse

from lion_studio.server import StudioHTTPServer
from test_studio_self_workspace_r7 import SourceFixture

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright unavailable")
class InstanceRegistrationBrowserTest(SourceFixture):
    @contextmanager
    def server(self, port):
        app = StudioHTTPServer(("127.0.0.1", port), self.workspace, source_root=self.root)
        thread = Thread(target=app.serve_forever, daemon=True)
        thread.start()
        try:
            yield app
        finally:
            app.shutdown()
            app.server_close()
            thread.join()

    def test_existing_tabs_keep_drafts_and_register_after_restart(self):
        with sync_playwright() as driver, ExitStack() as stack:
            executable = os.environ.get("CHROMIUM_EXECUTABLE") or shutil.which("chromium") or driver.chromium.executable_path
            if not Path(executable).is_file():
                self.skipTest("Chromium unavailable")
            browser = driver.chromium.launch(executable_path=executable)
            stack.callback(browser.close)
            context = browser.new_context(viewport={"width": 1800, "height": 1000})
            responses = []
            context.on("response", lambda r: responses.append(
                (r.request.frame.page, r.request.method, urlparse(r.url).path, r.status)))
            run = {"run_id": "first-run", "state": "READY", "components": [
                {"id": "studio", "status": "PASS", "summary": "fixture", "evidence": {}}]}
            run_for_tab = {}
            context.route("**/api/supervision", lambda r: r.fulfill(json=run_for_tab.get(r.request.frame.page, run)))
            context.route("**/api/supervision/session", lambda r: r.fulfill(json={"token": app.token}))
            drafts = ["# first draft\n", "# second draft\n"]
            pages = [context.new_page(), context.new_page()]
            with self.server(0) as app:
                port = app.server_port
                for tab, draft in zip(pages, drafts):
                    tab.goto(f"http://127.0.0.1:{port}/")
                    tab.wait_for_function("() => Number(document.querySelector('#live-status').dataset.generation)>0")
                    tab.locator("#se-tab-files").click()
                    tab.locator('#se-results [data-se-path="run_studio.py"] .se-file-name').click()
                    tab.locator("#se-edit").click()
                    tab.locator("#se-editor").fill(draft)
                    tab.wait_for_function("() => LionSelfModel.observations?.items?.length>0")
                sessions = [tab.evaluate("LionSelfModel.sessionId") for tab in pages]
                self.assertEqual(len(set(sessions)), 2)
                first, second = pages
                # A deferred mount report may still be queued after the editor opens.
                # Hold only tab two until it observes the replacement server's run.
                run_for_tab[second] = dict(run, state="TESTING")
                second.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                second.wait_for_selector('#studio[data-supervision=TESTING]', state='attached')
            app = stack.enter_context(self.server(port))
            self.assertFalse(app.self_model._instances)
            responses.clear()
            # This tab observes the new server through an actual pre-handler 403.
            first.evaluate("() => LionSelfModel.report()")
            self.assertEqual([(p, s) for tab, method, p, s in responses
                              if tab == first and p in {"/api/state", "/api/self-model/instances"}],
                             [("/api/self-model/instances", 403), ("/api/state", 200),
                              ("/api/self-model/instances", 200)])
            # Another tab sees the confirmed new run before it makes a report.
            # Repeated notifications may not duplicate initialization or mounts.
            run["run_id"] = "second-run"
            del run_for_tab[second]
            with second.expect_response(lambda r: r.url.endswith("/api/self-model/instances") and r.ok):
                second.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            second.evaluate("""() => {for(let n=0;n<2;n++){
                dispatchEvent(new CustomEvent('lion:supervision-session',{detail:{run_id:'second-run',state:'READY'}}));
                dispatchEvent(new Event('lion:supervision-ready'));
            }}""")
            self.assertEqual(second.locator("#self-model-inventory-button").count(), 1)
            with app.self_model._lock:
                session_mounts = {i["session_id"] for i in app.self_model._instances.values() if i["mounted"]}
            self.assertEqual(session_mounts, set(sessions))
            self.assertFalse(any(t == second and status == 403 and path == "/api/self-model/instances"
                                 for t, method, path, status in responses))
            for tab, draft in zip(pages, drafts):
                self.assertEqual(tab.locator("#se-editor").input_value(), draft)
                self.assertEqual(tab.locator("#self-help-dialog").count(), 1)
            # A real pre-admission 403 may also flush its diagnostic receipt.
            posts = {p for _, method, p, _ in responses if method == "POST"}
            self.assertIn("/api/self-model/instances", posts)
            self.assertLessEqual(posts, {"/api/self-model/instances", "/api/debug/client"})
