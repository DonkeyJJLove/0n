"""Discriminating R51 checks. Protocol tests do not claim model/browser success."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from lion_studio import problem_context as context, problem_kernel as kernel
from lion_studio import problem_generation as gen, problem_work_review as review
from lion_studio import problem_ui_verification as ui, problem_workspace as workspace
from lion_studio import problem_verification_view as verification
from lion_studio.store import digest
import test_problem_work_review_r16_9_50 as fixtures


class CurrentPostimageTests(unittest.TestCase):
    def state(self, before, after):
        path='panel.js';work={'id':'panel','artifact_id':'code','paths':[path]}
        state={'artifacts':{'code':{'kind':'SOURCE_CHANGES','value':{'changes':[{'path':path,'content':after}]}}},
            'source_workflow':{'original_delta':[{'path':path,'candidate_sha256':sha256(after.encode()).hexdigest(),
                'edits':workspace.deltas(before,after)}]}}
        return state,work

    def test_deleted_header_does_not_survive_as_current_context(self):
        old="const header=[label('0!n'),el('h1',{},'Panel A'),button('Close')];"
        new=old.replace("el('h1',{},'Panel A'),",'')
        state,work=self.state(old,new);before=deepcopy(state)
        windows=review.candidate_windows(state,work)
        self.assertEqual(windows[0]['content'],new)
        self.assertNotIn('Panel A',windows[0]['content']);self.assertEqual(state,before)
        self.assertTrue(windows[0]['complete_changed_region'])

    def test_undeleted_wrong_candidate_remains_visible(self):
        old="el('h1',{},'Panel A');const x=1;"
        state,work=self.state(old,old.replace('x=1','x=2'))
        self.assertIn('Panel A',review.candidate_windows(state,work)[0]['content'])

    def test_minified_late_edits_rebase_and_do_not_read_old_line(self):
        old='x'*12000+'abc'+'y'*5000+'def'+'z'*2000
        new=old.replace('abc','ONE_LONGER').replace('def','TWO')
        state,work=self.state(old,new);windows=review.candidate_windows(state,work,budget=800)
        # Supply two valid original-coordinate edits: SequenceMatcher is
        # allowed to coalesce repeated minified text into one larger delta.
        state['source_workflow']['original_delta'][0]['edits']=[
            {'start_offset':12000,'end_offset':12003,'new_text':'ONE_LONGER'},
            {'start_offset':17003,'end_offset':17006,'new_text':'TWO'}]
        windows=review.candidate_windows(state,work,budget=800)
        self.assertEqual(len(windows),2)
        self.assertLessEqual(sum(len(w.get('content','')) for w in windows),800)
        for w in windows:self.assertEqual(w['content'],new[w['start_offset']:w['end_offset']])
        self.assertTrue(any('TWO' in w['content'] for w in windows))
        state['artifacts']['code']['value']['changes'][0]['content']+='CHANGED'
        self.assertEqual(review.candidate_windows(state,work),[])


class RetainedDeliveryTests(unittest.TestCase):
    fixture=fixtures.WorkReviewTests.fixture
    opinion=fixtures.WorkReviewTests.opinion
    def test_exact_rejected_literal_does_not_erase_same_candidate_approval(self):
        state,work,attempt,_=self.fixture()
        review.retain(state,review.binding(state,work,attempt),self.opinion(),call_id='review',provider='CONTROLLED')
        failed=deepcopy(attempt);failed['id']='rejected-literal';failed['result']={
            'status':'FAILED','reason':'PROBLEM_LITERAL_MATCH_NOT_UNIQUE_OR_ABSENT',
            'binding_diagnostic':{'qualification':'EXACT_CAPTURED_LOCATIONS_ONLY;NO_PATCH_ADOPTED;SELECT_MORE_LITERAL_CONTEXT_OR_A_NARROWER_WINDOW'}}
        state['observations'].append(failed)
        self.assertEqual(gen.attempt(state,work)['id'],attempt['id'])
        self.assertFalse(__import__('lion_studio.problem_agenda',fromlist=['closure']).closure(state)['ready'])
        state['artifacts']['code']['value']['changes'][0]['content']+='different'
        self.assertEqual(gen.attempt(state,work)['id'],failed['id'])

    def test_other_failure_is_not_silently_ignored(self):
        state,work,attempt,_=self.fixture()
        review.retain(state,review.binding(state,work,attempt),self.opinion(),call_id='review',provider='CONTROLLED')
        failed=deepcopy(attempt);failed['id']='other-failure';failed['result']={'status':'FAILED','reason':'UNKNOWN_WRITE_OUTCOME'}
        state['observations'].append(failed)
        self.assertEqual(gen.attempt(state,work)['id'],failed['id'])


class ScopeAndBudgetTests(unittest.TestCase):
    def test_large_subject_retains_role_and_parent_without_runtime_promotion(self):
        state={'context':{'subject':{'core':{'identity':'section','function':'Selected context',
            'composition':{'parent_component_id':'panel'},'execution':'UNKNOWN',
            'sources':[{'path':'panel.js','role':'implementation'},{'path':'consumer.js','role':'consumer'}],
            'relations':['x'*5000]}}}}
        from lion_studio.problem_reconnaissance import subject_view
        row=subject_view(state['context']['subject']['core'])
        self.assertEqual(row['composition']['parent_component_id'],'panel')
        self.assertEqual(row['source_roles']['consumer.js'],'consumer')
        self.assertEqual(row['execution'],'UNKNOWN');self.assertNotIn('relations',row)

    def test_extended_finite_budget_preserves_defaults(self):
        self.assertEqual(kernel.budget()['max_steps'],24)
        b=kernel.budget({'max_steps':128,'max_seconds':14400})
        self.assertEqual(b['max_model_calls'],256)
        for bad in ({'max_steps':4097},{'max_model_calls':8193},{'max_seconds':604801}):
            with self.assertRaises(ValueError):kernel.budget(bad)

    def test_generation_intake_keeps_parent_and_roles_inside_real_transport(self):
        from pathlib import Path
        from types import SimpleNamespace
        from lion_studio.problem_solving import ProblemSolving, saas_preflight
        from lion_studio.cognitive_prompt import prompt_data
        import test_problem_loop_r16_9_24 as loop
        h=loop.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        original=json.loads((Path(__file__).parent/'fixtures/problem_initial_ui_context_r16_9_46.json').read_bytes())
        h.owner.model=SimpleNamespace(fresh_subject=lambda ref,ctx:{'sources':deepcopy(original['sources']),
            'core':deepcopy(original['core'])})
        service=ProblemSolving(h.owner,models=loop.Models([]),background=False)
        run=service.prepare({'id':'r51-intake-full-context','description':'Zmień zachowanie wskazanego panelu i zachowaj pozostałe funkcje.',
            'ref':'ui:scene.controls','context':{'instance_ref':'ui-instance:bounded','project_id':'qa-project:bounded',
                'project_revision':1,'selection_semantics':'POINTED_OBJECT','session_id':'ui-session:bounded'},
            'criteria':[],'coordinator':'SAAS','review_provider':'AUTO','planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordination_policy':gen.POLICY})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        call=service._prepare_call(run);data=prompt_data(call['prompt'])
        self.assertEqual(call['provider'],'SAAS');self.assertNotIn('admission_failure',call)
        self.assertLessEqual(saas_preflight(run,call)['characters'],7000)
        view=data['input_context']['selected_subject']
        self.assertEqual(view['composition'],original['core']['composition'])
        self.assertEqual(view['source_roles'],{s['path']:s['role'] for s in original['core']['sources']})

    def test_real_module_scope_is_available_without_fake_html(self):
        run={'source_baseline':{ui.STUDIO_PATHS[0]:'module'},'source_pins':[
            {'path':ui.STUDIO_PATHS[0],'sha256':sha256(b'module').hexdigest()}],'candidate_changes':[]}
        config={'surface':{'kind':'STUDIO_COMMUNICATION'},'viewport':{'width':800,'height':600},
            'cases':[{'id':'panel','actions':[],'assertions':[{'id':'mounted','selector':'#communication-devices',
                'property':'count','op':'equals','value':{'number':1}}]}]}
        with patch.object(ui,'provider',return_value={'id':ui.POLICY}):self.assertTrue(ui.supports(run))
        payload=ui.prepare_input(run,config)
        self.assertEqual(set(payload['candidate']),{ui.STUDIO_PATHS[0]})
        config['surface']['assets']=['fake.html']
        with self.assertRaises(ValueError):ui.specification(config)
        run['source_baseline']={}
        with self.assertRaises(ValueError):ui.prepare_input(run,{**config,'surface':{'kind':'STUDIO_COMMUNICATION'}})

    def test_ui_design_packet_fits_transport_without_clipping_goal(self):
        goal='Zachowaj pełny cel — usuń drugi nagłówek, pozostaw nawigację.'
        supplied={'goal':goal,'frozen_criteria':[{'id':'preserve','description':'Keep tabs'}],
            'verification_focus':{'obligation_ids':['panel'],'artifact_ids':['code'],
                'source_paths':list(ui.STUDIO_PATHS),'baseline_paths':list(ui.STUDIO_PATHS)},
            'registered_checkers':[{'id':ui.POLICY,'contract':ui.CONTRACT,
                'configuration':ui.configuration_schema()}],
            'allowed_action_ids':['source.check','source.read','context.read','verification.discover'],
            'interfaces':{'source.check':{},'source.read':{},'context.read':{}},'bound_source_assets':[]}
        value=verification.saas_packet({'observations':[]},supplied)
        self.assertEqual(value['goal'],goal);self.assertEqual(value['frozen_criteria'],supplied['frozen_criteria'])
        self.assertLess(len(json.dumps(value,ensure_ascii=False)),5600)
        self.assertIn('STUDIO_COMMUNICATION',value['registered_checkers'][0]['configuration']['surface*']['kind*'])

    def test_negative_text_predicate_requires_text_and_keeps_owner_validation(self):
        cfg={'surface':{'kind':'STUDIO_COMMUNICATION'},'viewport':{'width':800,'height':600},
            'cases':[{'id':'panel','actions':[],'assertions':[{'id':'absent','selector':'.cm-header',
                'property':'text','op':'not_contains','value':{'text':'unwanted'}}]}]}
        self.assertEqual(ui.specification(cfg),cfg)
        cfg['cases'][0]['assertions'][0]['value']={'number':1}
        with self.assertRaisesRegex(ValueError,'TEXT_PREDICATE'):ui.specification(cfg)


if __name__=='__main__':unittest.main()
