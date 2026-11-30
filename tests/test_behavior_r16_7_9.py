"""Real rejected postimages and bounded checker behavior, independent of models."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import unittest

from lion_studio import development_behavior as behavior
from lion_studio import development_behavior_legacy as legacy

FIXTURE=json.loads((Path(__file__).parent/'fixtures/launcher_rejected_r16_7_9.json').read_text(encoding='utf-8'))

class BehaviorV2Tests(unittest.TestCase):
    def setUp(self):
        self.before=FIXTURE['before'];self.first=FIXTURE['first'];self.second=FIXTURE['second']
        self.good=self.second.replace('    try:', '    outcome = "SUCCESS"\n    try:',1)
    def run_for(self,code,**extra):
        return {'description':'Po zastopowaniu programu wyświetl jego statystyki i czas wykonania',
            'repair_policy':'FINITE_REVIEW_REPAIR_V2','source_baseline':{'run_studio.py':self.before},
            'candidate_changes':[{'path':'run_studio.py','content':code}],**extra}
    def check(self,code):return behavior.verify_behavior(self.run_for(code))
    def test_first_actual_candidate_executes_and_reveals_wrong_exception_outcomes(self):
        result=self.check(self.first)
        self.assertEqual(result['status'],'FAIL');self.assertTrue(result['required']);self.assertEqual(len(result['cases']),9)
        failed={r['case'] for r in result['cases'] if r['status']=='FAIL'}
        self.assertEqual(failed,{'SystemExit(1)','SystemExit(2)','SystemExit(message)','KeyboardInterrupt','Exception'})
        case=next(r for r in result['cases'] if r['case']=='KeyboardInterrupt')
        self.assertEqual(case['observed']['outcome'],'SUCCESS');self.assertEqual(case['expected']['outcome'],'INTERRUPTED')
        self.assertTrue(case['observed']['exception']['same_instance'])
    def test_second_actual_candidate_reports_exact_undefined_outcome_counterexample(self):
        result=self.check(self.second)
        self.assertEqual(result['status'],'FAIL');self.assertEqual(len(result['cases']),9)
        failed=[r for r in result['cases'] if r['status']=='FAIL']
        self.assertEqual({r['case'] for r in failed},{'normal return','argv override'})
        for row in failed:
            self.assertEqual(row['observed']['exception']['type'],'NameError');self.assertEqual(row['observed']['stdout'],'')
            self.assertIn('outcome',row['observed']['exception']['message']);self.assertIsInstance(row['line'],int)
    def test_correct_monotonic_and_membership_variant_passes_all_cases(self):
        result=self.check(self.good)
        self.assertEqual(result['status'],'PASS',result['findings']);self.assertEqual(len(result['cases']),9)
        for row in result['cases']:
            self.assertEqual(row['observed']['duration'],row['expected']['duration']);self.assertEqual(row['observed']['lines'],1)
        override=result['cases'][-1]
        self.assertEqual(override['observed']['argv'],[['--port','18765','--port','18766','--fixture']])
    def test_perf_counter_direct_import_round_and_float_are_supported(self):
        code=self.good.replace('import time','from time import perf_counter').replace('time.monotonic()','perf_counter()')
        code=code.replace('duration = perf_counter() - start','duration = round(float(perf_counter() - start), 6)')
        self.assertEqual(self.check(code)['status'],'PASS')
    def test_notin_comparison_can_express_success_condition(self):
        code=self.good.replace('if e.code in (None, 0):\n            outcome = "SUCCESS"\n        elif e.code == 2:\n            outcome = "FAILED"\n        else:\n            outcome = "FAILED"','if e.code not in (None, 0):\n            outcome = "FAILED"\n        else:\n            outcome = "SUCCESS"')
        self.assertEqual(self.check(code)['status'],'PASS')
    def test_hardcoded_duration_is_never_tested_as_truthful(self):
        code=self.good.replace('duration = time.monotonic() - start','duration = 0.0')
        result=self.check(code);self.assertEqual(result['status'],'FAIL')
        self.assertTrue(all(r['observed']['duration']==0 for r in result['cases']))
        self.assertTrue(all('elapsed clock time' in ' '.join(r['violations']) for r in result['cases']))
    def test_additional_or_missing_prints_and_wrong_argv_fail(self):
        samples=[self.good+'    print("extra")\n',self.good.replace('*sys.argv[1:]','"--changed"'),
            self.good.replace('        print(f"duration_seconds={duration:.6f} outcome={outcome}")','        pass')]
        for sample in samples:
            with self.subTest(sample=sample[-80:]):self.assertEqual(self.check(sample)['status'],'FAIL')
    def test_exception_identity_must_survive(self):
        code=self.good.replace('        raise\n    except KeyboardInterrupt:', '        raise SystemExit(e.code)\n    except KeyboardInterrupt:',1)
        result=self.check(code);self.assertEqual(result['status'],'FAIL')
        row=next(r for r in result['cases'] if r['case']=='SystemExit(2)');self.assertFalse(row['observed']['exception']['same_instance'])
    def test_unsupported_code_is_unavailable_with_no_effects(self):
        with __import__('tempfile').TemporaryDirectory() as t:
            marker=Path(t)/'never-created'
            code=self.good.replace('    import time','    import time\n    open('+repr(str(marker))+', "w")')
            result=self.check(code)
            self.assertEqual(result['status'],'UNAVAILABLE');self.assertTrue(result['required']);self.assertEqual(result['cases'],[])
            self.assertFalse(marker.exists());self.assertIsInstance(result['location']['line'],int)
        code=self.good.replace('    import time','    import time\n    for x in range(3):\n        pass')
        self.assertEqual(self.check(code)['status'],'UNAVAILABLE')
    def test_value_and_format_budgets_prevent_unbounded_allocations(self):
        for statement in ['x = '+('9'*400),'x = "x" * 1000000000','x = []\n    x = [x, x]\n'*10,'print(f"{1:999999999999f}")']:
            code=self.good.replace('    import time','    import time\n    '+statement)
            self.assertIn(self.check(code)['status'],{'UNAVAILABLE','FAIL'})
    def test_required_check_survives_unchanged_launcher_and_blocks_approval(self):
        from lion_studio.development_fleet import FleetWorkflow
        from lion_studio.store import digest,ConflictError
        run=self.run_for(self.good);run.update(id='required-overlay',planning_data={'trusted_behavior_contract':behavior.CONTRACT})
        run['source_baseline']['core.py']='VALUE=1\n'
        run['candidate_changes']=[{'path':'core.py','content':'VALUE=2\n'}]
        evidence=behavior.verify_behavior(run)
        self.assertTrue(evidence['required']);self.assertEqual(evidence['status'],'FAIL')
        data={'behavior_evidence':evidence};run['review_package']={'data':data,'digest':digest(data)}
        run['saas_review']={'schema':'lion.source-worker-review/v1','request_id':run['id'],'review_digest':digest(data),
            'verdict':'APPROVE','summary':'OK','findings':[],'unverified':[]}
        with self.assertRaisesRegex(ConflictError,'BEHAVIOR_EVIDENCE_REQUIRED'):FleetWorkflow.require_review(run)
        # Existing valid launcher behavior can satisfy a wider candidate's
        # acceptance condition without forcing an unrelated launcher write.
        run['source_baseline']['run_studio.py']=self.good
        evidence=behavior.verify_behavior(run)
        self.assertTrue(evidence['required']);self.assertEqual(evidence['status'],'PASS',evidence['findings'])
    def test_declared_required_check_without_pinned_baseline_is_unavailable(self):
        run=self.run_for(self.good);run['source_baseline'].pop('run_studio.py')
        run['planning_data']={'trusted_behavior_contract':behavior.CONTRACT}
        result=behavior.verify_behavior(run)
        self.assertEqual(result['status'],'UNAVAILABLE');self.assertTrue(result['required'])

    def test_import_facade_does_not_implicitly_declare_process_launcher_checks(self):
        run=self.run_for(self.good);run['source_baseline']={'run_studio.py':'from execution_stats import summarize_stats\n','execution_stats.py':'def summarize_stats(tasks): return len(tasks)\n'}
        run['candidate_changes']=[{'path':'execution_stats.py','content':'def summarize_stats(tasks): return {"tasks_total": len(tasks)}\n'}]
        result=behavior.verify_behavior(run)
        self.assertEqual(result['status'],'NOT_RUN');self.assertFalse(result['required'])
        run['planning_data']={'trusted_behavior_contract':behavior.CONTRACT}
        result=behavior.verify_behavior(run)
        self.assertEqual(result['status'],'UNAVAILABLE');self.assertTrue(result['required'])

    def test_legacy_observation_is_byte_exact(self):
        run=self.run_for(self.second,repair_policy='FINITE_REVIEW_REPAIR_V1')
        self.assertEqual(behavior.verify_behavior(run),legacy.verify_behavior(run))
        self.assertEqual(behavior.verify_behavior(run)['policy'],'LAUNCHER_STATS_STUB_CASES_V1')
    def test_generic_code_is_not_claimed_to_have_behavior_tests(self):
        run=self.run_for(self.good);run['description']='Dodaj komentarz'
        result=behavior.verify_behavior(run)
        self.assertEqual(result['status'],'NOT_RUN');self.assertFalse(result['required'])

if __name__=='__main__':unittest.main()
