"""Browser exercises the real modeler chrome against controlled diagnostic responses."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
import re
from pathlib import Path
import shutil
from threading import Thread
import unittest
from urllib.parse import parse_qs, urlparse

from lion_studio.seeds import new_project

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright unavailable")
class SupervisionBrowserTests(unittest.TestCase):
    def setUp(self):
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
        self.url = f'http://127.0.0.1:{server.server_port}'

    def launch(self, driver):
        executable = os.environ.get('CHROMIUM_EXECUTABLE') or shutil.which('chromium') or driver.chromium.executable_path
        if not Path(executable).is_file():
            self.skipTest('Chromium unavailable')
        return driver.chromium.launch(executable_path=executable)

    @staticmethod
    def project_state():
        project = new_project('blank')
        return dict(token='fixture', project=project, projects=[dict(id=project['project_id'], name=project['name'])], events=[])

    def test_gate_indicators_trace_journal_and_explicit_recovery(self):
        project_state = self.project_state()
        run = dict(run_id='startup-1', state='BLOCKED', started_at='2026-01-01T10:00:00Z',
                   components=[dict(id=component, status='PASS', summary='HTTP', evidence={})
                               for component in ('studio','local','gateway','missions','broker','session','journal','saas_bridge')]
                              + [dict(id='ingress', status='FAIL', summary='Błąd Ingress', evidence={}),
                                 dict(id='saas_e2e', status='UNKNOWN', summary='Wymagana próba w osobnej rozmowie.',
                                      evidence={'reason':'OPERATOR_DIAGNOSTIC_SEND_REQUIRED'}, duration_ms=17)],
                   log_file='local/startup-1.jsonl',
                   analysis=dict(status='PASS', summary='Priorytet', evidence={'roles':['LOCAL_TRIAGE']}))
        protected_calls = []
        writes = []
        incident = dict(component_id='saas_e2e', trace_id='trace-19', event='REQUEST_FAILED',
                        code='TIMEOUT', events=[{'event':'REQUEST_FAILED'}])
        catalog_requests = []
        token = ['fixture']
        requests = []
        reject_next_post = []
        prefs = {'auto_saas': False}
        def fixture(route):
            req = route.request
            path = urlparse(req.url).path
            client_token = req.headers.get('x-lion-token')
            requests.append((req.method, path, client_token))
            if req.method == 'POST':
                writes.append((path, req.post_data_json))
            if reject_next_post and path == '/api/supervision/retest' and req.method == 'POST':
                token[0] = reject_next_post.pop()
            if path.startswith('/api/supervision') and path != '/api/supervision/session' and client_token != token[0]:
                route.fulfill(status=403,json={'error':'DEBUG_SESSION_TOKEN_REQUIRED' if req.method=='GET' else 'Brak tokenu sesji. Odśwież Studio.'})
                return
            if path.startswith('/api/supervision/') and client_token == token[0]:
                protected_calls.append(path)
            if path == '/api/supervision':
                result = run
            elif path == '/api/supervision/activity':
                result = {'status':'OBSERVED','incidents':[incident]}
            elif path == '/api/supervision/preferences':
                if req.method == 'POST':
                    prefs.update(req.post_data_json)
                result = prefs
            elif path == '/api/supervision/history':
                result = {'runs':[run]}
            elif path == '/api/supervision/events':
                result = {'events':[dict(event='RUN_FINISHED', state='BLOCKED')]}
            elif path in {'/api/supervision/saas-retest','/api/supervision/retest'}:
                run['run_id'] = 'startup-2'
                run['state'] = 'TESTING'
                run['components'][-1]['status'] = 'RUNNING'
                result = run
            elif path == '/api/self-model/catalog':
                catalog_requests.append(run['state'])
                result = {'components': []}
            elif path == '/api/state':
                result = dict(project_state, token=token[0])
            elif path == '/api/supervision/session':
                result = {'token':token[0]}
            else:
                result = {}
            route.fulfill(json=result)

        with sync_playwright() as driver:
            with self.launch(driver) as browser:
                page = browser.new_page(viewport={'width':1600,'height':1000}, reduced_motion='reduce')
                page.route('**/api/**', fixture)
                page.goto(self.url)
                studio = page.locator('#studio')
                expect(studio).to_have_attribute('data-supervision','BLOCKED')
                self.assertEqual(catalog_requests, [])
                self.assertTrue(page.locator('.commandbar').evaluate('(n)=>n.inert'))
                indicator = page.locator('[data-indicator=saas_e2e]')
                expect(indicator).to_have_attribute('data-status', 'UNKNOWN')
                expect(page.locator('#supervision-toggle')).to_contain_text('8/10 · Ingress, SaaS E2E')
                expect(indicator).to_contain_text('oczekuje na zgodę')
                expect(indicator).to_have_attribute('data-incident', '')
                self.assertEqual(indicator.locator('i').evaluate('(n)=>getComputedStyle(n).animationName'), 'none')
                indicator.focus()
                page.keyboard.press('Enter')
                panel = page.locator('#supervision-dialog')
                expect(panel).to_be_visible()
                expect(panel.get_by_label('Element', exact=True)).to_have_value('saas_e2e')
                expect(panel.locator('.supervision-detail')).to_contain_text('OPERATOR_DIAGNOSTIC_SEND_REQUIRED')
                panel.get_by_text('SaaS E2E · TIMEOUT', exact=False).click()
                expect(panel.get_by_text('trace-19', exact=False)).to_be_visible()
                panel.get_by_text('Lokalne dzienniki testów',exact=True).click()
                expect(panel.get_by_text('RUN_FINISHED',exact=False)).to_be_visible()
                cb = panel.get_by_role('checkbox')
                cb.check()
                expect(cb).to_be_enabled()
                self.assertTrue(prefs['auto_saas'])
                self.assertNotIn('/api/supervision/saas-retest', [p for p, _ in writes])
                panel.get_by_role('button', name='Zamknij', exact=True).click()
                compact = page.locator('#modeler-service-status')
                compact.get_by_role('button', name='Wyślij próbę do SaaS', exact=False).click()
                expect(studio).to_have_attribute('data-supervision', 'TESTING')
                expect(indicator).to_have_attribute('data-status','RUNNING')
                run['state'] = 'BLOCKED'
                run['components'][-1].update(status='UNKNOWN', evidence={'reason':'AWAITING_EXACT_READBACK'})
                expect(indicator).to_contain_text('oczekuje na odpowiedź')
                panel.get_by_role('button', name='Zamknij', exact=True).click()
                compact.get_by_role('button', name='Odczytaj odpowiedź SaaS', exact=False).click()
                expect(studio).to_have_attribute('data-supervision', 'TESTING')
                self.assertEqual([p for p, _ in writes].count('/api/supervision/saas-retest'), 1)
                self.assertIn(('/api/supervision/retest',{}), writes)
                run['state'] = 'READY'
                for row in run['components']:
                    row['status']='PASS'
                expect(studio).to_have_attribute('data-supervision', 'READY')
                expect(page.locator('#self-model-inventory-button')).to_have_count(1)
                self.assertEqual(catalog_requests, ['READY'])
                self.assertFalse(page.locator('.commandbar').evaluate('(n)=>n.inert'))
                self.assertIn('/api/supervision/events', protected_calls)
                self.assertIn('/api/supervision/preferences', protected_calls)
                self.assertIn(('/api/supervision/saas-retest',{}), writes)

                # The dedicated challenge passed before an independent exchange failed.
                run['components'][-1]['evidence'] = {
                    'request_id':'startup-saas-check', 'hub_request_id':'studio-hmk-check',
                    'transport_state':'DELIVERED', 'challenge_matched':True,
                    'delivered_at':'2026-01-01T10:01:05Z'}
                incident.update(request_id='request-development-review', at='2026-01-01T10:01:08Z')
                page.reload()
                expect(indicator).to_contain_text('potwierdzono · błąd innego żądania')
                expect(indicator).not_to_have_attribute('data-incident','')
                expect(indicator.locator('i')).to_have_text('✓')
                indicator.click()
                panel.locator('summary').filter(has_text='błąd innego żądania').click()
                expect(panel.get_by_text('request-development-review',exact=False)).to_be_visible()

                # A prior error on the hub alias has a later verified delivery.
                incident.update(request_id='studio-hmk-check', at='2026-01-01T10:01:04Z')
                page.reload()
                expect(indicator).to_contain_text('potwierdzono · błąd przed dostarczeniem')
                expect(indicator).not_to_have_attribute('data-incident','')

                for request_id in ('startup-saas-check', None):
                    incident.update(request_id=request_id, at='2026-01-01T10:01:08Z')
                    page.reload()
                    expect(indicator).to_have_attribute('data-incident','')
                    expect(indicator.locator('i')).to_have_text('!')


                # A rotated process token renews the protected status GET in the same refresh.
                # Old and still-unresolved HTTP incidents do not change the Studio probe verdict.
                token[0]='fixture-2'
                run.update(run_id='startup-3',started_at='2026-01-01T10:03:00Z',finished_at=None,state='TESTING')
                run['analysis']={'status':'RUNNING','summary':'Analiza LOCAL','evidence':{}}
                run['components'][-1].update(status='UNKNOWN',evidence={'reason':'OPERATOR_DIAGNOSTIC_SEND_REQUIRED'})
                incident.update(component_id='studio',at='2026-01-01T10:02:57Z',event='FETCH_FAILED',code='NETWORK_REQUEST_FAILED')
                write_count=len(writes)
                before=len(requests)
                page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                expect(page.locator('#supervision-toggle')).to_contain_text('9/10 · trwa analiza LOCAL · SaaS E2E')
                self.assertIn(('GET','/api/supervision','fixture-2'), requests[before:])
                self.assertIn(('GET','/api/supervision/session',None), requests[before:])
                self.assertEqual(len([v for v in writes[write_count:] if v[0].startswith('/api/supervision/')]),0)
                studio_led=page.locator('[data-indicator=studio]')
                studio_led.click()
                expect(panel).to_contain_text('zarejestrowano przed testem')
                expect(studio_led).not_to_have_attribute('data-incident','')
                expect(panel.get_by_role('button',name='Powtórz testy',exact=True)).to_be_disabled()

                run.update(state='READY',finished_at='2026-01-01T10:04:00Z')
                run['components'][-1].update(status='PASS',evidence={'transport_state':'DELIVERED','challenge_matched':True})
                incident.update(at='2026-01-01T10:04:07Z',event='HTTP_ERROR',code='HTTP_ERROR')
                page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                expect(studio).to_have_attribute('data-supervision','READY')
                panel.get_by_role('button',name='Zamknij',exact=True).click()
                studio_led.click()
                expect(studio_led).to_contain_text('potwierdzono · błąd żądania po teście')
                expect(studio_led.locator('i')).to_have_text('✓')
                expect(studio_led).to_have_attribute('data-request-incident','')
                expect(studio_led).not_to_have_attribute('data-incident','')
                expect(indicator).not_to_contain_text('oczekuje na zgodę')

                reject_next_post.append('fixture-3')
                before=len(writes)
                panel.get_by_role('button',name='Powtórz testy',exact=True).click()
                expect(panel).to_contain_text('Sesja Studio zmieniła się')
                expect(studio).to_have_attribute('data-supervision','READY')
                self.assertEqual([v for v in writes[before:] if v[0].startswith('/api/supervision/')],[('/api/supervision/retest',{})])

    def test_startup_shell_before_scripts_on_desktop_and_phone(self):
        with sync_playwright() as driver, self.launch(driver) as browser:
            for width in (1600, 390):
                with self.subTest(width=width):
                    page = browser.new_page(java_script_enabled=False, viewport={'width': width, 'height': 820})
                    page.goto(self.url)
                    sidebar = page.locator('#sidebar')
                    expect(sidebar.get_by_role('heading', name='Projekt i pliki')).to_be_visible()
                    status = sidebar.locator('#startup-status')
                    expect(status).to_be_in_viewport()
                    expect(status.locator('.startup-spinner')).to_be_visible()
                    self.assertTrue(status.inner_text().strip())
                    expect(page.locator('#loading')).to_be_hidden()
                    self.assertTrue(page.locator('.topbar,.commandbar,.workspace,.console,.inspector,.statusbar')
                                    .evaluate_all('(nodes) => nodes.every(node=>node.inert)'))
                    box = status.bounding_box()
                    self.assertGreaterEqual(box['x'], 0)
                    self.assertLessEqual(box['x'] + box['width'], width + 1)
                    page.close()

    def test_focus_pending_project_hydration_error_recovery_and_retest(self):
        run = dict(run_id='startup-focus', state='TESTING', components=[
            dict(id='studio', status='PASS'), dict(id='saas_e2e', status='RUNNING')])
        pending_state = []
        pending_navigation = []
        project_state = self.project_state()
        project = project_state['project']
        project['metadata']['catalog_view'] = dict(catalog_id='fixture', revision=1)
        project_state['projects'].append(dict(id='unavailable-project', name='Niedostępny projekt'))

        def fixture(route):
            path = urlparse(route.request.url).path
            if path == '/api/state':
                pending_state.append(route)
                return
            if path == '/api/architecture/navigate':
                pending_navigation.append(route)
                return
            if path == '/api/project':
                requested = parse_qs(urlparse(route.request.url).query).get('id')
                if requested == [project['project_id']]:
                    route.fulfill(json={'project':project, 'events':[]})
                else:
                    route.fulfill(status=404, json={'error':'Nie odnaleziono projektu'})
                return
            replies = {'/api/supervision': run, '/api/supervision/session': {'token':'fixture'}}
            route.fulfill(json=replies.get(path, {}))

        with sync_playwright() as driver, self.launch(driver) as browser:
            page = browser.new_page(viewport={'width': 1600, 'height': 950})
            page.add_init_script("localStorage.setItem('lion.modeler.panels.v1', JSON.stringify({sidebar:true,inspector:false}))")
            page.route('**/api/**', fixture)
            page.goto(self.url)
            studio = page.locator('#studio')
            sidebar = page.locator('#sidebar')
            card = sidebar.locator('#startup-status')
            details = card.locator('#startup-diagnostics')
            expect(card).to_contain_text(re.compile(r'SaaS E2E'))
            expect(card).to_contain_text('1/2')
            expect(card).to_be_in_viewport()
            expect(sidebar.locator('[data-panel-collapse]')).to_be_hidden()
            self.assertTrue(page.locator('.workspace').evaluate('(n)=>n.inert'))
            self.assertNotEqual(page.locator('.workspace').evaluate('(n)=>getComputedStyle(n).filter'), 'none')
            self.assertFalse(pending_state, 'Project must not load before supervision admits work')
            details.focus()
            page.keyboard.press('Enter')
            expect(page.locator('#supervision-dialog')).to_be_visible()
            page.keyboard.press('Escape')

            # A passed gate must not expose the empty model while /api/state is pending.
            run['state'] = 'READY'
            run['components'][-1]['status'] = 'PASS'
            with page.expect_request(lambda r: urlparse(r.url).path == '/api/state'):
                page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(studio).to_have_attribute('data-project-load','loading')
            expect(card).to_be_visible()
            expect(page.locator('#loading')).to_be_hidden()
            self.assertTrue(page.locator('.commandbar').evaluate('(n)=>n.inert'))
            pending_state.pop().fulfill(status=503, json={'error':'Projekt chwilowo niedostępny'})
            retry = card.locator('#startup-retry')
            expect(retry).to_be_visible()
            expect(studio).to_have_attribute('data-project-load','error')
            expect(card).to_contain_text(re.compile('projekt', re.I))
            with page.expect_request(lambda r: urlparse(r.url).path == '/api/state'):
                retry.click()
            with page.expect_request(lambda r: urlparse(r.url).path == '/api/architecture/navigate'):
                pending_state.pop().fulfill(json=project_state)
            expect(card).to_be_visible()
            self.assertTrue(page.locator('.workspace').evaluate('(n)=>n.inert'))
            project['metadata']['navigation'] = dict(node_id=None, loaded_children=1, total_children=1)
            pending_navigation.pop().fulfill(json={'project':project})
            expect(card).to_be_hidden()
            self.assertFalse(page.locator('.workspace').evaluate('(n)=>n.inert'))
            expect(sidebar.locator('[data-panel-restore]')).to_be_visible()

            selector = page.locator('#project-select')
            selector.select_option('unavailable-project')
            expect(studio).to_have_attribute('data-project-load','error')
            expect(card).to_be_visible()
            card.locator('#startup-previous').click()
            expect(card).to_be_hidden()
            expect(selector).to_have_value(project['project_id'])

            # Rerunning the checks from a maximized drawing must reveal the project
            # panel temporarily and preserve the operator's previous layout.
            page.locator('#scene-maximize').click()
            expect(studio).to_have_class(re.compile('scene-maximized'))
            run['state'] = 'BLOCKED'
            run['components'][-1].update(status='UNKNOWN', summary='Czeka na zgodę',
                                          evidence={'reason':'OPERATOR_DIAGNOSTIC_SEND_REQUIRED'})
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(card).to_be_in_viewport()
            expect(card).to_contain_text('SaaS E2E')
            expect(sidebar.get_by_role('button',name='Wyślij próbę do SaaS', exact=False)).to_be_in_viewport()
            self.assertTrue(page.evaluate("JSON.parse(localStorage.getItem('lion.modeler.panels.v1')).sidebar"))
            run['state'] = 'READY'
            run['components'][-1]['status'] = 'PASS'
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(card).to_be_hidden()
            expect(studio).to_have_class(re.compile('scene-maximized'))
