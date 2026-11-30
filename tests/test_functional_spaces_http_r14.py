"""HTTP routing boundary, source binding and conflict regressions for R14."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from lion_studio.server import StudioHTTPServer


class FunctionalSpacesHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name) / 'source'
        cls.root.mkdir()
        (cls.root / 'entry.txt').write_text('original\n', encoding='utf-8')
        cls.server = StudioHTTPServer(('127.0.0.1', 0), Path(cls.tmp.name) / 'workspace', source_root=cls.root)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = 'http://127.0.0.1:' + str(cls.server.server_port)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()
        cls.tmp.cleanup()

    def api(self, path, body=None, headers=None):
        h = {'Content-Type': 'application/json', 'X-Lion-Token': self.server.token} if body is not None else {}
        h.update(headers or {})
        request = Request(self.url + path, data=None if body is None else json.dumps(body).encode('utf-8'), headers=h)
        with urlopen(request, timeout=30) as response:
            return json.loads(response.read())

    def test_01_routes_require_token_same_origin_and_get_is_read_only(self):
        self.assertEqual(self.api('/api/functional-spaces/list')['total'], 0)
        for headers in ({'X-Lion-Token': 'invalid'}, {'Origin': 'https://unrelated.invalid'}):
            with self.subTest(headers=headers), self.assertRaises(HTTPError) as error:
                self.api('/api/functional-spaces/save', {'definition': {'name': 'Denied'}}, headers)
            self.assertEqual(error.exception.code, 403)
        with self.assertRaises(HTTPError) as error:
            self.api('/api/functional-spaces/bootstrap-broker')
        self.assertEqual(error.exception.code, 400)
        self.assertEqual(self.api('/api/functional-spaces/list')['total'], 0)

    def test_02_cas_preview_and_source_root_are_preserved_through_broker(self):
        function = self.api('/api/functional-spaces/save', {'definition': {'name': 'HTTP function'}})['definition']
        body = {'definition': {**function, 'name': 'Updated'}, 'expected_revision': function['revision']}
        self.api('/api/functional-spaces/save', body)
        with self.assertRaises(HTTPError) as error:
            self.api('/api/functional-spaces/save', body)
        self.assertEqual(error.exception.code, 409)
        node = self.server.functional_spaces.registry.put({'id': 'http-member', 'name': 'Member', 'kind': 'implementation_source'}, 0)['artifact']
        scope = self.api('/api/functional-spaces/save', {'definition': {'name': 'HTTP scope', 'kind': 'SCOPE', 'functionality_id': function['id'], 'seeds': [node['id']]}})['definition']
        preview = self.api('/api/functional-spaces/preview', {'scope_id': scope['id']})['snapshot']
        captured = self.api('/api/functional-spaces/capture', {'scope_id': scope['id'], 'expected_digest': preview['digest']})['snapshot']
        self.assertEqual(captured['digest'], preview['digest'])
        self.assertEqual(self.api('/api/functional-spaces/snapshot?snapshot_id=' + captured['id'])['snapshot'], captured)
        self.server.functional_spaces.registry.put({'id': node['id'], 'name': 'Changed'}, node['revision'])
        with self.assertRaises(HTTPError) as error:
            self.api('/api/functional-spaces/capture', {'scope_id': scope['id'], 'expected_digest': preview['digest']})
        self.assertEqual(error.exception.code, 409)
        with self.assertRaises(HTTPError) as error:
            self.api('/api/functional-spaces/list?source_root=/tmp/unbound')
        self.assertEqual(error.exception.code, 400)
        self.assertEqual(self.api('/api/source/read?path=entry.txt')['text'], 'original\n')
        source = self.api('/api/source/read?path=entry.txt')
        self.assertEqual(source['source_root'], str(self.root))
        with self.assertRaises(HTTPError) as error:
            self.api('/api/source/plan', {'kind': 'replace_text', 'path': 'entry.txt', 'expected_sha256': '0' * 64, 'content': 'changed\n'})
        self.assertEqual(error.exception.code, 409)
        with self.assertRaises(HTTPError) as error:
            self.api('/api/source/read?path=entry.txt&source_root=/tmp/unbound')
        self.assertEqual(error.exception.code, 400)
        self.assertEqual(self.api('/api/source/read?path=entry.txt')['text'], 'original\n')
        providers = self.server.control.routing.providers
        self.assertEqual(providers['core.functional_spaces.save']['effects'], 'DATABASE_CHANGE')
        self.assertEqual(providers['core.functional_spaces.changes.execute']['effects'], 'SOURCE_CHANGE')
        self.assertEqual(providers['core.functional_spaces.snapshot']['arguments_contract']['required'], ['snapshot_id'])
        self.assertEqual(self.server.control.routing.source_root, self.root)

    def test_03_explicit_source_admission_uses_host_root_and_mutating_route(self):
        result = self.api('/api/functional-spaces/index-sources', {'paths': ['entry.txt']})
        self.assertEqual(len(result['items']), 1)
        self.assertEqual(result['omissions'], [])
        record = result['items'][0]
        self.assertEqual(record['metadata']['source_workspace']['source_root'], str(self.root))
        self.assertEqual(record['metadata']['source_workspace']['path'], 'entry.txt')
        with self.assertRaises(HTTPError) as error:
            self.api('/api/functional-spaces/index-sources?paths=entry.txt')
        self.assertEqual(error.exception.code, 400)
        with self.assertRaises(HTTPError) as error:
            self.api('/api/functional-spaces/index-sources', {'paths': ['entry.txt'], 'source_root': '/tmp/unbound'})
        self.assertEqual(error.exception.code, 400)
        provider = self.server.control.routing.providers['core.functional_spaces.index-sources']
        self.assertEqual(provider['effects'], 'DATABASE_CHANGE')
        self.assertEqual(provider['arguments_contract']['required'], ['paths'])
