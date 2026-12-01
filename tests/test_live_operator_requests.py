"""Authenticated project links in the live panel reach the existing manual operator form."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import threading
import time
import unittest

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.server import StudioHTTPServer
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.store import digest
from test_studio_self_workspace_r7 import SourceFixture

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright unavailable")
class LiveOperatorBrowserTests(SourceFixture):
    def test_project_request_opens_the_exact_manual_form(self):
        server = StudioHTTPServer(("127.0.0.1", 0), self.workspace, source_root=self.root)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        server.self_workspace.ensure()
        project = server.self_workspace.default_project_id()
        source = SourceWorkspace(self.workspace, self.root)
        if not source.meta_sbom.status()['protected']:
            source.meta_sbom.control('enroll', expected_generation=0)
        registry = ArtifactRegistry(self.workspace)

        def create(name, project_id, path):
            candidate = digest([name, project_id])
            raw = (self.root / path).read_bytes()
            plan = source.plan("replace_text", path, sha256(raw).hexdigest(), content=raw.decode()+"\n# candidate\n",
                               origin={"kind":"PROBLEM_PUBLICATION","run_id":name,"candidate_digest":candidate})
            request = plan["meta_sbom"]["digest"]
            registry.put({"id":name,"identity_ref":name,"name":name,"kind":"PROBLEM_SOLVING_REQUEST","payload":{
                "goal":"Fixture goal", "source_root_binding":digest(str(self.root)), "state":"WAITING_META_SBOM",
                "deadline_unix":time.time()+300, "reference":{"project_id":project_id},
                "publication_candidate":{"artifact_digest":candidate},
                "source_publication_wait":{"candidate_digest":candidate,"plans":[{"digest":request,"plan_id":plan["plan_id"]}]}}},0)
            return request

        other = create("another-mission", "another-project", "src/demo.py")
        with sync_playwright() as driver:
            executable = os.environ.get("CHROMIUM_EXECUTABLE") or shutil.which("chromium") or driver.chromium.executable_path
            if not Path(executable).is_file():
                self.skipTest("Chromium unavailable")
            browser = driver.chromium.launch(executable_path=executable)
            try:
                context = browser.new_context(viewport={"width":1500, "height":1000})
                context.route("**/api/supervision/session", lambda route: route.fulfill(json={"token":server.token}))
                context.route("**/api/supervision", lambda route: route.fulfill(json={
                    "run_id":"fixture", "state":"READY", "components":[{"id":"studio","status":"PASS","summary":"fixture","evidence":{}}]}))
                page = context.new_page()
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                page.wait_for_function("() => Number(document.querySelector('#live-status').dataset.generation)>0")
                with page.expect_response(lambda r:"/api/meta-sbom/status?project_id=" in r.url) as inspected:
                    page.locator("#live-status").click()
                self.assertEqual(inspected.value.json(), {"project_id":project,"requests":[]})
                self.assertTrue(page.locator("#live-operator").is_hidden())
                page.locator("#live-close").click()
                request = create("right-mission", project, "run_studio.py")
                page.locator("#live-status").click()
                link = page.get_by_role("button", name="Otwórz wniosek META-SBOM · run_studio.py")
                link.wait_for()
                self.assertEqual(link.get_attribute("data-digest"), request)
                self.assertFalse(page.locator(f'#live-operator [data-digest="{other}"]').count())
                link.click()
                approve = page.get_by_role("button", name="Zatwierdź wniosek • run_studio.py")
                approve.click()
                page.get_by_role("heading", name="Ręczne generowanie kodu").wait_for()
                self.assertIn(request, page.locator("form").filter(has_text="Ręczne generowanie kodu").inner_text())
                self.assertEqual({row["state"] for row in source.meta_sbom.status()["requests"]}, {"PENDING"})
            finally:
                browser.close()
