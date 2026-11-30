"""Actual I61 context-routing failures; no model dispatch or mission replay."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from historical_ui_r50 import source_bytes
from unittest.mock import Mock
from lion_studio import problem_generation as gen,problem_worker as worker
from lion_studio import problem_source_navigation as nav,problem_context as context
from lion_studio import problem_kernel as kernel,problem_recovery as recovery
from lion_studio.problem_solving import ProblemSolving
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import canonical,digest
import test_problem_loop_r16_9_24 as loops

class SourceNavigationTests(unittest.TestCase):
    def actual(self):
        raw=(Path(__file__).parent/'fixtures/problem_source_navigation_i61.json').read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),'59ee6896e89f6ba743866834780e6fc3c9e302bd8b96c16b8bf13ab4319ae626')
        return json.loads(raw)

    def prefix(self,count=21,rebind=True):
        w=self.actual();s=deepcopy(w['state'])
        s['observations']=s['observations'][:count]
        s['pending']=None;s['active_call']=None;s['state']='REASONING'
        s['source_workflow']['work_assessments']={}
        if count<=21:
            s['artifacts']={};s['source_workflow'].pop('original_delta',None)
        s['source_workflow']['input_needs']={}
        reported=next((o for o in s['observations'] if o['operation']['capability']=='source.worker'
            and o['result'].get('status')=='NO_CHANGES_PROPOSED' and o['result'].get('needs')),None)
        if reported and rebind:
            cid=next(cid for cid in reported['ancestry']
                if any(a['id']==cid and a['purpose']=='SOURCE_WORKER' for a in w['attempts']))
            attempt=next(a for a in w['attempts'] if a['id']==cid)
            next(c for c in s['calls'] if c['id']==cid)['worker_binding']=deepcopy(attempt['worker_binding'])
            worker.retain_input_need(s,reported['operation'],reported['result'],cid)
        return s

    def supplied(self,s):
        return {'goal':s['goal'],'focus_ids':['root'],
            'budget_remaining':{'steps':24-s['step'],'model_calls':64-s['model_calls']},
            'source_workspace':{'artifact_id':'implementation'}}

    def fixture(self,s):
        h=loops.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        for name in ('src/lion_studio/web/scene-controls.js','src/lion_studio/web/renderer.js',
                'src/lion_studio/web/scene-controls.css'):
            # This incident is bound to the historical renderer, not today's UI.
            # Current GEOMETRY compatibility is checked independently by
            # test_problem_verification_scope_r16_9_50.GeometryRegressionTests.
            raw=((Path(__file__).parent/'fixtures/renderer_before_r56_670ff959.mjs').read_bytes()
                 if name=='src/lion_studio/web/renderer.js' else source_bytes(name))
            if name=='src/lion_studio/web/renderer.js':
                self.assertEqual(sha256(raw).hexdigest(),'670ff959f1bac412ec07d27107788999b2104b4292e7acc8ef5e956a37b78b48')
            self.assertEqual(sha256(raw).hexdigest(),s['source_pins'][name])
            p=h.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
        return h

    def test_actual_annotated_need_recognizes_only_its_literal_known_address(self):
        s=self.prefix();work=next(r for r in s['goal_agenda']['obligations'] if r['id'].endswith(':work:0'))
        need=worker.recipient_input_need(s,work['id'])
        self.assertEqual(need['requested_paths'],['src/lion_studio/web/scene-controls.js'])
        original=next(o['result']['needs'] for o in s['observations']
            if o['result'].get('status')=='NO_CHANGES_PROPOSED')
        self.assertEqual(need['needs'],original)
        self.assertIn('definition of the function drawOrientation',need['needs'][0])
        self.assertEqual(s['source_effect'],'NONE')

    def test_known_leading_addresses_require_exact_path_boundaries_and_explicit_separators(self):
        known={'pkg/a.py','pkg/a.py.bak','pkg/b.py'}
        self.assertEqual(worker.requested_input_paths(
            ['pkg/a.py – function name','pkg/b.py: extra input'],known),['pkg/a.py','pkg/b.py'])
        for prose in ('please read pkg/a.py','a.py – missing','pkg/a.pyx – missing',
                '../pkg/a.py – missing','pkg/a.py-with-text','PKG/A.PY – missing'):
            with self.subTest(prose=prose):
                self.assertEqual(worker.requested_input_paths([prose],known),[])

    def test_quarantined_path_is_excluded_lexically_even_if_it_were_reported_and_known(self):
        path='TESTS\\FIXTURES\\AUTOMATIC_CONTEXT_R16_7_5.HTML'
        self.assertEqual(worker.requested_input_paths([path,path+' – requested'],{path}),[])
        s=self.prefix()
        for o in s['observations']:
            if o['operation']['capability']=='source.read':
                o['result']['path']=path
        self.assertEqual(worker.source_context_windows(s),[])

    def test_need_remains_visible_after_search_and_other_work_without_marking_delivery(self):
        s=self.prefix();before=deepcopy(s);need=deepcopy(s['source_workflow']['input_needs'])
        service=object.__new__(ProblemSolving)
        _,value,_=service._cognitive_input(s,purpose='REASON',provider='SAAS',
            instruction='',data=self.supplied(s),representation_level=9)
        self.assertEqual(value['worker_input_need']['needs'],next(iter(need.values()))['needs'])
        self.assertNotIn('resolved',value['worker_input_need'])
        self.assertEqual(s,before)
        self.assertNotIn('declared_outcome_verified',s)

    def test_current_declaration_lines_identify_actual_code_without_claiming_read_coverage(self):
        s=self.prefix();before=deepcopy(s)
        view=nav.declaration_index(s,{'src/lion_studio/web/scene-controls.js','src/lion_studio/web/renderer.js'})
        self.assertLessEqual(len(canonical(view)),300);self.assertFalse(view['complete'])
        resolved=[(view['paths'][row[0]],row[1],row[2]) for row in view['rows']]
        self.assertIn(('src/lion_studio/web/scene-controls.js',27,'function drawOrientation'),resolved)
        self.assertIn(('src/lion_studio/web/renderer.js',118,'class CanvasScene'),resolved)
        for path,line,needle in resolved:
            text=source_bytes(path).decode('utf-8').splitlines()
            self.assertIn(needle,text[line-1])
        self.assertEqual(s,before)

    def test_tampered_or_stale_source_facts_cannot_supply_declaration_lines(self):
        path='src/lion_studio/web/scene-controls.js'
        for mode in ('fact','pin','legacy'):
            s=self.prefix()
            if mode=='fact':
                for o in s['observations']:
                    if o['operation']['capability']=='source.read' and o['result'].get('path')==path:
                        o['fact_digest']='0'*64
            elif mode=='pin':s['source_pins'][path]='0'*64
            else:s.pop('coordination_policy')
            with self.subTest(mode=mode):self.assertIsNone(nav.declaration_index(s,{path}))

    def test_compact_view_preserves_selected_source_and_all_operator_meaning(self):
        service=object.__new__(ProblemSolving)
        for count in (11,21,29):
            s=self.prefix(count)
            before=deepcopy(s)
            _,old,_=service._cognitive_input(s,purpose='REASON',provider='SAAS',
                instruction='',data=self.supplied(s),representation_level=8)
            _,new,_=service._cognitive_input(s,purpose='REASON',provider='SAAS',
                instruction='',data=self.supplied(s),representation_level=9)
            for key in ('goal','reference_frame','input_context','work_focus','latest_tool_result'):
                self.assertEqual(new.get(key),old.get(key),(count,key))
            self.assertEqual(s,before)

    def test_real_call_builder_fits_actual_failed_prefixes_without_handoff_or_dispatch(self):
        s=self.prefix();h=self.fixture(s);models=loops.Models([])
        service=ProblemSolving(h.owner,models=models,background=False)
        service._current=Mock();service._event=Mock()
        for count in (11,21,29):
            s=self.prefix(count);before=deepcopy(s)
            call=service._new_call(s,purpose='REASON',provider='SAAS',role='Koordynator problemu',
                instruction='',data=self.supplied(s),allow_input_handoff=False)
            with self.subTest(count=count):
                self.assertNotIn('admission_failure',call)
                self.assertEqual(call['provider'],'SAAS')
                # The common semantic carrier admits an earlier, richer
                # finite view while preserving the exact source/version.
                self.assertLessEqual(call['representation_level'],10 if count==29 else 9)
                self.assertLessEqual(call['transport_preflight']['characters'],7000)
                self.assertEqual(s['model_calls'],before['model_calls']+1)
                self.assertEqual(s['step'],before['step'])
                self.assertEqual(s['budget'],before['budget'])
                self.assertEqual(s['deadline_unix'],before['deadline_unix'])
                self.assertEqual(s['source_effect'],'NONE')
                self.assertEqual(s['observations'],before['observations'])
        self.assertEqual(models.calls,[])

    def test_new_view_keeps_exact_selected_read_and_does_not_admit_an_oversized_body(self):
        s=self.prefix(11);h=self.fixture(s);models=loops.Models([])
        service=ProblemSolving(h.owner,models=models,background=False)
        service._current=Mock();service._event=Mock()
        op={'capability':'source.read','arguments':{'path':'src/lion_studio/web/scene-controls.js','limit':9000}}
        page=service.tools.run(s,op)
        kernel.observe(s,op,page,observer='deterministic:source.read')
        count=s['model_calls'];budget=deepcopy(s['budget'])
        call=service._new_call(s,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction='',data=self.supplied(s),allow_input_handoff=False)
        self.assertEqual(call['admission_failure']['status'],'INPUT_BUDGET')
        self.assertEqual(call['admission_failure']['transport_preflight']['limit'],7000)
        self.assertEqual(s['model_calls'],count);self.assertEqual(s['budget'],budget)
        self.assertEqual(models.calls,[]);self.assertEqual(len(page['content']),9000)
        self.assertEqual(s['observations'][-2]['result']['content'],page['content'])
        self.assertEqual(s['source_effect'],'NONE')

    def test_coordinate_preview_retains_only_existing_choices_and_full_recovery_address(self):
        s=self.prefix(27);service=object.__new__(ProblemSolving);before=deepcopy(s)
        _,old,_=service._cognitive_input(s,purpose='REASON',provider='SAAS',
            instruction='',data=self.supplied(s),representation_level=8)
        _,new,_=service._cognitive_input(s,purpose='REASON',provider='SAAS',
            instruction='',data=self.supplied(s),representation_level=9)
        table=new['coordinate_table'];expanded=[]
        for values in table['rows']:
            choice={key:value for key,value in zip(table['columns'],values) if value is not None}
            choice['path']=table['paths'][choice.pop('path_index')];expanded.append(choice)
        self.assertLessEqual(len(expanded),4)
        self.assertEqual(len({row['path'] for row in expanded}),len(expanded))
        self.assertTrue(all(row in old['source_selections'] for row in expanded))
        self.assertFalse(table['complete']);self.assertEqual(table['total_choices'],len(old['source_selections']))
        self.assertEqual(gen.work_reference_binding(s)['refs'][table['read']],'/problem/recovery/pinned_ranges')
        retained=context.read(s,{'pointer':'/problem/recovery/pinned_ranges','limit':16})
        self.assertEqual(retained['root_ref'],'/problem/recovery/pinned_ranges')
        for index,row in enumerate(recovery.frame(s)['pinned_ranges']):
            page=context.read(s,{'pointer':'/problem/recovery/pinned_ranges/'+str(index)+'/selection','limit':16})
            self.assertEqual(page['value'],row['selection'])
        self.assertEqual(s,before)

    def test_existing_owner_references_accept_table_navigation_without_touching_code_literals(self):
        s=self.prefix(21);h=self.fixture(s);service=ProblemSolving(h.owner,models=loops.Models([]),background=False)
        service._current=Mock();service._event=Mock()
        call=service._new_call(s,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction='',data=self.supplied(s),representation_level=9)
        proposal={'focus':'root','reason':'Read exact ranges','operation':{'capability':'context.read',
            'arguments':{'pointer':'@ranges','limit':16},'role':'reader'}}
        lowered,receipt=gen.lower_references(s,call,proposal)
        self.assertEqual(lowered['operation']['arguments']['pointer'],'/problem/recovery/pinned_ranges')
        self.assertEqual(proposal['operation']['arguments']['pointer'],'@ranges')
        self.assertEqual(receipt['authority_effect'],'NONE')
        proposal['operation']={'capability':'source.worker','role':'worker','arguments':{
            'artifact_id':'@artifact','obligation_id':'@work','provider':'LOCAL',
            'task':'Literal @ranges in prose remains unchanged.',
            'sources':[{'path':'@ranges.py','start_line':1,'end_line':1}]}}
        lowered,_=gen.lower_references(s,call,proposal)
        self.assertEqual(lowered['operation']['arguments']['sources'],proposal['operation']['arguments']['sources'])
        self.assertEqual(lowered['operation']['arguments']['task'],proposal['operation']['arguments']['task'])

    def test_newly_acquired_annotated_request_reaches_real_worker_as_readonly_input(self):
        s=self.prefix(21);h=self.fixture(s)
        work=next(row for row in s['goal_agenda']['obligations'] if row['id'].endswith(':work:0'))
        op={'capability':'source.read','arguments':{'path':'src/lion_studio/web/scene-controls.js','start_line':27,'limit':1500}}
        service=ProblemSolving(h.owner,models=loops.Models([]),background=False)
        page=service.tools.run(s,op);observed=kernel.observe(s,op,page,observer='deterministic:source.read')
        original=next(o['operation'] for o in s['observations'] if o['operation']['capability']=='source.worker')
        original=deepcopy(original);original['arguments']['obligation_id']=work['id']
        before=deepcopy(s)
        bound,receipt=worker.bind_requested_input(s,original)
        self.assertIsNotNone(receipt)
        self.assertEqual(bound['arguments']['sources'],original['arguments']['sources'])
        self.assertEqual(s,before)
        self.assertEqual(receipt['source_observation_ids'],[observed['id']])
        binding=worker.capture(s,bound,h.owner.source)
        data=worker.task_data(s,bound,binding)
        self.assertIn(page['content'],data['refs'].values())
        self.assertEqual([row['path'] for row in binding['files']],['src/lion_studio/web/scene-controls.js'])
        self.assertTrue(binding['context_input_windows'][0]['read_only'])
        self.assertIsNotNone(worker.recipient_input_need(s,work['id']))

    def test_real_saas_call_accepts_a_fresh_complete_selected_body_page_without_repeating_its_index(self):
        s=self.prefix(29);h=self.fixture(s);models=loops.Models([])
        service=ProblemSolving(h.owner,models=models,background=False)
        service._current=Mock();service._event=Mock()
        op={'capability':'source.read','arguments':{'path':'src/lion_studio/web/scene-controls.js',
            'start_line':27,'limit':1500}}
        page=service.tools.run(s,op)
        kernel.observe(s,op,page,observer='deterministic:source.read')
        count=s['model_calls'];budget=deepcopy(s['budget'])
        call=service._new_call(s,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction='',data=self.supplied(s),allow_input_handoff=False)
        self.assertNotIn('admission_failure',call)
        data=prompt_data(call['prompt'])
        self.assertEqual(data['latest_tool_result']['result']['content'],page['content'])
        self.assertEqual(len(page['content']),1500)
        self.assertEqual(data['other_declarations_read'],'@source_navigation')
        self.assertNotIn('source_declarations',data)
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(s['model_calls'],count+1);self.assertEqual(s['budget'],budget)
        self.assertEqual(models.calls,[]);self.assertFalse(s['goal_verified'])
        self.assertEqual(s['source_effect'],'NONE')

    def test_an_annotated_request_does_not_make_old_or_changed_bytes_new_input(self):
        for mode in ('old','stale'):
            s=self.prefix(21);h=self.fixture(s)
            original=deepcopy(next(o['operation'] for o in s['observations']
                if o['operation']['capability']=='source.worker'))
            if mode=='old':
                at=next(i for i,o in enumerate(s['observations']) if o['result'].get('status')=='NO_CHANGES_PROPOSED')
                s['observations']=s['observations'][:at+1]
            else:
                for o in s['observations']:
                    if o['operation']['capability']=='source.read':
                        o['fact_digest']='0'*64
            bound,receipt=worker.bind_requested_input(s,original)
            with self.subTest(mode=mode):
                self.assertIsNone(receipt);self.assertEqual(bound,original)
                with self.assertRaisesRegex(ValueError,'INPUT_UNCHANGED'):worker.work_scope(s,bound)

    def test_raw_needs_are_not_cleared_by_a_navigation_preview_or_a_pure_preflight(self):
        s=self.prefix();h=self.fixture(s);models=loops.Models([])
        service=ProblemSolving(h.owner,models=models,background=False);service._current=Mock();service._event=Mock()
        original=deepcopy(s['source_workflow']['input_needs'])
        service._new_call(s,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction='',data=self.supplied(s),allow_input_handoff=False)
        self.assertEqual(s['source_workflow']['input_needs'],original)
        self.assertEqual(models.calls,[]);self.assertFalse(s['goal_verified'])
        self.assertEqual(s['source_effect'],'NONE')

if __name__=='__main__':unittest.main()
