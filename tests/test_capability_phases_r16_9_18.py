"""Captured requirement, phase gates, input measurements and exact packet bytes."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from lion_studio import development_capability_phases as phases
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_capabilities import capability_registry
from lion_studio.development_coordination import classify_plan_needs,normalize_needs
from lion_studio.development_fleet import FleetWorkflow,budget
from lion_studio.development_context_receipts import POLICY as CONTEXT_RECEIPT_POLICY
from lion_studio.development_plan_requirements import split_needs,bind_verifier,require_verification
from lion_studio.development_verification import evidence
from lion_studio.store import ConflictError,canonical,digest
from test_task_interpretation_r16_9_17 import incident_run

INCIDENT=json.loads((Path(__file__).parent/'fixtures/capability_phase_incident_r16_9_18.json').read_text(encoding='utf-8'))


def captured_run(phased=True):
    run=incident_run()
    run.update(id=INCIDENT['id'],description=INCIDENT['description'],state=INCIDENT['state'],
        source_pins=deepcopy(INCIDENT['source_pins']),source_baseline=deepcopy(INCIDENT['source_baseline']),
        result=deepcopy(INCIDENT['plan']),plan_requirements_policy='STAGED_PLAN_REQUIREMENTS_V1',
        verification_binding_policy='EXPLICIT_VERIFICATION_BINDINGS_V1',context_policy='PINNED_SOURCE_WINDOWS_V1',coordination_profile='SOURCE_COORDINATION_V1',
        execution_capabilities=capability_registry(INCIDENT['source_pins'],INCIDENT['description'],INCIDENT['source_baseline']),
        program={'canonical_source_digest':INCIDENT['program_digest'],'mission_id':'mission-'+INCIDENT['id']},
        budget=budget(packet_ceiling=5000 if phased else 2200))
    run['planning_data']['source_package']=deepcopy(INCIDENT['source_package'])
    if phased:run['capability_phase_contract']=phases.contract()
    return run


class CapabilityPhaseTests(unittest.TestCase):
    def test_exact_archived_plan_stays_blocked_under_its_historical_contract(self):
        run=captured_run(False);before=deepcopy(run['result'])
        blocked=classify_plan_needs(run,run['result'])
        self.assertEqual(blocked['state'],'NEEDS_CAPABILITY')
        self.assertEqual(blocked['needs'][0]['capability'],'run_generated_tests')
        self.assertEqual(run['result'],before)

    def test_same_plan_can_propose_bytes_without_claiming_missing_test_capability(self):
        run=captured_run();plan=deepcopy(run['result'])
        self.assertEqual(classify_plan_needs(run,plan),{})
        self.assertEqual(run['plan_requirements']['before_worker'],[])
        self.assertEqual(len(run['plan_requirements']['before_apply']),2)
        self.assertEqual({n['kind'] for n in run['plan_requirements']['before_apply']},{'CAPABILITY','VERIFICATION'})
        self.assertFalse(run['execution_capabilities']['run_generated_tests'])
        self.assertEqual(plan,INCIDENT['plan'])

    def test_missing_dynamic_test_is_not_replaced_by_static_syntax_pass(self):
        run=captured_run();plan=run['result'];classify_plan_needs(run,plan);bind_verifier(run,plan)
        checks=run['verification_bindings']['bindings']
        self.assertEqual(len(checks),2);self.assertTrue(all(c['status']=='UNAVAILABLE' for c in checks))
        self.assertIn('run_generated_tests',{c['provider'] for c in checks})
        actual=evidence(run,{'status':'NOT_REQUIRED'})
        self.assertEqual(len(actual['unresolved']),2)
        run['review_package']={'data':{'plan_verification':actual}}
        with self.assertRaisesRegex(ConflictError,'FLEET_PLAN_VERIFICATION_REQUIRED'):
            require_verification(run,{'status':'NOT_REQUIRED'})

    def test_registered_static_check_is_discovered_at_verification_phase(self):
        run=captured_run();path=next(p['path'] for p in run['source_pins'] if p['path'].endswith('.js'))
        run['result']['needs']=[{'kind':'CAPABILITY','capability':'NODE_SYNTAX_CHECK','path':path,'reason':'Sprawdź składnię kandydata.'}]
        self.assertEqual(classify_plan_needs(run,run['result']),{})
        bind_verifier(run,run['result']);binding=run['verification_bindings']['bindings'][0]
        self.assertEqual(binding['status'],'BOUND');self.assertEqual(binding['paths'],[path])
        self.assertEqual(evidence(run,{'status':'NOT_REQUIRED'})['obligations'][0]['status'],'PASS')

    def test_unknown_executor_and_arbitrary_shell_remain_before_worker(self):
        for name in ('run_arbitrary_commands','new_magic_test_runner','run_generated_tests --shell'):
            run=captured_run();run['result']['needs']=[{'kind':'CAPABILITY','capability':name,'reason':'Not executed; just a future test.'}]
            with self.subTest(name=name):
                blocked=classify_plan_needs(run,run['result'])
                self.assertEqual(blocked['state'],'NEEDS_CAPABILITY')
                self.assertEqual(run['plan_requirements']['before_apply'],[])

    def test_path_or_pin_outside_selected_worker_scope_is_not_deferred_as_verification(self):
        for extra in ({'path':'unselected.js'},{'path':INCIDENT['source_pins'][0]['path'],'sha256':'f'*64}):
            run=captured_run();need={'kind':'CAPABILITY','capability':'run_generated_tests','reason':'Check',**extra}
            self.assertFalse(phases.verification_role(run,run['result'],need))

    def test_verification_wait_without_tasks_does_not_turn_into_an_executor_error(self):
        run=captured_run();plan={'worker_tasks':[],'unknowns':[],
            'needs':[{'kind':'CAPABILITY','capability':'run_generated_tests','reason':'Dynamic proof still missing.'}]}
        blocked=classify_plan_needs(run,plan)
        self.assertEqual(blocked['state'],'NEEDS_VERIFICATION')
        self.assertEqual(blocked['needs'][0]['kind'],'CAPABILITY')

    def test_changed_contract_blocks_instead_of_falling_back_to_legacy(self):
        run=captured_run();run['capability_phase_contract']['unknown_operations']='ALLOW'
        with self.assertRaises(ConflictError):phases.verification_role(run,run['result'],run['result']['needs'][1])

    def test_resolution_preserves_predicate_and_builds_an_unlaunched_work_package(self):
        run=captured_run();run.update(revision=755,artifact_digest='a'*64)
        result=phases.control(run);self.assertEqual(len(result['requirements']),2)
        for row in result['requirements']:
            self.assertEqual(row['phase'],'BEFORE_APPLY');self.assertEqual(row['status'],'MISSING_PROOF_PROVIDER')
            self.assertEqual(row['construction_proposal']['state'],'PROPOSED_UNLAUNCHED')
            self.assertEqual(row['construction_proposal']['required_predicate'],row['requirement'].get('predicate') or row['requirement']['reason'])
            self.assertEqual(row['prepare_construction']['parent_id'],run['id'])
            self.assertEqual(row['prepare_construction']['requirement_digest'],digest(row['requirement']))

    def test_available_read_operation_is_not_reported_as_a_missing_executor(self):
        run=captured_run();run['result']['needs']=[{'kind':'CAPABILITY','capability':'read_pinned_file','reason':'Read inputs.'}]
        row=phases.control(run)['requirements'][0]
        self.assertEqual(row['phase'],'BEFORE_WORKER');self.assertEqual(row['status'],'AVAILABLE_NOT_ADMITTED')
        self.assertIsNone(row['construction_proposal'])

    def test_unknown_executor_has_no_implicit_verifier_construction_start(self):
        run=captured_run();run.update(revision=1,artifact_digest='a'*64)
        run['result']['needs']=[{'kind':'CAPABILITY','capability':'remote_deployment','reason':'Needs an executor.'}]
        row=phases.control(run)['requirements'][0]
        self.assertEqual(row['phase'],'BEFORE_WORKER');self.assertIsNone(row['prepare_construction'])

    def test_phase_upgrade_uses_archived_plan_identity_and_does_not_apply_to_unknown_sends(self):
        run=captured_run(False);proof=phases.upgrade_proof(run)
        self.assertEqual(proof['plan_digest'],digest(INCIDENT['plan']))
        self.assertEqual(proof['successor_contract_digest'],digest(phases.contract()))
        for state in ('OUTCOME_UNKNOWN','RUNNING','REVIEW_PENDING','CANCELLED'):
            self.assertIsNone(phases.upgrade_proof({**run,'state':state}))
        self.assertIsNone(phases.upgrade_proof(captured_run()))

    def test_exact_whole_file_envelope_previews_do_not_truncate_sources_or_call_models(self):
        # Use the same framed-worker generation as the production preparation.
        from lion_studio.development_worker_frames import contract
        from lion_studio.development_fleet import WORKER_OUTPUT_POLICY,_frame_inference_contract
        from lion_studio.development_plan_format import PLAN_CODEC_POLICY,plan_codec_contract
        run=captured_run();run.update(worker_output_policy=WORKER_OUTPUT_POLICY,worker_output_contract=contract(proposal_repair=True),
            local_inference_contract=_frame_inference_contract(),plan_codec_policy=PLAN_CODEC_POLICY,plan_codec_contract=plan_codec_contract())
        before=deepcopy(run);rows=phases.preview_worker_envelopes(FleetWorkflow.__new__(FleetWorkflow),run)
        renderer=next(r for r in rows if r['path'].endswith('renderer.js'))
        self.assertEqual(renderer['whole_file'],'REQUIRES_QUALIFIED_RANGES')
        self.assertGreater(renderer['metrics']['characters'],renderer['metrics']['limit_characters'])
        self.assertGreaterEqual(renderer['metrics']['source_characters'],len(run['source_baseline'][renderer['path']]))
        self.assertEqual(run,before)

    def test_empty_file_without_a_replace_adapter_is_reported_without_crashing_preview(self):
        run=captured_run();pin=run['source_pins'][0];run['source_baseline'][pin['path']]=''
        pin.update(bytes=0,sha256=sha256(b'').hexdigest())
        run['execution_capabilities']=capability_registry(run['source_pins'],run['description'],run['source_baseline'])
        row=next(r for r in phases.preview_worker_envelopes(FleetWorkflow.__new__(FleetWorkflow),run) if r['path']==pin['path'])
        self.assertEqual(row['whole_file'],'NO_REPLACE_ADAPTER');self.assertEqual(row['reason'],'EMPTY_FILE_HAS_NO_PATCH_ANCHOR')

    def test_packet_packing_preserves_every_data_character_and_exact_part_receipts(self):
        run=captured_run();run['prompt_language']='LPCL/1.2';run['context_receipt_policy']=CONTEXT_RECEIPT_POLICY
        workflow=FleetWorkflow.__new__(FleetWorkflow)
        data={'source':'\n'.join(INCIDENT['source_baseline'].values()),'description':INCIDENT['description']}
        calls=workflow.sequence_calls(run,'plan','Przygotuj plan.',data,{'type':'object'})
        parts=[prompt_data(c['text'])['fragment'] for c in calls if c['kind']=='context']
        self.assertEqual(''.join(parts),canonical(data))
        for call,part in zip(calls,parts):self.assertEqual(call['part_digest'],sha256(part.encode()).hexdigest())
        self.assertTrue(all(len(c['text'])<=8000 for c in calls))
        self.assertTrue(all(c['transport_preflight']['characters']<=7000 for c in calls))
        old=deepcopy(run);old.pop('capability_phase_contract');old['budget']['packet_characters']=2200
        self.assertLess(len(calls),len(workflow.sequence_calls(old,'plan','Przygotuj plan.',data,{'type':'object'})))

    def test_heavily_escaped_packets_shrink_without_changing_the_transport_ceiling(self):
        run=captured_run();run['prompt_language']='LPCL/1.2';run['context_receipt_policy']=CONTEXT_RECEIPT_POLICY
        data={'source':('\\"\n\t'+'ą')*5000};workflow=FleetWorkflow.__new__(FleetWorkflow)
        calls=workflow.sequence_calls(run,'review','Oceń wynik.',data,{'type':'object'})
        self.assertTrue(all(len(c['text'])<=8000 for c in calls))
        self.assertTrue(all(c['transport_preflight']['characters']<=7000 for c in calls))
        self.assertEqual(''.join(prompt_data(c['text'])['fragment'] for c in calls if c['kind']=='context'),canonical(data))
        self.assertEqual(run['budget']['packet_characters'],5000)

    def test_oversized_final_instruction_is_not_hidden_by_smaller_context_packets(self):
        run=captured_run();run['prompt_language']='LPCL/1.2'
        with self.assertRaisesRegex(ValueError,'FINAL_COMPILED_PROMPT_BUDGET'):
            FleetWorkflow.__new__(FleetWorkflow).sequence_calls(run,'plan','x'*8100,{'x':'data'},{'type':'object'})


if __name__=='__main__':unittest.main()
