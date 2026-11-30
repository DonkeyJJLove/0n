"""Structural addresses and source relations, independent of product labels."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
import json,shutil,unittest
from lion_studio.source_structure import build,_build
from lion_studio.problem_ranges import select
from lion_studio import problem_generation as generation,problem_kernel as kernel,problem_context as context
from lion_studio.workspace_contracts import contract,source_mounts,static_web_directory

class StructureTests(unittest.TestCase):
    def read(self,text,node):
        args={k:v for k,v in node['read'].items()if k!='path'}
        return select(text,args,require_end=True)['content']
    def test_python_ast_identity_uses_spans_and_parent_fields_not_a_display_name(self):
        text='class Opaque:\n    def calculate(self,x):\n        if x:\n            return x + 2\n        return 0\n'
        value=build(text,'model.py');nodes={r['id']:r for r in value['nodes']}
        function=next(r for r in nodes.values()if r['kind']=='FunctionDef')
        self.assertEqual(nodes[function['parent']]['kind'],'ClassDef')
        returned=next(r for r in nodes.values()if r['kind']=='Return')
        self.assertEqual(nodes[returned['parent']]['kind'],'If');self.assertEqual(returned['field'],'body/0')
        self.assertIn('return x + 2',self.read(text,returned));self.assertTrue(function['address'].startswith('node:'))
        self.assertEqual(value['source_sha256'],sha256(text.encode()).hexdigest())
    def test_unicode_bom_and_crlf_have_real_character_offsets(self):
        for text in ['# żółć 🧭\r\ndef f():\r\n    return "zażółć"\r\n','\ufeffdef f():\n    return "🧭"\n']:
            value=build(text,'unicode.py');node=next(r for r in value['nodes']if r['kind']=='Return')
            self.assertEqual(self.read(text,node),text[node['start_offset']:node['end_offset']])
    def test_tree_survives_complete_renaming_of_component_labels(self):
        def shape(label):
            text='<section aria-label="'+label+'"><header><button data-command="run">'+label+'</button></header></section>'
            g=build(text,'view.html');return [(r['kind'],r['parent'],r.get('tag'))for r in g['nodes']]
        self.assertEqual(shape('Nawigator'),shape('Niezwiązany obiekt'))
    def test_html_tree_and_script_stylesheet_refs_share_the_serving_mount_contract(self):
        text='<main><section id="one"><button type="button">Run</button></section></main><script src="/engine.js"></script><link rel="stylesheet" href="/theme.css">'
        g=build(text,'src/lion_studio/web/index.html',source_mounts(contract()))
        button=next(r for r in g['nodes']if r.get('tag')=='button');parent=next(r for r in g['nodes']if r['id']==button['parent'])
        self.assertEqual(parent['attributes']['id'],'one')
        self.assertEqual([r['path']for r in g['source_refs']],['src/lion_studio/web/engine.js','src/lion_studio/web/theme.css'])
        self.assertEqual(static_web_directory(Path('/package')),Path('/package/web'))
    def test_absolute_url_is_unresolved_without_declared_owner_mount(self):
        g=build('<script src="/engine.js"></script>','unrelated/index.html')
        self.assertNotIn('path',g['source_refs'][0])
    def test_mount_traversal_external_refs_and_forbidden_fixture_do_not_become_read_paths(self):
        text='<script src="/../../outside.js"></script><script src="https://example.invalid/a.js"></script><script src="../../tests/fixtures/automatic_context_r16_7_5.html"></script>'
        g=build(text,'web/index.html',source_mounts(contract()))
        self.assertTrue(all('path'not in r for r in g['source_refs']))
    @unittest.skipUnless(shutil.which('node'),'JavaScript AST parser requires Node')
    def test_real_js_ast_has_scopes_literal_calls_imports_and_static_template_children(self):
        text='import {mount} from "./producer.js"; function make(){const q=document.createElement("section");q.innerHTML=`<div><button>Run</button></div>`;return q;}'
        g=build(text,'src/ui/panel.js');self.assertIn('ESTREE',g['analyzer'])
        self.assertEqual(g['source_refs'][0]['path'],'src/ui/producer.js')
        call=next(r for r in g['nodes']if r.get('target')=='document.createElement')
        self.assertEqual(call['literal'],'section');self.assertIn('createElement',self.read(text,call))
        button=next(r for r in g['nodes']if r.get('tag')=='button');self.assertIsNotNone(button['parent'])
    @unittest.skipUnless(shutil.which('node'),'JavaScript AST parser requires Node')
    def test_js_utf16_offsets_are_translated_to_python_character_coordinates(self):
        text='const mark="🧭";function f(){return document.createElement("aside");}'
        g=build(text,'unicode.js');node=next(r for r in g['nodes']if r.get('target')=='document.createElement')
        self.assertEqual(self.read(text,node),'document.createElement("aside")')
        self.assertEqual(node['start_offset'],text.index('document.createElement'))
    @unittest.skipUnless(shutil.which('node'),'JavaScript AST parser requires Node')
    def test_dynamic_template_is_not_claimed_to_be_a_runtime_dom(self):
        text='const x=`<section>${condition ? "<button>A</button>" : "<a>B</a>"}</section>`;'
        g=build(text,'dynamic.js');self.assertFalse(g['complete'])
        self.assertFalse(any(r.get('tag')in{'button','a'}for r in g['nodes']))
        self.assertIn('NOT_LIVE_DOM',g['qualification'])
    def test_css_nested_rules_have_containment_but_not_computed_cascade_claims(self):
        text='@media (max-width:800px){.opaque > button:hover{color:red}.other{color:blue}}'
        g=build(text,'theme.css');child=next(r for r in g['nodes']if r.get('selector')=='.opaque > button:hover')
        self.assertIsNotNone(child['parent']);self.assertEqual(self.read(text,child),'.opaque > button:hover{color:red}')
        self.assertIn('NOT_COMPUTED_CASCADE',g['analyzer'])
    def test_bounds_and_invalid_source_report_incomplete_without_inventing_structure(self):
        g=build('<main>'+('<button>x</button>'*400)+'</main>','big.html')
        self.assertFalse(g['complete']);self.assertLessEqual(len(g['nodes']),256)
        g=build('def : invalid','bad.py');self.assertFalse(g['complete']);self.assertTrue(g['diagnostics'])
    def test_cache_cannot_be_poisoned_by_a_consumer_or_reused_across_versions(self):
        a=build('<main>A</main>','a.html');a['nodes'].clear()
        b=build('<main>A</main>','a.html');c=build('<main>B</main>','a.html')
        self.assertTrue(b['nodes']);self.assertNotEqual(b['nodes'][0]['address'],c['nodes'][0]['address'])
    def test_missing_js_parser_has_explicit_lexical_fallback(self):
        _build.cache_clear()
        with patch('lion_studio.source_structure.shutil.which',return_value=None):g=build('const x="<main>Fallback</main>";','no-node.js')
        self.assertFalse(g['complete']);self.assertIn('NOT_AST',g['analyzer']);self.assertTrue(g['diagnostics']);_build.cache_clear()
    @unittest.skipUnless(shutil.which('node'),'JavaScript AST parser requires Node')
    def test_javascript_program_is_parsed_as_data_and_never_executed(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory()as folder:
            marker=Path(folder)/'unexpected.txt'
            text='require("node:fs").writeFileSync('+json.dumps(str(marker))+',"executed");while(true){}'
            graph=build(text,'untrusted.js')
            self.assertIn('ESTREE',graph['analyzer']);self.assertFalse(marker.exists())
    def test_source_owner_retains_graph_and_only_current_refs_enter_local_read_choices(self):
        import test_problem_loop_r16_9_24 as fixtures
        from lion_studio.problem_solving import ProblemSolving
        h=fixtures.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        (h.root/'index.html').write_text('<script src="./engine.js"></script>')
        (h.root/'engine.js').write_text('export const x=2;')
        service=ProblemSolving(h.owner,models=fixtures.Models([]),background=False)
        s=service.prepare({'id':'structural-reader','description':'Inspect the artifact structure','coordination_policy':generation.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1'})['run']
        s['state']='REASONING';op={'capability':'source.read','arguments':{'path':'index.html','limit':1000}}
        result=service.tools.run(s,op);row=kernel.observe(s,op,result,observer='deterministic:source.read')
        self.assertIn('engine.js',context.navigation_choices(s)['source'])
        pointer=context.child('/observations',row['id'])+'/result/source_navigation/structure'
        self.assertEqual(context.read(s,{'pointer':pointer+'/source_refs/0/path'})['value'],'engine.js')
        s['source_pins']['index.html']='f'*64
        self.assertNotIn('engine.js',context.navigation_choices(s)['source'])
        self.assertEqual(s['source_effect'],'NONE')

if __name__=='__main__':unittest.main()
