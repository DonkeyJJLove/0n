"""Real mission/HTTP owners; controlled models and isolated source roots only."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from lion_studio import development_capability_phases as phases
from lion_studio.development_worker import intent_digest
from lion_studio.store import ConflictError,digest
import test_task_interpretation_flow_r16_9_17 as harness


class CapabilityPhaseFlowTests(unittest.TestCase):
    for _name in ('setUp','invoke','wait_for','base_setup','finish_jobs','local','provider','start',
                  'read_until','worker_plan','route_invocations','reopen_real','outline_until_stopped','prepare_subject'):
        locals()[_name]=getattr(harness.TaskInterpretationFlowTests,_name)
    del _name

    def plan(self,prepared, *, static=False):
        path=next(p for p in self.before if p.endswith('.css'))
        return {'schema':'lion.fleet-implementation-plan/v2','title':'Kandydat przed dowodem',
            'summary':'Worker przygotowuje podwojenie; test zachowania pozostaje obowiązkiem odbioru.',
            'steps':[{'id':'s1','title':'Podwojenie','description':'Przygotuj ograniczony kandydat.',
                'target_refs':['source:'+path],'source_refs':[path],'depends_on':[],'verification':['Sprawdź niezależnie.']}],
            'changes':[],'unknowns':[],'needs':[{'kind':'CAPABILITY','capability':'run_generated_tests','reason':'Brak testera dynamicznego.'},
                {'kind':'VERIFICATION','predicate':'Pełny cel działa w UI.','reason':'Wymagany niezależny dowód.'}],
            'worker_tasks':[{'id':'w1','drone_id':'drone:builder-01','depends_on':[],
                'order':{'schema':'lion.source-worker-order/v1','request_id':prepared['id'],'intent_digest':intent_digest(prepared),
                    'worker_ref':'worker.source.local','instruction':'Podwój width:166px do width:332px.','source_refs':[path],
                    'verification':['Zachowaj składnię i poczekaj na dowód UI.']},
                'source_requirements':[{'kind':'INPUT_FILE','path':path,'sha256':sha256(self.before[path].encode()).hexdigest(),'reason':'Pełne małe źródło.'}]}]}

    def stopped(self,identifier='phase-run',legacy=False):
        if legacy:
            with patch('lion_studio.development_capability_phases.contract',return_value=None):
                prepared=self.prepare_subject(identifier,answer=1,small=True)
        else:prepared=self.prepare_subject(identifier,answer=1,small=True)
        self.start(prepared);ready=self.outline_until_stopped(prepared)
        self.assertEqual(ready['state'],'OUTLINE_READY',ready.get('reason'))
        self.owner.plan_factory=lambda data:self.plan(prepared)
        self.service.ensure_provider=lambda:self.provider_calls.append('SAAS_EXPLICIT_START') or {'state':'CONTROLLED_READY'}
        self.start(ready)
        return self.read_until(ready['id'],{'NEEDS_CAPABILITY','NEEDS_VERIFICATION','WORKER_FAILED','REJECTED','BLOCKED','OUTCOME_UNKNOWN'})

    def test_available_worker_proposes_candidate_while_missing_verifier_prevents_apply(self):
        run=self.stopped()
        self.assertEqual(run['state'],'NEEDS_VERIFICATION',run.get('reason'))
        self.assertTrue(run['candidate_changes']);self.assertEqual(run['tasks']['w1']['state'],'PROPOSED')
        self.assertEqual(run['plan_requirements']['before_worker'],[])
        self.assertEqual(len(run['plan_requirements']['before_apply']),2)
        missing=run['review_package']['data']['plan_verification']['obligations']
        self.assertEqual(len(missing),2);self.assertTrue(all(r['status']=='UNAVAILABLE' for r in missing))
        self.assertEqual(len(self.http_model_calls),2);self.assertEqual(self.provider_calls,['SAAS_EXPLICIT_START'])
        for index,call in enumerate(run['sequence']['calls']):
            exchange=self.broker.get('request-'+run['id']+'-fleet-'+run['sequence']['kind']+'-'+str(index))
            self.assertEqual(call['transport_preflight']['compiled_sha256'],exchange['canonical_sent_message_sha256'])
            self.assertEqual(call['transport_preflight']['characters'],len(exchange['payload']))
            self.assertLessEqual(len(exchange['payload']),7000)
        for path,text in self.before.items():self.assertEqual((self.root/path).read_bytes(),text.encode())
        self.reopen_real();observed=self.service.observe(run['id'])['run']
        self.assertEqual(observed['candidate_changes'],run['candidate_changes']);self.assertEqual(len(self.http_model_calls),2)
        self.assertFalse(observed['verification_control']['can_prepare'])

    def test_preparation_exposes_actual_whole_file_limit_before_saas_plans_tasks(self):
        prepared=self.prepare_subject('whole-file-feasibility',answer=1)
        rows=prepared['worker_envelope_preview'];renderer=next(r for r in rows if r['path'].endswith('renderer.js'))
        self.assertEqual(renderer['whole_file'],'REQUIRES_QUALIFIED_RANGES')
        self.assertGreater(renderer['metrics']['characters'],renderer['metrics']['limit_characters'])
        self.assertEqual(prepared['planning_data']['capability_phases']['worker_envelopes'],rows)
        self.assertIn('READ_RANGE',prepared['planning_data']['task_interpretation_rules'])
        self.assertEqual(prepared['budget']['packet_characters'],5000)
        self.assertEqual(self.http_model_calls,[]);self.assertEqual(self.provider_calls,[])
        for path,text in self.before.items():self.assertEqual((self.root/path).read_bytes(),text.encode())

    def test_a_genuinely_missing_executor_still_blocks_before_any_worker_inference(self):
        original=self.plan
        def plan(prepared):
            value=original(prepared);value['needs'].append({'kind':'CAPABILITY','capability':'remote_deployment','reason':'Unavailable executor.'})
            return value
        self.plan=plan;run=self.stopped('unknown-executor')
        self.assertEqual(run['state'],'NEEDS_CAPABILITY',run.get('reason'))
        self.assertEqual(len(self.http_model_calls),1);self.assertFalse(run.get('candidate_changes'))
        row=next(r for r in run['capability_control']['requirements'] if r['requirement'].get('capability')=='remote_deployment')
        self.assertEqual(row['phase'],'BEFORE_WORKER');self.assertIsNone(row['prepare_construction'])

    def test_old_blocked_plan_prepares_one_new_phase_program_and_preserves_history(self):
        old=self.stopped('old-phase-capability',legacy=True)
        self.assertEqual(old['state'],'NEEDS_CAPABILITY',old.get('reason'))
        self.assertTrue(old['outline_control']['successor']['allowed'])
        before=deepcopy(self.service._load(old['id'])['payload']);calls=len(self.http_model_calls);sends=len(self.owner.chats)
        body={'id':'new-phase-program','execution_mode':'IMPLEMENT','description':old['description'],'ref':old['reference'],
            'predecessor_id':old['id'],'planning_strategy':'DECOMPOSE_REQUIRED_CONTEXT',
            'source_selection':[{'path':p['path'],'sha256':p['sha256']} for p in old['source_pins']]}
        new=self.service.prepare(body)['run'];self.assertEqual(new['state'],'PREPARED',new.get('reason'))
        self.assertEqual(new['capability_phase_contract'],phases.contract());self.assertEqual(new['source_pins'],old['source_pins'])
        self.assertEqual(new['description'],old['description']);self.assertEqual(self.service._load(old['id'])['payload'],before)
        self.assertEqual(len(self.http_model_calls),calls);self.assertEqual(len(self.owner.chats),sends)
        duplicate=self.service.prepare({**body,'id':'duplicate-phase-program'})['run']
        self.assertEqual(duplicate['state'],'DEFERRED');self.assertEqual(duplicate['defer']['reason'],'NO_NEW_EVIDENCE')

    def construction_parent(self):
        parent=self.stopped('construction-parent',legacy=True)
        self.assertEqual(parent['state'],'NEEDS_CAPABILITY')
        source=Path(__file__).resolve().parents[1]
        for name in ('src/lion_studio/development_verification.py','src/lion_studio/development_capabilities.py',
                     'src/lion_studio/development_capability_phases.py','tests/test_verification_bindings_r16_9_7.py'):
            path=self.root/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes((source/name).read_bytes())
        row=next(r for r in parent['capability_control']['requirements'] if r['requirement'].get('capability')=='run_generated_tests')
        return parent,row['prepare_construction']

    def test_capability_endpoint_prepares_real_source_bound_build_program_without_model_start(self):
        parent,body=self.construction_parent();before=deepcopy(self.service._load(parent['id'])['payload'])
        calls=len(self.http_model_calls);sends=len(self.owner.chats)
        child=self.service.post_api('capability/prepare',body)['run']
        self.assertEqual(child['state'],'PREPARED',child.get('reason'));self.assertNotEqual(child['id'],parent['id'])
        self.assertEqual(child['context']['capability_origin']['parent_id'],parent['id'])
        self.assertEqual(child['context']['capability_origin']['requirement_digest'],body['requirement_digest'])
        self.assertEqual(child['subject_ref'],parent['subject_ref']);self.assertEqual(child['capability_phase_contract'],phases.contract())
        self.assertGreater(len(child['source_pins']),len(parent['source_pins']))
        self.assertFalse({p['path'] for p in child['source_pins']}&{p['path'] for p in parent['source_pins']})
        self.assertEqual(child['planning_data']['capability_construction']['origin']['target_source_pins'],parent['source_pins'])
        self.assertFalse(child['progress']['activated']);self.assertEqual(self.service._load(parent['id'])['payload'],before)
        repeated=self.service.post_api('capability/prepare',body)['run'];self.assertEqual(repeated['id'],child['id'])
        self.assertEqual(len(self.http_model_calls),calls);self.assertEqual(len(self.owner.chats),sends)
        self.reopen_real();self.assertEqual(self.service.get(child['id'])['run']['program'],child['program'])

    def test_construction_rejects_stale_parent_substituted_need_and_extra_effect_fields_before_reads(self):
        parent,body=self.construction_parent()
        for changed in ({**body,'expected_parent_digest':'f'*64},{**body,'requirement_digest':'f'*64},
                        {**body,'expected_parent_revision':body['expected_parent_revision']+1},{**body,'command':'execute'}):
            with patch.object(self.service.source,'read',side_effect=AssertionError('No source read permitted')):
                with self.assertRaises((ConflictError,ValueError)):self.service.post_api('capability/prepare',changed)

    def test_phase_contract_or_feasibility_projection_drift_stops_before_inference(self):
        for key in ('capability_phase_contract','worker_envelope_preview'):
            run=self.prepare_subject('phase-drift-'+key,answer=1,small=True)
            record=self.service._load(run['id']);changed=deepcopy(record['payload']);changed.pop(key)
            self.service.registry.put({**record,'payload':changed},record['revision'])
            with self.assertRaises(ConflictError):self.start(run)
            self.assertEqual(self.http_model_calls,[]);self.assertEqual(self.provider_calls,[])


if __name__=='__main__':unittest.main()
