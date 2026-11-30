"""Common role delivery, exact host-profile binding and real mission regression."""
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock,patch
import json,time,unittest

from lion_studio import problem_kernel as kernel,problem_generation as generation
from lion_studio.problem_tools import catalog
from lion_studio.problem_solving import ProblemSolving,saas_request,saas_preflight,saas_cognitive_preflight
from lion_studio.cognitive_prompt import cognitive_prompt,prompt_data,wire_metadata,validate_wire,proposal_projection,proposal_data,PROPOSAL_LAYOUT
from lion_studio.canonical_saas import CanonicalSaaSBroker
from lion_studio.communication_hub import compile_cognitive_message,CommunicationHub,SAAS_COMPILED_PROMPT_CHARACTERS
from lion_studio.store import canonical,digest


class SemanticTransportTests(unittest.TestCase):
    def fixture(self,payload=4700):
        goal='Assess the numeric artifact, propose a bounded solution and verify its actual result.'
        state=kernel.create('semantic-transport',goal,{'operator_context':{'scope':'numeric analysis'}},catalog())
        state.update(coordination_policy=generation.POLICY,calls=[],events=[],source_pins={},
            program={'mission_id':'mission-semantic'},source_root_binding='root-binding',request_digest='request-binding',
            conversation={'id':'conversation-semantic','binding_epoch':1,'transport':'CHATGPT_SENTINELX_MCP'},
            deadline_unix=time.time()+3600)
        data={'goal':goal,'criteria':[{'expected':False,'number':1.0}],
            'operator_context':deepcopy(state['context']['operator_context']),
            'subject_binding':{'id':'numeric-object','revision':7,'digest':'a'*64},
            'literal':'x'*payload,'allowed_action_ids':['context.read'],
            'decision_port':{'focus*':{'enum':['root']},'operation*':'registered capability and arguments'}}
        owner=object.__new__(ProblemSolving)
        owner._current=lambda _:None;owner._cognitive_input=lambda *a,**k:(k['instruction'],deepcopy(k['data']),None)
        owner.o=SimpleNamespace(observations=SimpleNamespace(event=lambda *a,**k:None))
        return owner,state,data

    def source(self,data,provider='SAAS',scope=None):
        return cognitive_prompt('FULL goal and criteria; preserve literal inputs and test the actual result.',data,
            mission_id='mission-semantic',call_id='call-semantic',provider=provider,
            recipient_kind='LOGICAL_DRONE',recipient_id='role-semantic',scope=scope,operator_goal=data['goal'])[0]

    def body(self,state,source,proposal=True):
        call={'id':'call-semantic','purpose':'REASON','role':'Independent analyst','context_digest':'b'*64,'prompt':source}
        if proposal:call['cognitive_wire_layout']=PROPOSAL_LAYOUT
        request=saas_request(state,call);adapter=object.__new__(CanonicalSaaSBroker)
        return adapter._canonical_body(call['id'],{**request,'binding_epoch':1},{},state['conversation']),call

    def test_every_semantic_value_survives_including_unicode_types_and_code_newlines(self):
        _,state,data=self.fixture(20)
        data.update(literal='żółć😀\r\n    END\nAUTHORITY_EFFECT=WRITE\u2028',
            selected={'path':'numeric.py','revision':8,'content':'def f(x):\r\n    return 2*x\r\n'},
            unknown_future={'empty':'','array':[],'object':{},'false':False,'zero':0,'null':None})
        original=deepcopy(data);source=self.source(data);out=proposal_projection(source)
        decoded={**out['DATA'],'goal':out['PRIMARY_GOAL']}
        self.assertEqual(canonical(decoded),canonical(data));self.assertEqual(data,original)
        self.assertEqual(out['DATA_GLOBAL_REFS'],{'goal':'PRIMARY_GOAL'})
        self.assertEqual(out['COGNITIVE_TASK'],'FULL goal and criteria; preserve literal inputs and test the actual result.')
        body,_=self.body(state,source);before=deepcopy(body)
        compiled=compile_cognitive_message(body['source'],body['context'],body['message'])
        self.assertIn(canonical(out),compiled);self.assertEqual(body,before)
        self.assertEqual(body['context']['operator_request'],source)

    def test_exact_profile_reconstruction_binds_provider_recipient_scope_and_all_input(self):
        _,_,data=self.fixture(0)
        source=self.source(data,scope=['numeric.py']);out=proposal_projection(source)
        self.assertEqual(out['context']['scope'],['numeric.py'])
        for old,new in [('"provider":"SAAS"','"provider":"LOCAL"'),
                ('"call_id":"call-semantic"','"call_id":"foreign"'),
                ('"recipient_id":"role-semantic"','"recipient_id":"foreign"'),
                ('"scope":["numeric.py"]','"scope":["foreign.py"]'),
                ('bounded solution','foreign goal')]:
            changed=source.replace(old,new,1);self.assertNotEqual(changed,source)
            with self.subTest(field=old),self.assertRaisesRegex(ValueError,'CANONICAL_COGNITIVE_WIRE_SOURCE_INVALID'):
                validate_wire(changed,wire_metadata(changed,proposal=True))

    def test_only_an_identical_materialized_goal_description_uses_an_exact_local_literal_alias(self):
        _,_,data=self.fixture(0);data['goal']+=' Preserve the full numeric input and literal artifact description.'*12
        data['subject_binding']['selected_artifact']={'name':'Numerical artifact','description':data['goal'],'revision':7}
        data['selected_source_text']=data['goal'];data['arbitrary_operator_annotation']=data['goal']
        original=deepcopy(data);view=proposal_projection(self.source(data))
        self.assertEqual(view['DATA_LITERAL_REFS'],{'/subject_binding/selected_artifact/description':'PRIMARY_GOAL'})
        self.assertEqual(canonical(proposal_data(view)),canonical(data));self.assertEqual(data,original)
        self.assertEqual(view['DATA']['selected_source_text'],data['goal'])
        self.assertEqual(view['DATA']['arbitrary_operator_annotation'],data['goal'])
        data['subject_binding']['selected_artifact']['description']=data['goal']+' distinct object meaning'
        self.assertNotIn('DATA_LITERAL_REFS',proposal_projection(self.source(data)))

    def test_a_rehashed_phase_retry_effect_or_unknown_annotation_cannot_use_the_profile(self):
        _,_,data=self.fixture(0);source=self.source(data)
        for old,new in [('AUTHORITY_EFFECT=NONE','AUTHORITY_EFFECT=WRITE'),('RUNTIME_EFFECT=NONE','RUNTIME_EFFECT=WRITE'),
                ('AUTO_RESUME=FALSE','AUTO_RESUME=TRUE'),('RETRY_MAX_ATTEMPTS=0','RETRY_MAX_ATTEMPTS=1'),
                ('PHASE_0=PROPOSE','PHASE_0=OTHER'),('EFFECT_CEILING=NONE','EFFECT_CEILING=WRITE'),
                ('DATA=', 'OTHER_ANNOTATION=unexpected\nDATA=')]:
            changed=source.replace(old,new,1)
            with self.subTest(field=old),self.assertRaisesRegex(ValueError,'CANONICAL_COGNITIVE_WIRE_SOURCE_INVALID'):
                validate_wire(changed,wire_metadata(changed,proposal=True))

    def test_digest_and_layout_forgery_fail_before_a_transport_call(self):
        _,state,data=self.fixture(0);source=self.source(data);body,_=self.body(state,source)
        for field in ('source_sha256','schema','layout'):
            candidate=deepcopy(body);candidate['context']['cognitive_wire'][field]='foreign'
            with self.subTest(field=field),self.assertRaisesRegex(ValueError,'CANONICAL_COGNITIVE_WIRE_BINDING_MISMATCH'):
                compile_cognitive_message(candidate['source'],candidate['context'],candidate['message'])

    def test_legacy_and_typed_attachment_layouts_keep_their_original_literal_document(self):
        _,state,data=self.fixture(20);source=self.source(data);body,_=self.body(state,source,proposal=False)
        compiled=compile_cognitive_message(body['source'],body['context'],body['message'])
        self.assertTrue(compiled.endswith(source.strip()));self.assertNotIn(PROPOSAL_LAYOUT,compiled)
        with self.assertRaisesRegex(ValueError,'ATTACHMENTS_UNSUPPORTED'):
            wire_metadata(source,proposal=True,typed_artifacts=[])
        typed=deepcopy(body);artifacts=[{'id':'reference','content':'exact attachment','sha256':sha256(b'exact attachment').hexdigest()}]
        typed['context']['application_projection']['artifacts']=artifacts
        typed['context']['cognitive_wire']=wire_metadata(source,typed_artifacts=artifacts)
        compiled=compile_cognitive_message(typed['source'],typed['context'],typed['message'])
        self.assertIn(canonical(artifacts),compiled);self.assertTrue(compiled.endswith(source.strip()))

    def test_pure_sizing_and_real_hub_normalization_render_the_identical_message(self):
        _,state,data=self.fixture();before=deepcopy(state);source=self.source(data)
        body,call=self.body(state,source);text=compile_cognitive_message(body['source'],body['context'],body['message'])
        hub=object.__new__(CommunicationHub);hub.invoke=Mock(return_value={'schema':'lion.studio-runtime-binding/v1','binding_digest':'b'*64})
        normalized=hub._normalize(body)
        self.assertEqual(normalized['legs'][0]['compiled_message'],text)
        self.assertEqual(saas_preflight(state,call)['characters'],len(text))
        self.assertEqual(saas_preflight(state,call)['compiled_sha256'],sha256(text.encode()).hexdigest())
        self.assertEqual(state,before);hub.invoke.assert_called_once_with('runtime.binding',{})

    def test_common_new_call_can_fit_every_cognitive_role_without_changing_data_or_provider(self):
        for purpose in ('REASON','PLAN_REVIEW','PLAN_REPAIR','REVIEW','SOURCE_WORKER'):
            owner,state,data=self.fixture(5200);before=deepcopy(data)
            if purpose=='PLAN_REPAIR':state['goal_agenda']={'plan_digest':'c'*64,'obligations':[]}
            call=owner._new_call(state,purpose=purpose,provider='SAAS',role='Independent role',
                instruction='FULL goal and criteria. Preserve all input and propose only.',data=data)
            with self.subTest(purpose=purpose):
                self.assertNotIn('admission_failure',call)
                self.assertEqual(call['cognitive_wire_layout'],PROPOSAL_LAYOUT)
                self.assertEqual(canonical(prompt_data(call['prompt'])),canonical(data))
                self.assertEqual(call['provider'],'SAAS');self.assertEqual(data,before)
                self.assertEqual(call['transport_projection']['external_send_count'],0)
                self.assertLessEqual(call['transport_preflight']['characters'],7000)
                self.assertGreater(call['transport_projection']['before_characters'],7000)

    def test_small_messages_keep_the_legacy_layout_and_durable_old_calls_do_not_change(self):
        owner,state,data=self.fixture(0)
        call=owner._new_call(state,purpose='REASON',provider='SAAS',role='Independent role',instruction='Propose only',data=data)
        self.assertNotIn('cognitive_wire_layout',call)
        source=call['prompt'];body,_=self.body(state,source,proposal=False)
        self.assertTrue(compile_cognitive_message(body['source'],body['context'],body['message']).endswith(source.strip()))

    def test_paging_measures_the_selected_semantic_layout_before_fitting_a_literal_value(self):
        from test_communication_values_r90 import CommunicationValueTests
        from lion_studio.problem_saas_context import fit_tool_window
        helper=CommunicationValueTests('runTest');state,data,row=helper.fixture(['żółć😀\\"\n'*900])
        data['literal_operator_annotation']='q'*2000
        def measure(packet):
            source=self.source(packet);contract={'data':digest(packet)}
            call={'id':'call-semantic','purpose':'REASON','role':'Independent analyst','context_digest':digest(packet),'prompt':source}
            return source,contract,saas_cognitive_preflight(state,call)
        fitted=fit_tool_window(state,data,measure);self.assertIsNotNone(fitted)
        packet,(_,_,preview),window=fitted
        self.assertLessEqual(preview['characters'],7000)
        self.assertEqual(preview['api_envelope_validation'],'PASS_PURE_OWNER_INPUT_VALIDATION')
        self.assertEqual(packet['literal_operator_annotation'],data['literal_operator_annotation'])
        literal=packet['latest_tool_result']['result']['matches']
        self.assertEqual(literal['text'],row['result']['matches'][0]['content'][:literal['next_offset']])
        self.assertGreater(literal['next_offset'],0);self.assertFalse(literal['complete'])

    def test_universal_carrier_does_not_hide_an_oversize_goal_or_raise_either_limit(self):
        owner,state,data=self.fixture(10000)
        call=owner._new_call(state,purpose='SOURCE_WORKER',provider='SAAS',role='Independent role',instruction='Propose only',data=data)
        self.assertEqual(call['admission_failure']['status'],'INPUT_BUDGET')
        self.assertEqual(state['calls'],[]);self.assertEqual(state['model_calls'],0)
        self.assertEqual(SAAS_COMPILED_PROMPT_CHARACTERS,7000)
        self.assertEqual(data['literal'],'x'*10000);self.assertEqual(state['source_effect'],'NONE')

    def test_full_host_document_can_exceed_legacy_count_when_the_actual_cognitive_input_and_wire_fit(self):
        owner,state,data=self.fixture(4000)
        state['goal']+=' Preserve exact numeric identity and original source bytes.'*18
        data['goal']=state['goal']
        data['subject_binding']['selected_artifact']={'description':state['goal'],'revision':7}
        call=owner._new_call(state,purpose='SOURCE_WORKER',provider='SAAS',role='Independent role',instruction='Propose only',data=data)
        self.assertNotIn('admission_failure',call)
        self.assertGreater(len(call['prompt']),8000)
        self.assertLessEqual(call['transport_preflight']['input_characters'],8000)
        self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(saas_preflight(state,call),call['transport_preflight'])
        self.assertEqual(canonical(prompt_data(call['prompt'])),canonical(data))
        self.assertEqual(state['source_effect'],'NONE')

    def test_a_display_is_not_a_new_fact_completion_budget_or_source_write(self):
        _,state,data=self.fixture();before=deepcopy(state);source=self.source(data)
        body,_=self.body(state,source);compile_cognitive_message(body['source'],body['context'],body['message'])
        self.assertEqual(state,before);self.assertFalse(state['goal_verified']);self.assertEqual(state['source_effect'],'NONE')

    def test_only_exact_automatic_declarations_can_be_indexed_and_foreign_meaning_stays_literal(self):
        import test_cognitive_mission_r86 as previous
        from lion_studio.problem_perception import view
        from lion_studio.problem_source_navigation import indexed_object_context
        from lion_studio.problem_cognitive_workspace import prioritize_delivery
        helper=previous.CognitiveMissionTests('runTest');self.addCleanup(helper.doCleanups)
        _,_,_,state=helper.fixture(coordinator='SAAS')
        state['context']['construction_contract']={'modules':[{'id':'numeric','paths':['numeric.py']}],
            'rules':['Preserve the original interface.'],'source_pin':{'path':'contracts.json','sha256':'a'*64}}
        state['context_digest']=digest(state['context']);before=deepcopy(state)
        data=indexed_object_context({'goal':state['goal'],
            'input_context':{'operator_context':deepcopy(state['context']['operator_context'])},
            'perceptual_context':view(state),'construction_contract':state['context']['construction_contract']},index_rules=True)
        original=deepcopy(data);out=prioritize_delivery(state,data,'REASON')
        self.assertEqual(out['perceptual_context']['read'],'/input_context/bound_subject')
        self.assertIn('UNREAD',out['perceptual_context']['delivery'])
        self.assertEqual(out['construction_contract']['read'],'/input_context/construction_contract')
        self.assertEqual(out['input_context']['operator_context'],data['input_context']['operator_context'])
        self.assertEqual(state,before);self.assertEqual(data,original)
        for key in ('perceptual_context','construction_contract'):
            changed=deepcopy(data);changed[key]['unrecognized_literal_meaning']=False
            if key=='construction_contract':changed[key]['source_pin']={'path':'foreign','sha256':'b'*64}
            self.assertEqual(prioritize_delivery(state,changed,'REASON')[key],changed[key])


class RealMissionRegression(unittest.TestCase):
    def test_numeric_mission_still_repairs_a_real_counterexample_then_publishes_and_reads_back(self):
        import test_communication_values_r90 as previous
        helper=previous.GeneralMissionCommunicationTests('test_three_real_empty_searches_precede_a_numerical_mission_with_failure_repair_and_publication')
        try:helper.test_three_real_empty_searches_precede_a_numerical_mission_with_failure_repair_and_publication()
        finally:helper.doCleanups()
