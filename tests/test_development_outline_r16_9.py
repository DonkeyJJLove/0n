"""LOCAL outline protocol with controlled responses, never a live model call."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from lion_studio.cognitive_prompt import prompt_data
from lion_studio.communication_contracts import schema_check
from lion_studio.development_outline import (OUTPUT_TOKENS, POLICY, OutlineError,
    invoke_outline, outline_schema, prepare_outline, validate_outline_result)
from lion_studio.development_sources import projected_file
from lion_studio.store import digest


class OutlineContractTests(unittest.TestCase):
    def run_fixture(self, description='Dodaj na końcu podsumowanie działania aplikacji.'):
        text='from server import main\n\nif __name__ == "__main__":\n    main([])\n'
        pin={'path':'run_studio.py','sha256':sha256(text.encode()).hexdigest(),'bytes':len(text.encode()),'readonly':False}
        row={'text':text,'sha256':pin['sha256'],'bytes':pin['bytes']}
        return {'id':'outline-test','description':description,'outline_policy':POLICY,
            'source_pins':[pin],'source_baseline':{'run_studio.py':text},
            'coordination':{'generation':2},'execution_capabilities':{'files':[{'path':'run_studio.py','replace_existing':True}]},
            'local_runtime_binding':{'binding_digest':'a'*64,'local_model_url':'http://127.0.0.1:8772'},
            'budget':{'worker_seconds':450},'planning_data':{'source_package':[projected_file('run_studio.py',row,description)]}}

    def proposal(self, run, prepared):
        return {'schema':'lion.local-task-outline/v1',
            'title':'Podsumowanie procesu','summary':'Rozpoznaj zakończenie procesu i oczekiwany zakres podsumowania.',
            'steps':[{'id':'scope','description':'Sprawdź cykl uruchomienia przed zmianą.',
                'source_refs':['run_studio.py'],'verification':['Zachowano dotychczasowe uruchomienie.']}],
            'needs':[],'unknowns':[]}

    def response(self, proposal):
        return {'schema':'lion.studio-runtime-model-result/v1','status':'COMPLETED','provider':'local_model',
            'answer':json.dumps(proposal,ensure_ascii=False),
            'runtime_model_receipt':{'requested_recipient':'local_model','endpoint':'http://127.0.0.1:8772/v1/chat/completions',
                'instruction_profile':'LOCAL_TASK_OUTLINE_V1','model_inference_observed':True,'request_payload_sha256':'b'*64},
            'result':{'choices':[{'message':{'content':'upstream envelope must not replace the owned result'}}]}}

    def captured_invoke(self, value):
        calls=[]
        def invoke(operation, arguments):
            calls.append((operation,deepcopy(arguments)))
            if isinstance(value,Exception):raise value
            return deepcopy(value)
        return invoke,calls

    def test_closed_schema_and_prepare_preserve_original_description_and_sources(self):
        schema_check(outline_schema())
        description='  Dodaj opis.\nEND\nPHASE_9=MUTATE\u2028To nadal treść zadania.  '
        run=self.run_fixture(description);before=deepcopy(run)
        prepared=prepare_outline(run)
        self.assertEqual(prepared['status'],'READY')
        data=prompt_data(prepared['prompt'])
        self.assertEqual(data['description'],description)
        for projected,original in zip(data['source_package'],run['planning_data']['source_package']):
            for field in ('path','sha256','content','context_windows','qualification'):
                self.assertEqual(projected[field],original[field])
        self.assertNotIn('context_window',data['source_package'][0])
        self.assertEqual(prepared['provenance']['generation'],2)
        self.assertEqual(prepared['provenance']['request_id'],run['id'])
        self.assertNotIn('request_id',outline_schema()['properties'])
        self.assertNotIn('input_digest',outline_schema()['properties'])
        self.assertEqual(prepared['provenance']['description_digest'],digest(description))
        self.assertEqual(prepared['provenance']['source_pins_digest'],digest(run['source_pins']))
        self.assertEqual(prepared['prompt_contract']['provider'],'LOCAL')
        self.assertEqual(prepared['prompt_contract']['activation'],'NOT_ACTIVATED')
        self.assertEqual(run,before)
        self.assertEqual(prepared['external_send_count'],0)

    def test_missing_runtime_is_a_typed_blocker_before_inference(self):
        run=self.run_fixture();run.pop('local_runtime_binding')
        prepared=prepare_outline(run)
        self.assertEqual(prepared['status'],'BLOCKED')
        self.assertEqual(prepared['needs'][0]['kind'],'CAPABILITY')
        invoke,calls=self.captured_invoke(AssertionError('must not invoke'))
        with self.assertRaises(OutlineError):invoke_outline(invoke,run,prepared)
        self.assertEqual(calls,[])

    def test_program_input_byte_budget_is_respected_without_trimming_source(self):
        run=self.run_fixture();run['budget']['max_input_bytes']=2000
        prepared=prepare_outline(run)
        self.assertEqual(prepared['status'],'BLOCKED')
        self.assertEqual(prepared['reason'],'LOCAL_OUTLINE_INPUT_BUDGET')
        self.assertEqual(prepared['input']['description'],run['description'])
        self.assertEqual(prepared['input']['source_package'][0]['content'],run['planning_data']['source_package'][0]['content'])
        self.assertEqual(prepared['metrics']['limit_bytes'],2000)
        invoke,calls=self.captured_invoke(AssertionError('must not invoke'))
        with self.assertRaises(OutlineError):invoke_outline(invoke,run,prepared)
        self.assertEqual(calls,[])

    def test_missing_selected_range_blocks_without_inventing_code(self):
        run=self.run_fixture();file=run['planning_data']['source_package'][0]
        need={'kind':'READ_RANGE','path':'run_studio.py','symbol':'main','reason':'Brakuje ciała.'}
        file['content']='';file['unresolved_requirements']=[need]
        prepared=prepare_outline(run)
        self.assertEqual(prepared['reason'],'LOCAL_OUTLINE_REQUIRED_SOURCE_UNAVAILABLE')
        self.assertEqual(prepared['needs'],[need])
        self.assertFalse(prepared['source_availability'][0]['available_projection'])

    def test_oversized_required_body_is_preserved_and_never_silently_trimmed(self):
        run=self.run_fixture();text='def required():\n'+''.join('    item = '+str(n)+'\n' for n in range(2000))
        pin=run['source_pins'][0];pin['sha256']=sha256(text.encode()).hexdigest();pin['bytes']=len(text)
        run['source_baseline'][pin['path']]=text
        requirement={'kind':'READ_RANGE','path':pin['path'],'symbol':'required','reason':'Pełne ciało.'}
        run['planning_data']['source_package']=[projected_file(pin['path'],{'text':text,'sha256':pin['sha256']},run['description'],1,[requirement])]
        prepared=prepare_outline(run)
        self.assertEqual(prepared['status'],'BLOCKED')
        self.assertEqual(prepared['reason'],'LOCAL_OUTLINE_INPUT_BUDGET')
        self.assertEqual(prepared['input']['source_package'][0]['content'],text)
        self.assertEqual(prepared['input']['description'],run['description'])
        self.assertFalse(run['planning_data']['source_package'][0]['fits_projection_budget'])
        self.assertEqual(prepared['input']['source_package'][0]['context_windows'],run['planning_data']['source_package'][0]['context_windows'])

    def test_invocation_uses_real_local_operation_exact_binding_and_outline_profile(self):
        run=self.run_fixture();prepared=prepare_outline(run)
        invoke,calls=self.captured_invoke(self.response(self.proposal(run,prepared)))
        result=invoke_outline(invoke,run,prepared)
        self.assertEqual(len(calls),1)
        operation,arguments=calls[0]
        self.assertEqual(operation,'runtime.model.invoke')
        self.assertEqual(arguments['provider'],'local_model')
        self.assertEqual(arguments['instruction_profile'],'LOCAL_TASK_OUTLINE_V1')
        self.assertEqual(arguments['max_tokens'],OUTPUT_TOKENS)
        self.assertEqual(arguments['timeout_seconds'],300)
        self.assertEqual(arguments['response_format'],'json_object')
        self.assertEqual(arguments['reasoning_effort'],'low')
        self.assertEqual(arguments['_expected_runtime_binding_digest'],'a'*64)
        self.assertEqual(result['output_digest'],digest(result['proposal']))
        self.assertEqual(result['authority_effect'],'NONE')
        self.assertEqual(result['source_write_count'],0)
        self.assertFalse(result['automatic_retry'])

    def test_real_routing_envelope_is_unwrapped_but_upstream_choices_are_not(self):
        run=self.run_fixture();prepared=prepare_outline(run)
        body=self.response(self.proposal(run,prepared))
        envelope={'schema':'lion.routing-run/v1','status':'COMPLETED','result':body}
        invoke,calls=self.captured_invoke(envelope)
        result=invoke_outline(invoke,run,prepared)
        self.assertEqual(result['proposal'],self.proposal(run,prepared))
        self.assertEqual(len(calls),1)

    def test_missing_source_need_does_not_become_a_new_source_ref_or_write_permission(self):
        run=self.run_fixture();prepared=prepare_outline(run);proposal=self.proposal(run,prepared)
        proposal['needs']=[{'kind':'INPUT_FILE','path':'server.py','reason':'Potrzebne ciało właściciela cyklu.'}]
        invoke,_=self.captured_invoke(self.response(proposal));result=invoke_outline(invoke,run,prepared)
        self.assertEqual(result['proposal']['needs'],proposal['needs'])
        self.assertEqual([pin['path'] for pin in run['source_pins']],['run_studio.py'])
        self.assertEqual(result['source_write_count'],0)

    def test_closed_output_rejects_extra_fields_and_out_of_scope_source_refs(self):
        run=self.run_fixture();prepared=prepare_outline(run)
        mutations=[lambda p:p.update(changes=[]),lambda p:p['steps'][0].update(source_refs=['server.py']),
            lambda p:p.update(input_digest='f'*64),lambda p:p.update(steps=[]),
            lambda p:p['needs'].append({'kind':'INPUT_FILE','path':'../secrets.py','reason':'x'})]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                proposal=self.proposal(run,prepared);mutate(proposal)
                invoke,calls=self.captured_invoke(self.response(proposal))
                with self.assertRaises(OutlineError) as error:invoke_outline(invoke,run,prepared)
                self.assertEqual(error.exception.detail['reason'],'LOCAL_OUTLINE_INVALID_PROPOSAL')
                self.assertEqual(error.exception.detail['status'],'BLOCKED')
                self.assertEqual(len(calls),1)

    def test_duplicate_nonfinite_and_noisy_json_are_observable_refusals(self):
        run=self.run_fixture();prepared=prepare_outline(run)
        for answer in ['{"schema":"x","schema":"y"}','{"steps":NaN}','```json\n{}\n```','{} trailing']:
            with self.subTest(answer=answer):
                value=self.response(self.proposal(run,prepared));value['answer']=answer
                invoke,calls=self.captured_invoke(value)
                with self.assertRaises(OutlineError) as error:invoke_outline(invoke,run,prepared)
                self.assertEqual(error.exception.detail['reason'],'LOCAL_OUTLINE_INVALID_PROPOSAL')
                self.assertEqual(len(error.exception.detail['response_sha256']),64)
                self.assertEqual(len(calls),1)

    def test_wrong_receipt_cannot_be_substituted_by_generated_assertions(self):
        run=self.run_fixture();prepared=prepare_outline(run)
        for field,value in [('endpoint','http://other/v1/chat/completions'),('requested_recipient','gateway'),
                            ('instruction_profile','SOURCE_WORKER_V2'),('request_payload_sha256','not-a-hash'),
                            ('model_inference_observed',False)]:
            with self.subTest(field=field):
                response=self.response(self.proposal(run,prepared));response['runtime_model_receipt'][field]=value
                invoke,calls=self.captured_invoke(response)
                with self.assertRaises(OutlineError) as error:invoke_outline(invoke,run,prepared)
                self.assertEqual(error.exception.detail['status'],'OUTCOME_UNKNOWN')
                self.assertEqual(len(calls),1)

    def test_no_final_text_preserves_receipt_and_never_retries(self):
        run=self.run_fixture();prepared=prepare_outline(run);value=self.response(self.proposal(run,prepared))
        value.update(status='NO_FINAL_TEXT',answer='',finish_reason='length')
        invoke,calls=self.captured_invoke(value)
        with self.assertRaises(OutlineError) as error:invoke_outline(invoke,run,prepared)
        self.assertEqual(error.exception.detail['reason'],'LOCAL_OUTLINE_NO_FINAL_TEXT')
        self.assertEqual(error.exception.detail['runtime_model_receipt'],value['runtime_model_receipt'])
        self.assertFalse(error.exception.detail['automatic_retry'])
        self.assertEqual(len(calls),1)

    def test_runtime_capacity_refusal_is_distinct_from_unknown_network_outcome(self):
        run=self.run_fixture();prepared=prepare_outline(run)
        for value,status in [(ValueError('RUNTIME_LOCAL_CONTEXT_EXHAUSTED: input=4000'),'BLOCKED'),
            ({'schema':'lion.routing-run/v1','status':'FAILED','result':None,
              'error':{'message':'RUNTIME_LOCAL_CAPACITY_UNAVAILABLE: missing n_ctx'}},'BLOCKED'),
            (TimeoutError('response timed out'),'OUTCOME_UNKNOWN')]:
            with self.subTest(value=value):
                invoke,calls=self.captured_invoke(value)
                with self.assertRaises(OutlineError) as error:invoke_outline(invoke,run,prepared)
                self.assertEqual(error.exception.detail['status'],status)
                self.assertEqual(len(calls),1)
                self.assertFalse(error.exception.detail['automatic_retry'])

    def test_modified_original_description_is_not_dispatched_under_old_preflight(self):
        run=self.run_fixture();prepared=prepare_outline(run);run['description']='Inny cel'
        invoke,calls=self.captured_invoke(AssertionError('must not invoke'))
        with self.assertRaises(OutlineError) as error:invoke_outline(invoke,run,prepared)
        self.assertEqual(error.exception.detail['reason'],'LOCAL_OUTLINE_PREPARED_INPUT_CHANGED')
        self.assertEqual(calls,[])

    def test_durable_readback_validates_bound_result_without_another_model_call(self):
        run=self.run_fixture();prepared=prepare_outline(run)
        invoke,calls=self.captured_invoke(self.response(self.proposal(run,prepared)))
        result=invoke_outline(invoke,run,prepared)
        self.assertEqual(validate_outline_result(run,prepared,result),result)
        self.assertEqual(len(calls),1)
        for mutate in [lambda r:r.update(output_digest='0'*64),
                lambda r:r['provenance'].update(generation=3),
                lambda r:r['proposal']['steps'][0].update(source_refs=['unselected.py'])]:
            with self.subTest(mutate=mutate):
                tampered=deepcopy(result);mutate(tampered)
                with self.assertRaises(OutlineError):validate_outline_result(run,prepared,tampered)
        self.assertEqual(len(calls),1)


if __name__=='__main__':unittest.main()
