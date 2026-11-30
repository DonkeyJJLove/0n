from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch

from lion_studio.store import ConflictError
import test_problem_loop_r16_9_24 as fixture


class AdapterGenerationTests(unittest.TestCase):
    def test_change_between_server_start_and_first_tiger_mission_requires_fresh_process(self):
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            package = Path(temp) / 'lion_studio'
            shutil.copytree(project / 'src/lion_studio', package,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
            script = textwrap.dedent('''
                import sys
                from pathlib import Path
                sys.path[:0] = sys.argv[1:3]
                from lion_studio import server
                assert 'lion_studio.problem_solving' not in sys.modules
                changed = sys.argv[3] == 'change'
                if changed:
                    target = Path(sys.argv[1]) / 'lion_studio/problem_delivery.py'
                    with target.open('ab') as fp:
                        fp.write(b'\\n# isolated test generation\\n')
                import test_problem_loop_r16_9_24 as fixture
                from lion_studio.store import ConflictError
                f = fixture.ProblemLoopTests()
                f.setUp()
                try:
                    service = f.service([])
                    body = {'id': 'new-generation', 'description': 'Inspect'}
                    if changed:
                        with f.assertRaisesRegex(ConflictError, '^PROBLEM_ADAPTER_PROCESS_RESTART_REQUIRED$'):
                            service.prepare(body)
                        f.assertEqual(service.list()['items'], [])
                    else:
                        run = service.prepare(body)['run']
                        f.assertEqual(run['state'], 'PREPARED')
                        result = service.start({'id': run['id'], 'expected_digest': run['digest']})['run']
                        f.assertNotEqual(result['state'], 'PREPARED')
                    f.assertEqual(f.models.calls, [])
                finally:
                    f.doCleanups()
            ''')
            for phase in ('change', 'restart'):
                with self.subTest(phase=phase):
                    result = subprocess.run([sys.executable, '-I', '-B', '-c', script,
                                             temp, str(project / 'tests'), phase],
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_old_preparation_keeps_its_pin_and_sent_call_is_read_by_exact_id(self):
        f = fixture.ProblemLoopTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        service = f.service([{'status': 'OUTCOME_UNKNOWN', 'reason': 'lost acknowledgement'}])
        prepared_body = {'id': 'old', 'description': 'Inspect'}
        prepared = service.prepare(prepared_body)['run']
        sent = f.execute(service)
        self.assertEqual(len(f.models.calls), 1)
        original = Path.read_bytes
        def drift(path):
            data = original(path)
            return data + b'\n# fixture\n' if path.name == 'problem_delivery.py' else data
        with patch.object(Path, 'read_bytes', drift):
            self.assertEqual(service.prepare(prepared_body)['run']['digest'], prepared['digest'])
            with self.assertRaisesRegex(ConflictError, '^PROBLEM_ADAPTER_CONTRACT_CHANGED$'):
                service.start({'id': prepared['id'], 'expected_digest': prepared['digest']})
            self.assertEqual(service.get('old')['run']['state'], 'PREPARED')
            for _ in range(2):
                run = service.readback({'id': sent['id']})['run']
                self.assertEqual(run['active_call'], sent['active_call'])
        self.assertEqual(f.models.reads[-2:], [sent['active_call']] * 2)
        self.assertEqual(len(f.models.calls), 1)
