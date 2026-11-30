from copy import deepcopy
from hashlib import sha256
import ast
import json
from pathlib import Path
import unittest

from lion_studio.source_anchor_encoding import AnchorError, resolve_anchor
from lion_studio.development_worker import intent_digest, verify_edits
from lion_studio.source_patch_contract import resolve_output
from lion_studio.store import digest, ConflictError


FIXTURE = Path(__file__).parent / 'fixtures/worker_anchor_r16_9_3.json'


def captured():
    return json.loads(FIXTURE.read_text(encoding='utf-8'))


def layer(text):
    return json.dumps(text, ensure_ascii=False)[1:-1]


class Source:
    def __init__(self, text): self.text = text
    def read(self, path):
        return {'text': self.text, 'sha256': sha256(self.text.encode()).hexdigest(), 'readonly': False}


def binding(text):
    run = {'id': 'anchor-check', 'description': 'Update selected code', 'source_writable': True,
        'source_pins': [{'path': 'module.py', 'sha256': sha256(text.encode()).hexdigest()}],
        'context_policy': 'PINNED_SOURCE_WINDOWS_V1', 'coordination_profile': 'SOURCE_COORDINATION_V1'}
    order = {'schema': 'lion.source-worker-order/v1', 'request_id': run['id'],
        'intent_digest': intent_digest(run), 'worker_ref': 'worker.source.local',
        'instruction': 'Update selected code', 'source_refs': ['module.py'], 'verification': ['Review syntax and behavior']}
    return run, order


def proposal(run, order, old, new):
    return {'schema': 'lion.source-worker-edits/v1', 'order_digest': digest(order), 'changes': [
        {'path': 'module.py', 'expected_sha256': run['source_pins'][0]['sha256'], 'old_text': old, 'new_text': new}]}


class AnchorEncodingTests(unittest.TestCase):
    def test_actual_captured_answer_resolves_exact_pin_without_model_or_source_write(self):
        f = captured(); change = json.loads(f['answer'])['changes'][0]
        self.assertEqual(sha256(f['source'].encode()).hexdigest(), f['provenance']['source_sha256'])
        self.assertNotIn(change['old_text'], f['source'])
        old, new, receipt = resolve_anchor(f['source'], change['old_text'], change['new_text'])
        self.assertEqual(old, f['source']); ast.parse(new)
        self.assertEqual(sha256(new.encode()).hexdigest(), '34060fbcfea1bae9ee21ee3132dc14fe23c7948fa899a70ed907fb4d78e65498')
        self.assertEqual(receipt['representation'], 'JSON_ESCAPES_ONE_LAYER')
        self.assertEqual(receipt['raw_anchor_matches_capped_at_two'], 0)
        self.assertEqual(receipt['resolved_anchor_matches'], 1)
        self.assertEqual(receipt['authority_effect'], 'NONE')

    def test_literal_match_preserves_backslashes_windows_paths_and_unicode(self):
        old = 'path = r"C:\\new\\test"; pattern = r"\\d+"; text = "zażółć \\n"\n'
        new = old + '# 😀\n'
        self.assertEqual(resolve_anchor(old, old, new)[:2], (old, new))
        self.assertEqual(resolve_anchor(old, old, new)[2]['representation'], 'LITERAL')

    def test_canonical_single_layer_preserves_escaped_source_sequences(self):
        old = 'text = "line\\nend"\npath = r"C:\\new\\test"\n'
        new = old + '# Cześć 😀\n'
        self.assertEqual(resolve_anchor(old, layer(old), layer(new))[:2], (old, new))

    def test_unicode_json_escapes_and_surrogate_pair_are_one_layer(self):
        old = 'message = "Cześć 😀"\n'; new = old + '# zażółć\n'
        encode = lambda x: json.dumps(x, ensure_ascii=True)[1:-1]
        self.assertEqual(resolve_anchor(old, encode(old), encode(new))[:2], (old, new))

    def test_no_recursive_decode(self):
        old = 'a = 1\n'; new = 'a = 2\n'
        with self.assertRaises(AnchorError): resolve_anchor(old, layer(layer(old)), layer(layer(new)))

    def test_raw_ambiguous_match_never_changes_interpretation(self):
        original = 'a = 1\na = 1\n'
        with self.assertRaises(AnchorError) as ctx: resolve_anchor(original, 'a = 1', 'a = 2')
        self.assertEqual(ctx.exception.detail['status'], 'AMBIGUOUS')
        self.assertEqual(len(ctx.exception.detail['attempts']), 1)

    def test_overlapping_matches_are_ambiguous(self):
        with self.assertRaises(AnchorError) as ctx: resolve_anchor('aaaaa', 'aaa', 'b')
        self.assertEqual(ctx.exception.detail['status'], 'AMBIGUOUS')

    def test_decoded_ambiguous_matches_are_rejected(self):
        with self.assertRaises(AnchorError) as ctx: resolve_anchor('a=1\na=1\n', r'a=1\n', r'a=2\n')
        self.assertEqual(ctx.exception.detail['status'], 'AMBIGUOUS')

    def test_missing_anchor_has_specific_diagnostic(self):
        with self.assertRaises(AnchorError) as ctx: resolve_anchor('a = 1\n', 'missing', 'new')
        self.assertEqual(ctx.exception.detail['status'], 'NOT_FOUND')
        self.assertEqual(ctx.exception.detail['source_write_count'], 0)

    def test_invalid_escape_or_surrogate_in_replacement_never_uses_lossy_decoding(self):
        for new in [r'a = "\q"\n', r'a = "\x41"\n', r'a = "\ud800"\n', 'a = 2' + '\\']:
            with self.subTest(new=new), self.assertRaises(AnchorError): resolve_anchor('a = 1\n', r'a = 1\n', new)

    def test_decoded_nul_and_noop_are_rejected(self):
        for new in [r'a = "\u0000"\n', r'a = 1\n']:
            with self.subTest(new=new), self.assertRaisesRegex(ValueError, 'EDIT_TEXT'):
                resolve_anchor('a = 1\n', r'a = 1\n', new)

    def test_crlf_adaptation_is_explicit_and_composes_with_one_decode(self):
        old = 'a = 1\r\n'; new = 'a = 2\r\n'
        for before, after in [('a = 1\n', 'a = 2\n'), (r'a = 1\n', r'a = 2\n')]:
            with self.subTest(before=before):
                with self.assertRaises(AnchorError): resolve_anchor(old, before, after)
                result = resolve_anchor(old, before, after, allow_crlf=True)
                self.assertEqual(result[:2], (old, new))
                self.assertTrue(result[2]['representation'].endswith('_TO_CRLF'))
        with self.assertRaises(AnchorError): resolve_anchor(old + '# mixed\n', r'a = 1\n', r'a = 2\n', allow_crlf=True)


class AnchorVerifierTests(unittest.TestCase):
    def test_captured_compact_result_passes_real_edit_verifier_and_retains_raw_output(self):
        f = captured(); source = Source(f['source']); run, order = binding(f['source'])
        raw = json.loads(f['answer']); original = deepcopy(raw)
        output, projection = resolve_output(raw, [{'path': 'module.py', 'sha256':run['source_pins'][0]['sha256']}], digest(order))
        receipts = []; changes = verify_edits(source, run, order, output, anchor_receipts=receipts)
        self.assertEqual(raw, original); self.assertEqual(projection['raw_output_digest'], digest(raw))
        self.assertEqual(source.text, f['source']); self.assertEqual(len(changes), 1)
        self.assertEqual(receipts[0]['resolved_old_sha256'], f['provenance']['source_sha256'])
        self.assertEqual(receipts[0]['path'], 'module.py'); self.assertEqual(receipts[0]['edit_index'], 0)

    def test_stale_source_rejected_before_anchor_resolution(self):
        source = Source('a = 1\n'); run, order = binding(source.text)
        output = proposal(run, order, r'a = 1\n', r'a = 2\n'); source.text += '# user edit\n'
        with self.assertRaises(ConflictError): verify_edits(source, run, order, output)

    def test_decoded_anchor_cannot_leave_supplied_context(self):
        text = 'def hidden():\n    return 1\n' + '# filler\n' * 800 + 'def selected():\n    return 2\n'
        run, order = binding(text); run['source_requirements'] = [{'kind':'READ_RANGE','path':'module.py','start_line':803,'end_line':804}]
        output = proposal(run, order, r'def hidden():\n', r'def changed():\n')
        with self.assertRaisesRegex(ValueError, 'OUTSIDE_CONTEXT_WINDOW'): verify_edits(Source(text), run, order, output)

    def test_decoded_overlap_syntax_and_behavior_still_checked(self):
        text = 'def value():\n    return 1\n'; run, order = binding(text)
        output = proposal(run, order, layer(text), layer(text.replace('1', '2')))
        output['changes'].append(deepcopy(output['changes'][0]))
        with self.assertRaisesRegex(ValueError, 'OVERLAPPING_EDITS'): verify_edits(Source(text), run, order, output)
        output['changes'] = output['changes'][:1]; output['changes'][0]['new_text'] = r'def broken(\n'
        with self.assertRaises(SyntaxError): verify_edits(Source(text), run, order, output)
        run['description'] = 'Dodaj komentarz: Cześć'; order['intent_digest'] = intent_digest(run)
        output = proposal(run, order, layer(text), layer('# Cześć\n' + text.replace('1', '2')))
        with self.assertRaisesRegex(ValueError, 'COMMENT_POSTCONDITION'): verify_edits(Source(text), run, order, output)

    def test_receipts_are_emitted_only_after_all_changes_validate(self):
        text = 'a = 1\n'; run, order = binding(text); receipts = []
        output = proposal(run, order, r'a = 1\n', r'invalid syntax (\n')
        with self.assertRaises(SyntaxError): verify_edits(Source(text), run, order, output, anchor_receipts=receipts)
        self.assertEqual(receipts, [])


if __name__ == '__main__': unittest.main()
