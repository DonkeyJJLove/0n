"""Normal source selection, catalog boundaries, immutable simulation records and byte pins."""
import hashlib
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from lion_studio.architecture import stable_id
from lion_studio.live_workspace import LiveWorkspace
from lion_studio.self_workspace import SelfWorkspace
from lion_studio.source_process import selected_process
from lion_studio.source_model import project_source_reading
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.store import Store


class SelectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.root = base / 'project'
        self.root.mkdir()
        self.file = self.root / 'run_studio.py'
        self.file.write_bytes((Path(__file__).resolve().parents[1] / 'run_studio.py').read_bytes())
        owner = SelfWorkspace(Store(base / 'data'), self.root)
        self.pid = owner.ensure()['available_self_project']
        self.live = LiveWorkspace(owner)
        self.addCleanup(self.live.close)
        status = self.live.status(self.pid)
        self.live.sessions[status['scope']].future.result(timeout=12)
        self.view = self.live.view(self.pid, 1)
        self.project = self.view['project']
        self.node = next(n for n in self.project['artifacts'] if n['name'] == self.file.name)
        self.server = SimpleNamespace(live_workspace=self.live, catalogs=self.live.catalogs)
        self.pin = {k:self.view[k] for k in ('generation','project_id','catalog_id','catalog_revision')}
        self.pin.update(path=self.file.name, sha256=hashlib.sha256(self.file.read_bytes()).hexdigest())

    def test_scoped_launcher_boundary_and_persisted_receipt(self):
        meta = self.project['metadata']['navigation']
        target = self.node['id']
        boundary = stable_id('scope-boundary', self.view['catalog_id'], meta['mode'], meta['node_id'], target)
        self.node.update(id=boundary, name='↗ run_studio.py', kind='context_boundary')
        self.node['metadata'].update(navigation_role='context_boundary',navigation_target_id=target)
        report = selected_process(self.server, self.project, boundary)
        self.assertEqual(report['artifact_id'], boundary)
        self.assertEqual(report['status'], 'MODELED', report)
        self.assertEqual(report['sha256'], self.pin['sha256'])
        self.assertIs(report['runtime_observed'], False)
        self.assertEqual(report['steps'],report['scenario']['steps'])
        self.assertTrue(report['steps'])
        self.assertTrue(all(step['line'] > 0 for step in report['steps']))
        self.assertEqual(report['scenario']['qualification'], 'MODELED_SINGLE_PATH')
        run_id = report.pop('run_id')
        self.assertEqual(self.server.catalogs.get_simulation(run_id), report)
        self.node['metadata']['navigation_target_id'] = 'another-node'
        self.assertEqual(selected_process(self.server,self.project,boundary)['status'], 'UNAVAILABLE')

    def test_file_pin_separates_projects_and_rejects_stale_bytes(self):
        ok = selected_process(self.server,self.project,selected_file=self.pin)
        self.assertEqual(ok['status'], 'MODELED', ok)
        wrong = dict(self.pin, project_id='other')
        self.assertEqual(selected_process(self.server,self.project,selected_file=wrong)['status'],'UNAVAILABLE')
        self.file.write_text('raise RuntimeError("changed")')
        unavailable = selected_process(self.server,self.project,selected_file=self.pin)
        self.assertEqual(unavailable['status'], 'UNAVAILABLE')
        self.assertEqual(unavailable['steps'], [])
        self.assertNotIn('scenario', unavailable)

    def test_file_interior_and_explicit_symbol_have_independent_pins(self):
        owner = SourceWorkspace(self.live.workspace, self.root)
        def dispatch(operation, args):
            self.assertEqual(operation, 'source.read')
            return {'result':owner.read(**args)}
        self.server.control = SimpleNamespace(dispatch=dispatch)
        self.server.self_workspace = SimpleNamespace(root=self.root)
        reading = owner.read(self.file.name)
        interior = project_source_reading(reading,str(self.root))['project']
        root_id = interior['metadata']['initial_scope']
        whole = selected_process(self.server,interior,root_id)
        self.assertIn(whole['status'], {'MODELED','PARTIAL'},whole)
        func = next(n for n in interior['artifacts'] if n['metadata'].get('qualified_name') == 'launch')
        part = selected_process(self.server,interior,func['id'])
        self.assertEqual(part['sha256'],self.pin['sha256'])
        self.assertTrue(part['steps'])
        mixed = dict(interior, project_id='unrelated')
        self.assertEqual(selected_process(self.server,mixed,root_id)['status'],'UNAVAILABLE')

    def test_choice_pin_validation_and_original_design_path(self):
        with self.assertRaisesRegex(ValueError,'SOURCE_PIN_REQUIRED'):
            selected_process(self.server,self.project,self.node['id'],choices={'decision:L0.L12:0': True})
        bad=selected_process(self.server,self.project,self.node['id'],choices={'decision:L0.L12:0': True},expected_sha='0'*64)
        self.assertEqual(bad['status'], 'UNAVAILABLE')
        self.assertNotIn('scenario',bad)
        self.assertIsNone(selected_process(self.server,self.project))
