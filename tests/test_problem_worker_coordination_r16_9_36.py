"""Regressions from actual needs ignored by the mixed coordinator.

No response or target implementation is supplied to a production model.
These cases test input scope, real routing and literal transport retention.
"""
from copy import deepcopy
import json
import unittest

import test_problem_decision_carrier_r16_9_33 as fixtures
from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_worker as worker, problem_prompt_view as views
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_context import roots
from lion_studio.problem_tools import action_response_schema
from lion_studio.communication_contracts import pointer


class WorkerCoordinationTests(unittest.TestCase):
    def start(self):
        helper=fixtures.DecisionCarrierTests('runTest');self.addCleanup(helper.doCleanups)
        fixture,service,models,run=helper.start()
        helper.plan(run,reviewed=True)
        return fixture,service,models,run

    def order(self,run):
        row=run['goal_agenda']['obligations'][0]
        return {'capability':'source.worker','arguments':{'artifact_id':row['artifact_id'],
            'obligation_id':row['id'],'sources':[{'path':row['paths'][0],'selection':'CURRENT_FILE'}],
            'task':'Perform the declared unit with the current inputs.','provider':'LOCAL','completion':'CONTINUE'}}

    def unmet(self,run):
        op=self.order(run)
        worker.retain_input_need(run,op,{'status':'NO_CHANGES_PROPOSED',
            'needs':['The event implementation is absent from the selected input.']},'observed-worker')
        return op

    def test_rewording_or_control_errors_do_not_resolve_a_worker_input_need(self):
        _,_,_,run=self.start();op=self.unmet(run)
        op['arguments']['task']='Use different wording to perform the same work.'
        kernel.observe(run,{'capability':'reasoning_result','arguments':{}},
            {'status':'TRUNCATED'},observer='deterministic:model_result_validation')
        with self.assertRaisesRegex(ValueError,'PROBLEM_WORKER_INPUT_UNCHANGED'):
            worker.work_scope(run,op)
        self.assertEqual(run['source_effect'],'NONE')

    def test_new_literal_input_allows_reconsideration_without_claiming_resolution(self):
        fixture,service,_,run=self.start();op=self.unmet(run)
        (fixture.root/'events.js').write_text('export const current = 1;\n',encoding='utf-8')
        read={'capability':'source.read','arguments':{'path':'events.js'}}
        kernel.observe(run,read,service.tools.run(run,read),observer='deterministic:source.read')
        self.assertEqual(worker.work_scope(run,op)['id'],op['arguments']['obligation_id'])
        self.assertIn(op['arguments']['obligation_id'],run['source_workflow']['input_needs'])
        self.assertFalse(run['goal_verified'])

    def test_empty_ready_work_set_does_not_restore_unrestricted_worker_grammar(self):
        schema=action_response_schema(worker_code=True,allowed_ids=['source.worker','context.read'])
        data={'source_work_bindings':[],'worker_source_inventory':[{'path':'layout.css','file_characters':32}],
            'known_source_paths':['layout.css'],'source_destination_paths':['layout.css']}
        constrained=worker.constrain_selection_grammar(schema,data)
        names=[row['properties']['capability']['enum'][0] for row in constrained['properties']['operation']['oneOf']]
        self.assertNotIn('source.worker',names)
        self.assertIn('context.read',names)

    def test_local_coordinator_cannot_generate_the_same_blocked_work_binding(self):
        _,service,_,run=self.start();op=self.unmet(run);service._save(run)
        call=service._new_call(run,purpose='REASON',provider='LOCAL',role='Coordinator',instruction='Select next action.',
            data={'goal':run['goal'],'focus_ids':['root']})
        data=prompt_data(call['prompt'])
        self.assertNotIn(op['arguments']['obligation_id'],[row['obligation_id'] for row in data['source_work_bindings']])
        self.assertIn(op['arguments']['obligation_id'],data['worker_input_needs'])
        self.assertIn('source.worker',data['allowed_action_ids'],'Other ready units remain possible')

    def test_second_perspective_uses_actual_worker_location_not_preferred_location(self):
        _,service,_,run=self.start()
        run['reasoning_provider']='SAAS'
        run['calls']=[{'id':'observed-local-worker','purpose':'SOURCE_WORKER','provider':'LOCAL',
            'dispatch_started':True,'status':'COMPLETED'}]
        run['source_workflow']['attempts_since_direction']=2
        service._save(run);service._prepare_call(run)
        self.assertEqual(run['progress_handoffs'][-1]['provider'],'SAAS')

    def test_zero_send_refusal_is_not_an_observed_second_perspective(self):
        _,service,_,run=self.start()
        run.update(state='DEFERRED',reasoning_provider='SAAS',defer={'reason':'NO_ADMISSIBLE_PROGRESS'})
        run['calls']=[{'purpose':'REASON','provider':'LOCAL','status':'COMPLETED','dispatch_started':True},
            {'purpose':'REASON','provider':'SAAS','status':'BLOCKED','dispatch_started':False}]
        service._known_stall_handoff(run)
        self.assertEqual(run['cognitive_handoffs'][0]['from'],'LOCAL')
        self.assertEqual(run['cognitive_handoffs'][0]['to'],'SAAS')

    def test_lean_saas_scope_stays_readable_and_is_enforced_on_response(self):
        _,service,models,run=self.start();service._save(run)
        supplied=views.indexed_packet(run,{'goal':run['goal'],'focus_ids':['root'],
            'reference_frame':{'criteria':run['criteria']}})
        call=service._new_call(run,purpose='REASON',provider='SAAS',role='Coordinator',
            instruction='Choose one action per decision_port.',data=supplied,representation_level=8)
        self.assertEqual(call['provider'],'SAAS');self.assertLessEqual(call['transport_preflight']['characters'],7000)
        data=prompt_data(call['prompt']);registration=data['capability_registration']
        self.assertEqual(pointer(roots(run),registration['role_scope_read']),call['role_contract'])
        self.assertIn('source.read',data['interfaces'])
        value={'focus':'root','core':{key:'unknown' for key in kernel.CORE_FIELDS},
            'hypothesis':'A direct operation might work','counter_hypothesis':'It may be outside this role',
            'falsifier':'Observe role admission','operation':{'capability':'source.edit','role':'MODEL','arguments':{}}}
        self.assertIsNone(service._reserve_reasoning(run,call,json.dumps(value)))
        self.assertIn('PROBLEM_ROLE_OPERATION_BLOCKED',run['observations'][-1]['result']['reason'])
        self.assertEqual(models.calls,[]);self.assertEqual(run['source_effect'],'NONE')

    def test_selected_code_remains_literal_in_the_lean_view(self):
        fixture,service,_,run=self.start()
        content='const keepEveryCharacter = "literal source input";\n'*20
        (fixture.root/'component.js').write_bytes(content.encode('utf-8'))
        op={'capability':'source.read','arguments':{'path':'component.js','limit':1500}}
        kernel.observe(run,op,service.tools.run(run,op),observer='deterministic:source.read')
        before=deepcopy(run)
        supplied=views.indexed_packet(run,{'goal':run['goal'],'focus_ids':['root']})
        _,data,_=service._cognitive_input(run,purpose='REASON',provider='SAAS',instruction='Choose next.',
            data=supplied,representation_level=8)
        self.assertEqual(data['latest_tool_result']['result']['content'],content)
        self.assertEqual(run,before)


if __name__=='__main__':unittest.main()
