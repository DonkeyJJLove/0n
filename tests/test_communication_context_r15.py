"""Artifact context, historic pins and explicit global communications navigation."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest
import tempfile
import threading
from lion_studio.server import StudioHTTPServer
from lion_studio.functional_catalog import FunctionalCatalog
from lion_studio.model import normalize_workspace


class CommunicationContextR15Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_selected_artifact_functions_and_historical_context(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [shutil.which("node"), str(root / "tests/fixtures/communication_context_r15.cjs")],
            cwd=root, capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["qualification"], "STRICT_DOM_SURROGATE_NOT_BROWSER_OR_LIVE_SAAS")
        self.assertEqual(len(report["checks"]), 13)
        self.assertGreaterEqual(report["api_calls"], 9)

    @unittest.skipUnless(shutil.which("node"), "Node.js is unavailable")
    def test_production_navigation_with_real_http_catalog_and_archived_sources(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory); source = base / "source"; source.mkdir()
            target = source / "entry.py"; target.write_text("def before_change():\n    return 1\n", encoding="utf-8")
            server = StudioHTTPServer(("127.0.0.1", 0), base / "workspace", source_root=source)
            thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
            try:
                artifact = server.functional_spaces.index_sources(["entry.py"])["items"][0]
                FunctionalCatalog(base / "workspace", source).describe(artifact["id"], {"present":"Rzeczywista rola", "future":"Następna realizacja"})
                function = server.functional_spaces.save({"name":"HTTP navigation"})["definition"]
                scope = server.functional_spaces.save({"name":"HTTP scope", "kind":"SCOPE", "functionality_id":function["id"], "seeds":[artifact["id"]]})["definition"]
                snapshot = server.functional_spaces.capture(scope["id"])["snapshot"]
                node = {"id":"visible-source", "name":artifact["name"], "kind":"component", "revision":1, "metadata":{"artifact_registry":{"artifact_id":artifact["id"], "revision":artifact["revision"], "digest":artifact["digest"]}, "source_workspace":artifact["metadata"]["source_workspace"]}}
                project = normalize_workspace({"project_id":"http-navigation", "name":"HTTP navigation", "revision":1, "artifacts":[node], "relations":[]})
                scene = {"project":project, "selection":{"type":"artifact", "id":node["id"]}, "transient":False}
                historical = json.loads(json.dumps(scene)); historical["project"]["metadata"]["functional_space"]={"snapshot_id":snapshot["id"], "snapshot_digest":snapshot["digest"]}
                historical["project"]["artifacts"][0]["metadata"]["functional_space"]={"artifact_id":artifact["id"], "snapshot_id":snapshot["id"], "snapshot_digest":snapshot["digest"]}
                target.write_text("def after_change():\n    return 2\n", encoding="utf-8")
                config = {"url":"http://127.0.0.1:"+str(server.server_port), "token":server.token, "source_root":str(source), "artifact_id":artifact["id"], "name":artifact["name"], "scene":scene, "historical_scene":historical, "snapshot_id":snapshot["id"], "snapshot_digest":snapshot["digest"]}
                config_path=base / "config.json";config_path.write_text(json.dumps(config),encoding="utf-8")
                result = subprocess.run([shutil.which("node"), str(root / "tests/fixtures/communication_functional_http_r15.cjs"),str(config_path)], cwd=root,capture_output=True,text=True,timeout=90)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                report=json.loads(result.stdout.strip().splitlines()[-1]);self.assertEqual(report["status"],"PASS");self.assertEqual(len(report["checks"]),5)
                self.assertEqual(FunctionalCatalog(base / "workspace",source).detail(artifact["id"])["profile"]["present"],"Rzeczywista rola")
            finally:
                server.shutdown();thread.join();server.server_close()


if __name__ == "__main__":
    unittest.main()
