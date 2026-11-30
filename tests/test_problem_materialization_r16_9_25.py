"""Public SaaS counterexample plus different tasks on real local owners.

Controlled cognitive decisions test deterministic orchestration, not live
model intelligence. Model attempts, source plans, rollback and API are real.
"""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from types import SimpleNamespace
import test_problem_loop_r16_9_24 as f
from lion_studio import problem_kernel as k, problem_worker as worker, problem_context as ctx
from lion_studio.problem_tools import ProblemTools, catalog
from lion_studio.problem_solving import model_projection
from lion_studio.store import digest


class MaterializationTests(unittest.TestCase):
    def fixture(self):
        value = f.ProblemLoopTests(); value.setUp(); self.addCleanup(value.doCleanups); return value

    def test_exact_delivered_saas_answer_admits_operation_without_cutting_semantics(self):
        case = json.loads((Path(__file__).parent/'fixtures/problem_response_r16_9_25.json').read_text())
        original = json.loads(case['answer']); self.assertGreater(len(original['core']['order']), 500)
        decoded = k.decode(case['answer'])
        self.assertEqual(decoded, original)
        state = k.create('test', 'Investigate current inputs', {}, catalog())
        self.assertEqual(k.reserve(state, case['answer'])['capability'], 'context.read')
        self.assertEqual(state['briefs'][0]['value']['core']['order'], original['core']['order'])

    def test_semantic_budget_is_global_and_does_not_relax_execution_fields(self):
        value = f.brief('data.aggregate', {'values': [2, 3], 'operation': 'sum'})
        value['core']['order'] = 'krok ' * 2000
        self.assertEqual(k.decode(value)['core']['order'], value['core']['order'])
        value['operation']['execute'] = True
        self.assertIsNone(k.reserve(k.create('a', 'Compute', {}, catalog()), value))
        value['core']['order'] = 'x' * 96001
        with self.assertRaises(ValueError): k.decode(value)

    def test_shared_navigation_preserves_selected_source_index_in_large_context(self):
        state = k.create('ctx', 'Change a selected feature', {'selection': 'feature',
            'subject': {'details': 'described relation ' * 1000},
            'source_index': [{'path': 'src/feature.js', 'sha256': 'a'*64}, {'path': 'src/theme.css', 'sha256': 'b'*64}]}, catalog())
        projection = model_projection(state)
        self.assertEqual(projection['input_context']['source_index'][0]['path'], 'src/feature.js')
        tools = ProblemTools()
        result = tools.run(state, {'capability': 'context.read', 'arguments': {'pointer': '/input_context/source_index'}})
        self.assertEqual(result['value'], state['context']['source_index'])
        self.assertIn('/input_context', projection['navigation'].values())

    def test_saas_projection_retains_real_paths_and_routes_known_oversize_without_send(self):
        fixture=self.fixture()
        subject={'ref':{'id':'ui:tool','kind':'UI_COMPONENT','revision':1,'digest':'b'*64},
                 'core':{'name':'Selected tool','details':'x'*6000},'coverage':{},'context_digest':'c'*64,
                 'sources':[{'path':'src/view.js','sha256':'d'*64},{'path':'src/style.css','sha256':'e'*64}]}
        fixture.owner.model=SimpleNamespace(fresh_subject=lambda ref, context:deepcopy(subject))
        service=fixture.service([])
        run=service.prepare({'id':'projection','description':'Expand the selected tool while preserving interactions.',
            'ref':subject['ref'],'coordinator':'SAAS'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        call=service._prepare_call(run)
        from lion_studio.cognitive_prompt import prompt_data
        self.assertEqual(call['provider'],'SAAS')
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(prompt_data(call['prompt'])['input_context']['source_index'][0]['path'],'src/view.js')
        # A larger review is routed before any SaaS intent/admission. The
        # exact complete data survives, rather than cutting a code diff.
        run['active_call']=None;run['calls']=[];run['model_calls']=0
        data={'diff':'large required diff\n'*500}
        call=service._new_call(run,purpose='REVIEW',provider='SAAS',role='Critic',instruction='Review exact diff.',
                               data=data,allow_input_handoff=True)
        self.assertEqual(call['provider'],'LOCAL');self.assertEqual(prompt_data(call['prompt']),data)
        self.assertEqual(run['model_calls'],1);self.assertEqual(fixture.models.calls,[])

    def test_worker_port_uses_existing_local_profile_and_exact_journal(self):
        import test_local_model_invocations_r16_9_2 as invocations
        from lion_studio.problem_solving import ProblemModels
        fixture=invocations.LocalModelInvocationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        fixture.context_tokens=8192
        fixture.response['choices']=[{'message':{'content':json.dumps({'changes':[
            {'source_index':0,'old_text':'value = 1','new_text':'value = 2'}]})},'finish_reason':'stop'}]
        args={**fixture.arguments('worker-profile'),'instruction_profile':'SOURCE_WORKER_V2'}
        result=fixture.bridge.invoke_model(args)
        self.assertEqual(result['status'],'COMPLETED')
        sent=fixture.generations()[0][2]
        from lion_studio.runtime_bridge import SOURCE_WORKER_SYSTEM
        self.assertEqual(sent['messages'][0]['content'],SOURCE_WORKER_SYSTEM)
        before=len(fixture.generations());fixture.bridge.model_readback(fixture.selected('worker-profile'))
        self.assertEqual(len(fixture.generations()),before)

    def test_large_retained_read_provides_exact_field_and_slice_pointers(self):
        state = k.create('ctx', 'Read dataset', {'dataset': {'description': 'x'*14000, 'values': list(range(50))}}, catalog())
        tools = ProblemTools()
        indexed = tools.run(state, {'capability': 'context.read', 'arguments': {'pointer': '/input_context/dataset'}})
        self.assertEqual(indexed['status'], 'INDEXED')
        pointer = indexed['value']['fields']['description']['read']
        part = tools.run(state, {'capability': 'context.read', 'arguments': {'pointer': pointer, 'offset': 11000, 'limit': 100}})
        self.assertEqual(part['value'], 'x'*100)
        self.assertEqual(part['selection']['original_length'], 14000)

    def test_discovery_projection_has_usable_values_and_addressable_result(self):
        state = k.create('ctx', 'Find implementation', {}, catalog())
        op = {'capability': 'source.discover', 'arguments': {}}
        row = k.observe(state, op, {'status': 'OBSERVED', 'items': [{'path': 'src', 'kind': 'directory', 'readonly': False}],
                                  'total': 1, 'path': ''}, observer='deterministic:source.discover')
        view = ctx.observation(row)
        self.assertEqual(view['result']['items'][0]['path'], 'src')
        result = ProblemTools().run(state, {'capability': 'context.read', 'arguments': {'pointer': view['read']}})
        self.assertEqual(result['value'], row['result'])

    def test_nested_windows_keep_original_offsets_and_object_keys_are_pageable(self):
        state=k.create('window','Read retained input',{'records':[{'long':'x'*1200} for _ in range(30)],
                       'mapping':{'key/'+str(i):i for i in range(60)}},catalog())
        tools=ProblemTools()
        part=tools.run(state,{'capability':'context.read','arguments':{'pointer':'/input_context/records','offset':10,'limit':15}})
        self.assertEqual(part['value']['offset'],10)
        entry=part['value']['items'][0]
        self.assertEqual(entry['read'],'/input_context/records/10')
        self.assertEqual(tools.run(state,{'capability':'context.read','arguments':{'pointer':entry['read']}})['value'],{'long':'x'*1200})
        keys=tools.run(state,{'capability':'context.read','arguments':{'pointer':'/input_context/mapping','keys':True,'offset':50,'limit':20}})
        self.assertEqual(keys['total'],60);self.assertEqual(keys['next_offset'],60)
        item=keys['value'][0]
        self.assertEqual(tools.run(state,{'capability':'context.read','arguments':{'pointer':item['read']}})['value'],
                         state['context']['mapping'][item['key']])

    def test_current_candidate_values_are_visible_after_proposal_and_compaction(self):
        fixture=self.fixture();service=fixture.service([])
        run=service.prepare({'id':'working-set','description':'Retain current result'})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        tools=ProblemTools();tools.run(run,{'capability':'artifact.propose','arguments':{'id':'answer','kind':'DATA','value':{'n':8}}})
        for i in range(4):k.observe(run,{'capability':'data.aggregate','arguments':{'values':[i],'operation':'sum'}},
                                   {'status':'OBSERVED','value':i},observer='deterministic:aggregate')
        run['reasoning_projection_level']=1;service._save(run)
        call=service._prepare_call(run)
        from lion_studio.cognitive_prompt import prompt_data
        data=prompt_data(call['prompt'])
        self.assertEqual(data['working_artifacts']['answer']['value'],{'n':8})
        self.assertTrue(data['recent_observations'][0]['result']['read'].startswith('/observations/'))

    def test_no_change_worker_response_preserves_draft_and_never_claims_verification(self):
        fixture,state,tools,op=self.setup_worker()
        tools.run(state,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'logic.py',
                       'old_text':'return 1','new_text':'return 2'}})
        before=deepcopy(state['artifacts']);binding=worker.capture(state,op,tools.source)
        for proposal in [{'changes':[]},{'changes':[{'source_index':0,'old_text':'return 2','new_text':'return 2'}]}]:
            result=worker.accept(state,op,binding,json.dumps(proposal),tools)
            self.assertEqual(result['status'],'NO_CHANGES_PROPOSED')
            self.assertEqual(state['artifacts'],before);self.assertFalse(state['goal_verified'])

    def test_worker_receives_exact_selected_review_and_data_references(self):
        fixture,state,tools,op=self.setup_worker()
        finding={'path':'logic.py','requirement':'Preserve branch behavior and correct the exact failed condition.'}
        state['last_review']={'candidate_digest':'a'*64,'value':{'findings':[finding],'unverified':['behavior']}}
        op['arguments']['context_refs']=['/problem/last_review/value/findings/0']
        binding=worker.capture(state,op,tools.source);data=worker.task_data(state,op,binding)
        self.assertEqual(data['refs']['/problem/last_review/value/findings/0'],finding)
        self.assertEqual(data['goal'],state['goal'])

    def test_known_saas_no_send_refusal_keeps_agenda_on_available_location(self):
        fixture=self.fixture()
        service=fixture.service([{'incomplete':True}]*3+[
            {'status':'REJECTED','reason':'No available session','receipt':{'state':'WAITING_LOGIN','send_count':0}},
            f.brief('artifact.propose',{'id':'answer','kind':'REPORT','value':{'result':'retained'}}),
            f.brief('problem.finish',{'artifact_id':'answer','summary':'Retained result'})])
        run=fixture.execute(service)
        self.assertEqual(run['state'],'RESULT_READY')
        self.assertEqual([c['provider'] for c in fixture.models.calls],['LOCAL','LOCAL','LOCAL','SAAS','LOCAL','LOCAL'])
        self.assertEqual(run['known_provider_refusals']['SAAS']['state'],'WAITING_LOGIN')
        self.assertTrue(run['availability_fallback_used'])

    def test_role_change_and_reading_archived_facts_do_not_make_repetition_progress(self):
        state = k.create('ctx', 'Locate files', {}, catalog())
        op = k.reserve(state, f.brief('source.discover', {}))
        row = k.settle(state, op['id'], {'status': 'OBSERVED', 'items': []}, observer='deterministic:source.discover')
        before = k.evidence_digest(state)
        k.observe(state, {'capability': 'context.read', 'arguments': {'pointer': '/observations/'+row['id']}},
                  {'status': 'OBSERVED', 'value': row}, observer='deterministic:context.read')
        self.assertEqual(before, k.evidence_digest(state))
        self.assertIsNone(k.reserve(state, f.brief('source.discover', {}, role='Another prose role')))
        self.assertIn('REPEATED_ACTION', state['briefs'][-1]['diagnostic']['reason'])

    def setup_worker(self, paths=None):
        fixture = self.fixture(); state = k.create('worker', 'Implement the requested feature', {}, catalog())
        tools = ProblemTools(fixture.owner.source)
        for path, content in (paths or {'logic.py': 'def value():\n    return 1\n'}).items():
            (fixture.root/path).write_text(content, encoding='utf-8')
            tools.run(state, {'capability': 'source.read', 'arguments': {'path': path}})
        args = {'artifact_id': 'code', 'provider': 'LOCAL', 'task': 'Use the exact required value.',
                'sources': [{'path': p, 'start_line': 1, 'end_line': len(c.splitlines())} for p,c in
                            (paths or {'logic.py': 'def value():\n    return 1\n'}).items()]}
        op = k.reserve(state, f.brief('source.worker', args)); return fixture, state, tools, op

    def test_worker_atomic_patches_bind_hashes_and_leave_originals_until_publication(self):
        fixture,state,tools,op = self.setup_worker({'logic.py': 'def value():\n    return 1\n', 'view.css': '.panel {width: 120px;}\n'})
        binding = worker.capture(state, op, tools.source)
        result = worker.accept(state, op, binding, json.dumps({'changes': [
            {'source_index':0,'old_text':'return 1','new_text':'return 2'},
            {'source_index':1,'old_text':'width: 120px','new_text':'width: 240px'}]}), tools)
        self.assertEqual(result['status'], 'PROPOSED')
        self.assertEqual((fixture.root/'view.css').read_text(), '.panel {width: 120px;}\n')
        self.assertIn('return 2', state['artifacts']['code']['value']['changes'][0]['content'])
        self.assertEqual(result['binding_receipt']['policy'], 'OWNER_BOUND_SOURCE_PATCH_V2')

    def test_worker_rejects_outside_window_overlap_and_no_partial_candidate(self):
        fixture,state,tools,op = self.setup_worker()
        op['arguments']['sources'][0]['end_line'] = 1
        binding = worker.capture(state, op, tools.source)
        with self.assertRaises(ValueError): worker.accept(state, op, binding, json.dumps({'changes': [
            {'source_index':0,'old_text':'return 1','new_text':'return 2'}]}), tools)
        self.assertEqual(state['artifacts'], {})
        op['arguments']['sources'][0]['end_line'] = 2; binding=worker.capture(state,op,tools.source)
        with self.assertRaises(ValueError): worker.accept(state,op,binding,json.dumps({'changes':[
            {'source_index':0,'old_text':'return 1','new_text':'return 2'},
            {'source_index':0,'old_text':'return 1','new_text':'return 3'}]}),tools)
        self.assertEqual(state['artifacts'], {})

    def test_worker_rejects_stale_source_invalid_syntax_and_command_injection(self):
        fixture,state,tools,op = self.setup_worker(); binding=worker.capture(state,op,tools.source)
        for output in [{'changes':[{'source_index':0,'old_text':'return 1','new_text':'return ('}]},
                       {'changes':[], 'execute':'write this file'}]:
            with self.assertRaises((ValueError,SyntaxError)): worker.accept(state,op,binding,json.dumps(output),tools)
        self.assertEqual(state['artifacts'], {})
        (fixture.root/'logic.py').write_text('def value():\n    return 9\n')
        with self.assertRaises(ValueError): worker.accept(state,op,binding,json.dumps({'changes':[
            {'source_index':0,'old_text':'return 1','new_text':'return 2'}]}),tools)
        self.assertIn('return 9', (fixture.root/'logic.py').read_text())

    def test_worker_creates_absent_output_and_revises_retained_draft(self):
        fixture,state,tools,op = self.setup_worker()
        op['arguments']['sources']=[{'path':'new.py','start_line':1,'end_line':1}]
        binding=worker.capture(state,op,tools.source)
        worker.accept(state,op,binding,json.dumps({'changes':[{'source_index':0,'old_text':'','new_text':'count = 2\n'}]}),tools)
        self.assertFalse((fixture.root/'new.py').exists())
        binding=worker.capture(state,op,tools.source)
        worker.accept(state,op,binding,json.dumps({'changes':[{'source_index':0,'old_text':'count = 2','new_text':'count = 3'}]}),tools)
        self.assertEqual(state['artifacts']['code']['value']['changes'][0]['content'], 'count = 3\n')

    def test_actual_service_worker_then_distinct_review_and_owner_publication(self):
        fixture = self.fixture(); (fixture.root/'logic.py').write_text('value = 1\n')
        decisions=[f.brief('source.read',{'path':'logic.py'}),f.brief('source.worker',{
            'artifact_id':'code','provider':'LOCAL','task':'Set value to 2.',
            'sources':[{'path':'logic.py','start_line':1,'end_line':1}]}),
            f.brief('problem.finish',{'artifact_id':'code','summary':'Feature implemented'})]
        service=fixture.service(decisions); original=fixture.models.submit
        def submit(run,call):
            if call['purpose']=='SOURCE_WORKER':
                fixture.models.calls.append(deepcopy(call))
                return {'status':'COMPLETED','answer':json.dumps({'changes':[
                    {'source_index':0,'old_text':'value = 1','new_text':'value = 2'}]})}
            return original(run,call)
        fixture.models.submit=submit
        run=fixture.execute(service,goal='Set value to 2 using a worker.')
        self.assertEqual(run['state'],'RESULT_READY')
        self.assertEqual((fixture.root/'logic.py').read_text(),'value = 2\n')
        self.assertEqual([c['purpose'] for c in fixture.models.calls],['REASON','REASON','SOURCE_WORKER','REVIEW'])
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(run['goal_verified'])
        self.assertTrue(all('LPCL_VERSION=1.2' in c['prompt'] for c in fixture.models.calls))
        from lion_studio.cognitive_prompt import prompt_data
        self.assertEqual(prompt_data(fixture.models.calls[-1]['prompt'])['source_context'][0]['result']['content'].replace('\r\n','\n'),'value = 1\n')

    def test_critic_rejection_returns_to_same_agenda_then_materializes_worker_correction(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n')
        task=lambda target:f.brief('source.worker',{'artifact_id':'code','provider':'LOCAL','task':'Set value to '+str(target),
            'sources':[{'path':'logic.py','start_line':1,'end_line':1}]})
        service=fixture.service([f.brief('source.read',{'path':'logic.py'}),task(2),task(3)],reviews=[
            {'verdict':'REJECT','summary':'Goal requires 3','findings':['Set the required value to 3'],'unverified':[]},
            {'verdict':'APPROVE','summary':'Exact goal reflected','findings':[],'unverified':[]}])
        original=fixture.models.submit;targets=iter([(1,2),(2,3)])
        def submit(run,call):
            if call['purpose']=='SOURCE_WORKER':
                fixture.models.calls.append(deepcopy(call));before,after=next(targets)
                return {'status':'COMPLETED','answer':json.dumps({'changes':[
                    {'source_index':0,'old_text':'value = '+str(before),'new_text':'value = '+str(after)}]})}
            return original(run,call)
        fixture.models.submit=submit;run=fixture.execute(service,goal='Set value to 3')
        self.assertEqual(run['state'],'RESULT_READY');self.assertEqual((fixture.root/'logic.py').read_text(),'value = 3\n')
        self.assertEqual(sum(c['purpose']=='REVIEW' for c in fixture.models.calls),2)
        self.assertTrue(any(o['result'].get('status')=='REVIEW_REQUIRES_WORK' for o in run['observations']))
        self.assertTrue(any(b.get('origin')=='BOUND_RESULT_PROTOCOL' for b in run['briefs']))
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')

    def test_owner_selected_critique_routes_after_known_zero_send_refusal(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n')
        service=fixture.service([f.brief('source.read',{'path':'logic.py'}),f.brief('source.worker',{
            'artifact_id':'code','provider':'LOCAL','task':'Set value to 2',
            'sources':[{'path':'logic.py','start_line':1,'end_line':1}]})],reviews=[
            {'status':'REJECTED','reason':'No session','receipt':{'state':'WAITING_LOGIN','send_count':0}},
            {'verdict':'APPROVE','summary':'Exact change reviewed','findings':[],'unverified':[]}])
        original=fixture.models.submit
        def submit(run,call):
            if call['purpose']=='SOURCE_WORKER':
                fixture.models.calls.append(deepcopy(call))
                return {'status':'COMPLETED','answer':json.dumps({'changes':[
                    {'source_index':0,'old_text':'value = 1','new_text':'value = 2'}]})}
            return original(run,call)
        fixture.models.submit=submit;run=fixture.execute(service,goal='Set value to 2')
        self.assertEqual(run['state'],'RESULT_READY');self.assertEqual((fixture.root/'logic.py').read_text(),'value = 2\n')
        self.assertEqual([c['provider'] for c in fixture.models.calls if c['purpose']=='REVIEW'],['SAAS','LOCAL'])
        self.assertEqual(sum(c['purpose']=='REASON' for c in fixture.models.calls),2)

    def test_positive_review_observations_are_not_blocking_defects(self):
        from lion_studio.problem_review import decode
        review={'verdict':'APPROVE','summary':'Matches the goal','findings':['The requested value changed; other code remains.'],
                'blocking_issues':[],'unverified':[]}
        self.assertEqual(decode(json.dumps(review)),review)
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n')
        service=fixture.service([f.brief('source.read',{'path':'logic.py'}),
            f.brief('source.edit',{'artifact_id':'code','path':'logic.py','old_text':'value = 1','new_text':'value = 2'}),
            f.brief('problem.finish',{'artifact_id':'code','summary':'Submit candidate'})],reviews=[review])
        run=fixture.execute(service,goal='Set value to 2')
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual((fixture.root/'logic.py').read_text(),'value = 2\n')

    def test_ambiguous_legacy_approval_requires_classification_not_keyword_inference(self):
        from lion_studio.problem_review import decode,AmbiguousReview
        for notes in [['Everything is correct.'],['A necessary change is still missing.']]:
            with self.assertRaises(AmbiguousReview):decode(json.dumps({'verdict':'APPROVE','findings':notes,'unverified':[]}))
        review=decode(json.dumps({'verdict':'REJECT','findings':['A concrete defect'],'unverified':[]}))
        self.assertEqual(review['blocking_issues'],['A concrete defect'])
        with self.assertRaises(ValueError):decode('{"verdict":"APPROVE","verdict":"REJECT"}')

    def test_legacy_ambiguity_calls_critic_once_without_repeating_sources_or_worker(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n')
        service=fixture.service([f.brief('source.read',{'path':'logic.py'}),
            f.brief('source.edit',{'artifact_id':'code','path':'logic.py','old_text':'value = 1','new_text':'value = 2'}),
            f.brief('problem.finish',{'artifact_id':'code','summary':'Submit candidate'})],reviews=[
                {'verdict':'APPROVE','summary':'Updated','findings':['Value changed, other code intact'],'unverified':[]}])
        original=fixture.models.submit
        def submit(run,call):
            if call['purpose']=='REVIEW_CLARIFICATION':
                fixture.models.calls.append(deepcopy(call))
                return {'status':'COMPLETED','answer':json.dumps({'verdict':'APPROVE','summary':'Classified explicitly',
                       'findings':['Value changed, other code intact'],'blocking_issues':[],'unverified':[]})}
            return original(run,call)
        fixture.models.submit=submit;run=fixture.execute(service,goal='Set value to 2')
        self.assertEqual(run['state'],'RESULT_READY');self.assertEqual((fixture.root/'logic.py').read_text(),'value = 2\n')
        self.assertEqual([c['purpose'] for c in fixture.models.calls][-2:],['REVIEW','REVIEW_CLARIFICATION'])
        self.assertEqual(sum(o['operation']['capability']=='source.read' for o in run['observations']),1)

    def test_actual_review_http_uses_typed_schema_in_measurement_and_generation(self):
        import test_local_model_invocations_r16_9_2 as invocations
        from lion_studio.problem_review import schema
        fixture=invocations.LocalModelInvocationTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        fixture.context_tokens=8192
        fixture.response['choices']=[{'message':{'content':json.dumps({'verdict':'APPROVE','summary':'Scoped review',
                'findings':['Observation'],'blocking_issues':[],'unverified':[]})},'finish_reason':'stop'}]
        result=fixture.bridge.invoke_model({**fixture.arguments('review-profile'),'instruction_profile':'TIGER_REVIEW_V1'})
        self.assertEqual(result['status'],'COMPLETED')
        sent=fixture.generations()[0][2];measured=next(data for method,path,data in fixture.requests if path=='/apply-template')
        self.assertEqual(sent['response_format'],measured['response_format'])
        self.assertEqual(sent['response_format']['json_schema']['schema'],schema())

    def test_unchanged_rejected_candidate_is_not_automatically_reviewed_again(self):
        fixture,state,tools,op=self.setup_worker()
        service=fixture.service([]);state['known_provider_refusals']={}
        tools.run(state,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'logic.py',
            'old_text':'return 1','new_text':'return 2'}})
        state['pending']=None;state['state']='REASONING'
        service._submit_worker_candidate(state,'code');submission=state['pending']
        self.assertIsNotNone(submission)
        k.settle(state,submission['id'],{'status':'REVIEW_REQUIRES_WORK','findings':['Need different implementation']},
                 observer='model:critic',epistemic_class='INFER')
        service._submit_worker_candidate(state,'code')
        self.assertIsNone(state['pending']);self.assertEqual(len(state['submitted_candidates']),1)
        self.assertIn('return 1',(fixture.root/'logic.py').read_text())

    def test_missing_secondary_artifact_does_not_leave_a_false_current_failure_scope(self):
        state=k.create('multi','Build related outputs',{},catalog());tools=ProblemTools()
        tools.run(state,{'capability':'artifact.propose','arguments':{'id':'a','kind':'DATA','value':{'n':1}}})
        args={'checks':[{'path':'/a/value/n','predicate':{'op':'equals','value':1}},
                        {'path':'/b/value/n','predicate':{'op':'equals','value':2}}]}
        result=tools.run(state,{'capability':'evidence.check','arguments':args})
        self.assertEqual(result['status'],'FAIL');self.assertIsNone(result['artifact_digests']['b'])
        k.observe(state,{'capability':'evidence.check','arguments':args},result,observer='deterministic:check')
        tools.run(state,{'capability':'artifact.propose','arguments':{'id':'b','kind':'DATA','value':{'n':2}}})
        self.assertEqual(k.blocking_evidence(state,'a'),[])

    def test_worker_unknown_result_uses_exact_readback_without_second_inference(self):
        fixture=self.fixture();(fixture.root/'logic.py').write_text('value = 1\n')
        service=fixture.service([f.brief('source.read',{'path':'logic.py'}),f.brief('source.worker',{
            'artifact_id':'code','provider':'LOCAL','task':'Set value to 2.',
            'sources':[{'path':'logic.py','start_line':1,'end_line':1}]})])
        original=fixture.models.submit; calls=[]
        def submit(run,call):
            if call['purpose']=='SOURCE_WORKER':calls.append(call['id']);return {'status':'OUTCOME_UNKNOWN','reason':'lost acknowledgement'}
            return original(run,call)
        fixture.models.submit=submit
        run=fixture.execute(service)
        self.assertEqual(run['state'],'OUTCOME_UNKNOWN');self.assertEqual(len(calls),1)
        exact=calls[0];fixture.models.results[exact]={'status':'COMPLETED','answer':json.dumps({'changes':[
            {'source_index':0,'old_text':'value = 1','new_text':'value = 2'}]})}
        run=service.advance(run['id'],readback_only=True)['run']
        self.assertEqual(len(calls),1);self.assertIn('code',run['artifacts'])
        self.assertEqual((fixture.root/'logic.py').read_text(),'value = 1\n')


if __name__=='__main__':unittest.main()
