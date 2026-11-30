"""Public sample: only published geometry source, no private atlas or runtime dependency."""
from copy import deepcopy
import importlib.util
from pathlib import Path
import tempfile
import unittest

from lion_studio import architecture
from lion_studio.catalog_store import CatalogStore
from lion_studio.model import validate_workspace
from lion_studio.navigation import scope_view


class PublicGeometryCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("public_atlas", cls.root / "tools/build_public_atlas.py")
        cls.builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.builder)
        cls.catalog = architecture.load_catalog(cls.root / cls.builder.RESOURCE)

    def test_catalog_matches_public_geometry_source(self):
        self.assertEqual(self.catalog, self.builder.public_catalog(self.root))
        self.assertEqual(self.catalog["catalog_id"], self.builder.CATALOG)
        self.assertEqual(self.catalog["coverage"]["files"], len(self.builder.MODULES))
        for node in self.catalog["nodes"]:
            self.assertEqual(node["repository_id"], self.builder.REPO)
            self.assertFalse(node["source"].get("local_path") or node["source"].get("url"))
            if node["kind"] == "file":
                self.assertIn(node["path"], [f"src/lion_polyhedral/{n}.py" for n in self.builder.MODULES])

    def test_geometry_source_detail_and_browse(self):
        catalog = self.catalog
        self.assertEqual(architecture.validate_catalog(catalog), [])
        result = architecture.query_catalog(catalog, query="model.py", kind="method", limit=2)
        self.assertGreaterEqual(result["total"], 2)
        detail = architecture.node_detail(catalog, result["items"][0]["id"])
        self.assertEqual(detail["ancestors"][-1]["kind"], "class")
        self.assertGreaterEqual(detail["node"]["source"]["line_start"], 1)
        self.assertGreaterEqual(detail["node"]["source"]["line_end"], detail["node"]["source"]["line_start"])
        view = scope_view(catalog, "directory:src/lion_polyhedral")
        self.assertEqual([i for i in validate_workspace(view) if i["severity"] == "error"], [])
        self.assertGreater(view["metadata"]["navigation"]["relation_summaries"]["exact"], 0)

    def test_import_and_readback(self):
        with tempfile.TemporaryDirectory() as temp:
            store = CatalogStore(temp, seed=False)
            imported = deepcopy(self.catalog)
            imported["catalog_id"] = "public-geometry-readback"
            store.save(imported, None, "Import publicznego wzorca")
            second = CatalogStore(temp, seed=False).get("public-geometry-readback")
            self.assertEqual(second["nodes"], imported["nodes"])
            self.assertEqual(second["relations"], imported["relations"])
            self.assertEqual(second["revision"], 1)


if __name__ == "__main__":
    unittest.main()
