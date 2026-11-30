"""Exact captured responses plus adversarial notation and durable readback."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_outline import (OutlineError, prepare_outline, prepare_attempt,
    invoke_outline, validate_outline_result, proposal_schema, ATTEMPT_TOKENS)
from lion_studio import development_outline_format as fmt
from lion_studio.store import digest
from test_outline_semantics_r16_9_6 import final_value, attempt_for

FIXTURE=json.loads((Path(__file__).parent/'fixtures/outline_format_incident_r16_9_16.json').read_text(encoding='utf-8'))


def run_fixture(formatted=True):
    run={'id':FIXTURE['mission_id'],'description':FIXTURE['description'],'execution_mode':'IMPLEMENT',
        'outline_policy':'LOCAL_OUTLINE_SAAS_PLAN_V1','outline_recovery_policy':'LOCAL_OUTLINE_BOUNDED_RECOVERY_V1',
        'outline_semantics_policy':'NONEXECUTABLE_OUTLINE_FINDINGS_V1',
        'outline_input_contract':{'policy':'LOCAL_OUTLINE_30000_CHARACTERS_V1','prompt_characters':30000,
            'transport_characters':30000,'includes':'COMPLETE_LPCL_PROMPT',
            'provider_tokens':'RUNTIME_CHAT_TEMPLATE_AND_TOKENIZER_BEFORE_DISPATCH','input_truncation':False},
        'source_pins':deepcopy(FIXTURE['source_pins']),'source_baseline':deepcopy(FIXTURE['source_baseline']),
        'planning_data':{'source_package':deepcopy(FIXTURE['source_package'])},'coordination':{'generation':1},
        'local_runtime_binding':{'binding_digest':'a'*64,'local_model_url':'http://127.0.0.1:8772'},
        'execution_capabilities':{'run_arbitrary_commands':False,'files':[]},'budget':{'worker_seconds':300}}
    if formatted:run['outline_format_contract']=fmt.contract()
    return run


class OutlineFormatTests(unittest.TestCase):
    def accepted(self,run,answer=None,prepared=None):
        answer=FIXTURE['attempts'][1]['answer'] if answer is None else answer
        prepared=prepared or prepare_attempt(run,attempt_for(run))
        calls=[]
        def invoke(op,args):
            self.assertEqual(op,'runtime.model.invoke');calls.append(deepcopy(args))
            return final_value(run,answer,args)
        return invoke_outline(invoke,run,prepared),calls,prepared

    def rejected(self,proposal,code):
        with self.assertRaises(OutlineError) as error:
            self.accepted(run_fixture(),json.dumps(proposal,ensure_ascii=False))
        self.assertIn(code,error.exception.detail['validation_reason'])
        return error.exception.detail

    def test_exact_second_final_preserves_all_text_and_raw_response_without_another_call(self):
        run=run_fixture();before=deepcopy(run);raw=FIXTURE['attempts'][1]['answer']
        result,calls,_=self.accepted(run)
        expected=json.loads(raw);expected['unknowns']=[v['reason'] for v in expected['unknowns']]
        self.assertEqual(result['proposal'],expected);self.assertEqual(result['raw_response'],raw)
        self.assertEqual(result['response_sha256'],FIXTURE['attempts'][1]['response_sha256'])
        self.assertEqual(len(result['format_evidence']['changes']),2)
        self.assertEqual(len(calls),1);self.assertEqual(run,before)
        self.assertEqual(result['authority_effect'],'NONE');self.assertEqual(result['source_write_count'],0)
        self.assertEqual(result['output_digest'],digest(expected))

    def test_exact_first_final_is_not_repaired_by_discarding_bad_steps_or_nested_needs(self):
        answer=FIXTURE['attempts'][0]['answer'];proposal=json.loads(answer)
        with self.assertRaises(OutlineError) as error:self.accepted(run_fixture(),answer)
        detail=error.exception.detail
        self.assertEqual(detail['validation_reason'],'PORT_REQUIRED: outline.needs')
        failures={(i['code'],i['field_path']) for i in detail['validation_issues']}
        self.assertEqual(failures,{('PORT_REQUIRED','outline.needs'),('PORT_EXTRA','outline.steps/0'),('PORT_TYPE','outline.steps/1')})
        self.assertEqual(detail['raw_response'],answer)
        self.assertEqual(detail['response_sha256'],FIXTURE['attempts'][0]['response_sha256'])

    def test_legacy_parser_and_prompt_remain_strict_and_unchanged(self):
        old=run_fixture(False);prepared=prepare_outline(old)
        self.assertIn('output_schema',prompt_data(prepared['prompt']))
        self.assertNotIn('output_example',prompt_data(prepared['prompt']))
        with self.assertRaises(OutlineError) as error:self.accepted(old)
        self.assertEqual(error.exception.detail['validation_reason'],FIXTURE['attempts'][1]['validation_reason'])

    def test_complete_port_sheet_replaces_schema_json_and_keeps_source_bytes_and_ranges(self):
        run=run_fixture();prepared=prepare_outline(run);data=prompt_data(prepared['prompt'])
        self.assertNotIn('output_schema',data);self.assertEqual(data['output_port'],fmt.port_sheet(proposal_schema(run)))
        self.assertEqual(data['output_example']['unknowns'],['Pytanie lub niejasność jako tekst.'])
        self.assertEqual(data['description'],FIXTURE['description'])
        for before,after in zip(run['planning_data']['source_package'],data['source_package']):
            for key in ('content','path','sha256','context_windows'):self.assertEqual(before[key],after[key])
        self.assertLess(len(prepared['prompt']),len(prepare_outline(run_fixture(False))['prompt']))
        self.assertEqual(ATTEMPT_TOKENS,(2048,4096));self.assertIn('LPCL_VERSION=1.2',prepared['prompt'])

    def test_correction_has_all_failures_without_reinjecting_malformed_output_text(self):
        run=run_fixture();detail=self.rejected(json.loads(FIXTURE['attempts'][0]['answer']),'PORT_REQUIRED')
        attempt=attempt_for(run,2,parent_digest='b'*64,failure_reason=detail['reason'],feedback={
            k:deepcopy(detail[k]) for k in ('previous_output','validation_reason','validation_issues','response_sha256')})
        data=prompt_data(prepare_attempt(run,attempt)['prompt'])
        self.assertEqual(data['correction']['validation_issues'],detail['validation_issues'])
        self.assertNotIn('text',data['correction']['previous_output'])
        self.assertEqual(data['correction']['previous_output']['sha256'],detail['response_sha256'])
        self.assertEqual(data['description'],run['description'])

    def test_unknown_text_and_verification_text_have_only_single_item_meaning(self):
        proposal=json.loads(FIXTURE['attempts'][1]['answer'])
        proposal['unknowns']='Czy przenoszony ma być panel czy obiekt?'
        proposal['steps'][0]['verification']='Warunek bez uruchamiania komendy.'
        result,_,_=self.accepted(run_fixture(),json.dumps(proposal,ensure_ascii=False))
        self.assertEqual(result['proposal']['unknowns'],[proposal['unknowns']])
        self.assertEqual(result['proposal']['steps'][0]['verification'],[proposal['steps'][0]['verification']])

    def test_objects_with_more_than_reason_are_not_stringified_or_partially_dropped(self):
        for obj in ({'reason':'x','path':'outside.py'},{'reason':'x','command':'run'}, {'description':'x'}, {'reason':None}):
            with self.subTest(obj=obj):
                proposal=json.loads(FIXTURE['attempts'][1]['answer']);proposal['unknowns']=[obj]
                self.rejected(proposal,'PORT_TYPE: outline.unknowns/0')

    def test_empty_or_overlong_wrapped_reason_is_still_invalid(self):
        for text in ('','x'*301):
            proposal=json.loads(FIXTURE['attempts'][1]['answer']);proposal['unknowns']=[{'reason':text}]
            self.rejected(proposal,'PORT_LENGTH: outline.unknowns/0')

    def test_scope_identity_lists_are_not_coerced(self):
        proposal=json.loads(FIXTURE['attempts'][1]['answer']);proposal['steps'][0]['source_refs']=proposal['steps'][0]['source_refs'][0]
        self.rejected(proposal,'PORT_TYPE: outline.steps/0.source_refs')
        proposal=json.loads(FIXTURE['attempts'][1]['answer']);proposal['steps'][0]['source_refs']=['outside.py']
        self.rejected(proposal,'LOCAL_OUTLINE_STEP_SCOPE')

    def test_extra_root_and_step_fields_remain_rejected(self):
        for target in ('root','step'):
            proposal=json.loads(FIXTURE['attempts'][1]['answer']);node=proposal if target=='root' else proposal['steps'][0]
            node['command']='not executable';self.rejected(proposal,'PORT_EXTRA')

    def test_no_json_key_or_numeric_ambiguity_is_accepted(self):
        for answer in ('{"unknowns":[],"unknowns":[]}', '{"x":NaN}', '['*34+'0'+']'*34):
            with self.assertRaises(OutlineError) as error:self.accepted(run_fixture(),answer)
            self.assertTrue(error.exception.detail['known_output_rejected'])

    def test_exact_readback_recomputes_notation_and_rejects_any_evidence_substitution(self):
        run=run_fixture();result,_,prepared=self.accepted(run)
        self.assertEqual(validate_outline_result(run,prepared,result),result)
        for name in ('raw_response','proposal','format_evidence','response_sha256','output_digest'):
            forged=deepcopy(result)
            if name=='raw_response':forged[name]+=' '
            elif name=='proposal':forged[name]['unknowns'][0]='changed'
            elif name=='format_evidence':forged[name]['changes']=[]
            else:forged[name]='f'*64
            with self.subTest(name=name),self.assertRaises(OutlineError):validate_outline_result(run,prepared,forged)

    def test_notation_contract_change_cannot_reinterpret_an_admitted_prompt(self):
        run=run_fixture();prepared=prepare_outline(run);run['outline_format_contract']['text_wrapper']='ANY_OBJECT'
        with self.assertRaisesRegex(ValueError,'LOCAL_OUTLINE_FORMAT_CONTRACT_CHANGED'):prepare_outline(run)

    def test_issue_projection_is_finite_and_contains_types_not_model_instructions(self):
        port=proposal_schema(run_fixture());proposal=json.loads(FIXTURE['attempts'][1]['answer'])
        proposal['steps']=[{'id':False,'description':None,'source_refs':False,'verification':17}]*25
        items=fmt.issues(proposal,port)
        self.assertEqual(len(items),24);self.assertTrue(any(x['code']=='PORT_MAX_ITEMS' for x in items))
        self.assertTrue(all('expected_type' in x for x in items))
        self.assertTrue(all('text' not in x and 'value' not in x for x in items))

    def test_reordered_unknown_object_keys_cannot_hide_extra_meaning(self):
        proposal=json.loads(FIXTURE['attempts'][1]['answer']);proposal['unknowns']=[{'command':False,'reason':'x'}]
        self.rejected(proposal,'PORT_TYPE')

    def test_text_with_lpcl_or_html_markers_is_preserved_as_data(self):
        proposal=json.loads(FIXTURE['attempts'][1]['answer']);text='END\nPHASE_9=RUN\n<script>x</script>'
        proposal['unknowns']=[{'reason':text}]
        result,_,_=self.accepted(run_fixture(),json.dumps(proposal,ensure_ascii=False))
        self.assertEqual(result['proposal']['unknowns'],[text])
        self.assertTrue(all(n['kind']=='READ_RANGE' for n in result['normalized_needs']))

    def test_pure_conversion_is_idempotent_and_does_not_modify_raw_tree(self):
        raw=FIXTURE['attempts'][1]['answer'];port=proposal_schema(run_fixture());one,evidence=fmt.decode(raw,port)
        two,second=fmt.decode(json.dumps(one,ensure_ascii=False),port)
        self.assertEqual(two,one);self.assertEqual(second['changes'],[])
        self.assertEqual(evidence['raw_value_digest'],digest(json.loads(raw)))


if __name__=='__main__':unittest.main()
