"""Source coverage and exact LOCAL envelope regressions; no models or product writes."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_sources import discover,projected_file,source_windows,symbols
from lion_studio.development_worker import intent_digest,worker_input_contract,worker_prompt,worker_prompt_preflight,verify_edits,WorkerInputError
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.store import digest


class MemorySource:
    def __init__(self,files):self.files=files
    def read(self,path):
        text=self.files[path]
        return {'text':text,'sha256':sha256(text.encode()).hexdigest(),'bytes':len(text.encode()),'readonly':False}


def bound(files,requirements=(),description='Change selected code'):
    run={'id':'worker-exact-render','description':description,'source_writable':True,
        'source_pins':[{'path':path,'sha256':sha256(text.encode()).hexdigest()} for path,text in files.items()],
        'context_policy':'PINNED_SOURCE_WINDOWS_V1','coordination_profile':'SOURCE_COORDINATION_V1',
        'source_requirements':list(requirements),'prompt_language':'LPCL/1.2','model_output_contract':'OWNER_BOUND_PATCH_V2'}
    order={'schema':'lion.source-worker-order/v1','request_id':run['id'],'intent_digest':intent_digest(run),
        'worker_ref':'worker.source.local','instruction':'Change the selected code using shown ranges only.',
        'source_refs':list(files),'verification':['Verify requested source delta.']}
    return run,order


class SourceRangeTests(unittest.TestCase):
    def test_qualified_symbol_is_the_correct_owner_and_includes_complete_body(self):
        path='diagnostics.py'
        text='class FlightRecorder:\n    def configure(self, enabled):\n        self.enabled = enabled\n        return enabled\n\nclass UnavailableRecorder:\n    def configure(self, enabled):\n        return False\n'
        found=symbols(path,text)
        self.assertEqual([r['qualified_name'] for r in found if r['name']=='configure'],['FlightRecorder.configure','UnavailableRecorder.configure'])
        part=projected_file(path,MemorySource({path:text}).read(path),'debug',20,
            [{'kind':'READ_RANGE','path':path,'symbol':'FlightRecorder.configure'}])
        self.assertIn('return enabled',part['content']);self.assertNotIn('return False',part['content'])
        self.assertEqual(part['context_windows'][0]['end_line'],4)
        self.assertFalse(part['fits_projection_budget']);self.assertEqual(part['unresolved_requirements'],[])

    def test_ambiguous_symbol_and_stale_hash_are_explicit_gaps(self):
        path='module.py';text='class A:\n    def f(self):\n        return 1\nclass B:\n    def f(self):\n        return 2\n'
        for requirement,reason in [({'symbol':'f'},'QUALIFIED_SYMBOL_REQUIRED'),({'symbol':'A.f','sha256':'0'*64},'SOURCE_CHANGED')]:
            part=source_windows(path,text,'code',30,[{'kind':'READ_RANGE','path':path,**requirement}],sha256(text.encode()).hexdigest())
            self.assertEqual(part['context_windows'],[]);self.assertIn(reason,part['unresolved_requirements'][0]['reason'])

    def test_actual_debug_declarations_are_complete_and_wrong_configure_excluded(self):
        root=Path(__file__).resolve().parents[1]
        requests={'src/lion_studio/server.py':['main','StudioHTTPServer.__init__'],
            'src/lion_studio/diagnostics.py':['FlightRecorder.configure']}
        for path,names in requests.items():
            text=(root/path).read_text(encoding='utf-8');row=MemorySource({path:text}).read(path)
            requirements=[{'kind':'READ_RANGE','path':path,'symbol':name} for name in names]
            part=projected_file(path,row,'debug',100,requirements)
            self.assertEqual(part['unresolved_requirements'],[])
            declarations={r['qualified_name']:r for r in symbols(path,text)}
            for name in names:
                declared=declarations[name]
                self.assertTrue(any(r['start_line']<=declared['line'] and r['end_line']>=declared['end_line'] for r in part['context_windows']))
            if 'diagnostics' in path:self.assertNotIn('UnavailableRecorder',part['content'])

    def test_compound_coverage_has_two_real_spans_not_a_contiguous_claim(self):
        text='a = 1\n'+'# absent\n'*40+'b = 2\n';path='module.py'
        part=source_windows(path,text,'code',10,[{'kind':'READ_RANGE','path':path,'start_line':1,'end_line':1},
            {'kind':'READ_RANGE','path':path,'start_line':42,'end_line':42}])
        self.assertEqual(len(part['context_windows']),2);self.assertNotIn('start_line',part['context_window'])
        self.assertIn('omitted source range',part['content'])
        for row in part['context_windows']:
            self.assertEqual(sha256(text[row['start_offset']:row['end_offset']].encode()).hexdigest(),row['sha256'])

    def test_decorated_qualified_symbol_and_overlay_drift_require_current_bytes(self):
        path='a.py';text='class A:\n    @property\n    def value(self):\n        return 1\n'
        part=source_windows(path,text,'code',5,[{'kind':'READ_RANGE','path':path,'symbol':'A.value'}])
        self.assertEqual(part['context_windows'][0]['start_line'],2)
        self.assertTrue(part['content'].startswith('    @property'))
        before_sha=sha256(text.encode()).hexdigest();changed='# shifted\n'+text
        stale=source_windows(path,changed,'code',100,[{'kind':'READ_RANGE','path':path,'sha256':before_sha,'start_line':2,'end_line':4}])
        self.assertFalse(stale['context_windows']);self.assertIn('SOURCE_CHANGED',stale['unresolved_requirements'][0]['reason'])
        current=source_windows(path,changed,'code',5,[{'kind':'READ_RANGE','path':path,'symbol':'A.value'}])
        self.assertEqual(current['context_windows'][0]['start_line'],3)
        self.assertEqual(current['context_windows'][0]['end_line'],5)

    def test_partial_physical_line_never_claims_full_line_coverage(self):
        part=source_windows('a.py','value = '+repr('x'*6000),'code',30)
        self.assertFalse(part['context_windows'])
        text='unicode = "a\u2028b"\ndef target():\n    return 1\n'
        exact=source_windows('a.py',text,'code',5,[{'kind':'READ_RANGE','path':'a.py','symbol':'target'}])
        self.assertEqual(exact['context_windows'][0]['start_line'],2)
        self.assertTrue(exact['content'].startswith('def target():'))

    def test_invalid_boolean_bounds_never_become_coverage(self):
        part=source_windows('a.py','a=1\n','code',200,[{'kind':'READ_RANGE','path':'a.py','start_line':True,'end_line':1}])
        self.assertFalse(part['context_windows']);self.assertEqual(part['unresolved_requirements'][0]['reason'],'INVALID_SOURCE_RANGE')

    def test_six_retained_seeds_do_not_consume_new_recommendation_slots(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)/'source';root.mkdir()
            seeds=['seed'+str(i)+'.py' for i in range(6)]
            for path in seeds:(root/path).write_text('value = 1\n')
            (root/'debug_owner.py').write_text('def configure_debug():\n    return True\n')
            (root/'docs').mkdir();(root/'docs/debug.md').write_text('# Debug\ndebug owner configuration\n')
            (root/'auth.json').write_text('{"token":"must stay excluded"}')
            source=SourceWorkspace(Path(folder)/'workspace',root)
            result=discover(source,'Configure debug owner',seeds)
            self.assertTrue(set(seeds)<=set(result['recommended']))
            self.assertIn('debug_owner.py',result['recommended_new']);self.assertIn('debug_owner.py',result['recommended'])
            self.assertIn('docs/debug.md',[r['path'] for r in result['candidates']])
            self.assertNotIn('auth.json',[r['path'] for r in result['candidates']])


class ExactEnvelopeTests(unittest.TestCase):
    def test_optional_excerpt_shrinks_using_the_actual_full_lpcl_render(self):
        text='# long harmless context '+('x'*40)+'\n'
        files={'a.py':text*100,'b.py':text*100};run,order=bound(files)
        order['instruction']='Update only the visible source. '+('budget context '*72)
        result=worker_prompt_preflight(MemorySource(files),run,order)
        self.assertEqual(result['status'],'READY',result)
        self.assertLessEqual(len(result['prompt']),8000)
        self.assertEqual(result['metrics']['characters'],len(result['prompt']))
        self.assertEqual(result['metrics']['bytes'],len(result['prompt'].encode()))
        self.assertEqual(result['prompt'],worker_prompt(MemorySource(files),run,order))
        self.assertLess(result['metrics']['source_characters'],3600)

    def test_complete_required_large_body_defers_without_truncating_or_dispatching(self):
        text='def huge():\n'+''.join('    value_'+str(i)+' = '+repr('long input '*6)+'\n' for i in range(100))
        files={'module.py':text};run,order=bound(files,[{'kind':'READ_RANGE','path':'module.py','symbol':'huge'}])
        result=worker_prompt_preflight(MemorySource(files),run,order)
        self.assertEqual(result['status'],'DEFER');self.assertEqual(result['reason'],'FLEET_WORKER_INPUT_BUDGET')
        self.assertNotIn('prompt',result);self.assertEqual(result['source_coverage'][0]['ranges'][0]['end_line'],101)
        self.assertEqual(result['metrics']['source_characters'],len(text));self.assertEqual(result['external_send_count'],0)
        from lion_studio.development_coordination import normalize_needs
        self.assertTrue(normalize_needs(result['needs'],run))
        with self.assertRaises(WorkerInputError) as caught:worker_prompt(MemorySource(files),run,order)
        self.assertEqual(caught.exception.detail['next_step'],result['next_step'])

    def test_requested_missing_symbol_is_a_read_gap_instead_of_a_budget_failure(self):
        files={'a.py':'a = 1\n'};run,order=bound(files,[{'kind':'READ_RANGE','path':'a.py','symbol':'not_here'}])
        result=worker_prompt_preflight(MemorySource(files),run,order)
        self.assertEqual(result['status'],'DEFER');self.assertEqual(result['reason'],'FLEET_REQUIRED_SOURCE_RANGE_UNAVAILABLE')
        self.assertEqual(result['needs'][0]['kind'],'READ_RANGE')

    def test_exact_span_that_fits_is_preserved_when_other_optional_text_shrinks(self):
        text='def target():\n    return 1\n'+'# noise '+('x'*50)+'\n'
        files={'a.py':text+'# noise\n'*1000,'b.py':'# noise and more\n'*1000}
        run,order=bound(files,[{'kind':'READ_RANGE','path':'a.py','symbol':'target'}])
        result=worker_prompt_preflight(MemorySource(files),run,order);self.assertEqual(result['status'],'READY')
        data=prompt_data(result['prompt']);self.assertEqual(data['files'][0]['content'],'def target():\n    return 1\n')
        self.assertEqual(result['source_coverage'][0]['ranges'][0]['end_line'],2)

    def test_anchor_cannot_cross_omitted_ranges_even_when_it_matches_original(self):
        text='a = 1\n'+'# hidden\n'*20+'b = 2\n';files={'a.py':text}
        run,order=bound(files,[{'kind':'READ_RANGE','path':'a.py','start_line':1,'end_line':1},
            {'kind':'READ_RANGE','path':'a.py','start_line':22,'end_line':22}])
        output={'schema':'lion.source-worker-edits/v1','order_digest':digest(order),'changes':[{'path':'a.py',
            'expected_sha256':sha256(text.encode()).hexdigest(),'old_text':text,'new_text':'a = 2\nb = 3\n'}]}
        with self.assertRaisesRegex(ValueError,'OUTSIDE_CONTEXT_WINDOW'):verify_edits(MemorySource(files),run,order,output)
        output['changes'][0].update(old_text='b = 2\n',new_text='b = 3\n')
        self.assertTrue(verify_edits(MemorySource(files),run,order,output)[0]['content'].endswith('b = 3\n'))

    def test_text_edits_are_qualified_without_a_fake_syntax_or_behavior_pass(self):
        files={'docs/example.md':'# Example\nold\n'};run,order=bound(files)
        output={'schema':'lion.source-worker-edits/v1','order_digest':digest(order),'changes':[{'path':'docs/example.md',
            'expected_sha256':sha256(files['docs/example.md'].encode()).hexdigest(),'old_text':'old','new_text':'new'}]}
        result=verify_edits(MemorySource(files),run,order,output)[0]
        self.assertEqual(result['validation'],{'syntax':'NOT_EVALUATED','qualification':'TEXT_FORMAT_ONLY'})
        self.assertEqual(result['content'],'# Example\nnew\n')

    def test_declared_character_limit_does_not_claim_to_be_provider_tokens(self):
        contract=worker_input_contract();self.assertEqual(contract['initial_prompt_characters'],8000)
        self.assertEqual(contract['transport_characters'],12000)
        self.assertEqual(contract['capacity_policy'],'EXACT_LLAMA_CHAT_TOKENIZER_V1')
        self.assertIn('RUNTIME',contract['provider_token_admission'])


if __name__=='__main__':unittest.main()
