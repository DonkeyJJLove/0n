"""Independent coordinate and provenance counterexamples; no model or writes."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from lion_studio.development_revision_sources import (POLICY, RevisionSourceGap, project_range,
    bind_revision_context, contract, prepare_revision_sources)
from lion_studio.development_worker_frames import WorkerOutputError
from lion_studio.source_anchor_encoding import AnchorError
from lion_studio.source_patch_contract import resolve_output
from lion_studio.store import ConflictError, digest
import test_upgrade_r16_8_fleet as continuity


class RevisionRangeCoordinateTests(unittest.TestCase):
    def span(self, before, old, new):
        self.assertEqual(before.count(old), 1)
        start = before.index(old)
        return start, start + len(old), new

    def test_exact_edit_position_controls_repeated_line_mapping(self):
        before = 'pass\nanchor=1\npass\nanchor=2\npass\n'
        old = 'pass\nanchor=1\n'
        new = 'anchor=1\n'
        after = before.replace(old, new)
        proof = project_range(before, after, [self.span(before, old, new)], 3, 3)
        self.assertEqual((proof['start_line'], proof['end_line']), (2, 2))
        self.assertEqual(after[slice(*proof['after_offsets'])], 'pass\n')
        self.assertEqual(before[slice(*proof['before_offsets'])], 'pass\n')

    def test_multiple_spans_use_one_immutable_frame_preimage(self):
        before = 'a=1\nb=2\nc=3\nd=4\n'
        spans = [self.span(before, 'a=1\n', '#prefix\na=1\n'),
                 self.span(before, 'c=3\n', 'c=30\n#end\n')]
        after = '#prefix\na=1\nb=2\nc=30\n#end\nd=4\n'
        original = deepcopy(spans)
        proof = project_range(before, after, spans, 2, 3)
        self.assertEqual((proof['start_line'], proof['end_line']), (3, 5))
        self.assertEqual(after[slice(*proof['after_offsets'])], 'b=2\nc=30\n#end\n')
        self.assertEqual(spans, original)

    def test_unicode_offsets_are_source_codepoints_not_utf8_bytes(self):
        before = '# żółw 🐯\nx=1\ny=2\n'
        spans = [self.span(before, 'x=1\n', 'x=10\n# ślad\n')]
        after = '# żółw 🐯\nx=10\n# ślad\ny=2\n'
        proof = project_range(before, after, spans, 2, 2)
        self.assertEqual((proof['start_line'], proof['end_line']), (2, 3))
        self.assertEqual(proof['before_offsets'][0], len('# żółw 🐯\n'))
        self.assertEqual(after[slice(*proof['after_offsets'])], 'x=10\n# ślad\n')

    def test_physical_crlf_and_cr_lines_preserve_exact_offsets(self):
        for newline in ('\r\n', '\r'):
            with self.subTest(newline=repr(newline)):
                before = newline.join(('a=1', 'b=2', 'c=3', ''))
                old = 'b=2' + newline
                new = newline.join(('b=20', '# added', ''))
                after = before.replace(old, new)
                proof = project_range(before, after, [self.span(before, old, new)], 2, 2)
                self.assertEqual((proof['start_line'], proof['end_line']), (2, 3))
                self.assertEqual(after[slice(*proof['after_offsets'])], new)

    def test_inside_replacement_boundary_never_selects_unrelated_new_lines(self):
        before = 'a=1\nb=2\nc=3\nd=4\n'
        old = 'a=1\nb=2\nc=3\n'
        new = 'a=10\nb=20\nc=30\n'
        with self.assertRaises(RevisionSourceGap):
            project_range(before, before.replace(old, new), [self.span(before, old, new)], 2, 2)

    def test_deleted_selected_region_remains_unresolved(self):
        before = 'a=1\nb=2\nc=3\n'
        old = 'b=2\n'
        with self.assertRaises(RevisionSourceGap):
            project_range(before, before.replace(old, ''), [self.span(before, old, '')], 2, 2)

    def test_unexplained_postimage_bytes_cannot_be_relabelled_as_verified(self):
        before = 'a=1\nb=2\n'
        spans = [self.span(before, 'a=1', 'a=10')]
        with self.assertRaisesRegex(ConflictError, 'REVISION_SOURCE_POSTIMAGE_CHANGED'):
            project_range(before, 'a=10\nb=200\n', spans, 1, 2)

    def test_overlapping_spans_cannot_supply_coordinate_evidence(self):
        before = 'a=1\nb=2\nc=3\n'
        spans = [self.span(before, 'a=1\nb=2\n', 'a=10\n'),
                 self.span(before, 'b=2\n', 'b=20\n')]
        with self.assertRaisesRegex(ConflictError, 'REVISION_SOURCE_EDIT_SPANS_CHANGED'):
            project_range(before, 'a=10\nb=20\nc=3\n', spans, 1, 3)

    def test_non_line_aligned_destination_does_not_widen_to_neighbor(self):
        before = 'a=1\nb=2\nc=3\n'
        old = 'a=1\n'
        new = 'a=1; '
        with self.assertRaises(RevisionSourceGap):
            project_range(before, before.replace(old, new), [self.span(before, old, new)], 2, 2)

    def test_invalid_original_range_is_not_silently_clamped(self):
        before = 'a=1\nb=2\n'
        for start, end in ((0, 1), (2, 1), (1, 3)):
            with self.subTest(start=start, end=end):
                with self.assertRaises(RevisionSourceGap):
                    project_range(before, before, [], start, end)


class RevisionArchiveProofTests(unittest.TestCase):
    """One controlled stopped parent; all assertions below are read-only."""
    @classmethod
    def setUpClass(cls):
        from test_worker_preflight_continuation_r16_9_9 import SavedRevisionPreflightContinuationTests
        fixture_type = SavedRevisionPreflightContinuationTests
        method = next(name for name in dir(fixture_type) if name.startswith('test_'))
        fixture = fixture_type(methodName=method)
        cls.addClassCleanup(fixture.doCleanups)
        fixture.setUp()
        cls.fixture = fixture
        cls.parent = fixture.stopped_parent()
        cls.fleet = fixture.service.fleet
        cls.model_calls = len(fixture.http_model_calls)

    def setUp(self):
        self.run = deepcopy(self.parent)

    def tearDown(self):
        self.assertEqual(len(self.fixture.http_model_calls), self.model_calls)
        self.assertEqual((self.fixture.root / 'run_studio.py').read_bytes(),
            self.fixture.before.encode(), 'Proof validation cannot write source')

    def prepare(self):
        return prepare_revision_sources(self.fleet, self.run)

    def test_valid_archive_maps_original_obligation_and_does_not_mutate_parent(self):
        original = deepcopy(self.run)
        context = self.prepare()
        self.assertEqual(self.run, original)
        requirements = context['task_requirements']['t1']
        self.assertEqual(len(requirements), 1)
        self.assertEqual(requirements[0]['path'], 'run_studio.py')
        self.assertEqual(requirements[0]['start_line'], 1)
        self.assertEqual(requirements[0]['sha256'], context['candidate_pins']['run_studio.py'])
        self.assertNotEqual(requirements[0]['sha256'], original['source_pins'][0]['sha256'])
        self.assertEqual(context['original_requirements_digest'], digest(original['task_source_requirements']))
        receipt = context['task_receipts']['t1'][0]
        self.assertEqual(receipt['original'], original['task_source_requirements']['t1'][0])
        self.assertEqual(receipt['mapped'], requirements[0])
        self.assertTrue(receipt['transitions'])

    def test_missing_original_requirement_key_cannot_use_fallback_then_drop_obligation(self):
        del self.run['task_source_requirements']['t1']
        with self.assertRaises(ConflictError):
            self.prepare()

    def test_duplicate_task_id_cannot_disappear_inside_spec_dictionary(self):
        self.run['result']['worker_tasks'].append(deepcopy(self.run['result']['worker_tasks'][0]))
        with self.assertRaises(ConflictError):
            self.prepare()

    def test_duplicate_owner_pin_cannot_disappear_inside_pin_dictionary(self):
        self.run['source_pins'].append(deepcopy(self.run['source_pins'][0]))
        with self.assertRaises(ConflictError):
            self.prepare()

    def test_changed_baseline_is_not_promoted_to_revision_preimage(self):
        self.run['source_baseline']['run_studio.py'] += '# unrelated\n'
        with self.assertRaisesRegex(ConflictError, 'BASELINE_CHANGED'):
            self.prepare()

    def test_changed_candidate_digest_cannot_rebind_archived_review(self):
        self.run['repair_feedback']['candidate_digest'] = '0' * 64
        with self.assertRaisesRegex(ConflictError, 'REVIEW_CANDIDATE_CHANGED'):
            self.prepare()

    def test_changed_task_dependency_is_not_accepted_as_same_program_task(self):
        self.run['result']['worker_tasks'][0]['depends_on'] = ['unapproved-task']
        with self.assertRaises(ConflictError):
            self.prepare()

    def test_changed_task_source_scope_cannot_add_an_external_file(self):
        self.run['result']['worker_tasks'][0]['order']['source_refs'].append('outside.py')
        with self.assertRaises(ConflictError):
            self.prepare()

    def test_replacing_original_requirement_sha_with_candidate_sha_is_not_translation(self):
        from hashlib import sha256
        candidate = self.run['candidate_history'][0]['candidate_changes'][0]['content']
        self.run['task_source_requirements']['t1'][0]['sha256'] = sha256(candidate.encode()).hexdigest()
        with self.assertRaisesRegex(ConflictError, 'ORIGINAL_REQUIREMENTS_CHANGED'):
            self.prepare()

    def test_changed_raw_frame_cannot_supply_coordinate_proof(self):
        frame = self.run['candidate_history'][0]['tasks']['t1']['worker_output']['frames'][0]
        frame['generated']['model_output']['changes'][0]['new_text'] += '# tampered\n'
        with self.assertRaises(WorkerOutputError):
            self.prepare()

    def test_duplicate_anchor_is_rejected_even_when_projection_digests_are_recomputed(self):
        task = self.run['candidate_history'][0]['tasks']['t1']
        generated = task['worker_output']['frames'][0]['generated']
        raw = {'changes': [{'source_index': 0, 'old_text': 'import ', 'new_text': 'import  '}]}
        self.assertGreater(self.run['source_baseline']['run_studio.py'].count('import '), 1)
        rows = [{'path': 'run_studio.py', 'sha256': self.run['source_pins'][0]['sha256'],
                 'content': self.run['source_baseline']['run_studio.py']}]
        output, projection = resolve_output(raw, rows, generated['order_digest'])
        generated.update(model_output={**raw, 'more': False}, output=output,
            output_digest=digest(output), source_binding_projection=projection)
        with self.assertRaises(AnchorError) as caught:
            self.prepare()
        self.assertEqual(caught.exception.detail['status'], 'AMBIGUOUS')
        self.assertEqual(caught.exception.detail['attempts'][0]['matches_capped_at_two'], 2)

    def test_changed_owner_bundle_cannot_be_replaced_by_a_self_consistent_local_hash(self):
        self.run['candidate_history'][0]['change_bundle']['artifact_digest'] = '0' * 64
        with self.assertRaisesRegex(ConflictError, 'OWNER_BUNDLE_CHANGED'):
            self.prepare()

    def test_resealed_mapping_is_rejected_by_actual_currentness_with_same_program(self):
        from lion_studio.development_worker_continuation import prepare
        child = prepare(self.fleet, self.fixture.body(self.parent,
            'range-proof-resealed-currentness'))['run']
        self.fleet.o._current(child)
        original_program = deepcopy(child['program'])
        changed = deepcopy(child)
        context = changed['revision_source_context']
        context['task_requirements']['t1'][0]['start_line'] = 2
        context['digest'] = digest({key: value for key, value in context.items() if key != 'digest'})
        self.assertEqual(changed['program'], original_program)
        with self.assertRaisesRegex(ConflictError, 'REVISION_SOURCE_CONTEXT_CHANGED'):
            self.fleet.o._current(changed)

    def test_resealed_unproved_sha_is_rejected_by_actual_currentness_with_same_program(self):
        from lion_studio.development_worker_continuation import prepare
        child = prepare(self.fleet, self.fixture.body(self.parent,
            'range-proof-resealed-source-pin'))['run']
        self.fleet.o._current(child)
        original_program = deepcopy(child['program'])
        changed = deepcopy(child)
        context = changed['revision_source_context']
        context['task_requirements']['t1'][0]['sha256'] = '0' * 64
        context['digest'] = digest({key: value for key, value in context.items() if key != 'digest'})
        self.assertEqual(changed['program'], original_program)
        with self.assertRaisesRegex(ConflictError, 'REVISION_SOURCE_CONTEXT_CHANGED'):
            self.fleet.o._current(changed)

    def lineage(self, count=1):
        """Controlled immutable-owner records; no service write or invocation."""
        from lion_studio.development_worker_continuation import _parent_binding
        context = self.prepare()
        records = {}
        for index in range(count):
            name = 'proof-ancestor-' + str(index)
            payload = deepcopy(self.parent)
            payload.update(id=name, revision_source_policy=POLICY,
                revision_source_contract=contract(), revision_source_context=deepcopy(context))
            records[name] = {'id': name, 'revision': 1,
                'digest': digest({'controlled_owner_record': name}), 'payload': payload}
        for index in range(count - 1):
            records['proof-ancestor-' + str(index)]['payload']['worker_parent'] = _parent_binding(
                records['proof-ancestor-' + str(index + 1)])
        reads = []

        def load(identifier):
            reads.append(identifier)
            return deepcopy(records[identifier])

        view = {'id': 'proof-descendant', 'revision_source_policy': POLICY,
            'revision_source_contract': contract(), 'revision_source_context': context,
            'worker_parent': _parent_binding(records['proof-ancestor-0'])}
        facade = SimpleNamespace(o=SimpleNamespace(_load=load))
        return view, records, facade, reads

    def test_missing_or_changed_ancestor_binding_is_not_repaired_by_guessing(self):
        for mutation in ('missing', 'revision', 'digest'):
            with self.subTest(mutation=mutation):
                view, records, facade, reads = self.lineage()
                if mutation == 'missing':
                    records.clear()
                elif mutation == 'revision':
                    records['proof-ancestor-0']['revision'] += 1
                else:
                    records['proof-ancestor-0']['digest'] = '0' * 64
                with self.assertRaisesRegex(ConflictError, 'REVISION_SOURCE_PARENT_CHANGED'):
                    bind_revision_context(facade, view, {})
                self.assertEqual(reads, ['proof-ancestor-0'])

    def test_different_intermediate_context_cannot_bridge_original_archive(self):
        view, records, facade, reads = self.lineage(2)
        records['proof-ancestor-0']['payload']['revision_source_context']['task_requirements']['t1'][0]['start_line'] = 2
        with self.assertRaisesRegex(ConflictError, 'REVISION_SOURCE_PARENT_CONTEXT_CHANGED'):
            bind_revision_context(facade, view, {})
        self.assertEqual(reads, ['proof-ancestor-0'])

    def test_ancestor_cycle_stops_before_any_archive_or_inference_replay(self):
        from lion_studio.development_worker_continuation import _parent_binding
        view, records, facade, reads = self.lineage(2)
        records['proof-ancestor-1']['payload']['worker_parent'] = _parent_binding(records['proof-ancestor-0'])
        with self.assertRaisesRegex(ConflictError, 'REVISION_SOURCE_PARENT_LINEAGE_LIMIT'):
            bind_revision_context(facade, view, {})
        self.assertEqual(reads, ['proof-ancestor-0', 'proof-ancestor-1'])

    def test_ancestor_depth_limit_does_not_extend_the_declared_chain(self):
        view, records, facade, reads = self.lineage(17)
        with self.assertRaisesRegex(ConflictError, 'REVISION_SOURCE_PARENT_LINEAGE_LIMIT'):
            bind_revision_context(facade, view, {})
        self.assertEqual(reads, ['proof-ancestor-' + str(index) for index in range(16)])


class DistinctRevisionObligationTests(unittest.TestCase):
    setUp = continuity.PostimageRequirementTests.setUp
    invoke = continuity.PostimageRequirementTests.invoke
    wait_for = continuity.PostimageRequirementTests.wait_for
    ready = continuity.PostimageRequirementTests.ready
    start = continuity.PostimageRequirementTests.start
    until = continuity.PostimageRequirementTests.until
    task_plan = continuity.PostimageRequirementTests.task_plan
    stopped = continuity.PostimageRequirementTests.stopped

    def test_separate_absolute_and_symbol_obligations_both_survive_verified_revision(self):
        run = self.ready()
        needs = [
            {'kind': 'READ_RANGE', 'path': 'core.py', 'start_line': 1, 'end_line': 2,
             'reason': 'The original complete range remains an independent obligation.'},
            {'kind': 'READ_RANGE', 'path': 'core.py', 'symbol': 'value',
             'start_line': 1, 'end_line': 2,
             'reason': 'The qualified declaration is a distinct obligation; lines are its old hint.'}]
        plan = self.task_plan(run, requirements=needs)
        self.owner.plan_factory = lambda data: deepcopy(plan)

        def review(data, pin):
            reject = len(self.local_calls) == 1
            return {'schema': 'lion.source-worker-review/v1', 'request_id': data['request_id'],
                'review_digest': pin, 'verdict': 'REJECT' if reject else 'APPROVE',
                'summary': 'One bounded correction.' if reject else 'Controlled proposal reviewed.',
                'findings': ['Add the second bounded change in the same function.'] if reject else [],
                'unverified': []}

        self.owner.review_factory = review
        result = self.stopped(run)
        self.assertEqual(result['state'], 'CHANGES_APPLIED', result.get('reason'))
        self.assertEqual(len(self.local_calls), 2)
        self.assertEqual(result['result'], plan)
        context = result['revision_source_context']
        mapped = context['task_requirements']['t1']
        self.assertEqual(len(mapped), 2)
        absolute = next(need for need in mapped if 'symbol' not in need)
        symbolic = next(need for need in mapped if need.get('symbol') == 'value')
        self.assertEqual((absolute['start_line'], absolute['end_line']), (1, 3))
        self.assertNotIn('start_line', symbolic)
        self.assertNotIn('end_line', symbolic)
        self.assertEqual(symbolic['sha256'], absolute['sha256'])
        self.assertEqual(len(context['task_receipts']['t1']), 2)
        original_symbol = next(receipt['original'] for receipt in context['task_receipts']['t1']
            if receipt['original'].get('symbol') == 'value')
        self.assertEqual((original_symbol['start_line'], original_symbol['end_line']), (1, 2))
        self.assertEqual(result['task_source_requirements']['t1'],
            [receipt['original'] for receipt in context['task_receipts']['t1']])
        coverage = self.local_calls[1]['files'][0]['context_window']
        self.assertEqual((coverage['start_line'], coverage['end_line']), (1, 3))
        self.assertEqual((self.root / 'core.py').read_text().count('# test'), 2)


if __name__ == '__main__':
    unittest.main()
