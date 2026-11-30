"""Real multifile input deadlock: acquired companions are input, never edit scope."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch
import unittest

from lion_studio import problem_agenda as agenda, problem_generation as gen
from lion_studio import problem_kernel as kernel, problem_worker as worker, problem_spans as spans
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_solving import ProblemSolving, model_projection, saas_preflight
from lion_studio.problem_tools import action_response_schema
from lion_studio.problem_semantics import build
from lion_studio.store import digest


class ReadonlyInputDeliveryTests(unittest.TestCase):
    def fixture(self, newline='\n'):
        import test_problem_loop_r16_9_24 as fixtures
        actual=json.loads((Path(__file__).parent/'fixtures/problem_readonly_input_need_i40.json').read_text(encoding='utf-8'))
        h=fixtures.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        models=fixtures.Models([]);service=ProblemSolving(h.owner,models=models,background=False)
        state=service.prepare({'id':'readonly-input-delivery','description':actual['goal'],
            'coordination_policy':gen.POLICY,'planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'criteria':[],'budget':{'max_steps':24,'max_model_calls':64}})['run']
        state=service.start({'id':state['id'],'expected_digest':state['digest']})['run']
        texts={row['path']:row['content'].replace('\n',newline)
            for captured in actual['captures'].values() for row in captured['files']}
        for name,text in texts.items():(h.root/name).write_bytes(text.encode('utf-8'))
        if newline=='\n':
            self.assertEqual({name:sha256(text.encode()).hexdigest() for name,text in texts.items()},actual['source_pins'])
        rows=deepcopy(actual['obligations'][:2]);rows[0]['id']='api';rows[1]['id']='consumer'
        agenda.plan(state,{'obligations':rows})
        service.tools.run(state,{'capability':'goal.inspect','arguments':{
            'plan_digest':state['goal_agenda']['plan_digest'],'verdict':'ACCEPT','assessment':'Controlled future plan assessment'}})
        for name in texts:
            op={'capability':'source.read','arguments':{'path':name,'limit':1000}}
            kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.read')
        operation={'capability':'source.worker','arguments':{'artifact_id':'implementation','obligation_id':'api',
            'task':rows[0]['description'],'provider':'LOCAL','completion':'CONTINUE',
            'sources':[{'path':'api.py','selection':'CURRENT_FILE'}]}}
        captured=worker.capture(state,operation,service.tools.source)
        self.report(state,operation,captured,'initial-api-call',['consumer.py'])
        state['semantic_cloud']=build(state)
        return h,service,models,state,texts,operation

    def report(self,state,operation,captured,identifier,needs):
        state['calls'].append({'id':identifier,'purpose':'SOURCE_WORKER','provider':'LOCAL','worker_binding':captured})
        result={'status':'NO_CHANGES_PROPOSED','needs':needs}
        kernel.observe(state,operation,result,observer='deterministic:worker_patch_binding')
        worker.retain_input_need(state,operation,result,identifier)

    def incoming(self,state,operation):
        result=deepcopy(operation)
        result['arguments']['context_refs']=[worker.delivery_context_options(state,'api')[0]['context_ref']]
        return result

    def test_actual_dependency_reaches_worker_without_another_read_or_any_write_scope(self):
        for newline in ('\n','\r\n'):
            with self.subTest(newline=repr(newline)):
                _,service,models,state,texts,old=self.fixture(newline);before=deepcopy(state)
                self.assertEqual(worker.delivery_paths(state,'api'),[])
                self.assertEqual([r['path'] for r in worker.delivery_context_options(state,'api')],['consumer.py'])
                self.assertEqual(worker.input_need(state,'api')['requested_paths'],['consumer.py'])
                with patch.object(service.tools.source,'read',wraps=service.tools.source.read) as read:
                    with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
                        worker.capture(state,old,service.tools.source)
                    read.assert_not_called()
                incoming=self.incoming(state,old);captured=worker.capture(state,incoming,service.tools.source)
                data=worker.task_data(state,incoming,captured)
                self.assertEqual([r['path'] for r in captured['files']],['api.py'])
                self.assertEqual([r['path'] for r in captured['context_input_windows']],['consumer.py'])
                self.assertTrue(captured['context_input_windows'][0]['read_only'])
                self.assertEqual(data['refs'][incoming['arguments']['context_refs'][0]],texts['consumer.py'])
                foreign=deepcopy(incoming);foreign['arguments']['sources'].append({'path':'consumer.py','selection':'CURRENT_FILE'})
                with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_WORK_SCOPE'):
                    worker.capture(state,foreign,service.tools.source)
                with self.assertRaises(ValueError):spans.resolve_literal({'edits':[{
                    'file':1,'match':'scale(value)','replacement':'scale(value, 4)'}],'needs':[]},captured['files'])
                self.assertEqual(state,before);self.assertEqual(models.calls,[])
                self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(state['source_effect'],'NONE')

    def test_rewording_reference_alias_or_contained_page_cannot_redeliver_the_same_units(self):
        _,service,models,state,_,old=self.fixture();incoming=self.incoming(state,old)
        captured=worker.capture(state,incoming,service.tools.source)
        self.report(state,incoming,captured,'second-api-call',['consumer.py'])
        need=worker.input_need(state,'api')
        self.assertEqual(set(need['delivered_input_paths']),{'api.py','consumer.py'})
        self.assertTrue(next(r for r in need['delivered_input_windows'] if r['path']=='consumer.py')['read_only'])
        readop={'capability':'source.read','arguments':{'path':'consumer.py','limit':10}}
        kernel.observe(state,readop,service.tools.run(state,readop),observer='deterministic:source.read')
        # Acquiring a contained page is a knowledge event, not new bytes for this recipient.
        state['source_workflow']['input_needs']['api']['material_basis']=gen.input_basis(
            state,state['goal_agenda']['obligations'][0],requested_paths=['consumer.py'])
        self.assertEqual(worker.delivery_context_options(state,'api'),[])
        for reference in (incoming['arguments']['context_refs'][0],incoming['arguments']['context_refs'][0].removesuffix('/content'),
                worker.source_context_windows(state)[0]['context_ref']):
            retry=deepcopy(incoming);retry['arguments'].update(task='Try the same request again.',context_refs=[reference])
            with patch.object(service.tools.source,'read',wraps=service.tools.source.read) as read:
                with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
                    worker.capture(state,retry,service.tools.source)
                read.assert_not_called()
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')

    def test_context_pin_is_revalidated_against_physical_source_before_model_invocation(self):
        h,service,models,state,texts,old=self.fixture();incoming=self.incoming(state,old)
        (h.root/'consumer.py').write_bytes((texts['consumer.py']+'# concurrent edit\n').encode())
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_CONTEXT_SOURCE_CHANGED: consumer.py'):
            worker.capture(state,incoming,service.tools.source)
        self.assertEqual((h.root/'api.py').read_bytes(),texts['api.py'].encode())
        self.assertEqual(state,before);self.assertEqual(models.calls,[])

    def test_candidate_companion_uses_current_draft_bytes_and_still_has_no_patch_index(self):
        _,service,models,state,texts,old=self.fixture()
        content=texts['consumer.py']+'# retained candidate context\n'
        service.tools.run(state,{'capability':'artifact.propose','arguments':{
            'id':'implementation','kind':'SOURCE_CHANGES','value':{
                'changes':[{'path':'consumer.py','content':content}]}}})
        op={'capability':'source.read','arguments':{'path':'consumer.py','artifact_id':'implementation','limit':1000}}
        kernel.observe(state,op,service.tools.run(state,op),observer='deterministic:source.read')
        # The changed draft permits a new proposal. Its literal read is input,
        # not a second editable file or an approval of either work item.
        incoming=deepcopy(old)
        unit=next(r for r in worker.source_context_windows(state) if r['path']=='consumer.py'
            and r['sha256']==sha256(content.encode()).hexdigest())
        incoming['arguments']['context_refs']=[unit['context_ref']]
        captured=worker.capture(state,incoming,service.tools.source)
        self.assertEqual(captured['context_input_windows'][0]['sha256'],sha256(content.encode()).hexdigest())
        self.assertEqual(worker.task_data(state,incoming,captured)['refs'][unit['context_ref']],content)
        self.assertEqual([r['path'] for r in captured['files']],['api.py'])
        self.assertFalse(agenda.closure(state)['ready']);self.assertEqual(models.calls,[])
        self.assertEqual(state['source_effect'],'NONE')

    def test_only_current_owner_source_pages_can_satisfy_a_missing_source_input(self):
        _,service,models,state,_,old=self.fixture();incoming=self.incoming(state,old)
        source=next(r for r in state['observations'] if r['operation']['capability']=='source.read'
            and r['result']['path']=='consumer.py')
        for mutation in ('non_source','forged_fact','stale_pin','non_owner','path_mention','forbidden'):
            changed=deepcopy(state);row=next(r for r in changed['observations'] if r['id']==source['id'])
            if mutation=='non_source':row['operation']['capability']='context.read'
            elif mutation=='forged_fact':row['result']['content']='forged bytes'
            elif mutation=='stale_pin':changed['source_pins']['consumer.py']='f'*64
            elif mutation=='non_owner':row['observer']='model:source.read'
            elif mutation=='path_mention':row['result']={'path':'consumer.py','status':'OBSERVED','value':'consumer.py'}
            else:row['result']['path']='TESTS\\FIXTURES\\AUTOMATIC_CONTEXT_R16_7_5.HTML'
            with self.subTest(mutation=mutation):
                self.assertEqual(worker.source_context_windows(changed,incoming['arguments']['context_refs']),[])
        retry=deepcopy(old);retry['arguments']['context_refs']=['/problem/goal_agenda/obligations/1/paths']
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
            worker.capture(state,retry,service.tools.source)
        self.assertEqual(models.calls,[])

    def test_local_grammar_and_saas_bound_references_offer_readonly_delivery_with_exact_scope(self):
        _,service,models,state,texts,old=self.fixture();before=deepcopy(state)
        selected=gen.focus(state)
        self.assertEqual(selected['work']['id'],'api')
        value=gen.packet(state,model_projection(state),'LOCAL',selected)
        self.assertIn('source.worker',value['allowed_action_ids'])
        binding=next(r for r in value['source_work_bindings'] if r['obligation_id']=='api')
        self.assertEqual(binding['paths'],['api.py']);self.assertTrue(binding['required_context_refs'])
        schema=worker.constrain_selection_grammar(action_response_schema(worker_code=True,
            allowed_ids=['source.worker']),value)
        variants=[r['properties']['arguments'] for r in schema['properties']['operation']['oneOf']
            if r['properties']['capability']['enum']==['source.worker']
            and r['properties']['arguments']['properties']['obligation_id']['enum']==['api']]
        self.assertEqual(len(variants),1)
        self.assertIn('context_refs',variants[0]['required'])
        self.assertEqual(variants[0]['properties']['context_refs']['minItems'],1)
        call=service._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',
            instruction='',data=model_projection(state),representation_level=8)
        self.assertNotIn('admission_failure',call)
        supplied=prompt_data(call['prompt'])
        self.assertEqual(supplied['input_delivery']['paths'],[])
        self.assertEqual(supplied['input_delivery']['read_only_contexts'][0]['context_ref'],'@need_context0')
        self.assertTrue(all(r['path']=='api.py' for r in supplied['source_selections']))
        response={'focus':'root','reason':'Deliver the needed companion as input.','operation':{
            'capability':'source.worker','role':'worker','arguments':{**old['arguments'],
                'artifact_id':'@artifact','obligation_id':'@work','context_refs':['@need_context0']}}}
        lowered,_=gen.lower_references(state,call,response);operation=lowered['operation']
        captured=worker.capture(state,operation,service.tools.source)
        self.assertEqual(worker.task_data(state,operation,captured)['refs'][operation['arguments']['context_refs'][0]],texts['consumer.py'])
        self.assertLessEqual(saas_preflight(state,call)['characters'],7000)
        self.assertEqual(state['goal_agenda'],before['goal_agenda']);self.assertEqual(state['budget'],before['budget'])
        self.assertEqual(models.calls,[]);self.assertEqual(state['source_effect'],'NONE')


if __name__=='__main__':unittest.main()
