"""Regression: the LIVE owner, not the saved design catalog, binds Manual."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from urllib.request import urlopen
from urllib.error import HTTPError

import test_branch_catalog_r16_2 as fixture
import test_navigation_producer_r16_5_1 as http
from lion_studio.problem_selection import check_current
from lion_studio.store import ConflictError


class LiveManualSelectionTests(unittest.TestCase):
    setUp = fixture.BranchCatalogR162Tests.setUp
    start_http = http.NavigationProducerTests.start_http
    post = http.NavigationProducerTests.post

    def observe(self):
        live = self.server.live_workspace
        pid = self.project['project_id']
        status = live.status(pid, True)
        live.sessions[status['scope']].future.result(timeout=12)
        head = live.peek(pid)
        self.assertIn(head['status'], {'READY', 'PARTIAL'}, head)
        with urlopen(f'http://127.0.0.1:{self.server.server_port}/api/live/view?project_id={pid}&generation={head["generation"]}', timeout=10) as response:
            return json.load(response)['project']

    def open_live(self):
        self.start_http()
        from lion_studio.runtime_bridge import RuntimeBridge
        runtime = RuntimeBridge(self.base / 'workspace')
        no_send = self.service.invoke
        self.service.invoke = lambda op, args: {'result': runtime.binding()} if op == 'runtime.binding' else no_send(op,args)
        self.source_bytes = b'def run():\n    return 17\n\nrun()\n'
        (self.root / 'run_core.py').write_bytes(self.source_bytes)
        return self.observe()

    def request(self, project, name='run_core.py', origin='SCENE'):
        node = next(n for n in project['artifacts'] if n['name'] == name)
        return {'ref': {'kind':'ARTIFACT','id':node['id'],'revision':node['revision'],
                       'project_id':project['project_id']},
                'context': {'project_id':project['project_id'],'project_revision':project['revision'],
                            'project':deepcopy(project)}, 'origin':origin}

    def resolve(self, request):
        return self.post('/api/development/selection/resolve', request)['selection']

    def reject(self, request, code):
        with self.assertRaises(HTTPError) as error:
            self.resolve(request)
        self.assertEqual(error.exception.code, 409)
        self.assertIn(code, error.exception.read().decode('utf-8'))

    def navigate(self, previous, node):
        view = previous['metadata']['catalog_view']
        reply = self.post('/api/architecture/navigate', {
            'catalog_id':view['catalog_id'],'revision':view['revision'],'node_id':node,
            'mode':'design','offset':0,'limit':36,'context_limit':12,
            'project':previous,'prior_draft':previous['metadata'].get('navigation_draft')})
        page = reply['project']
        for key in ('project_id','revision','name','created_at','updated_at','frame'):
            if key in previous: page[key] = deepcopy(previous[key])
        page['metadata'] = {**previous['metadata'], **page['metadata']}
        page['metadata']['navigation_draft'] = reply['draft']
        return page

    def test_current_live_file_resolves_and_prepares_without_send(self):
        scene = self.open_live()
        self.assertNotEqual(scene['metadata']['catalog_view']['catalog_id'], self.catalog_id)
        self.assertEqual(scene['revision'], self.project['revision'])
        request = self.request(scene)
        selection = self.resolve(request)
        self.assertEqual(selection['artifact']['name'], 'run_core.py')
        self.assertFalse(selection['historical'])
        proof = selection['selection_resolution']
        self.assertEqual(proof['live_generation'], scene['metadata']['live_generation'])
        self.assertEqual(proof['source_pin']['sha256'], sha256(self.source_bytes).hexdigest())
        prepared = self.post('/api/development/problem/prepare', {
            'id':'live-manual-fixture','description':'Zaplanuj rozwój wybranego pliku.',
            'ref':request['ref'],'context':request['context'],'coordinator':'LOCAL',
            'selection_policy':'BOUND_ARTIFACT_V1','selection':{k:selection[k] for k in ('origin','context_digest','selection_digest')}})['run']
        self.assertEqual(prepared['bound_subject']['selection_digest'], selection['selection_digest'])
        check_current(self.service, prepared)
        self.assertEqual(self.server.store.get(scene['project_id']), self.project)
        self.assertEqual(self.calls, [])

    def test_navigation_symbol_and_return_use_same_published_owner(self):
        scene = self.open_live()
        request = self.request(scene)
        file_id = request['ref']['id']
        first = self.resolve(request)
        inner = self.navigate(scene, file_id)
        symbol = self.resolve(self.request(inner, 'run', 'PANEL'))
        self.assertEqual(symbol['artifact']['name'], 'run')
        self.assertEqual(symbol['selection_resolution']['live_generation'], first['selection_resolution']['live_generation'])
        returned = self.navigate(inner, scene['metadata']['initial_scope'])
        second = self.resolve(self.request(returned))
        self.assertEqual(first['selection_digest'], second['selection_digest'])

    def test_forged_catalog_scope_and_tampered_node_are_rejected(self):
        scene = self.open_live()
        for key, value in [('catalog_id','live-catalog:forged'), ('revision', 77)]:
            req = self.request(scene)
            req['context']['project']['metadata']['catalog_view'][key] = value
            self.reject(req,'DEVELOPMENT_LIVE_SELECTION_PIN_CHANGED')
        req = self.request(scene)
        req['context']['project']['metadata']['live_scope'] = 'live:foreign'
        self.reject(req,'DEVELOPMENT_LIVE_SELECTION_PIN_CHANGED')
        req = self.request(scene)
        node = next(n for n in req['context']['project']['artifacts'] if n['id']==req['ref']['id'])
        node['description'] = 'unverified client modification'
        self.reject(req,'DEVELOPMENT_SAVE_PROJECT_FIRST')

    def test_changed_bytes_fail_before_model_capture(self):
        scene = self.open_live()
        with self.server.live_workspace.lock:
            (self.root/'run_core.py').write_text('def run(): return 42\n',encoding='utf-8')
            # Keep the published head fixed in this check; the source-pin guard
            # must reject even before the next observer generation.
            self.reject(self.request(scene),'LIVE_PINNED_BYTES_CHANGED')

    def test_history_read_only_after_generation_changes(self):
        scene = self.open_live()
        old = self.resolve(self.request(scene))
        (self.root/'run_core.py').write_text('def run(): return 42\n',encoding='utf-8')
        current = self.observe()
        self.assertGreater(current['metadata']['live_generation'], scene['metadata']['live_generation'])
        previous = self.resolve(self.request(scene))
        self.assertTrue(previous['historical'])
        self.assertNotEqual(previous['selection_digest'], old['selection_digest'])
        self.assertFalse(any(row.get('path')=='run_core.py' for row in previous['source_pins']))
        req = self.request(scene)
        with self.assertRaises(HTTPError) as denied:
            self.post('/api/development/problem/prepare', {
                'id':'historic-no-start','description':'Zaplanuj rozwój.',
                'ref':req['ref'],'context':req['context'],
                'selection_policy':'BOUND_ARTIFACT_V1',
                'selection':{k:previous[k] for k in ('origin','context_digest','selection_digest')}})
        self.assertIn(denied.exception.code,(400,409,422))
        self.assertFalse(self.resolve(self.request(current))['historical'])

    def test_explicit_history_view_is_read_only_even_at_head(self):
        scene = self.open_live()
        req = self.request(scene)
        req['context']['live_history'] = True
        self.assertTrue(self.resolve(req)['historical'])


    def test_source_interior_maps_to_canonical_live_symbol(self):
        scene = self.open_live()
        self.server._control = None
        project = self.post('/api/source/analyze', {'path':'run_core.py'})['project']
        meta = scene['metadata']
        project['metadata']['source_model']['live_parent'] = {
            'project_id':scene['project_id'],'project_revision':scene['revision'],
            'scope':meta['live_scope'],'generation':meta['live_generation'],
            'catalog_id':meta['catalog_view']['catalog_id'],
            'catalog_revision':meta['catalog_view']['revision']}
        expected = self.resolve(self.request(self.navigate(scene,self.request(scene)['ref']['id']),'run','PANEL'))
        req = self.request(project, 'run', 'PANEL')
        try:
            selected = self.resolve(req)
        except HTTPError as exc:
            self.fail(exc.read().decode('utf-8'))
        self.assertEqual(selected['artifact']['id'],expected['artifact']['id'])
        self.assertEqual(selected['selection_resolution']['live_generation'],meta['live_generation'])
        self.assertFalse(selected['historical'])
        tampered = deepcopy(req)
        tampered['context']['project']['metadata']['source_model']['live_parent']['scope']='live:fake'
        self.reject(tampered,'DEVELOPMENT_LIVE_SELECTION_PIN_CHANGED')

    def test_simulation_then_live_selection(self):
        scene = self.open_live()
        self.server._control = None
        req = self.request(scene)
        simulation = self.post('/api/simulate', {'project':scene,
            'selected_artifact_id':req['ref']['id'],'max_steps':20})
        self.assertIsNotNone(simulation.get('source_process'),simulation)
        self.assertEqual(self.resolve(req)['artifact']['name'],'run_core.py')


    def test_head_advances_during_materialization_and_old_program_is_not_retargeted(self):
        from unittest.mock import patch
        scene = self.open_live()
        req = self.request(scene)
        selection = self.resolve(req)
        program = self.post('/api/development/problem/prepare', {
            'id':'frozen-before-head-advance','description':'Zaplanuj rozwój.',
            'ref':req['ref'],'context':req['context'],
            'selection_policy':'BOUND_ARTIFACT_V1','selection':{k:selection[k] for k in ('origin','context_digest','selection_digest')}})['run']
        owner = self.server.live_workspace
        original = self.service.model.subject
        def advancing(*args, **kwargs):
            result = original(*args, **kwargs)
            (self.root/'another.py').write_bytes(b'VALUE = 2\n')
            self.observe()
            return result
        with patch.object(self.service.model,'subject',side_effect=advancing):
            late = self.resolve(req)
        self.assertTrue(late['historical'])
        with self.assertRaises(ConflictError):
            check_current(self.service,program)
        self.assertEqual(program['bound_subject']['selection_digest'],selection['selection_digest'])


class LiveManualBrowserTests(unittest.TestCase):
    """Separate real-browser regression; startup qualification is fixture-only."""
    setUp = LiveManualSelectionTests.setUp
    start_http = LiveManualSelectionTests.start_http
    observe = LiveManualSelectionTests.observe
    open_live = LiveManualSelectionTests.open_live

    def test_real_chrome_simulation_navigation_and_manual(self):
        import os
        from pathlib import Path
        import shutil
        import subprocess
        import tempfile
        import time

        node = shutil.which('node')
        chrome = os.environ.get('CHROMIUM_EXECUTABLE') or shutil.which('chromium') or shutil.which('chrome')
        if not chrome and os.name == 'nt':
            chrome = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
        if not node or not chrome or not Path(chrome).is_file():
            self.skipTest('Chromium/Node not available')
        if subprocess.run([node,'-e','process.exit(typeof WebSocket === "function" ? 0 : 1)'],
                          capture_output=True,timeout=5).returncode:
            self.skipTest('Node WebSocket support unavailable')
        self.open_live()
        self.server._control = None
        with tempfile.TemporaryDirectory(prefix='lion-manual-browser-') as tmp:
            profile = Path(tmp)/'profile'
            browser = subprocess.Popen([chrome,'--headless=new','--disable-gpu','--remote-debugging-port=0',
                '--no-first-run','--no-default-browser-check','--window-size=1800,1000',
                f'--user-data-dir={profile}','about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            try:
                portfile = profile/'DevToolsActivePort'
                for _ in range(100):
                    if portfile.exists(): break
                    if browser.poll() is not None: self.fail('Chrome exited')
                    time.sleep(.1)
                port = portfile.read_text().splitlines()[0]
                with urlopen(f'http://127.0.0.1:{port}/json/list',timeout=4) as q:
                    pages=json.load(q)
                ws=next(p['webSocketDebuggerUrl'] for p in pages if p['type']=='page')
                conf=Path(tmp)/'connection.json'
                conf.write_text(json.dumps({'ws':ws,'token':self.server.token,
                    'url':f'http://127.0.0.1:{self.server.server_port}/'}),encoding='utf-8')
                result=subprocess.run([node,str(Path(__file__).parent/'fixtures/live_manual_browser.mjs'),str(conf)],
                    capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=95)
                print(result.stdout)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                self.assertIn('MANUAL_PICKER_PREPARED',result.stdout)
                self.assertIn('MANUAL_PREPARED',result.stdout)
                self.assertIn('SIMULATION_PLAYING',result.stdout)
            finally:
                browser.terminate()
                browser.wait(timeout=10)
