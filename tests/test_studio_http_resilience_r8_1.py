"""HTTP delivery survives diagnostic-console failure; Windows binds exclusively."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import socket
import tempfile
from threading import Thread
import unittest
from unittest.mock import Mock, patch
from urllib.request import ProxyHandler, build_opener
from urllib.error import HTTPError

from lion_studio import server as module
from lion_studio.server import Handler, StudioHTTPServer


class FailedConsole(io.StringIO):
    def write(self, text):
        raise OSError('ISOLATED_CONSOLE_WRITE_FAILURE')


class HTTPConsoleResilienceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name) / 'source'; cls.root.mkdir()
        (cls.root / 'run_studio.py').write_text('# isolated source fixture\n', encoding='utf-8')
        cls.server = StudioHTTPServer(('127.0.0.1', 0), Path(cls.temp.name) / 'workspace', source_root=cls.root)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True); cls.thread.start()
        cls.url = 'http://127.0.0.1:' + str(cls.server.server_port)
        cls.opener = build_opener(ProxyHandler({}))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join(); cls.temp.cleanup()

    def request(self, path):
        try:
            response = self.opener.open(self.url + path, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.read()

    def malformed(self):
        with socket.create_connection(('127.0.0.1', self.server.server_port), timeout=5) as connection:
            # A valid version with an extra word fails before self.path is set.
            connection.sendall(b'GET / extra HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n')
            data = b''
            while True:
                block = connection.recv(65536)
                if not block:
                    return data
                data += block

    def test_write_failure_still_delivers_root_health_and_malformed_400(self):
        errors = io.StringIO()
        with redirect_stdout(FailedConsole()), redirect_stderr(errors):
            status, html = self.request('/')
            self.assertEqual(status, 200); self.assertIn(b'<html', html.lower())
            status, health = self.request('/api/health')
            self.assertEqual(status, 200); self.assertEqual(json.loads(health)['version'], module.VERSION)
            self.assertIn(b' 400 ', self.malformed().split(b'\r\n', 1)[0])
        self.assertNotIn('Traceback', errors.getvalue())

    def test_closed_console_still_delivers_root_health_and_malformed_400(self):
        output = io.StringIO(); output.close(); errors = io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            self.assertEqual(self.request('/')[0], 200)
            self.assertEqual(self.request('/api/health')[0], 200)
            self.assertIn(b' 400 ', self.malformed().split(b'\r\n', 1)[0])
        self.assertNotIn('Traceback', errors.getvalue())

    def test_unexpected_handler_error_still_sends_500_with_broken_console(self):
        errors = io.StringIO()
        with patch.object(module.mimetypes, 'guess_type', side_effect=RuntimeError('PRIVATE_ERROR_PAYLOAD')):
            with redirect_stdout(FailedConsole()), redirect_stderr(errors):
                status, body = self.request('/')
        self.assertEqual(status, 500); self.assertIn('error', json.loads(body))
        self.assertNotIn('PRIVATE_ERROR_PAYLOAD', body.decode())
        self.assertNotIn('Traceback', errors.getvalue())
        self.assertEqual(self.request('/api/health')[0], 200)

    def test_log_omits_query_payload_and_handles_unparsed_request(self):
        handler = Handler.__new__(Handler); output = io.StringIO()
        with redirect_stdout(output):
            handler.log_message('code %d, message %s', 400, 'PRIVATE_BAD_REQUEST_TOKEN')
            handler.command = 'GET'
            handler.path = '/api/source/read?token=PRIVATE_QUERY_TOKEN&path=C:/private/source.py'
            handler.log_message('"%s" %s %s', 'PRIVATE_REQUEST_LINE', '200', '-')
        text = output.getvalue()
        self.assertIn('<unparsed> 400', text); self.assertIn('/api/source/read 200', text)
        self.assertNotIn('PRIVATE', text); self.assertNotIn('C:/private', text)


class ExclusiveBindingTests(unittest.TestCase):
    def bare_server(self):
        value = StudioHTTPServer.__new__(StudioHTTPServer)
        value.socket = Mock(); value.allow_reuse_address = True
        return value

    def test_windows_exclusive_option_precedes_bind_and_disables_reuse(self):
        value = self.bare_server(); calls = []
        value.socket.setsockopt.side_effect = lambda *args: calls.append(('option', args))
        with patch.object(module.sys, 'platform', 'win32'), patch.object(module.socket, 'SO_EXCLUSIVEADDRUSE', 43810, create=True):
            with patch.object(module.ThreadingHTTPServer, 'server_bind', autospec=True, side_effect=lambda instance: calls.append(('bind', instance.allow_reuse_address))):
                value.server_bind()
        self.assertEqual(calls, [('option', (socket.SOL_SOCKET, 43810, 1)), ('bind', False)])
        self.assertFalse(value.allow_reuse_address)

    def test_posix_preserves_reuse_and_does_not_set_windows_option(self):
        value = self.bare_server()
        with patch.object(module.sys, 'platform', 'linux'), patch.object(module.socket, 'SO_EXCLUSIVEADDRUSE', 43810, create=True):
            with patch.object(module.ThreadingHTTPServer, 'server_bind', autospec=True) as bind:
                value.server_bind()
        value.socket.setsockopt.assert_not_called(); bind.assert_called_once_with(value)
        self.assertTrue(value.allow_reuse_address)


if __name__ == '__main__':
    unittest.main()
