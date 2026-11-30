"""Exact incident and source-owner counterexamples; no live provider calls."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.development_source_resolution import contract, discover_required, resolve_pinned_input
from lion_studio.development_coordination import classify_plan_needs, normalize_needs
from lion_studio.development_capabilities import capability_registry
from lion_studio.development_plan_format import PLAN_CODEC_POLICY, plan_codec_contract
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.store import ConflictError


def incident():
    run = json.loads((Path(__file__).parent/'fixtures/source_resolution_incident_r16_9_15.json').read_text(encoding='utf-8'))
    run.update(plan_codec_policy=PLAN_CODEC_POLICY, plan_codec_contract=plan_codec_contract(),
        plan_requirements_policy='STAGED_PLAN_REQUIREMENTS_V1')
    run['execution_capabilities'] = capability_registry(run['source_pins'], run['description'], run['source_baseline'])
    return run


class PinnedInputResolutionTests(unittest.TestCase):
    def test_exact_observed_epoch_still_reproduces_needs_source_without_rewrite(self):
        run = incident(); before = deepcopy(run)
        self.assertEqual(classify_plan_needs(run, run['result'])['state'], 'NEEDS_SOURCE')
        self.assertEqual(run['source_pins'], before['source_pins'])
        self.assertEqual(run['result'], before['result'])

    def test_new_contract_resolves_both_exact_inputs_but_never_claims_ui_verification(self):
        run = incident(); run['source_input_contract'] = contract(); plan = deepcopy(run['result'])
        self.assertEqual(classify_plan_needs(run, plan), {})
        proof = run['plan_requirements']
        inputs = [r for r in proof['available_inputs'] if r['proof'].get('policy') == contract()['policy']]
        self.assertEqual({r['proof']['path'] for r in inputs},
            {'src/lion_studio/web/scene-controls.js', 'src/lion_studio/web/scene-controls.css'})
        self.assertTrue(all(r['proof']['model_read'] == 'NOT_ASSERTED' for r in inputs))
        self.assertTrue(all(r['proof']['worker_preflight'] == 'REQUIRED_BEFORE_INFERENCE' for r in inputs))
        self.assertEqual(len(proof['before_apply']), 1)
        self.assertEqual(proof['before_apply'][0]['predicate'], 'VISUAL_AND_INTERACTION_READBACK')
        self.assertEqual(plan, run['result'])

    def test_baseline_drift_missing_bytes_or_wrong_pin_never_becomes_availability(self):
        for mutation in ('content','missing','bytes','hash','readonly','duplicate'):
            run = incident(); run['source_input_contract'] = contract(); path = run['source_pins'][0]['path']
            if mutation == 'content': run['source_baseline'][path] += '\n'
            if mutation == 'missing': run['source_baseline'].pop(path)
            if mutation == 'bytes': run['source_pins'][0]['bytes'] += 1
            if mutation == 'hash': run['source_pins'][0]['sha256'] = 'b'*64
            if mutation == 'readonly': run['source_pins'][0]['readonly'] = True
            if mutation == 'duplicate': run['source_pins'].append(deepcopy(run['source_pins'][0]))
            need = next(n for n in normalize_needs(run['result']['needs'], run) if n.get('path') == path and n['kind'] == 'READ_RANGE')
            with self.subTest(mutation=mutation): self.assertIsNone(resolve_pinned_input(run, run['result'], need))

    def test_plain_source_reference_is_not_complete_worker_input(self):
        run = incident(); run['source_input_contract'] = contract()
        run['result']['worker_tasks'][0]['source_requirements'] = []
        self.assertEqual(classify_plan_needs(run, run['result'])['state'], 'NEEDS_SOURCE')

    def test_a_short_task_range_does_not_discharge_a_whole_file_need(self):
        run = incident(); run['source_input_contract'] = contract()
        for req in run['result']['worker_tasks'][0]['source_requirements']:
            req.update(kind='READ_RANGE', start_line=1, end_line=2)
        self.assertEqual(classify_plan_needs(run, run['result'])['state'], 'NEEDS_SOURCE')

    def test_no_task_plan_still_requires_planning_context(self):
        run = incident(); run['source_input_contract'] = contract(); run['result']['worker_tasks'] = []
        self.assertEqual(classify_plan_needs(run, run['result'])['state'], 'NEEDS_CAPABILITY')
        run['result']['needs'] = run['result']['needs'][:2]
        self.assertEqual(classify_plan_needs(run, run['result'])['state'], 'NEEDS_SOURCE')

    def test_contract_mutation_fails_closed_and_contract_returns_independent_copies(self):
        run = incident(); run['source_input_contract'] = contract()
        run['source_input_contract']['max_selected_files'] = 99
        with self.assertRaisesRegex(ConflictError, 'CONTRACT_CHANGED'):
            classify_plan_needs(run, run['result'])
        self.assertEqual(contract()['max_selected_files'], 16)

    def test_changed_symbol_requirement_is_not_rebound_as_already_available(self):
        run = incident(); run['source_input_contract'] = contract()
        path = 'unit.py'; text = 'def exact():\n    return 9\n'; pin = sha256(text.encode()).hexdigest()
        run.update(source_pins=[{'path':path,'sha256':pin,'bytes':len(text.encode())}], source_baseline={path:text})
        run['result']['worker_tasks'][0]['order']['source_refs'] = [path]
        run['result']['worker_tasks'][0]['source_requirements'] = [{'kind':'INPUT_FILE','path':path,'reason':'Full source'}]
        symbol = 'exact'
        run['result']['needs'] = [{'kind':'READ_RANGE','path':path,'sha256':'b'*64,
            'symbol':symbol,'reason':'Original requested hash must hold.'}]
        self.assertEqual(classify_plan_needs(run, run['result'])['state'], 'NEEDS_SOURCE')


class RequiredSourceDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)/'source'; self.root.mkdir()
        self.source = SourceWorkspace(Path(self.temp.name)/'state', self.root)
        self.write('seed.py', 'def main():\n    return 1\n')
        self.run = {'id':'read-only-gap', 'description':'Find required source',
            'source_pins':[self.pin('seed.py')], 'source_baseline':{'seed.py':self.source.read('seed.py')['text']}}

    def write(self, path, content):
        file = self.root/path; file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding='utf-8', newline='')

    def pin(self, path):
        row = self.source.read(path)
        return {k:row[k] for k in ('path','sha256','bytes')}

    def needs(self, values):
        self.run['coordination'] = {'needs':normalize_needs(values, self.run)}

    def test_exact_path_beyond_heuristic_top96_is_read_first_without_directory_scan(self):
        self.write('deep/z_owner.py', 'def required_symbol():\n    return 42\n')
        self.needs([{'kind':'INPUT_FILE','path':'deep/z_owner.py','reason':'Full named input'}])
        with patch.object(self.source, 'list', side_effect=AssertionError('Exact lookup must not scan')):
            result = discover_required(self.source, self.run)
        r = result['resolution']; self.assertEqual(r['status'], 'READY'); self.assertEqual(r['files_read'], 2)
        self.assertEqual(result['recommended_new'], ['deep/z_owner.py'])
        self.assertEqual(r['requirements'][0]['status'], 'FOUND_NEW_SOURCE')
        self.assertEqual(r['requirements'][0]['ranges'], [{'start_line':1,'end_line':2}])
        self.assertEqual(result['candidates'][0]['path'], 'deep/z_owner.py')
        self.assertEqual(result['external_send_count'], 0); self.assertEqual(result['source_write_count'], 0)

    def test_existing_whole_file_is_resolved_without_adding_six_unrelated_files(self):
        self.needs([{'kind':'INPUT_FILE','path':'seed.py','reason':'Full existing source'}])
        self.write('unrelated.py', 'x=42\n'); before = deepcopy(self.run)
        r = discover_required(self.source, self.run)
        self.assertEqual(r['resolution']['status'], 'READY')
        self.assertEqual(r['recommended'], ['seed.py']); self.assertEqual(r['recommended_new'], [])
        self.assertEqual(r['resolution']['requirements'][0]['status'], 'AVAILABLE_PINNED')
        self.assertEqual(self.run, before)

    def test_range_and_symbol_are_both_resolved_against_current_owner_bytes(self):
        self.write('deep/a.py', '# introduction\ndef exact():\n    return 9\n# tail\n')
        self.needs([{'kind':'READ_RANGE','path':'deep/a.py','symbol':'exact',
            'start_line':4,'end_line':4,'reason':'Declaration and tail'}])
        r = discover_required(self.source, self.run)['resolution']
        self.assertEqual(r['status'], 'READY')
        self.assertEqual(r['requirements'][0]['ranges'], [{'start_line':2,'end_line':4}])

    def test_unknown_symbol_never_becomes_a_lexical_excerpt(self):
        self.needs([{'kind':'READ_RANGE','path':'seed.py','symbol':'nonexistent','reason':'Exact requested symbol'}])
        r = discover_required(self.source, self.run)['resolution']
        self.assertEqual(r['status'], 'BLOCKED'); self.assertIsNone(r['selection'])
        self.assertEqual(r['requirements'][0]['status'], 'RANGE_UNRESOLVED')

    def test_changed_retained_pin_blocks_even_if_new_source_is_found(self):
        self.write('new.py', 'x=1\n'); self.write('seed.py', '# changed\nx=2\n')
        self.needs([{'kind':'INPUT_FILE','path':'new.py','reason':'Missing input'}])
        r = discover_required(self.source, self.run)['resolution']
        self.assertEqual(r['status'], 'BLOCKED'); self.assertIsNone(r['selection'])
        self.assertEqual(r['failures'][0]['status'], 'RETAINED_SOURCE_UNAVAILABLE')

    def test_wrong_requested_hash_and_missing_path_remain_unresolved(self):
        self.write('new.py', 'x=1\n')
        for need in ({'kind':'INPUT_FILE','path':'new.py','sha256':'b'*64,'reason':'Wrong hash'},
                     {'kind':'INPUT_FILE','path':'missing.py','reason':'Not present'}):
            self.needs([need]); r = discover_required(self.source, self.run)['resolution']
            with self.subTest(need=need):
                self.assertEqual(r['status'], 'BLOCKED'); self.assertIsNone(r['selection'])
                self.assertTrue(r['unresolved'])

    def test_protected_and_excluded_paths_are_rejected_before_source_read(self):
        from lion_studio.development_source_resolution import EXCLUDED_NAMES
        forbidden = 'tests/fixtures/'+next(iter(EXCLUDED_NAMES))
        self.needs([{'kind':'INPUT_FILE','path':forbidden,'reason':'Must not be read'}])
        original = self.source.read; calls=[]
        def guarded(path, **kwargs):
            self.assertNotEqual(path, forbidden); calls.append(path); return original(path, **kwargs)
        with patch.object(self.source, 'read', side_effect=guarded): r = discover_required(self.source, self.run)
        self.assertEqual(calls, ['seed.py']); self.assertEqual(r['resolution']['status'], 'BLOCKED')
        self.write('.git/private.py', 'private=1\n')
        self.needs([{'kind':'INPUT_FILE','path':'.git/private.py','reason':'Protected'}])
        self.assertEqual(discover_required(self.source, self.run)['resolution']['status'], 'BLOCKED')

    def test_file_count_budget_is_reported_without_truncating_required_selection(self):
        values=[]
        for i in range(16):
            path=f'file_{i}.py'; self.write(path, 'x=1\n')
            values.append({'kind':'INPUT_FILE','path':path,'reason':'Required'})
        self.needs(values); r = discover_required(self.source, self.run)['resolution']
        self.assertEqual(r['status'], 'BLOCKED'); self.assertEqual(r['selected_files'], 17)
        self.assertIsNone(r['selection']); self.assertEqual(r['failures'][0]['status'], 'SOURCE_SCOPE_BUDGET')

    def test_durable_repeated_read_keeps_same_evidence_identity_without_activation(self):
        self.needs([{'kind':'INPUT_FILE','path':'seed.py','reason':'Read'}])
        first = discover_required(self.source, self.run); second = discover_required(self.source, self.run)
        self.assertEqual(first, second); self.assertNotIn('operator_activation', self.run)
        self.assertEqual((self.root/'seed.py').read_text(), 'def main():\n    return 1\n')

    def test_new_whole_file_need_is_carried_into_complete_successor_projection(self):
        from types import SimpleNamespace
        from lion_studio.development_coordination import source_requirements
        from lion_studio.development_sources import projected_file
        self.write('new.py', '# complete physical line\n'*400)
        self.needs([{'kind':'INPUT_FILE','path':'new.py','reason':'Read complete source'}])
        self.run.update(state='NEEDS_SOURCE', reference={'kind':'SOURCE_FILE','id':'seed.py'})
        owner = SimpleNamespace(source=self.source, model=None, _load=lambda _: {'payload':self.run})
        requirements = source_requirements(owner, {'id':'new-run','predecessor_id':self.run['id'],
            'description':self.run['description'],'ref':self.run['reference']})
        row = self.source.read('new.py')
        part = projected_file('new.py', row, self.run['description'], 1200, requirements)
        self.assertEqual(part['content'], row['text']); self.assertEqual(part['qualification'], 'FULL_FILE')
        self.assertFalse(part['fits_projection_budget'])

    def test_total_byte_budget_is_visible_and_no_required_file_is_silently_removed(self):
        self.write('large.txt', 'a'*530000)
        self.needs([{'kind':'INPUT_FILE','path':'large.txt','reason':'Large source'}])
        r = discover_required(self.source, self.run)['resolution']
        self.assertEqual(r['status'], 'BLOCKED'); self.assertGreater(r['baseline_bytes'], 512*1024)
        self.assertEqual(len(r['requirements']), 1); self.assertIsNone(r['selection'])

    def test_exact_captured_manipulator_source_reads_resolve_both_files(self):
        run = incident()
        for path, text in run['source_baseline'].items(): self.write(path, text)
        before = deepcopy(run); result = discover_required(self.source, run)
        self.assertEqual(result['resolution']['status'], 'READY')
        self.assertEqual(len(result['resolution']['requirements']), 2)
        self.assertEqual(result['recommended_new'], [])
        self.assertEqual(result['resolution']['files_read'], 3)
        self.assertEqual({r['path'] for r in result['resolution']['selection']}, {p['path'] for p in run['source_pins']})
        self.assertEqual(run, before)


if __name__ == '__main__': unittest.main()
