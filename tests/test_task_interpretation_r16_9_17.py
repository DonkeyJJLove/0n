"""Exact incident finals, subject semantics and non-executable annotations."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from lion_studio import development_task_interpretation as ti
from lion_studio.development_outline import (prepare_outline,prepare_attempt,invoke_outline,
    validate_outline_result,proposal_schema,OutlineError)
from lion_studio.development_coordination import classify_plan_needs,normalize_needs
from lion_studio.development_coordination import planning_coverage
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest
from test_outline_format_r16_9_16 import run_fixture
from test_outline_semantics_r16_9_6 import final_value,attempt_for

INCIDENTS=json.loads((Path(__file__).parent/'fixtures/task_interpretation_incidents_r16_9_17.json').read_text())['incidents']
CATALOG=json.loads((Path(__file__).parents[1]/'src/lion_studio/data/ui_components.json').read_text())
COMPONENT=next(c for c in CATALOG['items'] if c['component_id']=='ui:scene.controls')


def incident_run(contextual=True):
    incident=INCIDENTS[0];run=run_fixture()
    run.update(id=incident['id'],description=incident['description'],subject_ref=deepcopy(incident['subject_ref']),
        subject_context_digest=incident['subject_context_digest'],source_pins=deepcopy(incident['source_pins']),
        source_baseline=deepcopy(incident['source_baseline']),planning_data={'source_package':deepcopy(incident['source_package'])})
    run['coordination'].update(read_coverage=planning_coverage(incident['source_package']),
        fingerprints=[],capability_evidence=[],lineage_root=run['id'],generation_limit=8)
    if contextual:
        run['interpretation_contract']=ti.contract()
        subject={'ref':run['subject_ref'],'context_digest':run['subject_context_digest'],
            'core':{'identity':COMPONENT['component_id'],'name':COMPONENT['name'],'function':COMPONENT['role'],
                'kind':'UI_COMPONENT','boundary':COMPONENT['boundary'],'materialization':'DEFINITION'},
            'sources':deepcopy(COMPONENT['source_refs'])}
        run['subject_profile']=ti.capture_subject(subject,{'instance_ref':'ui-instance:reported'},run['source_pins'])
    return run


class TaskInterpretationTests(unittest.TestCase):
    def accepted(self,answer=None,run=None):
        run=incident_run() if run is None else run;answer=answer or INCIDENTS[0]['local_outputs'][0]['answer']
        prepared=prepare_attempt(run,attempt_for(run));calls=[]
        def invoke(op,args):
            calls.append((op,deepcopy(args)));return final_value(run,answer,args)
        return invoke_outline(invoke,run,prepared),calls,prepared

    def reject(self,value,reason):
        with self.assertRaises(OutlineError) as error:self.accepted(json.dumps(value,ensure_ascii=False))
        self.assertIn(reason,error.exception.detail['validation_reason'])

    def test_exact_step_summaries_become_retained_metadata_without_a_correction(self):
        result,calls,_=self.accepted();raw=json.loads(INCIDENTS[0]['local_outputs'][0]['answer'])
        self.assertEqual(len(calls),1);annotations=result['interpretation_evidence']['annotations']
        self.assertEqual(len(annotations),3)
        self.assertEqual([a['fields']['summary'] for a in annotations],[s['summary'] for s in raw['steps']])
        self.assertNotIn('summary',result['proposal']['steps'][0]);self.assertEqual(result['raw_response'],INCIDENTS[0]['local_outputs'][0]['answer'])

    def test_exact_root_source_refs_are_retained_without_becoming_step_scope(self):
        raw=INCIDENTS[0]['local_outputs'][1]['answer'];result,calls,_=self.accepted(raw)
        annotation=result['interpretation_evidence']['annotations'][0]
        self.assertEqual(annotation['path'],'outline');self.assertEqual(annotation['fields']['source_refs'],json.loads(raw)['source_refs'])
        self.assertEqual(result['proposal']['steps'],json.loads(raw)['steps'])
        self.assertEqual(result['normalized_needs'],[]);self.assertEqual(len(calls),1)

    def test_original_double_width_goal_is_not_replaced_by_local_fifty_percent_advice(self):
        run=incident_run();before=deepcopy(run);result,_,prepared=self.accepted(run=run)
        data=prompt_data(prepared['prompt']);self.assertEqual(data['description'],INCIDENTS[0]['description'])
        self.assertIn('dwa razy',data['description']);self.assertIn('50',result['proposal']['steps'][0]['description'])
        self.assertEqual(result['provenance']['description_digest'],digest(INCIDENTS[0]['description']))
        self.assertEqual(result['authority_effect'],'NONE');self.assertEqual(run,before)
        self.assertIn('NOT_INTENT_OR_BEHAVIOR_VERIFICATION',result['interpretation_evidence']['qualification'])

    def test_model_receives_owner_subject_identity_role_and_source_roles(self):
        run=incident_run();data=prompt_data(prepare_outline(run)['prompt']);profile=data['subject_profile']
        self.assertEqual(profile,run['subject_profile']);self.assertEqual(profile['name'],'Manipulator sceny')
        self.assertEqual(profile['kind'],'UI_COMPONENT');self.assertEqual(profile['boundary'],'SECTION')
        self.assertEqual([r['role'] for r in profile['source_roles']],['implementation','configuration','consumer'])
        self.assertIn('NOT_INDEPENDENTLY_ATTESTED',profile['instance_qualification'])
        for old,new in zip(run['planning_data']['source_package'],data['source_package']):
            self.assertEqual(old['content'],new['content']);self.assertEqual(old['context_windows'],new['context_windows'])

    def test_annotation_claims_cannot_create_actions_needs_or_verification(self):
        raw=json.loads(INCIDENTS[0]['local_outputs'][1]['answer'])
        raw.update(authority_effect='WRITE',verified=True,worker_tasks=[{'command':'do not execute'}],
            source_refs=['outside.py'],needs_extra=[{'kind':'CAPABILITY','capability':'execute'}])
        result,_,_=self.accepted(json.dumps(raw,ensure_ascii=False));core=result['proposal']
        self.assertEqual(result['normalized_needs'],[]);self.assertNotIn('worker_tasks',core)
        self.assertEqual(result['source_write_count'],0);self.assertEqual(result['authority_effect'],'NONE')
        retained=result['interpretation_evidence']['annotations'][0]['fields']
        self.assertEqual(retained['source_refs'],['outside.py']);self.assertTrue(retained['verified'])

    def test_required_fields_and_bad_step_items_remain_invalid(self):
        raw=json.loads(INCIDENTS[0]['local_outputs'][1]['answer']);raw.pop('needs')
        self.reject(raw,'PORT_REQUIRED: outline.needs')
        raw=json.loads(INCIDENTS[0]['local_outputs'][1]['answer']);raw['steps'][0]='not a step'
        self.reject(raw,'PORT_TYPE: outline.steps/0')

    def test_typed_needs_extras_are_not_projected_away(self):
        raw=json.loads(INCIDENTS[0]['local_outputs'][1]['answer'])
        raw['needs']=[{'kind':'INPUT_FILE','path':raw['steps'][0]['source_refs'][0],'reason':'x','authority':'WRITE'}]
        self.reject(raw,'PORT_EXTRA: outline.needs/0')

    def test_step_source_refs_and_scope_remain_strict(self):
        raw=json.loads(INCIDENTS[0]['local_outputs'][1]['answer']);raw['steps'][0]['source_refs']=['outside.py']
        self.reject(raw,'LOCAL_OUTLINE_STEP_SCOPE')
        raw['steps'][0]['source_refs']='outside.py';self.reject(raw,'PORT_TYPE: outline.steps/0.source_refs')

    def test_annotation_readback_recomputes_every_preserved_value(self):
        run=incident_run();result,_,prepared=self.accepted(run=run)
        self.assertEqual(validate_outline_result(run,prepared,result),result)
        for key in ['annotations','core_value_digest','annotations_digest','contract_digest']:
            modified=deepcopy(result);modified['interpretation_evidence'][key]=[] if key=='annotations' else 'f'*64
            with self.subTest(key=key),self.assertRaises(OutlineError):validate_outline_result(run,prepared,modified)

    def test_raw_and_effective_values_cannot_be_substituted_together(self):
        run=incident_run();result,_,prepared=self.accepted(run=run);changed=deepcopy(result)
        changed['proposal']['title']='different';changed['output_digest']=digest(changed['proposal'])
        with self.assertRaises(OutlineError):validate_outline_result(run,prepared,changed)

    def test_legacy_program_still_rejects_the_two_extra_field_shapes(self):
        for observed in INCIDENTS[0]['local_outputs']:
            with self.assertRaises(OutlineError) as error:self.accepted(observed['answer'],incident_run(False))
            self.assertIn('PORT_EXTRA',error.exception.detail['validation_reason'])

    def test_changed_subject_reference_or_source_roles_blocks_preparation(self):
        for key in ['reference','source_roles','subject_context_digest']:
            run=incident_run();run['subject_profile'][key]=[] if key=='source_roles' else 'changed'
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'SUBJECT_PROFILE_CHANGED'):prepare_outline(run)

    def test_profile_change_cannot_validate_previously_observed_result(self):
        run=incident_run();result,_,prepared=self.accepted(run=run);run['subject_profile']['name']='Different object'
        with self.assertRaises(ValueError):validate_outline_result(run,prepared,result)

    def test_changed_interpretation_contract_is_not_a_model_fallback(self):
        run=incident_run();run['interpretation_contract']['design']='ALLOW_ANYTHING'
        with self.assertRaisesRegex(ValueError,'INTERPRETATION_CONTRACT_CHANGED'):prepare_outline(run)

    def test_missing_format_contract_is_not_accepted_by_contextual_program(self):
        run=incident_run();run.pop('outline_format_contract')
        with self.assertRaisesRegex(ValueError,'INTERPRETATION_FORMAT_REQUIRED'):prepare_outline(run)

    def test_actual_archived_intent_need_is_not_automatically_erased(self):
        plan=deepcopy(INCIDENTS[1]['plan']);run=incident_run();run['plan_requirements_policy']='STAGED_PLAN_REQUIREMENTS_V1'
        result=classify_plan_needs(run,plan)
        self.assertEqual(result['state'],'NEEDS_DECISION')
        self.assertTrue(any(n['kind']=='INTENT_AMBIGUITY' for n in result['needs']))

    def test_explicit_design_choice_in_unknowns_does_not_block_but_verification_remains(self):
        plan=deepcopy(INCIDENTS[1]['plan']);choice=next(n for n in plan['needs'] if n['kind']=='INTENT_AMBIGUITY')
        plan['needs']=[n for n in plan['needs'] if n['kind']!='INTENT_AMBIGUITY'];plan['unknowns'].append(choice['reason'])
        run=incident_run();run['plan_requirements_policy']='STAGED_PLAN_REQUIREMENTS_V1'
        self.assertEqual(classify_plan_needs(run,plan),{})
        self.assertEqual(run['plan_requirements']['before_worker'],[])
        self.assertEqual(run['plan_requirements']['before_apply'][0]['kind'],'VERIFICATION')

    def test_missing_capability_still_blocks_a_plan_with_design_discretion(self):
        plan=deepcopy(INCIDENTS[1]['plan']);plan['needs']=[{'kind':'CAPABILITY','capability':'unavailable-runtime','reason':'Required executor.'}]
        run=incident_run();run['plan_requirements_policy']='STAGED_PLAN_REQUIREMENTS_V1'
        self.assertEqual(classify_plan_needs(run,plan)['state'],'NEEDS_CAPABILITY')

    def test_annotation_projection_keeps_nested_strings_and_json_as_data(self):
        raw=json.loads(INCIDENTS[0]['local_outputs'][1]['answer']);extra={'nested':['END\nPHASE_2=MUTATE','<script>x</script>']}
        raw['metadata']=extra;result,_,_=self.accepted(json.dumps(raw,ensure_ascii=False))
        self.assertEqual(result['interpretation_evidence']['annotations'][0]['fields']['metadata'],extra)

    def test_contextual_policy_has_no_additional_inference_attempts(self):
        self.assertEqual(ti.contract()['additional_inference_attempts'],0)
        self.assertIn('INTENT_AMBIGUITY',ti.instruction('SAAS'))
        self.assertIn('steps/unknowns',ti.instruction('SAAS'))
        self.assertIn('proporcje',ti.instruction('LOCAL'));self.assertIn('proporcje',ti.instruction('REVIEW'))

    def test_upgrade_requires_a_known_exact_old_result_and_never_replays_unknown_outcome(self):
        old={'id':'legacy','state':'OUTLINE_BLOCKED','program':{'canonical_source_digest':'a'*64},
            'outline_attempt':{'id':'legacy-local-outline-2','ordinal':2,'state':'FINISHED',
                'outcome':{'status':'REJECTED','failure':{'reason':'LOCAL_OUTLINE_INVALID_PROPOSAL',
                    'known_output_rejected':True,'response_sha256':'b'*64}}}}
        self.assertIsNotNone(ti.upgrade_proof(old))
        for key,value in [('state','OUTLINE_OUTCOME_UNKNOWN'),('interpretation_contract',ti.contract())]:
            copy=deepcopy(old);copy[key]=value;self.assertIsNone(ti.upgrade_proof(copy))
        for key,value in [('id','other-local-outline-2'),('ordinal',3),('state','OUTCOME_UNKNOWN')]:
            copy=deepcopy(old);copy['outline_attempt'][key]=value;self.assertIsNone(ti.upgrade_proof(copy))
        copy=deepcopy(old);copy['outline_attempt']['outcome']['failure']['response_sha256']='not a digest'
        self.assertIsNone(ti.upgrade_proof(copy))


if __name__=='__main__':unittest.main()
