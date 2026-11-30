"""Coordination counterexamples over the real Studio source/mission owners.

R16.9 explicitly starts the LOCAL outline and then SaaS continuation. The
gateway and LOCAL replies are controlled fixtures. These tests prove local
coordination/currentness/receipt boundaries, not a live model's understanding or
arbitrary goal completion. No external SaaS turn or user project is changed.
"""
from copy import deepcopy
from hashlib import sha256
import ast
import json
from pathlib import Path
import time
import unittest

import test_branch_canonical_r16_1 as canonical_fixture
from fleet_fixture_r16_7 import FleetOwner, outline_reply, start_execution, bound_worker_reply

from lion_studio.branch_development import BranchDevelopment
from lion_studio.development_fleet import FleetWorkflow, Overlay
from lion_studio.development_worker import intent_digest
from lion_studio.store import ConflictError, digest


class CoordinationOwnerIntegrationTests(unittest.TestCase):
    setUp = canonical_fixture.BranchCanonicalR161Tests.setUp
    invoke = canonical_fixture.BranchCanonicalR161Tests.invoke
    wait_for = canonical_fixture.BranchCanonicalR161Tests.wait_for

    def configure(self):
        self.owner = FleetOwner()
        self.hub.invoke = self.owner
        self.local_calls = []
        self.outline_calls = []
        def local(operation, arguments):
            if operation == 'runtime.binding':
                return {'enabled': True, 'binding_digest': 'a' * 64,
                        'local_model_url': 'http://127.0.0.1:8772'}
            if arguments.get('instruction_profile') == 'LOCAL_TASK_OUTLINE_V1':
                return outline_reply(arguments, self.outline_calls)
            self.local_calls.append((operation, deepcopy(arguments)))
            raise AssertionError('A source/decision/capability gap must not invoke a LOCAL source worker')
        self.service.invoke = local
        self.broker.on_readback = lambda rid: self.service.advance_pending(request_id=rid)
        self.broker.max_watch_seconds = 30

    def selection(self, paths):
        return [{'path': path, 'sha256': self.service.source.read(path)['sha256']} for path in paths]

    def prepare(self, identifier, paths=None, predecessor=None, description='Dodaj parametr włączający debug.', strategy=None):
        body = {'id': identifier, 'execution_mode': 'IMPLEMENT', 'description': description,
                'ref': {'kind': 'SOURCE_FILE', 'id': 'core.py'}, 'context': {}}
        if paths is not None: body['source_selection'] = self.selection(paths)
        if predecessor is not None: body['predecessor_id'] = predecessor
        if strategy is not None: body['planning_strategy'] = strategy
        return self.service.prepare(body)['run']

    def proposal(self, data, needs=(), unknowns=()):
        from lion_studio.development_fleet import plan_schema
        profile = data.get('coordination_profile', 'SOURCE_COORDINATION_V1')
        # The profile is owned by the prepared run, not inferred from a model.
        schema = plan_schema(profile)['properties']['schema']['enum'][0]
        return {'schema': schema, 'title': 'Rozpoznanie debug', 'summary': 'Potrzebne konkretne wejście.',
                'steps': [{'id': 's1', 'title': 'Debug', 'description': 'Wykorzystaj istniejący recorder.',
                           'source_refs': ['core.py'], 'target_refs': ['source:core.py'],
                           'depends_on': [], 'verification': ['Flaga zachowuje istniejące ustawienia.']}],
                'changes': [], 'worker_tasks': [], 'unknowns': list(unknowns), 'needs': list(needs)}

    def run_to_stop(self, run):
        start_execution(self.service, run)
        stopped = {'NEEDS_SOURCE', 'NEEDS_CAPABILITY', 'NEEDS_VERIFICATION', 'NEEDS_DECISION',
                   'DEFERRED', 'REJECTED', 'WORKER_FAILED', 'BLOCKED', 'OUTCOME_UNKNOWN',
                   'OUTLINE_BLOCKED', 'OUTLINE_OUTCOME_UNKNOWN'}
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            result = self.service.observe(run['id'])['run']
            if result['state'] in stopped: return result
            time.sleep(.02)
        self.fail('Integration did not reach finite stop: ' + result['state'])

    def make_gap_sources(self):
        (self.root / 'run_studio.py').write_bytes(b'from core import main\nmain()\n')
        text = '# preamble unrelated\n' * 350 + 'def launch_options(argv):\n    return argv\n'
        (self.root / 'options.py').write_bytes(text.encode('utf-8'))
        symbol = next(n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.FunctionDef))
        self.need = {'kind': 'READ_RANGE', 'path': 'options.py', 'symbol': 'launch_options',
                     'start_line': symbol.lineno, 'end_line': symbol.end_lineno,
                     'reason': 'Funkcja leży poza przekazanym fragmentem.'}
        return ['core.py', 'run_studio.py', 'options.py']

    def test_source_gap_successor_retains_launcher_and_new_range_requires_new_owner_start(self):
        self.configure(); paths = self.make_gap_sources()
        prepared = self.prepare('r168-integration-first', paths)
        self.owner.plan_factory = lambda data: self.proposal(data, [self.need])
        first = self.run_to_stop(prepared)
        self.assertEqual(first['state'], 'NEEDS_SOURCE', first.get('reason'))
        sent = self.owner.count('runtime.conversations.chat')
        self.assertEqual(self.local_calls, [])
        # Explicit dropping is rejected; automatic continuation retains all pins.
        with self.assertRaisesRegex(ConflictError, 'REQUIRED_SOURCE_DROPPED'):
            self.prepare('r168-integration-dropped', ['options.py'], first['id'])
        second = self.prepare('r168-integration-next', predecessor=first['id'])
        self.assertEqual({p['path'] for p in second['source_pins']}, set(paths))
        self.assertEqual(second['coordination']['lineage_root'], first['coordination']['lineage_root'])
        self.assertEqual(second['coordination']['predecessor_id'], first['id'])
        self.assertEqual(second['coordination']['generation'], first['coordination']['generation'] + 1)
        self.assertEqual(second['state'], 'PREPARED', second.get('reason'))
        self.assertNotIn('operator_activation', second)
        self.assertNotEqual(second['program']['canonical_source_digest'], first['program']['canonical_source_digest'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'), sent)
        projected = next(f for f in second['planning_data']['source_package'] if f['path'] == 'options.py')
        self.assertIn('def launch_options(argv):\n    return argv\n', projected['content'])
        self.assertEqual((self.root / 'core.py').read_bytes(), self.original)

    def test_same_gap_same_supplied_bytes_defers_after_durable_reopen_without_resend(self):
        self.configure(); paths = self.make_gap_sources()
        self.owner.plan_factory = lambda data: self.proposal(data, [self.need])
        first = self.run_to_stop(self.prepare('r168-loop-first', paths))
        self.assertEqual(first['state'], 'NEEDS_SOURCE', first.get('reason'))
        second_prepared = self.prepare('r168-loop-next', predecessor=first['id'])
        second = self.run_to_stop(second_prepared)
        self.assertIn(second['state'], {'NEEDS_SOURCE', 'DEFERRED'}, second.get('reason'))
        before = self.owner.count('runtime.conversations.chat')
        # Reopen through the existing registry/workspace, no in-memory lineage aid.
        self.service = BranchDevelopment(self.workspace, self.model, self.devices, self.registry,
            source_root=self.root, ensure_provider=lambda: {'state': 'CANONICAL_NODE_READY'},
            invoke=self.service.invoke)
        third = self.prepare('r168-loop-third', predecessor=second['id'])
        self.assertEqual(third['state'], 'DEFERRED', third.get('reason'))
        self.assertEqual(set(third['coordination']['defer']),
                         {'reason', 'missing_artifact', 'resume_state', 'next_step'})
        self.service.start({'id': third['id'], 'expected_digest': third['digest']})
        for _ in range(2): self.service.observe(third['id'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'), before)
        self.assertEqual(self.local_calls, [])

    def test_output_create_and_verification_capability_gaps_never_search_for_more_source(self):
        self.configure()
        for number, need in enumerate((
                {'kind': 'OUTPUT_ARTIFACT', 'path': 'new_debug.py', 'reason': 'Nowy plik wynikowy.'},
                {'kind': 'CAPABILITY', 'capability': 'CREATE_SOURCE', 'reason': 'Brak wykonawcy tworzenia.'},
                {'kind': 'VERIFICATION', 'capability': 'VERIFY_DEBUG_STARTUP', 'reason': 'Brak testu uruchomienia.'})):
            with self.subTest(need=need):
                self.owner.plan_factory = lambda data, item=need: self.proposal(data, [item])
                result = self.run_to_stop(self.prepare('r168-typed-' + str(number), ['core.py']))
                self.assertIn(result['state'], {'NEEDS_CAPABILITY', 'NEEDS_VERIFICATION'}, result.get('reason'))
                self.assertNotEqual(result['state'], 'NEEDS_SOURCE')
                self.assertNotIn('new_debug.py', {p['path'] for p in result['source_pins']})
                self.assertEqual(self.local_calls, [])
                self.assertFalse((self.root / 'new_debug.py').exists())

    def test_unclassified_legacy_prose_is_a_decision_for_new_profile_and_preserves_source_bytes(self):
        self.configure()
        self.owner.plan_factory = lambda data: self.proposal(data, unknowns=['Brakuje niezależnego dowodu zachowania.'])
        result = self.run_to_stop(self.prepare('r168-unclassified', ['core.py']))
        self.assertEqual(result['state'], 'NEEDS_DECISION', result.get('reason'))
        self.assertEqual(result['coordination']['needs'][0]['kind'], 'UNCLASSIFIED')
        self.assertEqual(self.local_calls, [])
        self.assertEqual((self.root / 'core.py').read_bytes(), self.original)

    def test_predecessor_cannot_change_goal_or_reuse_activation(self):
        self.configure(); self.owner.plan_factory = lambda data: self.proposal(data, needs=[
            {'kind': 'INTENT_AMBIGUITY', 'reason': 'Ustal znaczenie debug.'}])
        first = self.run_to_stop(self.prepare('r168-goal-owner', ['core.py']))
        self.assertEqual(first['state'], 'NEEDS_DECISION', first.get('reason'))
        with self.assertRaisesRegex(ConflictError, 'PREDECESSOR_GOAL_CHANGED'):
            self.prepare('r168-unrelated-owner', ['core.py'], first['id'], description='Usuń rejestr diagnostyki.')
        self.assertEqual((self.root / 'core.py').read_bytes(), self.original)


    def test_declared_intent_blocker_cannot_be_evaded_by_returning_worker_tasks(self):
        self.configure()
        def proposal(data):
            value = self.proposal(data, needs=[{'kind': 'INTENT_AMBIGUITY',
                'reason': 'Czy debug ma wymuszać wyłączenie dotychczasowej diagnostyki?'}])
            value['worker_tasks'] = [{'id': 'guess', 'drone_id': 'drone:builder-01', 'depends_on': [],
                'order': {'schema': 'lion.source-worker-order/v1', 'request_id': data['request_id'],
                          'intent_digest': data['intent_digest'], 'worker_ref': 'worker.source.local',
                          'instruction': 'Dodaj zgadnięte ustawienie debug.', 'source_refs': ['core.py'],
                          'verification': ['Składnia poprawna.']}}]
            return value
        self.owner.plan_factory = proposal
        result = self.run_to_stop(self.prepare('r168-explicit-blocker', ['core.py']))
        self.assertEqual(result['state'], 'NEEDS_DECISION', result.get('reason'))
        self.assertEqual(self.local_calls, [])
        self.assertEqual((self.root / 'core.py').read_bytes(), self.original)


    def budget_plan(self, data, symbol='giant'):
        value = self.proposal(data)
        value['worker_tasks'] = [{'id': 'comment', 'drone_id': 'drone:builder-01', 'depends_on': [],
            'source_requirements': [{'kind': 'READ_RANGE', 'path': 'core.py', 'symbol': symbol,
                                     'reason': 'Potrzebne ciało edytowanej funkcji.'}],
            'order': {'schema': 'lion.source-worker-order/v1', 'request_id': data['request_id'],
                      'intent_digest': data['intent_digest'], 'worker_ref': 'worker.source.local',
                      'instruction': 'Dodaj komentarz test w funkcji ' + symbol + '.',
                      'source_refs': ['core.py'], 'verification': ['Komentarz obecny, AST bez zmiany.']}}]
        return value

    def giant_source(self):
        text = 'def value():\n    return 1\n\ndef giant():\n' + '    # existing unrelated details\n' * 500 + '    return 2\n'
        (self.root / 'core.py').write_bytes(text.encode('utf-8'))
        return text

    def test_budget_gap_can_be_replanned_with_explicit_strategy_then_real_owner_applies_small_patch(self):
        self.configure(); original = self.giant_source(); goal = 'Dodaj komentarz: test'
        self.owner.plan_factory = lambda data: self.budget_plan(data, 'giant')
        first = self.run_to_stop(self.prepare('r168-budget-first', ['core.py'], description=goal))
        self.assertEqual(first['state'], 'NEEDS_CAPABILITY', first.get('reason'))
        self.assertEqual(self.local_calls, [])
        self.assertEqual((self.root / 'core.py').read_text(), original)
        sent = self.owner.count('runtime.conversations.chat')
        next_run = self.prepare('r168-budget-decomposed', predecessor=first['id'],
            description=goal, strategy='DECOMPOSE_REQUIRED_CONTEXT')
        self.assertEqual(next_run['state'], 'PREPARED', next_run.get('reason'))
        self.assertEqual(next_run['coordination']['planning_strategy'], 'DECOMPOSE_REQUIRED_CONTEXT')
        handoff = next_run['planning_data']['predecessor_plan_handoff']
        self.assertEqual(handoff['tasks'][0]['source_requirements'][0]['symbol'], 'giant')
        self.assertNotIn('request_id', handoff['tasks'][0]['order'])
        measurement = handoff['input_preflight'][0]
        self.assertEqual(measurement['status'], 'DEFER')
        self.assertGreater(measurement['metrics']['characters'], measurement['metrics']['limit_characters'])
        self.assertNotIn('operator_activation', next_run)
        self.assertEqual(self.owner.count('runtime.conversations.chat'), sent)
        self.assertEqual({p['path'] for p in next_run['source_pins']}, {'core.py'})
        self.owner.plan_factory = lambda data: self.budget_plan(data, 'value')
        def local(operation, arguments):
            if operation == 'runtime.binding':
                return {'enabled': True, 'binding_digest': 'a' * 64,
                        'local_model_url': 'http://127.0.0.1:8772'}
            if arguments.get('instruction_profile') == 'LOCAL_TASK_OUTLINE_V1':
                return outline_reply(arguments, self.outline_calls)
            from lion_studio.cognitive_prompt import prompt_data
            data = prompt_data(arguments['message']); self.local_calls.append(deepcopy(data))
            self.assertIn('def value():', data['files'][0]['content'])
            self.assertNotIn('existing unrelated details', data['files'][0]['content'])
            answer = {'changes': [{'source_index': 0, 'old_text': 'def value():',
                                  'new_text': '# test\ndef value():'}]}
            return bound_worker_reply(arguments, {'status': 'COMPLETED', 'provider': 'local_model', 'answer': json.dumps(answer),
                    'runtime_model_receipt': {'requested_recipient': 'local_model',
                    'endpoint': 'http://127.0.0.1:8772/v1/chat/completions',
                    'model_inference_observed': True, 'request_payload_sha256': 'b' * 64}})
        self.service.invoke = local
        start_execution(self.service, next_run)
        deadline = time.monotonic() + 15
        terminal = {'CHANGES_APPLIED', 'NEEDS_SOURCE', 'NEEDS_CAPABILITY', 'NEEDS_VERIFICATION',
                    'NEEDS_DECISION', 'DEFERRED', 'REJECTED', 'WORKER_FAILED', 'BLOCKED', 'OUTCOME_UNKNOWN',
                    'OUTLINE_BLOCKED', 'OUTLINE_OUTCOME_UNKNOWN'}
        while time.monotonic() < deadline:
            after = self.service.observe(next_run['id'])['run']
            if after['state'] in terminal: break
            time.sleep(.02)
        self.assertEqual(after['state'], 'CHANGES_APPLIED', after.get('reason'))
        self.assertEqual(len(self.local_calls), 1)
        self.assertEqual((self.root / 'core.py').read_text(), '# test\n' + original)
        self.assertEqual(after['change_bundle']['status'], 'APPLIED')
        self.assertEqual(after['completion_evidence']['source_change'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(after['completion_evidence']['goal_verified'])

    def test_repeated_infeasible_decomposition_is_bounded_without_new_source_or_send(self):
        self.configure(); original = self.giant_source(); goal = 'Dodaj komentarz: test'
        self.owner.plan_factory = lambda data: self.budget_plan(data, 'giant')
        first = self.run_to_stop(self.prepare('r168-repeat-budget-first', ['core.py'], description=goal))
        self.assertEqual(first['state'], 'NEEDS_CAPABILITY', first.get('reason'))
        second_prepared = self.prepare('r168-repeat-decomposed', predecessor=first['id'],
            description=goal, strategy='DECOMPOSE_REQUIRED_CONTEXT')
        self.assertEqual(second_prepared['state'], 'PREPARED', second_prepared.get('reason'))
        second = self.run_to_stop(second_prepared)
        self.assertEqual(second['state'], 'NEEDS_CAPABILITY', second.get('reason'))
        sent = self.owner.count('runtime.conversations.chat')
        third = self.prepare('r168-repeat-decomposed-again', predecessor=second['id'],
            description=goal, strategy='DECOMPOSE_REQUIRED_CONTEXT')
        self.assertEqual(third['state'], 'DEFERRED', third.get('reason'))
        self.service.start({'id': third['id'], 'expected_digest': third['digest']})
        self.assertEqual(self.owner.count('runtime.conversations.chat'), sent)
        self.assertEqual(self.local_calls, [])
        self.assertEqual((self.root / 'core.py').read_text(), original)


class ActualDebugProjectionIntegrationTests(unittest.TestCase):
    def source_row(self, path):
        root = Path(__file__).resolve().parents[1]
        text = (root / path).read_text(encoding='utf-8')
        return {'text': text, 'sha256': sha256(text.encode()).hexdigest(), 'bytes': len(text.encode()), 'readonly': False}

    def symbol(self, text, wanted):
        found = []
        def visit(node, parents=()):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                parents = (*parents, node.name)
                if '.'.join(parents) == wanted: found.append(node)
            for child in ast.iter_child_nodes(node): visit(child, parents)
        visit(ast.parse(text)); self.assertEqual(len(found), 1)
        return found[0]

    def test_actual_configure_projection_is_qualified_not_the_unavailable_recorder(self):
        from lion_studio.development_sources import projected_file
        path = 'src/lion_studio/diagnostics.py'; row = self.source_row(path)
        target = self.symbol(row['text'], 'FlightRecorder.configure')
        need = {'kind': 'READ_RANGE', 'path': path, 'sha256': row['sha256'],
                'symbol': 'FlightRecorder.configure', 'reason': 'Dokładne ciało aktywnego recordera.'}
        result = projected_file(path, row, 'debug configure', limit=120, requirements=[need])
        expected = ''.join(row['text'].splitlines(keepends=True)[target.lineno-1:target.end_lineno])
        self.assertIn(expected, result['content'])
        ranges = result['context_windows']
        self.assertTrue(any(r['start_line'] <= target.lineno and r['end_line'] >= target.end_lineno for r in ranges))
        self.assertEqual(result.get('unresolved_requirements', []), [])
        # The two same-name methods are separate lexical identities.
        other = self.symbol(row['text'], 'UnavailableRecorder.configure')
        self.assertFalse(any(r['start_line'] <= other.lineno <= r['end_line'] for r in ranges))

    def test_actual_full_debug_bodies_are_not_silently_trimmed_into_fake_feasible_order(self):
        from lion_studio.development_worker import worker_prompt_preflight
        rows = {p: self.source_row(p) for p in ('src/lion_studio/server.py', 'src/lion_studio/diagnostics.py')}
        requirements = []
        for path, names in (('src/lion_studio/server.py', ['StudioHTTPServer.__init__', 'main']),
                            ('src/lion_studio/diagnostics.py', ['FlightRecorder.configure'])):
            for name in names:
                requirements.append({'kind': 'READ_RANGE', 'path': path, 'sha256': rows[path]['sha256'],
                                     'symbol': name, 'reason': 'Niezbędny pełny zakres debug.'})
        run = {'id': 'r168-actual-debug', 'description': 'Dodaj parametr uruchamiający debug.',
               'source_writable': True, 'source_pins': [{'path': p, 'sha256': r['sha256']} for p, r in rows.items()],
               'context_policy': 'PINNED_SOURCE_WINDOWS_V1', 'worker_input_policy': 'EXACT_RENDER_V1',
               'prompt_language': 'LPCL/1.2', 'source_requirements': requirements,
               'model_output_contract': 'OWNER_BOUND_PATCH_V2'}
        order = {'schema': 'lion.source-worker-order/v1', 'request_id': run['id'],
                 'intent_digest': intent_digest(run), 'worker_ref': 'worker.source.local',
                 'instruction': 'Zmień main i użyj istniejącego FlightRecorder.configure; zachowaj trwałe ustawienia.',
                 'source_refs': list(rows), 'verification': ['Flaga debug nie wyłącza istniejącego recordera.']}
        checked = worker_prompt_preflight(Overlay({p: r['text'] for p, r in rows.items()}), run, order)
        self.assertIn(checked['status'], {'READY', 'DEFER'})
        if checked['status'] == 'READY':
            self.assertLessEqual(checked['metrics']['characters'], checked['metrics']['limit_characters'])
            # Feasibility is valid only when all complete required bodies were supplied.
            for req in requirements:
                node = self.symbol(rows[req['path']]['text'], req['symbol'])
                coverage = next(c for c in checked['source_coverage'] if c['path'] == req['path'])
                self.assertTrue(any(r['start_line'] <= node.lineno and r['end_line'] >= node.end_lineno for r in coverage['ranges']))
        else:
            self.assertNotIn('prompt', checked)
            self.assertTrue(checked['needs'])
            self.assertFalse(all(n['kind'] == 'INPUT_FILE' for n in checked['needs']))
            self.assertTrue(checked.get('reason'))


class SourceEffectQualificationIntegrationTests(unittest.TestCase):
    """Actual source receipts must not be promoted to an unbounded goal proof."""
    setUp = canonical_fixture.BranchCanonicalR161Tests.setUp
    invoke = canonical_fixture.BranchCanonicalR161Tests.invoke
    wait_for = canonical_fixture.BranchCanonicalR161Tests.wait_for

    def test_reconciled_source_receipt_does_not_claim_general_behavior_or_goal_verified(self):
        from test_fleet_r16_7 import FleetTests
        run = FleetTests.ready(self)
        start_execution(self.service, run)
        deadline = time.monotonic() + 15
        stopped = {'CHANGES_APPLIED', 'NEEDS_SOURCE', 'NEEDS_CAPABILITY', 'NEEDS_VERIFICATION',
                   'NEEDS_DECISION', 'DEFERRED', 'REJECTED', 'WORKER_FAILED', 'BLOCKED', 'OUTCOME_UNKNOWN',
                   'OUTLINE_BLOCKED', 'OUTLINE_OUTCOME_UNKNOWN'}
        while time.monotonic() < deadline:
            result = self.service.observe(run['id'])['run']
            if result['state'] in stopped: break
            time.sleep(.02)
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        self.assertIn('# test', (self.root / 'core.py').read_text())
        self.assertEqual(result['change_bundle']['status'], 'APPLIED')
        self.assertEqual(result['completion_evidence']['source_change'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(result['completion_evidence']['goal_verified'])
        self.assertEqual(result['goal_status'], 'NOT_VERIFIED')
        self.assertEqual(result['behavior_verification']['status'], 'NOT_RUN')
        self.assertEqual(result['execution_capabilities']['generic_behavioral_runner'], 'UNAVAILABLE')


    def test_css_worker_review_owner_apply_readback_keeps_format_and_behavior_qualifications(self):
        self.owner = FleetOwner(); self.hub.invoke = self.owner
        path = 'style.css'; original = 'body { color: #111; }\n'
        # Fixed LF fixture bytes make the expected pin independent of Windows
        # text-mode translation; CRLF owner behavior has separate coverage.
        (self.root / path).write_bytes(original.encode('utf-8'))
        calls = []
        outline_calls = []
        def local(operation, arguments):
            if operation == 'runtime.binding':
                return {'enabled': True, 'binding_digest': 'a' * 64,
                        'local_model_url': 'http://127.0.0.1:8772'}
            if arguments.get('instruction_profile') == 'LOCAL_TASK_OUTLINE_V1':
                return outline_reply(arguments, outline_calls)
            self.assertEqual(operation, 'runtime.model.invoke')
            from lion_studio.cognitive_prompt import prompt_data
            data = prompt_data(arguments['message']); calls.append(deepcopy(data))
            self.assertEqual([f['path'] for f in data['files']], [path])
            answer = {'changes': [{'source_index': 0, 'old_text': '#111', 'new_text': '#222'}]}
            return bound_worker_reply(arguments, {'status': 'COMPLETED', 'provider': 'local_model', 'answer': json.dumps(answer),
                    'runtime_model_receipt': {'requested_recipient': 'local_model',
                    'endpoint': 'http://127.0.0.1:8772/v1/chat/completions',
                    'model_inference_observed': True, 'request_payload_sha256': 'b' * 64}})
        self.service.invoke = local
        self.broker.on_readback = lambda rid: self.service.advance_pending(request_id=rid)
        self.broker.max_watch_seconds = 30
        run = self.service.prepare({'id': 'r168-css-owner-flow', 'execution_mode': 'IMPLEMENT',
            'description': 'Zmień kolor tekstu body z #111 na #222.',
            'ref': {'kind': 'SOURCE_FILE', 'id': 'style.css'},
            'source_selection': [{'path': path, 'sha256': self.service.source.read(path)['sha256']}]})['run']
        def plan(data):
            from lion_studio.development_fleet import COORDINATED_PLAN_ID
            return {'schema': COORDINATED_PLAN_ID, 'title': 'Kolor body', 'summary': 'Minimalna podmiana CSS.',
                'steps': [{'id': 's1', 'title': 'Kolor', 'description': 'Zmień istniejący styl.',
                           'source_refs': [path], 'target_refs': ['source:' + path], 'depends_on': [],
                           'verification': ['Widok wymaga osobnego testu renderowania.']}],
                'unknowns': [], 'changes': [], 'needs': [],
                'worker_tasks': [{'id': 'css', 'drone_id': 'drone:builder-01', 'depends_on': [],
                    'order': {'schema': 'lion.source-worker-order/v1', 'request_id': data['request_id'],
                              'intent_digest': data['intent_digest'], 'worker_ref': 'worker.source.local',
                              'instruction': 'Zmień istniejący kolor #111 na #222.', 'source_refs': [path],
                              'verification': ['Kolor podmieniony, pozostałe bajty zachowane.']}}]}
        self.owner.plan_factory = plan
        start_execution(self.service, run)
        deadline = time.monotonic() + 15
        terminal = {'CHANGES_APPLIED', 'NEEDS_SOURCE', 'NEEDS_CAPABILITY', 'NEEDS_VERIFICATION',
                    'NEEDS_DECISION', 'DEFERRED', 'REJECTED', 'WORKER_FAILED', 'BLOCKED', 'OUTCOME_UNKNOWN',
                    'OUTLINE_BLOCKED', 'OUTLINE_OUTCOME_UNKNOWN'}
        while time.monotonic() < deadline:
            result = self.service.observe(run['id'])['run']
            if result['state'] in terminal: break
            time.sleep(.02)
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        self.assertEqual(len(outline_calls), 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual((self.root / path).read_text(), original.replace('#111', '#222'))
        self.assertEqual(result['change_bundle']['status'], 'APPLIED')
        self.assertEqual(result['review_package']['checks']['syntax'], 'NOT_EVALUATED')
        self.assertEqual(result['review_package']['checks']['behavioral_tests'], 'NOT_RUN')
        self.assertEqual(result['completion_evidence']['source_change'], 'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(result['completion_evidence']['goal_verified'])
        self.assertEqual(result['goal_status'], 'NOT_VERIFIED')
        self.assertEqual(self.owner.count('runtime.conversations.create'), 1)


if __name__ == '__main__': unittest.main()
