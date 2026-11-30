"""Browser exercises the real modeler chrome against controlled diagnostic responses."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import shutil
from threading import Thread
import unittest
from urllib.parse import urlparse

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright unavailable")
class SupervisionBrowserTests(unittest.TestCase):
    def test_gate_indicators_trace_journal_and_explicit_recovery(self):
        static = Path(__file__).resolve().parents[1] / 'src' / 'lion_studio' / 'web'
        class QuietHandler(SimpleHTTPRequestHandler):
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=static))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        run = dict(run_id='startup-1', state='BLOCKED', started_at='2026-01-01T10:00:00Z',
                   components=[dict(id='studio', status='PASS', summary='HTTP', evidence={}),
                               dict(id='saas_e2e', status='FAIL', summary='Brak potwierdzenia',
                                    evidence={'challenge_observed': False}, duration_ms=17)],
                   log_file='local/startup-1.jsonl',
                   analysis=dict(status='PASS', summary='Priorytet', evidence={'roles':['LOCAL_TRIAGE']}))
        protected_calls = []
        writes = []
        prefs = {'auto_saas': False}
        def fixture(route):
            req = route.request
            path = urlparse(req.url).path
            if req.method == 'POST':
                writes.append((path, req.post_data_json))
            if path.startswith('/api/supervision/') and req.headers.get('x-lion-token') == 'fixture':
                protected_calls.append(path)
            if path == '/api/supervision':
                result = run
            elif path == '/api/supervision/activity':
                result = {'status':'OBSERVED','incidents':[dict(component_id='saas_e2e', trace_id='trace-19',
                    event='REQUEST_FAILED', code='TIMEOUT', events=[{'event':'REQUEST_FAILED'}])]}
            elif path == '/api/supervision/preferences':
                if req.method == 'POST':
                    prefs.update(req.post_data_json)
                result = prefs
            elif path == '/api/supervision/history':
                result = {'runs':[run]}
            elif path == '/api/supervision/events':
                result = {'events':[dict(event='RUN_FINISHED', state='BLOCKED')]}
            elif path == '/api/supervision/saas-retest':
                run['run_id'] = 'startup-2'
                run['state'] = 'TESTING'
                run['components'][1]['status'] = 'RUNNING'
                result = run
            elif path in {'/api/state', '/api/supervision/session'}:
                result = {'token':'fixture'}
            else:
                result = {}
            route.fulfill(json=result)

        with sync_playwright() as driver:
            executable = os.environ.get('CHROMIUM_EXECUTABLE') or shutil.which('chromium') or driver.chromium.executable_path
            if not Path(executable).is_file():
                self.skipTest('Chromium unavailable')
            with driver.chromium.launch(executable_path=executable) as browser:
                page = browser.new_page(viewport={'width':1600,'height':1000}, reduced_motion='reduce')
                page.route('**/api/**', fixture)
                page.goto(f'http://127.0.0.1:{server.server_port}')
                studio = page.locator('#studio')
                expect(studio).to_have_attribute('data-supervision','BLOCKED')
                self.assertTrue(page.locator('.commandbar').evaluate('(n)=>n.inert'))
                indicator = page.locator('[data-indicator=saas_e2e]')
                expect(indicator).to_have_attribute('data-status', 'FAIL')
                expect(indicator).to_have_attribute('data-incident', '')
                self.assertEqual(indicator.locator('i').evaluate('(n)=>getComputedStyle(n).animationName'), 'none')
                indicator.focus()
                page.keyboard.press('Enter')
                panel = page.locator('#supervision-dialog')
                expect(panel).to_be_visible()
                expect(panel.get_by_label('Element', exact=True)).to_have_value('saas_e2e')
                expect(panel.locator('.supervision-detail')).to_contain_text('challenge_observed')
                panel.get_by_text('SaaS E2E · TIMEOUT', exact=False).click()
                expect(panel.get_by_text('trace-19', exact=False)).to_be_visible()
                panel.get_by_text('Lokalne dzienniki testów',exact=True).click()
                expect(panel.get_by_text('RUN_FINISHED',exact=False)).to_be_visible()
                cb = panel.get_by_role('checkbox')
                cb.check()
                expect(cb).to_be_enabled()
                self.assertTrue(prefs['auto_saas'])
                self.assertNotIn('/api/supervision/saas-retest', [p for p, _ in writes])
                panel.get_by_role('button', name='Wyślij próbę do SaaS i powtórz testy').click()
                expect(studio).to_have_attribute('data-supervision', 'TESTING')
                expect(indicator).to_have_attribute('data-status','RUNNING')
                run['state'] = 'READY'
                run['components'][1]['status'] = 'PASS'
                expect(studio).to_have_attribute('data-supervision', 'READY')
                self.assertFalse(page.locator('.commandbar').evaluate('(n)=>n.inert'))
                self.assertIn('/api/supervision/events', protected_calls)
                self.assertIn('/api/supervision/preferences', protected_calls)
                self.assertIn(('/api/supervision/saas-retest',{}), writes)
