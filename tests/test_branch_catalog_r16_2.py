"""Real self-project selection resolves its full pinned catalog, without sends."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import time
import unittest

from lion_studio.catalog_store import CatalogStore
from lion_studio.canonical_saas import CanonicalSaaSBroker, TRANSPORT
from lion_studio.communication_hub import CommunicationHub
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.holomosaic import canonical, sha
from lion_studio.server import StudioHTTPServer
from lion_studio.store import ConflictError
from test_branch_canonical_r16_1 import CanonicalOwner


class BranchCatalogR162Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='branch-catalog-r16-2-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / 'source'; self.root.mkdir()
        (self.root / 'run_studio.py').write_text(
            '# isolated source fixture; never executed\nfrom src.example import value\nvalue()\n', encoding='utf-8')
        (self.root / 'src').mkdir()
        self.source_bytes = b'def value():\n    return 1\n'
        (self.root / 'src' / 'example.py').write_bytes(self.source_bytes)
        self.server = StudioHTTPServer(('127.0.0.1', 0), self.base / 'workspace', source_root=self.root)
        self.addCleanup(self.server.server_close)
        self.calls = []
        calls = self.calls

        class NoSendControl:
            routing = None
            def dispatch(self, operation, arguments):
                calls.append((operation, arguments))
                raise AssertionError('Preparation/history must not call a transport owner: ' + operation)

        self.server._control = NoSendControl()
        # Use the real full catalog created by SelfWorkspace, without seeding
        # unrelated bundled federation catalogs in this isolated test workspace.
        self.catalogs = CatalogStore(self.base / 'workspace', seed=False)
        self.server._catalogs = self.catalogs
        self.project = self.server.store.get(self.server.self_workspace.default_project_id())
        self.selected = next(node for node in self.project['artifacts'] if node['name'] == 'src')
        self.catalog_id = self.project['metadata']['catalog_view']['catalog_id']
        self.service = self.server.development

    def body(self, identifier='development-00000000-0000-4000-8000-000000000001'):
        return {'id': identifier, 'description': 'Zaplanuj rozwój wybranej gałęzi.',
            'ref': {'kind': 'ARTIFACT', 'id': self.selected['id'], 'revision': self.selected['revision'],
                    'project_id': self.project['project_id']},
            'context': {'project_id': self.project['project_id'], 'project_revision': self.project['revision'],
                        'project': deepcopy(self.project)}}

    def prepare(self, identifier='development-00000000-0000-4000-8000-000000000001'):
        return self.service.post_api('prepare', self.body(identifier))['run']

    def test_actual_src_selection_persists_and_observes_a_prepared_mission(self):
        self.assertTrue(self.project['metadata']['catalog_view'])
        with self.assertRaises(KeyError):
            self.server.self_model.registry.get(self.selected['id'])
        run = self.prepare()
        self.assertEqual(run['state'], 'PREPARED')
        self.assertEqual(self.server.self_model.registry.get(run['id'])['artifact']['payload']['state'], 'PREPARED')
        observed = self.service.post_api('observe', {'id': run['id']})['run']
        self.assertEqual(observed, run)
        self.assertIsNone(run['transport'])
        self.assertEqual(self.calls, [])

    def test_scope_contains_full_catalog_descendants_boundary_and_current_byte_pins(self):
        run = self.prepare()
        branch = run['branch']; source = branch['source']
        self.assertEqual(source['source'], 'CATALOG')
        self.assertEqual(source['id'], self.catalog_id)
        self.assertEqual(source['revision'], self.project['metadata']['catalog_view']['revision'])
        self.assertEqual(source['root_id'], self.selected['metadata']['catalog_node_id'])
        self.assertTrue(branch['complete_subtree'])
        catalog = self.catalogs.get(self.catalog_id, source['revision'])
        children = {}
        for node in catalog['nodes']:
            children.setdefault(node.get('parent_id'), []).append(node['id'])
        selected, pending = set(), [source['root_id']]
        while pending:
            identity = pending.pop()
            if identity not in selected:
                selected.add(identity); pending.extend(children.get(identity, []))
        self.assertEqual({node['id'] for node in branch['nodes']}, selected)
        self.assertTrue(selected - {node['id'] for node in self.project['artifacts']})
        internal = [edge['id'] for edge in catalog['relations'] if edge['source'] in selected and edge['target'] in selected]
        boundary = [edge['id'] for edge in catalog['relations'] if (edge['source'] in selected) != (edge['target'] in selected)]
        self.assertEqual([edge['id'] for edge in branch['relations']], internal)
        self.assertEqual([edge['id'] for edge in branch['boundary_relations']], boundary)
        self.assertTrue(boundary)
        pin = run['source_pins'][0]
        self.assertEqual(pin['path'], 'src/example.py')
        self.assertEqual(pin['sha256'], sha256(self.source_bytes).hexdigest())
        data = prompt_data(run['prompt_preview'])
        self.assertEqual(data['source_package'][0]['path'], pin['path'])
        self.assertEqual(data['source_package'][0]['sha256'], pin['sha256'])
        self.assertEqual(data['coverage']['catalog_scope']['nodes'], len(selected))
        self.assertFalse(data['coverage']['catalog_scope']['scene_projection_used_as_scope'])
        self.assertEqual(self.calls, [])

    def test_changed_catalog_revision_blocks_prepare_and_start_but_history_is_read_only(self):
        run = self.prepare('development-pinned-history')
        catalog = self.catalogs.get(self.catalog_id)
        catalog['name'] += ' changed'
        self.catalogs.save(catalog, catalog['revision'])
        with self.assertRaisesRegex(ConflictError, 'SCOPE_REVISION_CHANGED'):
            self.prepare('development-stale-view')
        with self.assertRaisesRegex(ConflictError, 'SCOPE_REVISION_CHANGED'):
            self.service.start({'id': run['id'], 'expected_digest': run['digest']})
        (self.root / 'src' / 'example.py').write_text('changed after preparation\n', encoding='utf-8')
        self.assertEqual(self.service.get(run['id'])['run'], run)
        self.assertEqual(self.service.list(reference=run['subject_ref'])['items'], [run])
        self.assertEqual(self.server.self_model.registry.get(run['id'])['artifact']['revision'], run['revision'])
        self.assertEqual(self.calls, [])

    def test_catalog_content_changed_since_observation_is_not_silently_rebound(self):
        (self.root / 'src' / 'example.py').write_text('def value():\n    return 2\n', encoding='utf-8')
        with self.assertRaisesRegex(ConflictError, 'DEVELOPMENT_CATALOG_SOURCE_CHANGED'):
            self.prepare()
        self.assertEqual(self.service.list()['total'], 0)
        self.assertEqual(self.calls, [])

    def test_incomplete_catalog_selection_pin_does_not_fall_back_to_scene_scope(self):
        changed = deepcopy(self.project)
        next(node for node in changed['artifacts'] if node['id'] == self.selected['id'])['metadata'].pop('catalog_node_id')
        changed = self.server.store.save(changed, self.project['revision'], 'test', 'Remove pin for refusal test')
        self.project = changed
        self.selected = next(node for node in changed['artifacts'] if node['name'] == 'src')
        with self.assertRaisesRegex(ValueError, 'CATALOG_SELECTION_PIN_REQUIRED'):
            self.prepare()
        self.assertEqual(self.service.list()['total'], 0)
        self.assertEqual(self.calls, [])

    def test_only_explicit_current_local_owner_binding_is_read_and_git_blob_is_distinct(self):
        catalog = self.catalogs.get(self.catalog_id)
        node = next(node for node in catalog['nodes'] if node['name'] == 'example.py')
        node['source']['blob'] = 'a' * 40  # Git object identity is not a current byte SHA-256.
        sources, omissions = self.service._catalog_sources([node])
        self.assertEqual(sources[0]['sha256'], sha256(self.source_bytes).hexdigest())
        self.assertEqual(omissions, [])
        foreign = deepcopy(node); foreign['source']['local_path'] = str(self.base / 'another-owner' / 'src' / 'example.py')
        sources, omissions = self.service._catalog_sources([foreign])
        self.assertEqual(sources, [])
        self.assertEqual(omissions[0]['reason'], 'CATALOG_SOURCE_NOT_CURRENT_LOCAL_OWNER_BINDING')
        no_byte_pin = deepcopy(node); no_byte_pin['source']['sha256'] = 'a' * 40
        sources, omissions = self.service._catalog_sources([no_byte_pin])
        self.assertEqual(sources, [])
        self.assertEqual(omissions[0]['reason'], 'CATALOG_CONTENT_SHA256_NOT_AVAILABLE')

    def test_large_catalog_uses_explicit_read_only_overview_and_full_scope_pin(self):
        catalog = self.catalogs.get(self.catalog_id)
        template = next(node for node in catalog['nodes'] if node['kind'] == 'function')
        for ordinal in range(2100):
            node = deepcopy(template)
            node.update(id=template['id'] + ':fixture:' + str(ordinal), name='fixture_' + str(ordinal))
            catalog['nodes'].append(node)
        revision = self.catalogs.save(catalog, catalog['revision'])['revision']
        project = deepcopy(self.project)
        project['metadata']['catalog_view']['revision'] = revision
        self.project = self.server.store.save(project, project['revision'], 'test', 'Pin enlarged full owner fixture')
        self.selected = next(node for node in self.project['artifacts'] if node['name'] == 'src')
        run = self.prepare('development-large-catalog-fixture')
        self.assertEqual(run['branch']['source']['projection'], 'BRANCH_OVERVIEW_V1')
        self.assertFalse(run['branch']['complete_subtree'])
        self.assertTrue(run['branch']['full_scope_complete'])
        self.assertFalse(run['source_writable'])
        self.assertGreater(run['branch']['full_scope_ref']['node_count'], 2000)
        with self.assertRaisesRegex(ValueError,'SCOPE_TOO_LARGE'):
            self.server.devices.scope_preview({key:value for key,value in run['branch']['source'].items()
                if key not in {'projection','expected_digest'}})
        self.assertLessEqual(len(run['branch']['nodes']), 4)
        self.assertEqual(run['branch']['source']['expected_digest'], run['branch']['full_scope_ref']['subtree_digest'])
        self.assertLessEqual(len(run['source_pins']), 3)
        self.assertIn('changes=[]', run['prompt_preview'])
        self.assertTrue(run['coverage']['prompt_projection']['branch_projection_explicit'])
        self.assertTrue(run['coverage']['prompt_projection']['branch_graph_truncated'])
        self.assertFalse(run['coverage']['full_scope_ref']['model_access'])
        for pin in run['source_pins']:
            self.assertEqual(pin['sha256'], sha256(self.source_bytes).hexdigest())
        if run['source_pins']:
            pin = run['source_pins'][0]
            proposal = {'schema': 'lion.branch-development-plan/v1', 'title': 'Overview', 'summary': 'Read-only.',
                'steps': [{'id': 's1', 'title': 'Plan', 'description': 'Plan next focused work.',
                    'target_refs': [run['branch']['root_id']], 'source_refs': [], 'depends_on': [], 'verification': ['Review']}],
                'unknowns': [], 'changes': [{'path': pin['path'], 'expected_sha256': pin['sha256'], 'content': 'not allowed'}]}
            with self.assertRaisesRegex(ValueError, 'DEVELOPMENT_SOURCE_READONLY'):
                self.service._validate_plan(run, proposal)
        self.assertEqual(self.calls, [])

    def wait_for(self, predicate, *, seconds=4, diagnostic=None):
        started = time.monotonic()
        deadline = started + seconds
        while time.monotonic() < deadline:
            value = predicate()
            if value:
                self._last_wait_elapsed = time.monotonic() - started
                return value
            time.sleep(.01)
        details = diagnostic() if diagnostic else None
        self.fail('Controlled canonical owner did not produce the expected durable result'
                  + (': ' + json.dumps(details, ensure_ascii=False, sort_keys=True) if details is not None else ''))

    def test_production_src_runs_in_background_and_archives_canonical_delivery_provenance(self):
        # Production Server/Devices/Branch/Adapter/Hub run unchanged. Only the
        # external runtime owner is a fixture; no browser/account/SaaS is used.
        owner = CanonicalOwner()
        hub = CommunicationHub(self.server.store.workspace, owner)
        def invoke(operation, arguments):
            if operation == 'communication.plan': return hub.plan(arguments)
            if operation == 'communication.execute': return hub.execute(arguments['request_id'], arguments['plan_digest'])
            if operation == 'communication.status': return hub.status(arguments['request_id'], arguments.get('refresh', False))
            if operation == 'communication.transport': return hub.transport(arguments['request_id'], arguments['plan_digest'], arguments['leg_id'])
            return owner(operation, arguments)
        broker = self.server.holomosaic
        broker.invoke = invoke
        broker.poll_interval = .02
        broker.max_watch_seconds = 3
        self.service.ensure_provider = lambda: {'state': 'CONTROLLED_RUNTIME_OWNER_NOT_LIVE_SAAS'}
        prepared = self.prepare()
        started = self.service.start({'id': prepared['id'], 'expected_digest': prepared['digest']})['run']
        self.assertEqual(started['state'], 'SUBMITTED', started.get('reason'))
        self.wait_for(lambda: owner.count('runtime.conversations.dispatch') == 1)
        self.assertEqual(owner.count('runtime.conversations.create'), 1)
        self.assertEqual(owner.count('runtime.conversations.chat'), 1)
        self.assertLessEqual(len(owner.chat_body['message']), 8000)
        request_id = started['transport']['request_id']
        exchange = broker._raw(request_id)
        raw_scope_artifact = next(item for item in exchange['artifacts'] if item['id'] == 'operating-space-part-1-of-1')
        raw_scope = json.loads(raw_scope_artifact['content'])
        canonical_plan = hub._load(exchange['canonical_hub_request_id'])[0]
        context = canonical_plan['context']
        self.assertEqual(context['operator_request'], prepared['prompt_preview'])
        data = prompt_data(context['operator_request'])
        descriptor = next(item for item in context['application_projection']['artifacts'] if item['id'] == raw_scope_artifact['id'])
        self.assertEqual(descriptor['projection_policy'], 'BRANCH_SCOPE_TO_EXACT_OPERATOR_DATA_V1')
        self.assertEqual(descriptor['original_sha256'], sha(raw_scope_artifact['content']))
        self.assertEqual(descriptor['local_ref_access'], 'NOT_MODEL_ACCESSIBLE')
        self.assertEqual(descriptor['projected_sha256'], sha(canonical({key: data[key] for key in
            ('branch', 'nodes', 'relations', 'boundary_relations', 'source_package')})))
        self.assertIn('/nodes/*/metadata/mtime_ns', descriptor['omitted_fields'])
        for item in descriptor['supplemental_nodes']:
            original = raw_scope['nodes'][item['operator_node_index']]
            self.assertEqual(item['semantic'], original['semantic'])
            self.assertEqual(item.get('metadata', {}), {key: value for key, value in original.get('metadata', {}).items() if key != 'mtime_ns'})
            source = {**descriptor['common_source_for_all_nodes'], **item.get('source', {})}
            if 'source_package_index' in source:
                pin = data['source_package'][source.pop('source_package_index')]
                source.update(path=pin['path'], sha256=pin['sha256'])
            self.assertEqual(source, {key: value for key, value in original['source'].items()
                if key not in {'local_path', 'local_path_is_snapshot', 'observed_at'} and value is not None})
        # Every mismatch retains the full artifact rather than authorizing a
        # projection from the visible or approximately matching topology.
        for mutate in (
            lambda scope: scope['source'].update(revision=999),
            lambda scope: scope.update(source_digest='f' * 64),
            lambda scope: scope['nodes'][0].update(name='Different root'),
            lambda scope: scope['boundary_relations'].clear(),
            lambda scope: scope['participants'].append({'id': 'drone:foreign'}),
        ):
            changed = deepcopy(raw_scope); mutate(changed)
            attachment = {**raw_scope_artifact, 'content': canonical(changed), 'sha256': sha(canonical(changed))}
            self.assertIsNone(CanonicalSaaSBroker._branch_scope_projection(attachment, data, raw_scope['source']['mission_id']))
        foreign = {**raw_scope_artifact, 'id': 'rag-foreign'}
        self.assertIsNone(CanonicalSaaSBroker._branch_scope_projection(foreign, data, raw_scope['source']['mission_id']))
        identity = {key: deepcopy(exchange[key]) for key in
            ('conversation_id', 'message', 'source', 'artifacts', 'role', 'binding_epoch', 'route', 'worker')}
        changed_scope = deepcopy(raw_scope); changed_scope['source']['revision'] = 999
        scope_input = next(item for item in identity['artifacts'] if item['id'] == raw_scope_artifact['id'])
        scope_input.update(content=canonical(changed_scope), sha256=sha(canonical(changed_scope)))
        with self.assertRaisesRegex(ValueError, 'COMMUNICATION_COMPILED_PROMPT_8000_LIMIT'):
            broker._prepare_canonical(request_id + '-mismatched-scope', identity, {}, {'transport': TRANSPORT})
        self.assertEqual(owner.count('runtime.conversations.chat'), 1)
        # No client observe/get call advances this completion. The adapter's
        # finite watcher notifies the production server's persisted mission.
        owner.answer = json.dumps({'schema': 'lion.branch-development-plan/v1', 'title': 'Rozwój src',
            'summary': 'Propozycja z kontrolowanego właściciela.', 'steps': [{
                'id': 's1', 'title': 'Ulepsz value', 'description': 'Rozwiń zachowanie.',
                'target_refs': [prepared['branch']['root_id']], 'source_refs': ['src/example.py'],
                'depends_on': [], 'verification': ['Zweryfikuj zachowanie value.']}],
            'unknowns': [], 'changes': []}, ensure_ascii=False)
        def archived():
            record = self.server.self_model.registry.get(prepared['id'])['artifact']
            return record if record['payload']['state'] == 'PLAN_READY' else None
        record = self.wait_for(archived)
        result = record['payload']; transport = result['transport']
        self.assertEqual(transport['response_transport'], TRANSPORT)
        self.assertEqual(transport['canonical_conversation_id'], 'cv-r9')
        self.assertEqual(transport['canonical_request_message_id'], 'msg-user-r9')
        self.assertEqual(transport['canonical_response_message_id'], 'msg-answer-r9')
        self.assertEqual(transport['canonical_binding_epoch'], 2)
        self.assertIsNone(transport['canonical_mission_id'])
        self.assertEqual(transport['proof']['method'], 'CANONICAL_DELIVERED_EVENT')
        self.assertEqual(result['result']['steps'][0]['source_refs'], ['src/example.py'])
        plan = self.server.self_model.registry.get(result['plan_artifact_ref']['id'])['artifact']
        self.assertEqual(plan['payload']['request_id'], prepared['id'])
        self.assertEqual((self.root / 'src' / 'example.py').read_bytes(), self.source_bytes)
        self.assertIsNone(self.server._development_observer_error)
        self.assertEqual(owner.count('runtime.conversations.chat'), 1)

    def test_actual_candidate_src_overview_reaches_canonical_plan_with_ui_closed(self):
        root = Path(__file__).resolve().parents[1]
        workspace = self.base / 'actual-candidate-workspace'
        server = StudioHTTPServer(('127.0.0.1', 0), workspace, source_root=root)
        self.addCleanup(server.server_close)
        owner = CanonicalOwner()
        hub = CommunicationHub(workspace, owner)
        class ControlledControl:
            routing = None
            def dispatch(self, operation, args):
                if operation == 'communication.plan': value = hub.plan(args)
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
        node = next(node for node in project['artifacts'] if node['name'] == 'src')
        prepared = service.prepare({'id': 'development-actual-src-r162', 'description': 'Zaplanuj rozwój wybranej gałęzi.',
            'ref': {'kind': 'ARTIFACT', 'id': node['id'], 'revision': node['revision'], 'project_id': project['project_id']},
            'context': {'project_id': project['project_id'], 'project_revision': project['revision'], 'project': project}})['run']
        self.assertEqual(prepared['branch']['source']['projection'], 'BRANCH_OVERVIEW_V1')
        self.assertGreater(prepared['branch']['full_scope_ref']['node_count'], 100)
        self.assertFalse(prepared['branch']['complete_subtree'])
        self.assertTrue(prepared['branch']['full_scope_complete'])
        self.assertFalse(prepared['source_writable'])
        self.assertFalse(prepared['coverage']['full_scope_ref']['model_access'])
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
        self.assertTrue(scope['projected_sha256_scope'].endswith('_AND_OVERVIEW'))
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
        self.actual_src_metrics = {
            'qualification': 'PRODUCTION_SERVER_ADAPTER_HUB_WITH_CONTROLLED_EXTERNAL_RUNTIME_OWNER_NOT_LIVE_SAAS',
            'source_root': str(root), 'full_scope': prepared['branch']['full_scope_ref'],
            'represented_nodes': len(prepared['branch']['nodes']), 'code_source_pins': len(prepared['source_pins']),
            'source_writable': prepared['source_writable'], 'scope_preview_utf8_bytes': len(canonical(preview).encode()),
            'prompt_utf8_bytes': len(prepared['prompt_preview'].encode()),
            'compiled_characters': len(owner.chat_body['message']),
            'compiled_utf8_bytes': len(owner.chat_body['message'].encode()),
            'fixture_create_calls': owner.count('runtime.conversations.create'),
            'fixture_chat_calls': owner.count('runtime.conversations.chat'),
            'fixture_dispatch_calls': owner.count('runtime.conversations.dispatch'),
            'actual_saas_sends': 0, 'final_state': result['state'],
            'canonical_conversation_id': result['transport']['canonical_conversation_id'],
            'canonical_delivery_proof': result['transport']['proof']['method'],
            'plan_artifact_ref': result['plan_artifact_ref'], 'client_observe_calls': 0,
            'archive_wait_seconds': round(self._last_wait_elapsed, 3),
            'archive_wait_budget_seconds': server.holomosaic.max_watch_seconds + 5,
        }


if __name__ == '__main__':
    unittest.main()
