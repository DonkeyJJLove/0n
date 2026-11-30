"""I69 stall on new source material; private pure control tests, no replay."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import time
import unittest
from unittest.mock import Mock

from lion_studio import problem_cognitive_material as material
from lion_studio import problem_spans as spans
from lion_studio.problem_solving import ProblemSolving
from lion_studio.store import digest


class MaterialHandoffTests(unittest.TestCase):
    def actual(self):
        raw=(Path(__file__).parent/'fixtures/problem_material_handoff_i69.json').read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),'e7c3325c75c22333c67cb647607f7778853b905f28014b3cd147d85d88c17a3f')
        return json.loads(raw)

    def state(self):
        state=deepcopy(self.actual()['state'])
        # Only a private clock for this pure method invocation. The archived
        # mission and its original deadline are never loaded into a service.
        state['deadline_unix']=time.time()+300
        first=deepcopy(state)
        css='src/lion_studio/web/scene-controls.css'
        first['observations']=[row for row in first['observations']
            if row['result'].get('path')!=css]
        state['cognitive_handoffs'][0]['material_basis']=material.basis(first)
        return state

    def owner(self):
        owner=object.__new__(ProblemSolving);owner._event=Mock()
        return owner

    def restall(self,state):
        state.update(state='DEFERRED',stalls=3,defer={'reason':'OBSERVATIONS_DID_NOT_REDUCE_UNCERTAINTY'})

    def fact(self,row):
        row['fact_digest']=digest({'operation':row['operation']['capability'],
            'arguments':row['operation']['arguments'],'result':row['result'],
            'observer':row['observer'],'ancestry':row.get('ancestry',[])})
        return row

    def test_actual_new_css_acquisition_has_a_different_material_basis(self):
        state=self.state()
        self.assertNotEqual(state['cognitive_handoffs'][0]['material_basis'],material.basis(state))
        css=next(row for row in state['observations'] if row['result'].get('path','').endswith('scene-controls.css'))
        self.assertGreater(css['knowledge_acquisition']['new_units'],6000)

    def test_new_material_allows_a_second_perspective_with_original_budget_and_history(self):
        state=self.state();before=deepcopy(state);owner=self.owner()
        owner._known_stall_handoff(state)
        self.assertEqual(state['state'],'REASONING');self.assertEqual(state['reasoning_provider'],'SAAS')
        self.assertEqual(len(state['cognitive_handoffs']),2)
        self.assertEqual(state['cognitive_handoffs'][0],before['cognitive_handoffs'][0])
        self.assertFalse(state['cognitive_handoffs'][-1]['independent_evidence'])
        for key in ('budget','deadline_unix','step','model_calls','observations','artifacts','source_effect','goal_verified','program'):
            self.assertEqual(state[key],before[key],key)
        self.assertEqual(state['source_effect'],'NONE');self.assertEqual(state['artifacts'],{})

    def test_another_stall_on_identical_material_does_not_rotate_forever(self):
        state=self.state();owner=self.owner();owner._known_stall_handoff(state)
        self.restall(state);before=deepcopy(state);owner._known_stall_handoff(state)
        self.assertEqual(state,before)

    def test_repeated_source_receipt_alias_does_not_create_new_material(self):
        state=self.state();before=material.basis(state)
        row=deepcopy(next(row for row in state['observations'] if row['operation']['capability']=='source.read'))
        row['id']='fresh-receipt-id';row['observed_at']='different-clock'
        state['observations'].append(row)
        self.assertEqual(material.basis(state),before)

    def test_plan_rewording_opinions_and_operational_ledger_metadata_are_not_material(self):
        state=self.state();before=material.basis(state)
        state['goal_agenda']['obligations'][0]['description']='Another model wording.'
        state['knowledge_ledger']['acquired_units']+=100000
        state['cognitive_handoffs'][0]['cause']['missing']='new wrapper id'
        row=deepcopy(state['observations'][-1]);row['result']['reason']='A different failed patch';self.fact(row)
        state['observations'].append(row)
        self.assertEqual(material.basis(state),before)

    def test_stale_tampered_and_model_claimed_source_windows_do_not_buy_a_handoff(self):
        state=self.state();css='src/lion_studio/web/scene-controls.css'
        source=next(row for row in state['observations'] if row['result'].get('path')==css)
        state['observations']=[row for row in state['observations'] if row is not source]
        before=material.basis(state)
        for kind in ('fact','model','pin'):
            private=deepcopy(state);row=deepcopy(source)
            if kind=='fact':row['fact_digest']='0'*64
            elif kind=='model':row['observer']='model:SAAS';row['epistemic_class']='INFER';self.fact(row)
            else:private['source_pins'][css]='0'*64
            private['observations'].append(row)
            with self.subTest(kind=kind):self.assertEqual(material.basis(private),before)

    def checked(self):
        state=self.state();artifact={'id':'implementation','kind':'SOURCE_CHANGES','value':{'changes':[]}}
        state['artifacts']={'implementation':artifact}
        row={'id':'controlled-check','operation':{'capability':'source.check','arguments':{'artifact_id':'implementation'}},
            'observer':'deterministic:source.check','epistemic_class':'OBS','ancestry':[],
            'result':{'status':'FAIL','artifact_id':'implementation','artifact_digest':digest(artifact),
                'behavior':{'status':'FAIL','cases':[{'case':'measured','status':'FAIL','observed':{'value':3}}]}}}
        self.fact(row)
        return state,row

    def test_current_observed_case_changes_material_but_receipt_directories_do_not(self):
        state,row=self.checked();before=material.basis(state);state['observations'].append(row)
        first=material.basis(state);self.assertNotEqual(first,before)
        alias=deepcopy(row);alias['id']='another-check-receipt'
        alias['result']['behavior']['execution_directory']='another-temporary-directory';self.fact(alias)
        state['observations'].append(alias);self.assertEqual(material.basis(state),first)
        alias=deepcopy(row);alias['result']['behavior']['cases'][0]['observed']['value']=4;self.fact(alias)
        state['observations'].append(alias);self.assertNotEqual(material.basis(state),first)

    def test_unbound_or_inferred_check_cannot_supply_fresh_material(self):
        state,row=self.checked();before=material.basis(state)
        for kind in ('fact','artifact','model'):
            private=deepcopy(state);test=deepcopy(row)
            if kind=='fact':test['fact_digest']='0'*64
            elif kind=='artifact':test['result']['artifact_digest']='0'*64;self.fact(test)
            else:test['epistemic_class']='INFER'
            private['observations'].append(test)
            with self.subTest(kind=kind):self.assertEqual(material.basis(private),before)

    def test_global_limits_unresolved_calls_and_pending_effects_still_stop(self):
        for boundary in ('steps','calls','time','active','pending','unknown'):
            state=self.state()
            if boundary=='steps':state['step']=state['budget']['max_steps']
            elif boundary=='calls':state['model_calls']=state['budget']['max_model_calls']
            elif boundary=='time':state['deadline_unix']=time.time()-1
            elif boundary=='active':state['active_call']='unresolved-existing-call'
            elif boundary=='pending':state['pending']={'id':'unsettled-effect'}
            else:state['state']='OUTCOME_UNKNOWN'
            before=deepcopy(state);self.owner()._known_stall_handoff(state)
            with self.subTest(boundary=boundary):self.assertEqual(state,before)

    def test_legacy_handoff_without_material_binding_stays_terminal(self):
        state=self.state();state['cognitive_handoffs'][0].pop('material_basis')
        before=deepcopy(state);self.owner()._known_stall_handoff(state);self.assertEqual(state,before)

    def test_legacy_program_keeps_one_handoff_even_with_new_material(self):
        state=self.state();state.pop('coordination_policy')
        before=deepcopy(state);self.owner()._known_stall_handoff(state);self.assertEqual(state,before)

    def test_rejected_literal_is_available_for_repair_and_never_automatically_applied(self):
        attempt=self.actual()['worker_attempt'];files=deepcopy(attempt['worker_binding']['files'])
        before=deepcopy(files);answer=json.loads(attempt['answer'])
        with self.assertRaises(spans.SpanBindingError) as caught:spans.resolve_literal(answer,files)
        self.assertEqual(caught.exception.diagnostic['rejected_match'],answer['edits'][0]['match'])
        self.assertEqual(caught.exception.diagnostic['captured_match_offsets'],[])
        self.assertEqual(files,before)


if __name__=='__main__':unittest.main()
