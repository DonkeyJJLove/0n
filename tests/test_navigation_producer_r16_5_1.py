"""Use the real navigation producer and browser envelope, not a hand-made lens."""
from copy import deepcopy
import json
import threading
import unittest
from pathlib import Path
from lion_studio.server import StudioHTTPServer
from lion_studio.catalog_store import CatalogStore
from lion_studio.communication_hub import CommunicationHub
from lion_studio.holomosaic import canonical
from test_branch_canonical_r16_1 import CanonicalOwner
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import test_branch_catalog_r16_2 as fixture
from test_browser_snapshot_r16_3 import through_browser

class NavigationProducerTests(unittest.TestCase):
    setUp=fixture.BranchCatalogR162Tests.setUp
    body=fixture.BranchCatalogR162Tests.body
    wait_for=fixture.BranchCatalogR162Tests.wait_for

    def start_http(self):
        thread=threading.Thread(target=self.server.serve_forever,daemon=True);thread.start()
        self.addCleanup(thread.join,4);self.addCleanup(self.server.shutdown)
    def post(self,path,body):
        request=Request('http://127.0.0.1:%d%s'%(self.server.server_port,path),data=json.dumps(body).encode(),
            headers={'Content-Type':'application/json','X-Lion-Token':self.server.token})
        with urlopen(request,timeout=10) as response:return json.load(response)
    def navigate(self,node):
        previous=deepcopy(self.project); view=previous['metadata']['catalog_view']
        result=self.post('/api/architecture/navigate',through_browser({'catalog_id':view['catalog_id'],
            'revision':view['revision'],'node_id':node,'mode':'design','offset':0,'limit':36,'context_limit':12,
            'project':previous,'prior_draft':previous['metadata'].get('navigation_draft')}))
        page=result['project']
        for key in ('project_id','revision','name','created_at','updated_at'):
            if key in previous:page[key]=deepcopy(previous[key])
        page['frame']=deepcopy(previous['frame'])
        page['metadata']={**previous['metadata'],**page['metadata']}
        if result.get('draft'):page['metadata']['navigation_draft']=result['draft']
        self.project=through_browser(page)
        self.selected=next(n for n in self.project['artifacts'] if n.get('metadata',{}).get('navigation_role')=='context_boundary')
        self.assertTrue(page['metadata']['navigation']['draft_applied'])
        self.assertEqual(result['draft']['nodes'],[]);self.assertEqual(result['draft']['relations'],[])

    def test_real_navigation_then_http_prepare_does_not_require_save(self):
        self.start_http();saved=deepcopy(self.project)
        catalog=self.catalogs.get(self.catalog_id)
        node=next(n for n in catalog['nodes'] if n['name']=='run_studio.py')
        self.navigate(node['id'])
        result=self.post('/api/development/prepare',self.body('development-public-navigation'))['run']
        self.assertEqual(result['state'],'PREPARED')
        self.assertEqual(result['subject_ref']['id'],self.selected['metadata']['navigation_target_id'])
        self.assertEqual(self.server.store.get(saved['project_id']),saved)
        self.assertEqual(self.calls,[])

    def test_second_navigation_with_prior_empty_draft_is_accepted(self):
        self.start_http();catalog=self.catalogs.get(self.catalog_id)
        node=next(n for n in catalog['nodes'] if n['name']=='run_studio.py')
        self.navigate(node['id']);self.navigate(node['id'])
        result=self.post('/api/development/prepare',self.body('development-second-navigation'))['run']
        self.assertEqual(result['state'],'PREPARED');self.assertEqual(self.calls,[])

    def test_real_edit_after_navigation_remains_rejected(self):
        self.start_http();catalog=self.catalogs.get(self.catalog_id)
        node=next(n for n in catalog['nodes'] if n['name']=='run_studio.py')
        self.navigate(node['id']);self.project['artifacts'][0]['position'][0]+=.5
        with self.assertRaises(HTTPError) as response:self.post('/api/development/prepare',self.body())
        self.assertEqual(response.exception.code,409)
        text=response.exception.read().decode()
        self.assertIn('DEVELOPMENT_SAVE_PROJECT_FIRST',text)
        self.assertIn('project.artifacts',text)
        mismatch=next(e for e in self.server.diagnostics.events(component='mission')['items'] if e['event']=='VIEW_MISMATCH')
        self.assertIn('position',mismatch['details']['operation'])

    def test_real_http_navigation_of_actual_server_file_reaches_archived_plan(self):
        root = Path(__file__).resolve().parents[1]
        workspace = self.base / 'actual-candidate-workspace'
        server = StudioHTTPServer(('127.0.0.1', 0), workspace, source_root=root)
        self.addCleanup(server.server_close)
        owner = CanonicalOwner()
        hub = CommunicationHub(workspace, owner)
        class ControlledControl:
            routing = None
            def dispatch(self, operation, args):
                if operation == 'communication.plan':
                    server._test_hub_body = deepcopy(args)
                    value = hub.plan(args)
                elif operation == 'communication.execute': value = hub.execute(args['request_id'], args['plan_digest'])
                elif operation == 'communication.status': value = hub.status(args['request_id'], args.get('refresh', False))
                elif operation == 'communication.transport': value = hub.transport(args['request_id'], args['plan_digest'], args['leg_id'])
                else: value = owner(operation, args)
                return {'result': value}
        server._control = ControlledControl()
        server._catalogs = CatalogStore(workspace, seed=False)
        service = server.development
        service.ensure_provider = lambda: {'state': 'CONTROLLED_RUNTIME_OWNER_NOT_LIVE_SAAS'}
        server.holomosaic.poll_interval = .02
        server.holomosaic.max_watch_seconds = 10
        project = server.store.get(server.self_workspace.default_project_id())
        catalog = server.catalogs.get(project['metadata']['catalog_view']['catalog_id'])
        origin = next(n for n in catalog['nodes'] if n.get('source', {}).get('path') == 'run_studio.py')
        self.server=server;self.project=project
        self.start_http();self.navigate(origin['id']);project=self.project
        target = next(n for n in catalog['nodes'] if n.get('source', {}).get('path') == 'src/lion_studio/server.py' and n['kind'] == 'file')
        node = next(n for n in project['artifacts'] if n.get('metadata', {}).get('navigation_target_id') == target['id'])
        prepared = self.post('/api/development/prepare',{'id': 'development-actual-src-r162', 'description': 'Zaplanuj rozwój wybranej gałęzi.',
            'ref': {'kind': 'ARTIFACT', 'id': node['id'], 'revision': node['revision'], 'project_id': project['project_id']},
            'context': {'project_id': project['project_id'], 'project_revision': project['revision'], 'project': project}})['run']
        self.assertEqual(prepared['subject_ref']['id'], target['id'])
        self.assertTrue(prepared['selection_resolution']['boundary_reference'])
        self.assertLessEqual(len(prepared['prompt_preview'].encode()), prepared['budget']['max_input_bytes'])
        started = service.start({'id': prepared['id'], 'expected_digest': prepared['digest']})['run']
        self.assertEqual(started['state'], 'SUBMITTED', started.get('reason'))
        self.wait_for(lambda: owner.count('runtime.conversations.dispatch') == 1)
        self.assertEqual(owner.count('runtime.conversations.chat'), 1)
        self.assertLessEqual(len(owner.chat_body['message']), 8000)
        exchange = server.holomosaic._raw(started['transport']['request_id'])
        plan = hub._load(exchange['canonical_hub_request_id'])[0]
        self.assertEqual(plan['context']['operator_request'], prepared['prompt_preview'])
        scope = next(item for item in plan['context']['application_projection']['artifacts'] if item['id'] == 'operating-space-part-1-of-1')
        self.assertEqual(scope['projection_policy'], 'BRANCH_SCOPE_TO_EXACT_OPERATOR_DATA_V1')
        owner.answer = json.dumps({'schema': 'lion.branch-development-plan/v1', 'title': 'Plan strategiczny src',
            'summary': 'Następny krok wymaga zawężonej misji i źródeł.', 'steps': [{'id': 's1',
                'title': 'Wybierz funkcjonalność', 'description': 'Przygotuj osobny zakres do implementacji.',
                'target_refs': [prepared['branch']['root_id']], 'source_refs': [], 'depends_on': [],
                'verification': ['Ustal zakres i przypnij źródła przed zmianą.']}], 'unknowns': [], 'changes': []}, ensure_ascii=False)
        def archived():
            record = server.self_model.registry.get(prepared['id'])['artifact']
            return record['payload'] if record['payload']['state'] == 'PLAN_READY' else None
        def archive_diagnostic():
            run = server.self_model.registry.get(prepared['id'])['artifact']['payload']
            raw = server.holomosaic._raw(started['transport']['request_id'])
            phases = service.mission.snapshot(prepared['id'])
            return {'run_state': run['state'], 'run_reason': run.get('reason'),
                'exchange_state': raw['state'], 'exchange_error': raw.get('error'),
                'canonical_status': raw.get('canonical_leg', {}).get('status'),
                'observer_error': server._development_observer_error,
                'observer_lock_held': server._development_advance_lock.locked(),
                'watch_seconds': server.holomosaic.max_watch_seconds,
                'watch_deadline_unix': raw.get('canonical_watch_deadline'),
                'watch_jobs': {key: job.is_alive() for key, job in server.holomosaic._jobs.items()},
                'phases': [{'phase_id': phase['phase_id'], 'state': (phase['result'] or {}).get('state')}
                           for phase in phases['phases']], 'driver': phases['driver']}
        # The full source-catalog callback may still be doing permitted work
        # after four seconds under the four-worker regression. Wait for this
        # test's explicit finite watcher budget plus a bounded archive margin.
        result = self.wait_for(archived, seconds=server.holomosaic.max_watch_seconds + 5,
                               diagnostic=archive_diagnostic)
        self.assertEqual(result['transport']['canonical_conversation_id'], 'cv-r9')
        self.assertEqual(result['transport']['proof']['method'], 'CANONICAL_DELIVERED_EVENT')
        self.assertEqual(result['result']['changes'], [])
        self.assertEqual(owner.count('runtime.conversations.chat'), 1)
        self.assertIsNone(server._development_observer_error)
        preview = server.devices.scope_preview(prepared['branch']['source'])
        self.assertLessEqual(len(canonical(preview).encode()), 2400)
