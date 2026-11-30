"""Browser JSON round trips against the production preparation owner."""
from copy import deepcopy
import json
import subprocess
import threading
import unittest
from urllib.request import Request, urlopen

import test_branch_catalog_r16_2 as catalog_fixture
from lion_studio.store import ConflictError, digest
from lion_studio.runtime_bootstrap import RuntimeProfileError
from lion_studio.server import canonical_profile_failure


def through_browser(value):
    code = 'let s="";process.stdin.on("data",d=>s+=d).on("end",()=>process.stdout.write(JSON.stringify(JSON.parse(s))));'
    response = subprocess.run(['node', '-e', code], input=json.dumps(value),
                              text=True, capture_output=True, check=True, timeout=10)
    return json.loads(response.stdout)


class BrowserSnapshotTests(unittest.TestCase):
    setUp = catalog_fixture.BranchCatalogR162Tests.setUp
    body = catalog_fixture.BranchCatalogR162Tests.body

    def test_real_http_preparation_accepts_browser_snapshot_without_send(self):
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.shutdown)
        body = through_browser(self.body('development-browser-http'))
        request = Request('http://127.0.0.1:%d/api/development/prepare' % self.server.server_port,
                          data=json.dumps(body).encode(), headers={
                              'Content-Type': 'application/json', 'X-Lion-Token': self.server.token})
        with urlopen(request, timeout=10) as response:
            result = json.load(response)
        self.assertEqual(result['run']['state'], 'PREPARED')
        self.assertEqual(self.calls, [])

    def test_saved_project_survives_actual_browser_number_roundtrip(self):
        body = through_browser(self.body('development-browser-saved'))
        self.assertNotEqual(digest(body['context']['project']), digest(self.project))
        before = deepcopy(self.project)
        run = self.service.post_api('prepare', body)['run']
        self.assertEqual(run['state'], 'PREPARED')
        self.assertEqual(self.server.store.get(before['project_id']), before)
        self.assertTrue(self.server.store.verify(before['project_id'])['valid'])
        self.assertEqual(self.calls, [])

    def test_real_number_change_still_requires_save(self):
        body = through_browser(self.body('development-browser-moved'))
        body['context']['project']['artifacts'][0]['position'][0] += .25
        with self.assertRaisesRegex(ConflictError, 'DEVELOPMENT_SAVE_PROJECT_FIRST'):
            self.service.post_api('prepare', body)
        self.assertEqual(self.calls, [])

    def test_boolean_does_not_become_equivalent_to_one(self):
        self.project['metadata']['test_flag'] = True
        self.project = self.server.store.save(self.project, self.project['revision'])
        body = through_browser(self.body('development-browser-boolean'))
        body['context']['project']['metadata']['test_flag'] = 1
        with self.assertRaisesRegex(ConflictError, 'DEVELOPMENT_SAVE_PROJECT_FIRST'):
            self.service.post_api('prepare', body)

    def test_missing_key_and_changed_text_still_require_save(self):
        for suffix in ['missing', 'text']:
            with self.subTest(suffix=suffix):
                body = through_browser(self.body('development-browser-' + suffix))
                if suffix == 'text': body['context']['project']['name'] += ' changed'
                else: del body['context']['project']['metadata']['catalog_view']
                with self.assertRaises((ConflictError, ValueError, KeyError)):
                    self.service.post_api('prepare', body)
        self.assertEqual(self.calls, [])

    def test_lossy_large_integer_roundtrip_is_rejected(self):
        self.project['metadata']['counter'] = 9007199254740993
        self.project = self.server.store.save(self.project, self.project['revision'])
        body = through_browser(self.body('development-browser-lossy'))
        self.assertNotEqual(body['context']['project']['metadata']['counter'], self.project['metadata']['counter'])
        with self.assertRaisesRegex(ConflictError, 'DEVELOPMENT_SAVE_PROJECT_FIRST'):
            self.service.post_api('prepare', body)


class StartupDiagnosticTests(unittest.TestCase):
    def test_profile_reason_preserved_without_raw_details(self):
        result = canonical_profile_failure(RuntimeProfileError('RUNTIME_FILE_PIN_CHANGED:script_sha256 secret-value'))
        self.assertEqual(result['reason'], 'RUNTIME_FILE_PIN_CHANGED')
        self.assertEqual(result['stage'], 'PROFILE')
        self.assertEqual(result['error_type'], 'RuntimeProfileError')
        self.assertNotIn('secret-value', json.dumps(result))

    def test_unknown_error_content_is_not_disclosed(self):
        result = canonical_profile_failure(ValueError('credential=secret-value'))
        self.assertEqual(result['reason'], 'RUNTIME_PREPARATION_FAILED')
        self.assertNotIn('secret-value', json.dumps(result))


if __name__ == '__main__':
    unittest.main()
