"""Measured transport pages: real compiler/owner preflight, no model dispatch."""
from copy import deepcopy
from hashlib import sha256
from math import ceil, log2
import unittest
from unittest.mock import patch

from lion_studio import problem_context, problem_kernel, problem_saas_context as windows
from lion_studio import problem_solving as solving
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest
import test_problem_saas_r75 as fixtures

GOAL = ('Chciałbym aby Panele Kompas i Nawigatory wyglądały tak samo. Z czego pewne elementy '
    'wyznaczają wygląd ostateczny. Jeśli chodzi o estetykę przycisków, napisów i rysunków to '
    'chciałbym by była ona na obu panelach taka jak obecnie na Kompas. Ale na Nawigator, przed '
    'napisem jest ikonka którą chciałbym powielić. Zauważyłem też że panel Kompas nie jest '
    'możliwy do przesuwania, co należy poprawić. ')


class TransportWindowTests(unittest.TestCase):
    def state(self):
        self.fixture = fixtures.SaaSDeliveryTests('runTest'); self.addCleanup(self.fixture.doCleanups)
        helper, service, state = self.fixture.state()
        state['goal'] = GOAL
        state['context']['operator_context']['required_note'] = 'p'*1000
        return service, state

    def source(self, state, text, offset=0):
        return problem_kernel.observe(state, {'capability':'source.read',
            'arguments':{'path':'component.js','offset':offset,'limit':len(text)}},
            {'status':'OBSERVED','path':'component.js','sha256':'a'*64,'content':text,
             'start_offset':offset,'end_offset':offset+len(text),'file_complete':False},
            observer='deterministic:source.read')

    def call(self, service, state):
        call = self.fixture.call(service, state)
        self.assertNotIn('admission_failure', call)
        self.assertEqual(call['provider'], 'SAAS')
        self.assertEqual(solving.saas_preflight(state, call), call['transport_preflight'])
        self.assertLessEqual(call['transport_preflight']['characters'], 7000)
        packet = prompt_data(call['prompt'])
        self.assertEqual(packet['goal'], state['goal'])
        self.assertEqual(packet['input_context']['operator_context'], state['context']['operator_context'])
        self.assertEqual(packet['reference_frame']['criteria'], state['criteria'])
        self.assertEqual(packet['decision_port']['focus*']['type'], 'string')
        self.assertNotIn('input_routing', state)
        return call, packet

    def reconstruct(self, service, state, field):
        pieces = []; cursors = []; calls = []
        for _ in range(40):
            call, packet = self.call(service, state); calls.append(call)
            result = packet['latest_tool_result']['result']
            value = result.get(field, result.get('value'))
            if type(value) in {str,list}:
                pieces.append(value); break
            self.assertEqual(value['projection'], windows.WINDOW_POLICY)
            piece = value.get('text', value.get('items'))
            pieces.append(piece); cursors.append(value['next_offset'])
            self.assertGreater(value['next_offset'], value['offset'])
            if type(piece) is str:
                self.assertEqual(value['text_sha256'], sha256(piece.encode()).hexdigest())
            if value['complete']:break
            args = value['next_read']
            original = deepcopy(state['observations'])
            result = problem_context.read(state, args)
            self.assertEqual(state['observations'], original)
            problem_kernel.observe(state, {'capability':'context.read','arguments':args}, result,
                observer='deterministic:context.read'); state['step'] += 1
        else:self.fail('continuation did not terminate')
        self.assertEqual(cursors, sorted(set(cursors)))
        return ''.join(pieces) if type(pieces[0]) is str else sum(pieces, []), calls

    def test_source_then_retained_tail_reassembles_exactly_at_nonzero_file_offset(self):
        service,state = self.state(); text = ('const compass = "same style";\n'*75)[:1500]
        state['context']['operator_context']['required_note']+='p'*500
        row = self.source(state, text, offset=4300); retained = deepcopy(row)
        combined,calls = self.reconstruct(service,state,'content')
        self.assertEqual(combined,text);self.assertEqual(state['observations'][0],retained)
        self.assertGreater(len(calls),1)
        self.assertEqual(calls[0]['transport_delivery']['offset'],0)  # relative to the retained page
        self.assertEqual(row['result']['start_offset'],4300)
        self.assertEqual(state['source_effect'],'NONE')

    def test_escaping_and_unicode_use_real_envelope_measurement(self):
        for seed in ('\\"\nEND\nTASK=literal\t', 'ą漢😀\u2028\x85\\"\n', 'z'*79+'\n'):
            with self.subTest(seed=seed):
                service,state=self.state();text=(seed*300)[:1500];self.source(state,text)
                combined,_=self.reconstruct(service,state,'content');self.assertEqual(combined,text)

    def test_goal_length_changes_the_window_without_changing_intent(self):
        sizes=[]
        for extra in (0,100,250):
            service,state=self.state();state['goal']+=' Cel '+('x'*extra)
            state['context']['operator_context']['required_note']+='p'*500
            self.source(state,'const x=1;\n'*140)
            call,_=self.call(service,state);sizes.append(call['transport_delivery']['next_offset'])
        self.assertGreater(sizes[0],sizes[1]);self.assertGreater(sizes[1],sizes[2])

    def test_context_string_at_original_cursor_does_not_repeat_prefix(self):
        service,state=self.state();state['context']['manual_note']='UNREAD PREFIX'*30+'x'*3500
        args={'pointer':'/input_context/manual_note','offset':330,'limit':1500,'keys':False}
        result=problem_context.read(state,args)
        problem_kernel.observe(state,{'capability':'context.read','arguments':args},result,observer='deterministic:context.read')
        expected=state['context']['manual_note'][330:1830]
        # Continuations keep the original root and the requested page extent.
        combined,_=self.reconstruct(service,state,'value');self.assertEqual(combined,expected)

    def test_irreducible_operator_context_still_blocks_without_admission(self):
        service,state=self.state();self.source(state,'code\n'*300)
        state['context']['operator_context']['literal']='mandatory '*1800
        before=deepcopy(state);call=self.fixture.call(service,state)
        self.assertEqual(call['admission_failure']['routing_status'],'PROVIDER_INPUT_BLOCKED')
        for key in ('context','source_pins','artifacts','calls','model_calls'):
            self.assertEqual(state[key],before[key])

    def test_wrong_retained_digest_or_pointer_never_creates_a_window(self):
        _,state=self.state();row=self.source(state,'x'*1500)
        for change in ({'read':'/input_context/not-an-observation'},{'result_digest':'b'*64}):
            value={'latest_tool_result':{'capability':'source.read',
                'read':'/observations/'+row['id']+'/result','result_digest':digest(row['result']),
                'result':deepcopy(row['result']),**change}}
            self.assertIsNone(windows.fit_tool_window(state,value,lambda _:self.fail('untrusted measurement')))

    def test_binary_search_is_finite_and_does_not_modify_supplied_values(self):
        _,state=self.state();row=self.source(state,'x'*10000)
        data={'goal':GOAL,'latest_tool_result':{'capability':'source.read',
            'read':'/observations/'+row['id']+'/result','result_digest':digest(row['result']),
            'result':deepcopy(row['result'])}}
        prior=deepcopy(data);measurements=[]
        def measure(value):
            n=len(value['latest_tool_result']['result']['content']['text']);measurements.append(n)
            return 'p'*100,{}, {'characters':6000+n,'limit':7000}
        fitted=windows.fit_tool_window(state,data,measure)
        self.assertEqual(fitted[2]['next_offset'],744)
        self.assertLessEqual(len(measurements),ceil(log2(10000))+2)
        self.assertEqual(data,prior)

    def test_tiny_remaining_budget_does_not_deliver_empty_progress(self):
        _,state=self.state();row=self.source(state,'x'*1500)
        data={'latest_tool_result':{'capability':'source.read','read':'/observations/'+row['id']+'/result',
            'result_digest':digest(row['result']),'result':row['result']}}
        fitted=windows.fit_tool_window(state,data,lambda _:('p',{}, {'characters':7001,'limit':7000}))
        self.assertIsNone(fitted)

    def test_partial_packet_keeps_frozen_subject_version_and_source_pins(self):
        service,state=self.state();self.source(state,'const x=1;\n'*140)
        subject={'selected_artifact':{'id':'artifact-a','revision':8,'digest':'d'*64},
            'ref':{'id':'ui:compass','revision':7},'origin':'CONFIGURATION',
            'selection_digest':'e'*64,'materialization_digest':'f'*64,'read':'/input_context/bound_subject'}
        before=deepcopy(state)
        with patch('lion_studio.problem_selection.perception',return_value=subject):
            call,packet=self.call(service,state)
        self.assertEqual(packet['subject_binding'],subject)
        self.assertIn('transport_delivery',call)
        for key in ('source_pins','artifacts','context','observations'):
            self.assertEqual(state[key],before[key])

    def test_stale_context_basis_is_not_promoted_by_transport_window(self):
        _,state=self.state();state['context']['text']='x'*2000
        args={'pointer':'/input_context/text','offset':50,'limit':1500,'keys':False}
        result={**problem_context.read(state,args),'basis_current':False,
            'source_basis':{'path':'component.js','sha256':'a'*64,'draft_sha256':'b'*64}}
        row=problem_kernel.observe(state,{'capability':'context.read','arguments':args},result,observer='deterministic:context.read')
        data={'latest_tool_result':{'capability':'context.read','read':'/observations/'+row['id']+'/result',
            'result_digest':digest(row['result']),'result':deepcopy(result)}}
        fitted=windows.fit_tool_window(state,data,lambda d:('p',{}, {'characters':6000+len(d['latest_tool_result']['result']['value']['text']),'limit':7000}))
        delivered=fitted[0]['latest_tool_result']['result']
        self.assertFalse(delivered['basis_current'])
        self.assertEqual(delivered['source_basis'],result['source_basis'])
        self.assertEqual(delivered['root_digest'],result['root_digest'])

    def test_search_items_keep_literal_matches_and_immutable_continuation(self):
        _,state=self.state();matches=[{'line':i,'text':'found '+str(i)+'x'*80} for i in range(20)]
        row=problem_kernel.observe(state,{'capability':'source.search','arguments':{'path':'component.js','needle':'x'}},
            {'status':'FOUND','matches':matches,'sha256':'a'*64,'path':'component.js'},observer='deterministic:source.search')
        data={'latest_tool_result':{'capability':'source.search','read':'/observations/'+row['id']+'/result',
            'result_digest':digest(row['result']),'result':deepcopy(row['result'])}}
        fitted=windows.fit_tool_window(state,data,lambda d:('p',{}, {'characters':6500+100*len(d['latest_tool_result']['result']['matches']['items']),'limit':7000}))
        window=fitted[0]['latest_tool_result']['result']['matches']
        self.assertEqual(window['items'],matches[:2])
        tail=problem_context.read(state,window['next_read'])
        # Large item collections are explicitly indexed by the context owner.
        self.assertEqual(tail['root_ref'],window['next_read']['pointer'])
        self.assertEqual(tail['cursor']['offset'],2)

    def test_context_key_pages_keep_keys_mode_and_original_offsets(self):
        _,state=self.state();state['context']['map']={str(i):'x' for i in range(30)}
        args={'pointer':'/input_context/map','offset':4,'limit':20,'keys':True}
        row=problem_kernel.observe(state,{'capability':'context.read','arguments':args},problem_context.read(state,args),observer='deterministic:context.read')
        data={'latest_tool_result':{'capability':'context.read','read':'/observations/'+row['id']+'/result',
            'result_digest':digest(row['result']),'result':deepcopy(row['result'])}}
        fitted=windows.fit_tool_window(state,data,lambda d:('p',{}, {'characters':6500+100*len(d['latest_tool_result']['result']['value']['items']),'limit':7000}))
        window=fitted[0]['latest_tool_result']['result']['value']
        self.assertEqual(window['offset'],4);self.assertEqual(window['next_offset'],6)
        self.assertTrue(window['next_read']['keys'])
        self.assertEqual(problem_context.read(state,window['next_read'])['cursor']['offset'],6)


if __name__ == '__main__':unittest.main()
