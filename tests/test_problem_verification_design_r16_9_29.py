"""A cognitive checker designer supplies a proposal, never an observation.

These are controlled owner tests. Native execution and actual model choices
are qualified in the separate Windows reports.
"""
from copy import deepcopy
import unittest
from unittest.mock import patch

import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_tools import action_response_schema
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest
from lion_studio import problem_ui_verification as ui


class VerificationDesignTests(unittest.TestCase):
    setUp=fixtures.ProblemLoopTests.setUp

    def candidate(self,changed=True):
        text='<!doctype html><button id="go">Go</button><output id="n">0</output><script>let n=0;</script>'
        (self.root/'counter.html').write_text(text,encoding='utf-8',newline='')
        service=ProblemSolving(self.owner,models=fixtures.Models([]),background=False)
        run=service.prepare({'id':'checker-design','description':'Clicking Go increments the visible counter; retain the original title and layout.',
            'review_provider':'LOCAL','criteria':[]})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        service.tools.run(run,{'capability':'source.read','arguments':{'path':'counter.html'}})
        agenda.plan(run,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','description':'Implement the requested interaction','artifact_id':'code','paths':['counter.html']},
            {'id':'click','kind':'EVIDENCE','description':'Observe an increment after the actual button event','artifact_id':'code','depends_on':['build']}]})
        if changed:service.tools.run(run,{'capability':'source.edit','arguments':{'artifact_id':'code','path':'counter.html','old_text':'let n=0;','new_text':'let n=0; document.querySelector("#go").onclick=()=>document.querySelector("#n").textContent=String(++n);'}})
        service._save(run)
        return service,run

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_designer_receives_actual_supported_contract_and_exact_subject_without_pass(self,_provider):
        service,run=self.candidate();before=deepcopy(run['artifacts']);observations=deepcopy(run['observations'])
        call=service._verification_call(run);data=prompt_data(call['prompt'])
        self.assertEqual(call['role'],'Projektant sprawdzeń');self.assertEqual(call['purpose'],'REASON')
        self.assertEqual(data['goal'],run['goal']);self.assertEqual(data['artifact_id'],'code')
        self.assertEqual(data['verification_focus']['providers'],['DECLARATIVE_UI_NATIVE_BROWSER_V1'])
        self.assertEqual(data['verification_focus']['obligation_ids'],['click'])
        # The typed configuration is delivered once in the executable tool
        # interface; repeating it in the registry used the small model's
        # context twice without adding any supported operation.
        self.assertIn('cases*',data['interfaces']['source.check']['configuration*'])
        self.assertEqual(data['registered_checkers'][0]['id'],'DECLARATIVE_UI_NATIVE_BROWSER_V1')
        self.assertNotIn('configuration',data['registered_checkers'][0])
        self.assertEqual(run['artifacts'],before);self.assertEqual(run['observations'],observations)
        self.assertFalse(agenda.closure(run)['ready']);self.assertIsNone(run['pending'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_local_grammar_binds_the_designer_to_supported_provider_candidate_and_evidence(self,_provider):
        service,run=self.candidate();call=service._verification_call(run);data=prompt_data(call['prompt'])
        schema=action_response_schema(worker_code=True,allowed_ids=data['allowed_action_ids'],
            verification_focus=data['verification_focus'],strict_carrier=True)
        selected=next(row for row in schema['properties']['operation']['oneOf'] if row['properties']['capability']['enum']==['source.check'])
        args=selected['properties']['arguments']
        self.assertEqual(set(args['required']),{'artifact_id','behavior_provider','configuration','obligation_ids'})
        self.assertEqual(args['properties']['artifact_id']['enum'],['code'])
        self.assertEqual(args['properties']['behavior_provider']['enum'],['DECLARATIVE_UI_NATIVE_BROWSER_V1'])
        self.assertEqual(args['properties']['obligation_ids']['items']['enum'],['click'])

    def test_design_attempts_are_bounded_for_the_same_candidate_and_requirement_generation(self):
        service,run=self.candidate();row=next(r for r in agenda.view(run)['obligations'] if r['id']=='click')
        signature=digest([run['artifacts']['code'],[('click',row['obligation_revision'])]])
        run['verification_design_attempts']={signature:3}
        self.assertIsNone(service._verification_call(run))
        self.assertEqual(run['model_calls'],0)
        self.assertFalse(agenda.closure(run)['ready'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_snapshot_designer_gets_actual_unchanged_asset_instead_of_empty_changes(self,_provider):
        service,run=self.candidate(changed=False)
        service.tools.run(run,{'capability':'source.snapshot','arguments':{'artifact_id':'code','paths':['counter.html']}})
        service._save(run)
        self.assertEqual(run['artifacts']['code']['value']['changes'],[])
        data=prompt_data(service._verification_call(run)['prompt'])
        asset=data['bound_source_assets'][0]
        self.assertTrue(asset['complete']);self.assertIn('id="go"',asset['content'])
        self.assertEqual(asset['content'],(self.root/'counter.html').read_text(encoding='utf-8'))
        self.assertEqual(asset['read']['arguments'],{'path':'counter.html','artifact_id':'code'})
        self.assertEqual(data['verification_focus']['source_paths'],['counter.html'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_actual_configuration_grammar_binds_cases_assets_and_typed_values(self,_provider):
        service,run=self.candidate();data=prompt_data(service._verification_call(run)['prompt'])
        schema=action_response_schema(allowed_ids=data['allowed_action_ids'],verification_focus=data['verification_focus'])
        op=next(row for row in schema['properties']['operation']['oneOf'] if row['properties']['capability']['enum']==['source.check'])
        config=op['properties']['arguments']['properties']['configuration']['properties']
        html=config['surface']['oneOf'][0]
        self.assertEqual(set(html['required']),{'kind','entry','assets'})
        self.assertEqual(html['properties']['entry']['enum'],['counter.html'])
        case=config['cases']['items']['properties']
        self.assertEqual(case['id']['enum'],['click'])
        click=case['actions']['items']['oneOf'][0]
        self.assertEqual(set(click['required']),{'action','selector'})
        self.assertNotIn('ms',click['properties'])
        text=case['assertions']['items']['oneOf'][2]
        self.assertNotIn('name',text['properties'])
        self.assertEqual(text['properties']['value']['required'],['text'])
        self.assertFalse(text['properties']['value']['additionalProperties'])

    def test_generation_view_does_not_supply_selectors_or_accepted_results(self):
        generated=ui.generation_schema(['runtime-proof'],['counter.html'])
        import json
        raw=json.dumps(generated)
        self.assertNotIn('#go',raw);self.assertNotIn('PASS',raw)
        self.assertEqual(generated['properties']['cases']['items']['properties']['id']['enum'],['runtime-proof'])

    def test_generation_only_offers_present_surfaces_and_available_baseline_comparisons(self):
        generated=ui.generation_schema(['runtime-proof'],['new.html'],[])
        props=generated['properties']
        self.assertEqual(len(props['surface']['oneOf']),1)
        self.assertEqual(props['surface']['oneOf'][0]['properties']['kind']['enum'],['HTML'])
        numeric=props['cases']['items']['properties']['assertions']['items']['oneOf'][1]
        self.assertNotIn('ratio_to_original_gte',numeric['properties']['op']['enum'])
        existing=ui.generation_schema(['runtime-proof'],['old.html'],['old.html'])
        numeric=existing['properties']['cases']['items']['properties']['assertions']['items']['oneOf'][1]
        self.assertIn('ratio_to_original_gte',numeric['properties']['op']['enum'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_display_keeps_typed_configuration_choices_instead_of_json_placeholder(self,_provider):
        service,run=self.candidate();call=service._verification_call(run);data=prompt_data(call['prompt'])
        config=data['interfaces']['source.check']['configuration*']
        self.assertEqual(config['cases*']['items']['id*'],['click'])
        click=config['cases*']['items']['actions*']['items']['oneOf'][0]
        self.assertEqual(click['action*'],['click']);self.assertIn('selector*',click)
        self.assertLess(len(call['prompt']),18000)

    def test_attribute_names_are_actual_identifiers_instead_of_human_assertion_labels(self):
        import re
        config=ui.generation_schema(['proof'],['counter.html'])
        named=config['properties']['cases']['items']['properties']['assertions']['items']['oneOf'][3]
        pattern=named['properties']['name']['pattern']
        self.assertIsNotNone(re.fullmatch(pattern,'aria-label'))
        self.assertIsNone(re.fullmatch(pattern,'Counter after two clicks'))
        self.assertIn('textContent',ui.CONTRACT['property_semantics']['text'])

    @patch('lion_studio.problem_ui_verification.provider',return_value={'qualification':'CONTROLLED_ENGINE_AVAILABILITY_METADATA_ONLY'})
    def test_coordinator_keeps_registered_configuration_after_design_attempt_budget(self,_provider):
        service,run=self.candidate();row=next(r for r in agenda.view(run)['obligations'] if r['id']=='click')
        signature=digest([run['artifacts']['code'],[('click',row['obligation_revision'])]])
        run['verification_design_attempts']={signature:3};service._save(run)
        call=service._prepare_call(run);data=prompt_data(call['prompt'])
        self.assertEqual(call['role'],'Koordynator problemu')
        self.assertEqual(data['verification_focus']['obligation_ids'],['click'])
        self.assertIn('cases*',data['interfaces']['source.check']['configuration*'])
        self.assertIn('textContent',data['registered_checker_property_semantics'][ui.POLICY]['text'])
        self.assertFalse(agenda.closure(run)['ready'])


if __name__=='__main__':unittest.main()
