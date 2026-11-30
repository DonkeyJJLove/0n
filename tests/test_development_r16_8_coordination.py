"""Finite recovery, current-source identity and typed-stop regressions."""
from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lion_studio.development_coordination import (
    classify_plan_needs, evidence_fingerprint, normalize_needs, planning_coverage,
    precursor, prepare_coordination, relevant_capabilities, retained_selection, source_requirements)
from lion_studio.store import ConflictError


def pin(path, text):
    return {'path': path, 'sha256': sha256(text.encode()).hexdigest(), 'readonly': False}


class MemoryRegistry:
    def __init__(self, records=None): self.records = records or {}
    def get(self, key): return {'artifact': {'id': key, 'payload': deepcopy(self.records[key])}}
    def query(self, **kwargs):
        return {'items': [{'id': key} for key in self.records], 'has_more': False}


class MemorySource:
    def __init__(self, files): self.files = files
    def read(self, path):
        if path not in self.files: raise ValueError('SOURCE_FILE_NOT_FOUND')
        return {'text': self.files[path], 'sha256': sha256(self.files[path].encode()).hexdigest(), 'readonly': False}


class CoordinationTests(unittest.TestCase):
    def owner(self):
        files = {'core.py': '\n'.join('line' + str(i) for i in range(1, 101)) + '\n',
                 'extra.py': 'irrelevant = 1\n', 'missing.py': 'def needed():\n    return True\n'}
        registry = MemoryRegistry()
        return SimpleNamespace(registry=registry, source=MemorySource(files),
                               _load=lambda key: registry.get(key)['artifact'])

    def body(self, name='root', **extra):
        return {'id': name, 'description': 'Dodaj parametr debug.',
                'ref': {'kind': 'SOURCE_FILE', 'id': 'core.py'}, **extra}

    def projected(self, owner, start=1, end=10, path='core.py'):
        full = owner.source.read(path)
        return {'path': path, 'sha256': full['sha256'],
                'content': '\n'.join(full['text'].splitlines()[start - 1:end]) + '\n',
                'context_window': {'complete': False, 'start_line': start, 'end_line': end}}

    def save_waiting(self, owner, needs, name='root', start=1, end=10):
        body = self.body(name)
        pins = [pin('core.py', owner.source.files['core.py'])]
        files = [self.projected(owner, start, end)]
        run = {**body, 'source_pins': pins, 'source_baseline': {'core.py': owner.source.files['core.py']},
               'state': 'PREPARED', 'reference': body['ref'], 'planning_data': {'source_package': files}}
        run['coordination'] = prepare_coordination(owner, body, pins, files)
        run.update(classify_plan_needs(run, {'worker_tasks': [], 'needs': needs, 'unknowns': []}))
        owner.registry.records[name] = deepcopy(run)
        return run

    def test_selected_file_is_range_need_not_more_selected_files(self):
        owner = self.owner()
        run = self.save_waiting(owner, [{'kind': 'INPUT_FILE', 'path': 'core.py', 'reason': 'Nie widać kodu.'}])
        self.assertEqual(run['state'], 'NEEDS_SOURCE')
        self.assertEqual(run['needs'][0]['kind'], 'READ_RANGE')
        self.assertEqual((run['needs'][0]['start_line'], run['needs'][0]['end_line']), (1, 100))

    def test_no_new_ids_or_irrelevant_files_do_not_make_progress(self):
        owner = self.owner()
        previous = self.save_waiting(owner, [{'kind': 'READ_RANGE', 'path': 'core.py',
            'start_line': 40, 'end_line': 50, 'reason': 'Potrzebna funkcja.'}])
        pins = previous['source_pins'] + [pin('extra.py', owner.source.files['extra.py'])]
        files = [self.projected(owner), {'path': 'extra.py', 'sha256': pins[1]['sha256'], 'content': owner.source.files['extra.py']}]
        successor = prepare_coordination(owner, self.body('next', predecessor_id='root'), pins, files)
        self.assertEqual(successor['state'], 'DEFERRED')
        self.assertEqual(successor['defer']['reason'], 'NO_NEW_EVIDENCE')
        self.assertEqual(set(successor['defer']), {'reason', 'missing_artifact', 'resume_state', 'next_step'})

    def test_new_required_range_survives_reopen_and_allows_fresh_program(self):
        owner = self.owner()
        previous = self.save_waiting(owner, [{'kind': 'READ_RANGE', 'path': 'core.py',
            'start_line': 40, 'end_line': 50, 'reason': 'Potrzebna funkcja.'}])
        owner.registry.records = json.loads(json.dumps(owner.registry.records))
        successor = prepare_coordination(owner, self.body('next', predecessor_id='root'),
            previous['source_pins'], [self.projected(owner, 40, 50)])
        self.assertEqual(successor['state'], 'READY')
        self.assertEqual(successor['lineage_root'], 'root')
        self.assertEqual(successor['generation'], 2)
        self.assertNotIn('operator_activation', successor)
        self.assertEqual(successor['read_coverage'][0]['ranges'], [[40, 50]])

    def test_two_prepared_siblings_cannot_repeat_same_evidence(self):
        owner = self.owner()
        previous = self.save_waiting(owner, [{'kind': 'READ_RANGE', 'path': 'core.py',
            'start_line': 40, 'end_line': 50, 'reason': 'Potrzebna funkcja.'}])
        body = self.body('next', predecessor_id='root')
        first = prepare_coordination(owner, body, previous['source_pins'], [self.projected(owner, 40, 50)])
        owner.registry.records['next'] = {**previous, 'id': 'next', 'state': 'PREPARED', 'coordination': first}
        second = prepare_coordination(owner, self.body('fork', predecessor_id='root'), previous['source_pins'], [self.projected(owner, 40, 50)])
        self.assertEqual(second['state'], 'DEFERRED')

    def test_typed_capability_or_verification_never_requests_more_sources(self):
        owner = self.owner()
        for need, expected in [({'kind': 'CAPABILITY', 'capability': 'create_file', 'reason': 'Brak adaptera.'}, 'NEEDS_CAPABILITY'),
                ({'kind': 'VERIFICATION', 'capability': 'GENERIC_TESTS', 'reason': 'Brak dowodu.'}, 'NEEDS_VERIFICATION'),
                ({'kind': 'OUTPUT_ARTIFACT', 'path': 'new.md', 'reason': 'Nowy wynik.'}, 'NEEDS_CAPABILITY'),
                ({'kind': 'INTENT_AMBIGUITY', 'reason': 'Co oznacza wyłączenie debug?'}, 'NEEDS_DECISION')]:
            with self.subTest(kind=need['kind']):
                run = self.save_waiting(owner, [need])
                self.assertEqual(run['state'], expected)

    def test_legacy_prose_does_not_become_file_authority(self):
        owner = self.owner()
        run = self.save_waiting(owner, [{'kind': 'UNCLASSIFIED', 'reason': 'Brak testów i niejasny debug.'}])
        self.assertEqual(run['state'], 'NEEDS_DECISION')
        self.assertEqual(source_requirements(owner, self.body('next', predecessor_id='root')), [])

    def test_mandatory_pins_retained_auto_explicit_drop_rejected(self):
        owner = self.owner()
        previous = self.save_waiting(owner, [{'kind': 'INPUT_FILE', 'path': 'missing.py', 'reason': 'Potrzebne wejście.'}])
        auto = retained_selection(owner, self.body('next', predecessor_id='root'), [])
        self.assertEqual({p['path'] for p in auto}, {'core.py', 'missing.py'})
        with self.assertRaisesRegex(ConflictError, 'REQUIRED_SOURCE_DROPPED'):
            retained_selection(owner, self.body('next', predecessor_id='root', source_selection=[]), [])

    def test_unicode_line_separator_in_literal_is_not_a_source_line(self):
        text = "value = 'first\u2028second'\n"
        pins = [pin('core.py', text)]
        needs = normalize_needs([{'kind': 'INPUT_FILE', 'path': 'core.py', 'reason': 'Kod.'}],
                                {'source_pins': pins, 'source_baseline': {'core.py': text}})
        self.assertEqual(needs[0]['end_line'], 1)
        self.assertEqual(planning_coverage([{'path': 'core.py', 'sha256': pins[0]['sha256'], 'content': text}])[0]['ranges'], [[1, 1]])

    def test_direct_named_range_can_pin_its_missing_file_without_heuristic_discovery(self):
        owner = self.owner()
        self.save_waiting(owner, [{'kind': 'READ_RANGE', 'path': 'missing.py',
            'symbol': 'needed', 'reason': 'Konkretny właściciel źródła.'}])
        auto = retained_selection(owner, self.body('next', predecessor_id='root'), [])
        self.assertEqual({p['path'] for p in auto}, {'core.py', 'missing.py'})
        requirements = source_requirements(owner, self.body('next', predecessor_id='root'))
        self.assertEqual(requirements[0]['sha256'], owner.source.read('missing.py')['sha256'])

    def test_old_absolute_lines_never_bless_new_sha_but_symbols_reresolve(self):
        owner = self.owner()
        self.save_waiting(owner, [{'kind': 'READ_RANGE', 'path': 'core.py', 'start_line': 40,
                                  'end_line': 50, 'reason': 'Stare linie.'}])
        old_sha = owner.source.read('core.py')['sha256']
        owner.source.files['core.py'] = '# inserted\n' + owner.source.files['core.py']
        lines = source_requirements(owner, self.body('next', predecessor_id='root'))[0]
        self.assertEqual(lines['sha256'], old_sha)
        prior = owner.registry.records['root']['coordination']['needs'][0]
        prior['symbol'] = 'FlightRecorder.configure'
        symbolic = source_requirements(owner, self.body('next', predecessor_id='root'))[0]
        self.assertNotIn('start_line', symbolic)
        self.assertNotEqual(symbolic['sha256'], old_sha)

    def test_capability_novelty_is_relevant_only(self):
        needs = normalize_needs([{'kind': 'CAPABILITY', 'reason': 'Brak wykonawcy.', 'capability': 'create_file'}])
        before = relevant_capabilities(needs, {'policy': 'V1', 'create_file': False, 'delete_file': False})
        unrelated = relevant_capabilities(needs, {'policy': 'V1', 'create_file': False, 'delete_file': True})
        after = relevant_capabilities(needs, {'policy': 'V1', 'create_file': True})
        self.assertEqual(before, unrelated)
        self.assertNotEqual(before, after)
        self.assertNotEqual(evidence_fingerprint('goal', needs, [], [], before),
                            evidence_fingerprint('goal', needs, [], [], after))

    def test_explicit_decomposition_changes_constraints_once_without_inheriting_start(self):
        owner = self.owner()
        need = {'kind': 'CAPABILITY', 'capability': 'LOCAL_INPUT_BUDGET_OR_TASK_DECOMPOSITION',
                'reason': 'Wymagany pełny render nie mieści się.'}
        prior = self.save_waiting(owner, [need])
        prior['worker_input_preflight'] = {'t1': {'status': 'DEFER', 'reason': 'FLEET_WORKER_INPUT_BUDGET',
            'metrics': {'characters': 8226, 'limit_characters': 8000}, 'prompt': 'private payload'}}
        owner.registry.records['root'] = prior
        body = self.body('next', predecessor_id='root', planning_strategy='DECOMPOSE_REQUIRED_CONTEXT')
        coord = prepare_coordination(owner, body, prior['source_pins'], [self.projected(owner)])
        self.assertEqual(coord['state'], 'READY')
        self.assertEqual(coord['planning_strategy'], 'DECOMPOSE_REQUIRED_CONTEXT')
        self.assertNotIn('prompt', coord['prior_preflight'][0])
        next_run = {**prior, 'id': 'next', 'planning_strategy': 'DECOMPOSE_REQUIRED_CONTEXT', 'coordination': coord}
        next_run.update(classify_plan_needs(next_run, {'worker_tasks': [], 'needs': [need], 'unknowns': []}))
        owner.registry.records['next'] = next_run
        repeated = prepare_coordination(owner, self.body('third', predecessor_id='next',
            planning_strategy='DECOMPOSE_REQUIRED_CONTEXT'), prior['source_pins'], [self.projected(owner)])
        self.assertEqual(repeated['state'], 'DEFERRED')
        self.assertEqual(repeated['defer']['reason'], 'NO_NEW_EVIDENCE')

    def test_only_task_bound_budget_changes_are_relevant_to_decomposition(self):
        owner = self.owner()
        prior = self.save_waiting(owner, [{'kind': 'CAPABILITY',
            'capability': 'LOCAL_INPUT_BUDGET_OR_TASK_DECOMPOSITION', 'reason': 'Budżet promptu.'}])
        irrelevant = prepare_coordination(owner, self.body('next', predecessor_id='root', budget={'max_seconds': 7200}),
                                          prior['source_pins'], [self.projected(owner)])
        relevant = prepare_coordination(owner, self.body('next', predecessor_id='root', budget={'max_tasks': 8}),
                                        prior['source_pins'], [self.projected(owner)])
        self.assertEqual(irrelevant['state'], 'DEFERRED')
        self.assertEqual(relevant['state'], 'READY')
        with self.assertRaisesRegex(ValueError, 'PLANNING_STRATEGY'):
            prepare_coordination(owner, self.body('bad', planning_strategy='RETRY_FOREVER'),
                                 prior['source_pins'], [self.projected(owner)])

    def test_changed_goal_subject_and_active_predecessors_cannot_inherit(self):
        owner = self.owner(); self.save_waiting(owner, [{'kind': 'UNCLASSIFIED', 'reason': 'Co dalej?'}])
        with self.assertRaisesRegex(ConflictError, 'GOAL_CHANGED'):
            precursor(owner, self.body('next', predecessor_id='root', description='Inne zadanie'))
        with self.assertRaisesRegex(ConflictError, 'SUBJECT_CHANGED'):
            precursor(owner, self.body('next', predecessor_id='root', ref={'kind': 'SOURCE_FILE', 'id': 'extra.py'}))
        owner.registry.records['root']['state'] = 'SUBMITTED'
        with self.assertRaisesRegex(ConflictError, 'NOT_TERMINAL'):
            precursor(owner, self.body('next', predecessor_id='root'))

    def test_eight_generations_is_finite_even_with_new_ranges(self):
        owner = self.owner()
        previous = self.save_waiting(owner, [{'kind': 'READ_RANGE', 'path': 'core.py', 'start_line': 40,
                                             'end_line': 50, 'reason': 'Kolejny zakres.'}])
        owner.registry.records['root']['coordination']['generation'] = 8
        successor = prepare_coordination(owner, self.body('next', predecessor_id='root'),
                                         previous['source_pins'], [self.projected(owner, 40, 50)])
        self.assertEqual(successor['state'], 'DEFERRED')
        self.assertEqual(successor['defer']['reason'], 'GENERATION_BUDGET_EXHAUSTED')

    def test_coverage_does_not_fill_gaps_between_two_real_slices(self):
        owner = self.owner(); row = self.projected(owner)
        row['context_window'] = {'complete': False, 'ranges': [[1, 10], [90, 100]]}
        row['context_windows'] = [{'start_line': 1, 'end_line': 10}, {'start_line': 90, 'end_line': 100}]
        coverage = planning_coverage([row])[0]
        self.assertEqual(coverage['ranges'], [[1, 10], [90, 100]])
        self.assertNotIn([1, 100], coverage['ranges'])

    def test_explicit_blocker_is_not_evaded_by_adding_worker_tasks(self):
        owner = self.owner(); previous = self.save_waiting(owner, [{'kind': 'UNCLASSIFIED', 'reason': 'Niejawne.'}])
        result = classify_plan_needs(previous, {'worker_tasks': [{'id': 't1'}], 'unknowns': [],
            'needs': [{'kind': 'CAPABILITY', 'capability': 'create_file', 'reason': 'Potrzeba nowego pliku.'}]})
        self.assertEqual(result['state'], 'NEEDS_CAPABILITY')

    def test_invalid_path_range_bool_and_unqualified_read_are_rejected(self):
        for need in [{'kind': 'INPUT_FILE', 'reason': 'x', 'path': '../secret'},
                     {'kind': 'READ_RANGE', 'reason': 'x', 'path': 'core.py', 'start_line': True, 'end_line': 2},
                     {'kind': 'READ_RANGE', 'reason': 'x', 'path': 'core.py'}]:
            with self.subTest(need=need), self.assertRaises(ValueError): normalize_needs([need])


if __name__ == '__main__': unittest.main()
