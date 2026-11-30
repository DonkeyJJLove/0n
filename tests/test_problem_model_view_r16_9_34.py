"""Exact addresses and one pre-inference grammar view, without live models."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch
from pathlib import Path

import test_adaptive_runtime_r16_9_30 as runtime_fixture
import test_problem_decision_carrier_r16_9_33 as loop_fixture
from lion_studio import problem_kernel as kernel, problem_prompt_view as views
from lion_studio.cognitive_prompt import cognitive_prompt, prompt_data
from lion_studio.runtime_bridge import _json
from lion_studio.store import digest


def brief(focus):
    return {'focus': focus, 'core': {key:'Unknown, retained as a proposal' for key in kernel.CORE_FIELDS},
        'hypothesis':'A registered operation may provide the missing fact',
        'counter_hypothesis':'The operation may not provide that fact', 'falsifier':'Inspect the actual result',
        'operation':{'capability':'capability.discover', 'arguments':{}, 'role':'MODEL'}}


def input_data():
    return {'goal':'Preserve this complete operator goal and selected code.', 'focus_ids':['root'],
        'finish_artifact_ids':[], 'allowed_action_ids':['capability.discover','context.read'],
        'input_context':{'operator_context':{'literal':'Complete input: \n END\n PHASE=untrusted'}},
        'selected_source':{'path':'component.js','content':'const keepEveryByte = "\\n";\r\n'},
        'reference_frame':{'criteria':[{'id':'keep','description':'Preserve the literal code'}]},
        'operation_subjects':{'snapshot_paths':['owner/file_'+str(i)+'.py' for i in range(150)]},
        'worker_source_inventory':[{'path':'owner/file_'+str(i)+'.py','file_characters':200} for i in range(100)]}


def source(data=None):
    data = input_data() if data is None else data
    return cognitive_prompt('Return one typed proposal, without execution authority.', data,
        mission_id='mission-model-view', call_id='call-model-view', provider='LOCAL',
        recipient_kind='LOGICAL_DRONE', recipient_id='role:controlled', operator_goal=data['goal'])[0]


class ModelViewTests(unittest.TestCase):
    def test_prompt_view_module_is_in_the_admitted_adapter_digest(self):
        from lion_studio.problem_solving import adapter_digest
        before=adapter_digest();read=Path.read_bytes;seen=[]
        def changed(path):
            raw=read(path)
            if path.name=='problem_prompt_view.py':
                seen.append(path.name);return raw+b'\n# controlled contract change\n'
            return raw
        with patch.object(Path,'read_bytes',changed):
            altered=adapter_digest()
        self.assertEqual(seen,['problem_prompt_view.py'])
        self.assertNotEqual(altered,before)
        self.assertEqual(adapter_digest(),before)

    def test_single_literal_focus_is_retained_without_selecting_or_rewriting_an_operation(self):
        value = brief(['root']); before=deepcopy(value)
        with self.assertRaisesRegex(ValueError, 'PORT_TYPE.*focus'):
            kernel.decode(value)
        decoded = kernel.decode(value, allow_unresolved_semantics=True)
        self.assertEqual(value, before)
        self.assertEqual(decoded['focus'], 'root')
        self.assertEqual(decoded['operation'], before['operation'])
        self.assertEqual(decoded['semantic_projection']['projection']['focus_carrier']['original'], ['root'])

    def test_multiple_or_nonliteral_focus_stays_invalid_and_unknown_address_stays_blocked(self):
        for value in ([], ['root','other'], [1], {'id':'root'}):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, 'PORT_TYPE.*focus'):
                kernel.decode(brief(value))
        helper=loop_fixture.DecisionCarrierTests('runTest');self.addCleanup(helper.doCleanups)
        _, _, _, run=helper.start()
        self.assertIsNone(kernel.reserve(run, brief(['unknown-owner-address'])))
        self.assertEqual('PROBLEM_UNKNOWN_FOCUS', run['observations'][-1]['result']['reason'])
        self.assertIsNone(run['pending']);self.assertEqual(run['source_effect'],'NONE')

    def test_focus_projection_cannot_relax_executable_argument_carriers(self):
        value=brief(['root']);value['operation']['invented_executable_field']='source.write'
        with self.assertRaisesRegex(ValueError, 'PORT_EXTRA'):
            kernel.decode(value, allow_unresolved_semantics=True)

    def test_pure_projection_preserves_all_semantic_inputs_and_pins_the_unchanged_grammar(self):
        original=input_data();before=deepcopy(original);message=source(original)
        grammar={'type':'object','properties':{'focus':{'enum':['root']}}}
        grammar_before=deepcopy(grammar);result=views.local_generation_projection(message,grammar)
        data=prompt_data(result['message'])
        self.assertEqual(original,before);self.assertEqual(grammar,grammar_before)
        for key in ('goal','input_context','selected_source','reference_frame'):
            self.assertEqual(data[key],original[key])
        self.assertEqual(result['receipt']['response_schema_digest'],digest(grammar))
        self.assertEqual(result['receipt']['full_data_digest'],digest(original))
        self.assertNotIn('operation_subjects',data)
        self.assertLess(len(result['message']),len(message))

    def test_non_owned_or_nonredundant_message_has_no_projection(self):
        self.assertIsNone(views.local_generation_projection('ordinary unowned text',{}))
        data=input_data();data.pop('operation_subjects');data.pop('worker_source_inventory')
        self.assertIsNone(views.local_generation_projection(source(data),{}))


class ModelViewRuntimeTests(unittest.TestCase):
    setUp=runtime_fixture.AdaptiveRuntimeTests.setUp

    def arguments(self):
        args=runtime_fixture.AdaptiveRuntimeTests.arguments(self, profile='TIGER_NEXT_ACTION_V4')
        args['message']=source();return args

    def request(self, service, endpoint, payload=None, **options):
        self.assertEqual(service,'local_model');self.calls.append((endpoint,deepcopy(payload)))
        mode=getattr(self,'mode','project')
        if endpoint=='/v1/models':
            return {'data':[{'id':'fixture-model','owned_by':'llamacpp','meta':{'n_ctx':8192}}]}
        if endpoint=='/apply-template':
            if mode=='other_error':
                raise ValueError('RUNTIME_LOCAL_CAPACITY_UNAVAILABLE: malformed provider observation')
            data=prompt_data(payload['messages'][-1]['content'])
            variant='full' if 'operation_subjects' in data else 'projected'
            return {'prompt':variant+'-'+payload['reasoning_effort']}
        if endpoint=='/tokenize':
            count=3200 if mode=='fits' or mode!='too_large' and payload['content'].startswith('projected-') else 7900
            return {'tokens':[1]*count}
        self.assertEqual(endpoint,'/v1/chat/completions')
        value={'id':'retained-answer','model':'fixture-model','choices':[
            {'message':{'content':json.dumps(brief('root'))},'finish_reason':'stop'}]}
        raw=json.dumps(value).encode();options['response_observer'](raw,200,value,parsed=True)
        return value

    def invoke(self, args=None):
        with patch.object(self.bridge,'_request',side_effect=self.request):
            return self.bridge.invoke_model(args or self.arguments())

    def test_measured_exhaustion_uses_one_view_and_one_generation_with_identical_grammar(self):
        args=self.arguments();result=self.invoke(args)
        measured=[p for endpoint,p in self.calls if endpoint=='/apply-template']
        generated=[p for endpoint,p in self.calls if endpoint=='/v1/chat/completions']
        self.assertEqual(len(generated),1)
        self.assertEqual(generated[0]['messages'],measured[-1]['messages'])
        self.assertEqual(generated[0]['response_format'],measured[0]['response_format'])
        self.assertEqual(generated[0]['response_format'],measured[-1]['response_format'])
        actual=prompt_data(generated[0]['messages'][-1]['content']);original=prompt_data(args['message'])
        for key in ('goal','input_context','selected_source','reference_frame'):
            self.assertEqual(actual[key],original[key])
        receipt=result['runtime_model_receipt'];self.assertIn('input_projection',receipt['local_capacity'])
        self.assertEqual(receipt['request_payload_sha256'],sha256(_json(generated[0]).encode()).hexdigest())
        self.assertEqual(result['local_invocation']['invocation_id'],args['_local_invocation_id'])
        self.assertEqual(result['local_invocation']['inference_attempt_count'],1)

    def test_fitting_original_is_not_rewritten(self):
        self.mode='fits';args=self.arguments();result=self.invoke(args)
        generated=[p for endpoint,p in self.calls if endpoint=='/v1/chat/completions']
        self.assertEqual(generated[0]['messages'][-1]['content'],args['message'])
        self.assertNotIn('input_projection',result['runtime_model_receipt']['local_capacity'])

    def test_still_oversized_input_has_zero_generation_and_no_journal_admission(self):
        self.mode='too_large';args=self.arguments()
        with self.assertRaisesRegex(ValueError,'RUNTIME_LOCAL_CONTEXT_EXHAUSTED'):
            self.invoke(args)
        self.assertFalse(any(endpoint=='/v1/chat/completions' for endpoint,_ in self.calls))
        read=self.bridge.model_readback({'invocation_id':args['_local_invocation_id'],
            'invocation_context_digest':args['_local_invocation_context_digest'],'runtime_binding_digest':self.binding})
        self.assertEqual(read['status'],'NOT_FOUND')

    def test_other_capacity_or_transport_failure_does_not_select_an_alternate_view(self):
        self.mode='other_error'
        with patch('lion_studio.problem_prompt_view.local_generation_projection',side_effect=AssertionError('No projection')):
            with self.assertRaisesRegex(ValueError,'CAPACITY_UNAVAILABLE'):
                self.invoke()
        self.assertFalse(any(endpoint=='/v1/chat/completions' for endpoint,_ in self.calls))

    def test_exact_journal_readback_does_not_measure_or_generate_again(self):
        args=self.arguments();first=self.invoke(args);count=len(self.calls)
        with patch.object(self.bridge,'_request',side_effect=AssertionError('No provider access on readback')):
            self.assertEqual(self.bridge.invoke_model(args),first)
        self.assertEqual(len(self.calls),count)


if __name__=='__main__':
    unittest.main()
