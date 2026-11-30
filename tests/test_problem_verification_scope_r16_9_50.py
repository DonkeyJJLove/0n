"""I64 counterexamples: exact baseline regression and bounded checker design.

Controlled engine tests do not claim live model or native browser success.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import problem_agenda as agenda,problem_generation as gen,problem_kernel as kernel
from lion_studio import problem_verification_view as view
from lion_studio import development_cad_verification as cad,problem_ui_verification as ui
from lion_studio.cognitive_prompt import cognitive_prompt,prompt_data
from lion_studio.problem_solving import saas_preflight,program_input_digest,semantic_projection
from lion_studio.store import digest
import test_problem_verification_design_r16_9_29 as design
import test_problem_verification_failure_r16_9_50 as previous

ROOT=Path(__file__).resolve().parents[1]
FIXTURES=Path(__file__).with_name('fixtures')


def checker_observation(identifier,*,observer='deterministic:verification.discover',epistemic_class='OBS'):
    operation={'capability':'verification.discover','arguments':{'id':identifier}}
    result={'status':'OBSERVED','providers':[{'id':identifier}]}
    fact={'operation':operation['capability'],'arguments':operation['arguments'],
        'result':result,'observer':observer,'ancestry':[]}
    return {'id':'selected-checker','operation':operation,'result':result,'observer':observer,
        'ancestry':[],'epistemic_class':epistemic_class,'fact_digest':digest(fact)}


class GeometryRegressionTests(unittest.TestCase):
    def assess(self,mutation=None):
        fixture=json.loads((FIXTURES/'problem_geometry_regression_i64.json').read_text(encoding='utf-8'))
        # The recorded counterexample retains its exact historical baseline.
        # Current presentation changes must separately preserve its geometry.
        baseline=(FIXTURES/'renderer_before_r56_670ff959.mjs').read_text(encoding='utf-8')
        current=(ROOT/cad.RENDERER).read_text(encoding='utf-8')
        self.assertEqual(sha256(baseline.encode()).hexdigest(),fixture['original_sha256'])
        self.assertEqual(sha256(fixture['candidate_renderer'].encode()).hexdigest(),fixture['candidate_sha256'])
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)
            (p/'baseline.mjs').write_text(baseline,encoding='utf-8')
            (p/'candidate.mjs').write_text(fixture['candidate_renderer'],encoding='utf-8')
            (p/'current.mjs').write_text(current,encoding='utf-8')
            script="""import {GEOMETRY as before} from './baseline.mjs';
import {GEOMETRY as wrong} from './candidate.mjs';
import {GEOMETRY as current} from './current.mjs';
import {signature,assess} from %s;
const currentCompatibility=assess(signature(before),signature(current));
if(currentCompatibility.status!=='PASS')throw Error('CURRENT_RENDERER_GEOMETRY_CHANGED:'+JSON.stringify(currentCompatibility));
let after=JSON.parse(JSON.stringify(before));
const mutation=%s;
if(mutation==='point')after.vertices[0][0]+=.1;
if(mutation==='topology')after.faces[0].vertices.reverse();
if(mutation==='invalid')after.faces[0].vertices[0]=9999;
if(mutation==='cube')after=wrong;
const original=JSON.stringify(before),candidate=JSON.stringify(after);
const result=assess(signature(before),signature(after));
console.log(JSON.stringify({result,unchanged:original===JSON.stringify(before)&&candidate===JSON.stringify(after)}));
""" % (json.dumps((cad.DATA/'cad-geometry-contract.mjs').as_uri()),json.dumps(mutation))
            (p/'check.mjs').write_text(script,encoding='utf-8')
            result=subprocess.run(['node',str(p/'check.mjs')],capture_output=True,text=True,check=True,timeout=15)
        return json.loads(result.stdout)

    def test_recorded_unpublished_cube_is_a_real_differential_failure(self):
        value=self.assess('cube');case=value['result']
        self.assertEqual(case['status'],'FAIL')
        self.assertEqual((case['observed']['before']['faces'],case['observed']['after']['faces']),(14,6))
        self.assertEqual((case['observed']['before']['vertices'],case['observed']['after']['vertices']),(24,8))
        self.assertTrue(value['unchanged'])

    def test_unchanged_baseline_preserves_shared_geometry(self):
        self.assertEqual(self.assess()['result']['status'],'PASS')

    def test_changed_vertex_coordinates_fail_even_with_identical_counts(self):
        self.assertEqual(self.assess('point')['result']['status'],'FAIL')

    def test_changed_face_winding_is_not_hidden_by_identical_face_histogram(self):
        self.assertEqual(self.assess('topology')['result']['status'],'FAIL')

    def test_invalid_vertex_reference_fails_without_throwing(self):
        value=self.assess('invalid');self.assertEqual(value['result']['status'],'FAIL')
        self.assertFalse(value['result']['observed']['after']['valid'])

    def test_both_native_owners_pin_the_new_shared_fixture_dependency(self):
        self.assertIn('cad-geometry-contract.mjs',cad.ASSETS)
        self.assertIn('cad-geometry-contract.mjs',ui.ASSETS)
        self.assertIn('renderer_geometry_preserved',cad.CASE_IDS)


class CheckerProjectionTests(unittest.TestCase):
    def packet(self):
        recorded=json.loads((FIXTURES/'problem_verification_budget_i64.json').read_text(encoding='utf-8'))
        value=recorded['input']
        value['obligations']=value['obligations'][:1]
        value['verification_focus']['obligation_ids']=value['verification_focus']['obligation_ids'][:1]
        return recorded,value

    def wire(self,value,identifier=None):
        old=previous.captured();state=old['state'];call=old['verification_calls'][0]
        state=deepcopy(state);state['goal']=value['goal']
        state['observations']=[checker_observation(identifier)] if identifier else []
        projected=view.saas_packet(state,value)
        prompt,contract=cognitive_prompt(view.SAAS_INSTRUCTION,projected,
            mission_id=state['program']['mission_id'],call_id=call['id'],provider='SAAS',
            recipient_kind='LOGICAL_DRONE',recipient_id='role:'+digest(call['role'])[:24],operator_goal=state['goal'])
        wire=saas_preflight(state,{'id':call['id'],'purpose':'REASON','role':call['role'],
            'prompt':prompt,'context_digest':digest({'data':projected,'contract':contract})})
        return projected,wire

    def test_recorded_multichecker_input_selects_one_contract_under_original_wire_limit(self):
        recorded,value=self.packet();self.assertGreater(recorded['old_saas_packet_characters'],7000)
        original=deepcopy(value)
        for identifier in (None,cad.POLICY,ui.POLICY):
            with self.subTest(identifier=identifier):
                projected,wire=self.wire(value,identifier)
                self.assertLessEqual(wire['characters'],7000)
                self.assertEqual(wire['api_envelope_validation'],'PASS_PURE_OWNER_INPUT_VALIDATION')
                self.assertEqual(projected['goal'],value['goal'])
                self.assertEqual(projected['obligations'],value['obligations'])
                self.assertEqual(projected['frozen_criteria'],value['frozen_criteria'])
                self.assertEqual(projected['input_context']['operator_context'],value['input_context']['operator_context'])
        self.assertEqual(value,original)

    def test_unselected_provider_schema_is_unread_and_cannot_be_executed_from_this_display(self):
        _,value=self.packet();projected,_=self.wire(value)
        self.assertTrue(projected['checker_selection_required'])
        self.assertNotIn('source.check',projected['allowed_action_ids'])
        self.assertTrue(all('configuration' not in row for row in projected['registered_checkers']))
        self.assertIn('verification.discover',projected['interfaces'])

    def test_selected_ui_retains_all_typed_actions_assertions_and_exact_obligation(self):
        _,value=self.packet();projected,_=self.wire(value,ui.POLICY)
        selected=next(row for row in projected['registered_checkers'] if row['id']==ui.POLICY)
        schema=selected['configuration'];cases=schema['cases*']
        self.assertEqual(cases['items']['id*'],value['verification_focus']['obligation_ids'])
        self.assertEqual([row['action*'][0] for row in cases['items']['actions*']['items']['oneOf']],list(ui.ACTIONS))
        self.assertEqual(len(cases['items']['assertions*']['items']['oneOf']),4)
        self.assertIn('width*',schema['viewport*'])
        self.assertIn('source.check',projected['allowed_action_ids'])

    def test_large_explicit_source_and_failed_receipts_are_not_indexed_or_shortened(self):
        _,value=self.packet();value['latest_tool_result']={'result':{'content':'Literal source window '*800}}
        value['current_check_attempts']=[{'status':'FAIL','reason':'Observed wrong geometry','read':'/observations/failure/result'}]
        value['bound_source_assets'].append({'path':'literal.js','complete':True,'content':'Full code '*900})
        projected,wire=self.wire(value,ui.POLICY)
        self.assertEqual(projected['latest_tool_result'],value['latest_tool_result'])
        self.assertEqual(projected['current_check_attempts'],value['current_check_attempts'])
        self.assertEqual(projected['bound_source_assets'][-1]['content'],value['bound_source_assets'][-1]['content'])
        self.assertGreater(wire['characters'],7000)

    def test_only_exact_deterministic_observed_lookup_selects_documentation(self):
        row=checker_observation(ui.POLICY);self.assertEqual(view.selected_checker({'observations':[row]},[ui.POLICY]),ui.POLICY)
        for observer,kind in [('model:SAAS','INFER'),('deterministic:verification.discover','INFER')]:
            bad=checker_observation(ui.POLICY,observer=observer,epistemic_class=kind)
            self.assertIsNone(view.selected_checker({'observations':[bad]},[ui.POLICY]))
        row['result']['providers'].append({'id':cad.POLICY})
        self.assertIsNone(view.selected_checker({'observations':[row]},[ui.POLICY]))


class VerificationDesignScopeTests(unittest.TestCase):
    setUp=design.VerificationDesignTests.setUp
    candidate=design.VerificationDesignTests.candidate

    def generated(self):
        service,state=self.candidate()
        state['coordination_policy']=gen.POLICY
        state['program']['binding']['criteria_digest']=program_input_digest(state)
        for work in state['goal_agenda']['obligations']:
            if work['kind']!='IMPLEMENTATION':continue
            kernel.observe(state,{'capability':'source.worker','arguments':{'artifact_id':'code','obligation_id':work['id']},
                'work_obligation_digest':digest(work)},
                {'status':'PROPOSED','needs':[],'changed_paths':work['paths']},observer='deterministic:worker_patch_binding')
        from test_problem_generation_r16_9_50 import approved_work_opinions
        approved_work_opinions(state)
        state['semantic_cloud']=semantic_projection(state)
        return service,state

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_AVAILABILITY_ONLY'})
    def test_discovery_without_id_preserves_full_legacy_contract_and_explicit_id_is_bounded(self,_provider):
        service,state=self.generated()
        old=service.tools.run(state,{'capability':'verification.discover','arguments':{}})
        chosen=service.tools.run(state,{'capability':'verification.discover','arguments':{'id':ui.POLICY}})
        full=service.tools.run(state,{'capability':'verification.discover','arguments':{'id':ui.POLICY,'full':True}})
        self.assertEqual(full['providers'],[row for row in old['providers'] if row['id']==ui.POLICY])
        self.assertEqual(chosen['providers'][0]['contract'],full['providers'][0]['contract'])
        self.assertNotIn('configuration_schema',chosen['providers'][0])
        self.assertEqual(chosen['providers'][0]['configuration_schema_read']['arguments'],{'id':ui.POLICY,'full':True})
        with self.assertRaisesRegex(ValueError,'UNKNOWN_ID'):
            service.tools.run(state,{'capability':'verification.discover','arguments':{'id':'invented'}})
        self.assertEqual(state['source_effect'],'NONE')

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_AVAILABILITY_ONLY'})
    def test_each_generated_design_focuses_one_obligation_without_removing_other_duties(self,_provider):
        service,state=self.generated()
        agenda.plan(state,{'obligations':[{'id':'second','kind':'EVIDENCE','artifact_id':'code',
            'description':'Observe preserved title and original layout','depends_on':['build']}]})
        state['semantic_cloud']=semantic_projection(state)
        before=deepcopy(state['goal_agenda']);call=service._verification_call(state);data=prompt_data(call['prompt'])
        self.assertEqual(data['verification_focus']['obligation_ids'],['click'])
        self.assertEqual(state['goal_agenda'],before)
        self.assertEqual(data['goal'],state['goal'])
        self.assertFalse(agenda.closure(state)['ready'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_AVAILABILITY_ONLY'})
    def test_same_material_stays_bounded_but_new_exact_read_reopens_design_within_original_budget(self,_provider):
        service,state=self.generated();budget=deepcopy(state['budget'])
        for _ in range(3):self.assertIsNotNone(service._verification_call(state))
        self.assertIsNone(service._verification_call(state))
        kernel.observe(state,{'capability':'reasoning_result','arguments':{}},{'status':'REJECTED','reason':'Only an opinion'},observer='model:LOCAL',epistemic_class='INFER')
        self.assertIsNone(service._verification_call(state))
        operation={'capability':'source.read','arguments':{'path':'counter.html','limit':20}}
        kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.read')
        state['semantic_cloud']=semantic_projection(state)
        for _ in range(3):self.assertIsNotNone(service._verification_call(state))
        self.assertIsNone(service._verification_call(state))
        kernel.observe(state,operation,service.tools.run(state,operation),observer='deterministic:source.read')
        state['semantic_cloud']=semantic_projection(state)
        self.assertIsNone(service._verification_call(state))
        self.assertEqual(state['budget'],budget)
        self.assertEqual(state['source_effect'],'NONE')


if __name__=='__main__':unittest.main()

