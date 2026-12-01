"""Run the offline contract tests, source-index tests and reference geometry checks."""
from pathlib import Path
import argparse
import json
import os
import sys
import unittest

root = Path(__file__).resolve().parent
sys.path[:0] = [str(root / 'src'), str(root / 'tools')]
# Forked test interpreters need the same project imports as this launcher.
# Editing sys.path alone does not propagate to a separate Python process.
inherited_paths = os.environ.get('PYTHONPATH', '').split(os.pathsep)
os.environ['PYTHONPATH'] = os.pathsep.join(dict.fromkeys(
    [str(root / 'src'), str(root / 'tools'), *[p for p in inherited_paths if p]]))

def check_repository():
    from repository_inventory import main as inventory_cli
    from docs.podrecznik.generuj_indeks import inventory as source_inventory

    layout_status = inventory_cli(["--root", str(root), "--check"])
    index_path = root / "docs/podrecznik/indeks-zrodel-api.json"
    index_matches = json.loads(index_path.read_bytes()) == source_inventory(root)
    if not index_matches:
        print("Indeks źródeł różni się od bieżącego checkoutu. "
              "Odtwórz go skryptem docs/podrecznik/generuj_indeks.py.", file=sys.stderr)

    sys.path.insert(0, str(root / "tests"))
    suites = unittest.defaultTestLoader.loadTestsFromNames([
        "test_repository_inventory", "test_local_checkout_inventory", "test_studio_documentation_r8",
        "test_studio_evolution", "test_studio_artifact_evolution",
    ])
    result = unittest.TextTestRunner(verbosity=1).run(suites)
    return 0 if layout_status == 0 and index_matches and result.wasSuccessful() else 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", action="store_true",
                        help="Sprawdź układ commita HEAD, indeks bieżących źródeł, dokumentację i modele ewolucji.")
    if parser.parse_args().repository:
        sys.exit(check_repository())
    suite = unittest.TestSuite()
    suite.addTests(unittest.TestLoader().discover(str(root / 'tests'), pattern='test_*.py'))
    suite.addTests(unittest.TestLoader().discover(str(root / 'tools'), pattern='test_index_sources.py'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    from geometry_profile import build
    geometry = build()['verification']
    print(json.dumps({'geometry': geometry, 'tests_run': result.testsRun,
                      'failures': len(result.failures), 'errors': len(result.errors)}, indent=2))
    sys.exit(0 if result.wasSuccessful() else 1)
