"""Run the offline contract tests, source-index tests and reference geometry checks."""
from pathlib import Path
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

if __name__ == '__main__':
    suite = unittest.TestSuite()
    suite.addTests(unittest.TestLoader().discover(str(root / 'tests'), pattern='test_*.py'))
    suite.addTests(unittest.TestLoader().discover(str(root / 'tools'), pattern='test_index_sources.py'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    from geometry_profile import build
    geometry = build()['verification']
    print(json.dumps({'geometry': geometry, 'tests_run': result.testsRun,
                      'failures': len(result.failures), 'errors': len(result.errors)}, indent=2))
    sys.exit(0 if result.wasSuccessful() else 1)
