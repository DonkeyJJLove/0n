"""Checker selection/currentness and subprocess protocol; no fake native claim."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import development_cad_verification as cad
from lion_studio import development_verification as verification
from lion_studio.development_verification_continuation import _projection, _criteria
from lion_studio.development_capability_phases import contract
from lion_studio.development_coordination import normalize_needs
from lion_studio.development_plan_requirements import split_needs
from lion_studio.development_fleet import FleetWorkflow
from lion_studio.store import ConflictError, digest

ROOT = Path(__file__).resolve().parents[1]


def provider():
    return {'id': cad.POLICY, 'kind': 'BEHAVIOR', 'paths': list(cad.PATHS),
        'scope': cad.CONTRACT['scope'], 'contract': deepcopy(cad.CONTRACT), 'engine_policy': cad.POLICY,
        'implementation_sha256': {n: sha256((cad.DATA/n).read_bytes()).hexdigest() for n in cad.ASSETS},
        'engine_sha256': cad.ENGINE_SHA256}


def fixture():
    files = {p: (ROOT/p).read_text(encoding='utf-8') for p in cad.PATHS}
    pins = [{'path': p, 'sha256': sha256(t.encode()).hexdigest()} for p,t in files.items()]
    plan = {'worker_tasks': [{'order': {'source_refs': [cad.CSS]}}], 'needs': [
        {'kind': 'VERIFICATION', 'reason': 'Measure the layout', 'predicate': 'Two times the expanded width'},
        {'kind': 'CAPABILITY', 'capability': 'run_generated_tests', 'reason': 'Run bounded tests'},
        {'kind': 'CAPABILITY', 'capability': 'generic_behavioral_runner', 'reason': 'Observe interactions'}]}
    run = {'id': 'saved-cad', 'state': 'NEEDS_VERIFICATION', 'description': 'Make the manipulator wider',
        'source_pins': pins, 'source_baseline': files, 'result': plan, 'planning_data': {},
        'execution_capabilities': {'registered_behavioral_runners': []},
        'capability_phase_contract': contract(), 'plan_requirements_policy': 'STAGED_PLAN_REQUIREMENTS_V1',
        'repair_policy': 'FINITE_REVIEW_REPAIR_V2', 'verification_binding_policy': verification.POLICY,
        'candidate_changes': [{'path': cad.CSS, 'expected_sha256': pins[0]['sha256'],
            'content': files[cad.CSS].replace('width:166px', 'width:332px', 1)}],
        'change_bundle': {'artifact_digest': 'b'*64}}
    split_needs(run, plan, normalize_needs(plan['needs'], run))
    return run


def selection(run):
    return {'provider_digest': digest(provider()), 'need_ids': [n['need_id'] for n in run['plan_requirements']['before_apply']],
        'specification': {'provider': cad.POLICY, 'width_ratio': 2}}


class CADVerificationTests(unittest.TestCase):
    def setUp(self):
        self.owner = patch.object(cad, 'provider', side_effect=provider)
        self.owner.start(); self.addCleanup(self.owner.stop)

    def test_missing_proof_is_not_closed_by_availability_or_model_capability_names(self):
        run=fixture(); verification.bind(run, run['result'])
        self.assertEqual({n['status'] for n in run['verification_bindings']['bindings']}, {'UNAVAILABLE'})
        self.assertNotIn('selected_behavior_contract', run)
        self.assertFalse(run['execution_capabilities'].get('run_generated_tests', False))

    def test_explicit_selection_binds_each_unchanged_requirement_without_changing_plan(self):
        parent=fixture(); before=deepcopy(parent); picked=selection(parent)
        child=_projection(parent, picked)
        self.assertEqual(parent, before); self.assertEqual(child['result'], parent['result'])
        self.assertEqual(child['source_pins'], parent['source_pins'])
        self.assertEqual(child['candidate_changes'], parent['candidate_changes'])
        bindings=child['verification_bindings']['bindings']
        self.assertEqual(len(bindings), 3)
        self.assertTrue(all(b['selection']=='EXPLICIT_CHECKER_SELECTION' and b['status']=='BOUND' for b in bindings))
        self.assertEqual(child['selected_behavior_contract'], cad.CONTRACT)
        self.assertNotIn('cad_verification_receipt', child)

    def test_selection_rejects_unknown_obligations_provider_drift_and_executable_test_data(self):
        run=fixture(); good=selection(run)
        for key,value in [('need_ids',['unknown']),('provider_digest','0'*64),('command','cmd.exe')]:
            wrong={**deepcopy(good),key:value}
            with self.subTest(key=key), self.assertRaises((ValueError,ConflictError)):cad.extension(run,wrong)
        for ratio in [True,0,9,float('nan'),float('inf'),'2']:
            with self.subTest(ratio=str(ratio)),self.assertRaises(ValueError):cad.specification({'provider':cad.POLICY,'width_ratio':ratio})
        self.assertEqual(cad.specification({'provider':cad.POLICY,'width_ratio':None})['width_ratio'],None)

    def test_foreign_changes_and_missing_pins_cannot_run_through_cad_contract(self):
        run=fixture();run['candidate_changes'].append({'path':'other.js','content':'alert(1)'})
        with self.assertRaisesRegex(ValueError,'OUTSIDE_CAD_SCOPE'):cad.extension(run,selection(run))
        run=fixture();run['source_pins'].pop()
        with self.assertRaisesRegex(ValueError,'MISSING_PINS'):cad.extension(run,selection(run))

    def test_native_protocol_receipt_is_exact_readback_and_not_a_second_execution(self):
        run=_projection(fixture(),selection(fixture()))
        with tempfile.TemporaryDirectory() as directory:
            binary=Path(directory)/'engine';binary.write_bytes(b'controlled engine protocol')
            pin=sha256(binary.read_bytes()).hexdigest();calls=[]
            def execute(args,**kwargs):
                calls.append((args,kwargs));stage=Path(kwargs['cwd'])
                payload=json.loads((stage/'input.json').read_text())
                self.assertEqual(payload['candidate'][cad.CSS],run['candidate_changes'][0]['content'])
                self.assertEqual(payload['baseline'][cad.CSS],run['source_baseline'][cad.CSS])
                self.assertNotIn('NODE_OPTIONS',kwargs['env']);self.assertNotIn('ELECTRON_RUN_AS_NODE',kwargs['env'])
                value={'schema':'lion.cad-browser-result/v1','status':'PASS',
                    'cases':[{'case':n,'status':'PASS'} for n in [*cad.CASE_IDS,'desktop_width_ratio']],
                    'renderer_hidden':True,'sandbox':True,'temporary_profile':True,'external_network_allowed':False}
                (stage/'result.json').write_text(json.dumps(value));return SimpleNamespace(returncode=0)
            with patch.object(cad,'ENGINE',binary),patch.object(cad,'ENGINE_SHA256',pin),patch.object(subprocess,'CREATE_NO_WINDOW',0,create=True),patch.object(cad.subprocess,'run',side_effect=execute),patch.dict('os.environ',{'NODE_OPTIONS':'untrusted','ELECTRON_RUN_AS_NODE':'1'}):
                run=_projection(fixture(),selection(fixture()))
                first=cad.verify(run);self.assertEqual(first['status'],'PASS')
                self.assertEqual(cad.verify(run),first);self.assertEqual(len(calls),1)
                proof=verification.evidence(run,first);self.assertFalse(proof['unresolved'])
                self.assertEqual(len(calls),1)
                run['cad_verification_receipt']['observation']['cases'][0]['status']='FAIL'
                with self.assertRaisesRegex(ConflictError,'RECEIPT_CHANGED'):cad.verify(run)

    def test_candidate_checker_specification_and_asset_drift_invalidate_cached_proof(self):
        base=fixture();run=_projection(base,selection(base))
        altered=deepcopy(run);altered['candidate_changes'][0]['content']+='\n/* drift */'
        with self.assertRaisesRegex(ConflictError,'EXTENSION_CHANGED'):verification.catalog(altered)
        altered=provider();altered['implementation_sha256'][cad.ASSETS[0]]='f'*64
        with patch.object(cad,'provider',return_value=altered):
            with self.assertRaisesRegex(ConflictError,'EXTENSION_CHANGED'):verification.catalog(run)

    def test_partial_selection_preserves_unavailable_obligations(self):
        parent=fixture();pick=selection(parent);pick['need_ids']=pick['need_ids'][:1]
        run=_projection(parent,pick)
        self.assertEqual(sum(n['status']=='UNAVAILABLE' for n in run['verification_bindings']['bindings']),2)

    def test_diff_does_not_claim_css_syntax_was_checked(self):
        run=fixture();run['source_baseline'][cad.CSS]+='\n/* '+('x'*5000)+' */'
        row=FleetWorkflow.review_file(run,run['candidate_changes'][0])
        self.assertNotIn('SYNTAX_CHECKED',row['qualification'])
        self.assertIn('CHECK_RESULTS_ARE_REPORTED_SEPARATELY',row['qualification'])


if __name__=='__main__':unittest.main()
