"""Current owner subjects guide representation without granting authority."""
from copy import deepcopy
import unittest
import test_problem_loop_r16_9_24 as fixtures
from lion_studio import problem_agenda as agenda, problem_solving as solving
from lion_studio.problem_semantics import build
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_tools import action_response_schema


class AffordanceTests(unittest.TestCase):
    def prepare(self,context=None,criteria=None,acceptance_policy=agenda.POLICY):
        fixture=fixtures.ProblemLoopTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        service=fixture.service([])
        run=service.prepare({'id':'affordance-test','description':'Create the declared source output',
            'acceptance_policy':acceptance_policy,'context':context or {'artifact_id':'implementation','paths':['new.md']},
            'criteria':criteria or []})['run']
        run=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
        return fixture,service,run

    def projection(self,service,run,incoming=None):
        run['semantic_cloud']=build(run);service._save(run)
        call=service._new_call(run,purpose='REASON',provider='LOCAL',role='Coordinator',instruction='Choose the next operation.',
            data=deepcopy(incoming) if incoming is not None else {'focus_ids':['root'],'source_workspace':deepcopy(run.get('source_workflow'))})
        return prompt_data(call['prompt'])

    def schema(self,data):
        schema=action_response_schema(worker_code=True,workspace=data.get('source_workspace') or {},
            focus_ids=data['focus_ids'],allowed_ids=data['allowed_action_ids'],strict_carrier=True,
            source_paths=data.get('known_source_paths'),operation_subjects=data['operation_subjects'])
        from lion_studio import problem_worker
        schema=problem_worker.constrain_selection_grammar(schema,data)
        return {row['properties']['capability']['enum'][0]:row['properties']['arguments'] for row in schema['properties']['operation']['oneOf']}

    def plan(self,run,*,data=False):
        rows=[{'id':'build','kind':'IMPLEMENTATION','description':'Materialize the declared source',
            'artifact_id':'implementation','paths':['new.md']},
            {'id':'proof','kind':'EVIDENCE','description':'Observe the requested result','artifact_id':'implementation'}]
        if data:rows.append({'id':'report','kind':'IMPLEMENTATION','description':'A separate requested report','artifact_id':'report'})
        agenda.plan(run,{'obligations':rows})

    def test_initial_plan_uses_declared_identity_and_metadata_paths_without_file_access(self):
        fixture,service,run=self.prepare();data=self.projection(service,run)
        self.assertEqual(data['allowed_action_ids'],['goal.plan','source.discover','source.read','source.search','context.read','capability.discover','problem.defer'])
        from lion_studio import problem_plan
        expected=problem_plan.schema(data['initial_plan_binding'])
        displayed=data['interfaces']['goal.plan']
        from lion_studio.problem_recovery import compact_schema
        self.assertEqual(displayed,compact_schema(expected))
        source=expected['oneOf'][0]['properties']['source']
        evidence=source['properties']['evidence']['items']
        self.assertNotIn('artifact_id',evidence['properties'])
        self.assertNotIn('check',evidence['properties'])
        self.assertNotIn('criterion_ids',evidence['properties'],'No frozen criterion id exists for this goal')
        self.assertEqual(data['initial_plan_binding']['source_artifact_id'],'implementation')
        self.assertEqual(data['known_source_paths'],['new.md'])
        self.assertEqual(run['source_pins'],{});self.assertFalse((fixture.root/'new.md').exists())
        self.assertEqual({c['id'] for c in data['capabilities']},set(data['allowed_action_ids']))

    def test_source_plan_has_worker_interface_before_pins_and_no_unready_subject_operations(self):
        fixture,service,run=self.prepare();self.plan(run);data=self.projection(service,run);schemas=self.schema(data)
        for name in ('source.check','artifact.read','evidence.check','goal.evidence','source.snapshot','artifact.propose'):
            self.assertNotIn(name,schemas);self.assertNotIn(name,data['interfaces'])
            self.assertNotIn(name,{c['id'] if isinstance(c,dict) else c for c in data['capabilities']})
        self.assertIn('source.worker',schemas);self.assertIn('source.read',schemas)
        evidence=next(row for row in schemas['goal.plan']['properties']['obligations']['items']['oneOf']
            if row['properties']['kind']['enum']==['EVIDENCE'])
        self.assertIn('check',evidence['properties'],'A later plan can bind an actual candidate predicate')
        self.assertEqual(schemas['source.worker']['properties']['artifact_id']['enum'],['implementation'])
        self.assertEqual(data['interfaces']['source.worker']['artifact_id*'],['implementation'])
        self.assertIn('sources*',data['interfaces']['source.worker']);self.assertIn('completion*',data['interfaces']['source.worker'])
        selections=data['interfaces']['source.worker']['sources*']['items']['oneOf']
        self.assertEqual(selections[0]['selection*'],['CURRENT_FILE'])
        self.assertEqual(run['source_pins'],{});self.assertEqual(fixture.models.calls,[])

    def test_current_subjects_bind_checker_read_and_data_proposal_identities(self):
        _,service,run=self.prepare();self.plan(run,data=True)
        run['artifacts']={'implementation':{'id':'implementation','kind':'SOURCE_CHANGES','value':{'changes':[]}},
            'report':{'id':'report','kind':'REPORT','value':{'text':'retained'}}}
        data=self.projection(service,run);schemas=self.schema(data)
        self.assertEqual(schemas['source.check']['properties']['artifact_id']['enum'],['implementation'])
        self.assertEqual(schemas['artifact.read']['properties']['id']['enum'],['implementation','report'])
        self.assertEqual(schemas['artifact.propose']['properties']['id']['enum'],['report'])
        self.assertEqual(schemas['source.worker']['properties']['artifact_id']['enum'],['implementation'])
        self.assertNotIn('SOURCE_CHANGES',schemas['artifact.propose']['properties']['kind']['enum'])
        self.assertNotIn('goal.evidence',schemas,'An artifact is not an actual behavioral receipt')

    def test_data_implementation_without_source_paths_cannot_be_delegated_as_file_work(self):
        context={'artifact_id':'answer','numbers':[5,9,16],'paths':['numbers.json']}
        criteria=[{'id':'mean','description':'Mean is ten','check':{'path':'/answer/value/mean',
            'predicate':{'op':'equals','value':10}}}]
        _,service,run=self.prepare(context,criteria)
        agenda.plan(run,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','artifact_id':'answer','description':'Return the numeric result'},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'answer','description':'Observe the exact mean','criterion_ids':['mean']}]})
        data=self.projection(service,run);schemas=self.schema(data)
        self.assertEqual(data['operation_subjects']['worker_artifact_ids'],[])
        self.assertNotIn('source.worker',data['allowed_action_ids']);self.assertNotIn('source.worker',schemas)
        self.assertNotIn('source.worker',data['interfaces']);self.assertNotIn('source.worker',data['capabilities'])
        self.assertEqual(schemas['artifact.propose']['properties']['id']['enum'],['answer'])
        self.assertIn('data.aggregate',data['interfaces'])

    def test_frozen_value_field_protocol_disallows_source_paths_in_initial_data_plan(self):
        criteria=[{'id':'mean','description':'Independent wording','check':{'path':'/result/value/mean',
            'predicate':{'op':'equals','value':10}}}]
        _,service,run=self.prepare({'artifact_id':'result','paths':['operator_context.numbers']},criteria)
        data=self.projection(service,run);schemas=self.schema(data)
        self.assertEqual(data['operation_subjects']['data_output_ids'],['result'])
        rows=schemas['goal.plan']['properties']['obligations']['items']['oneOf']
        implementation=[row for row in rows if row['properties']['kind']['enum']==['IMPLEMENTATION']]
        self.assertEqual(len(implementation),1)
        self.assertEqual(implementation[0]['properties']['artifact_id']['enum'],['result'])
        self.assertNotIn('paths',implementation[0]['properties'])

    def test_mixed_frozen_output_protocols_compile_disjoint_data_and_source_identities(self):
        criteria=[{'id':'mean','description':'Data output','check':{'path':'/result/value/mean','predicate':{'op':'equals','value':10}}},
            {'id':'source','description':'Source output','check':{'path':'/implementation/value/changes/0/content','predicate':{'op':'contains','value':'LIMIT'}}}]
        _,service,run=self.prepare({'artifact_id':'implementation','paths':['new.md']},criteria)
        data=self.projection(service,run)
        for capability in ('goal.plan','goal.revise'):
            # goal.revise is a subsequent representation; initial selection
            # deliberately admits only goal.plan and problem.defer.
            schema=action_response_schema(allowed_ids=[capability],strict_carrier=True,
                operation_subjects=data['operation_subjects'])
            rows=schema['properties']['operation']['oneOf'][0]['properties']['arguments']['properties']['obligations']['items']['oneOf']
            implementation=[row for row in rows if row['properties']['kind']['enum']==['IMPLEMENTATION']]
            self.assertEqual(len(implementation),2)
            typed={tuple(row['properties']['artifact_id']['enum']):row for row in implementation}
            self.assertNotIn('paths',typed[('result',)]['properties'])
            self.assertIn('paths',typed[('implementation',)]['properties'])

    def test_frozen_data_protocol_overrides_mistaken_model_file_plan_without_rewriting_it(self):
        criteria=[{'id':'mean','description':'Data output','check':{'path':'/result/value/mean','predicate':{'op':'equals','value':10}}}]
        _,service,run=self.prepare({'artifact_id':'result','numbers':[5,9,16]},criteria)
        agenda.plan(run,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','artifact_id':'result','paths':['operator_context.numbers'],'description':'Mistaken file interpretation'},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'result','description':'Observe frozen output'}]})
        before=deepcopy(run['goal_agenda']);data=self.projection(service,run);schemas=self.schema(data)
        self.assertEqual(run['goal_agenda'],before)
        self.assertEqual(data['operation_subjects']['worker_artifact_ids'],[])
        self.assertNotIn('source.worker',schemas);self.assertNotIn('source.worker',data['allowed_action_ids'])
        self.assertEqual(schemas['artifact.propose']['properties']['id']['enum'],['result'])
        self.assertIn('goal.revise',schemas)
        self.assertEqual(data['source_destination_paths'],[])

    def test_protocol_derivation_uses_only_frozen_pointer_shape_and_preserves_source_legacy(self):
        from lion_studio.problem_workspace import output_protocols
        state={'criteria':[
            {'description':'SOURCE words have no effect','check':{'path':'/a~1b/value/f~0ield','predicate':{'op':'equals','value':{'changes':[]}}}},
            {'check':{'path':'/code/value/changes/0/content','predicate':{'op':'contains','value':'mean'}}},
            {'check':{'path':'/untagged/kind','predicate':{'op':'equals','value':'SOURCE_CHANGES'}}}]}
        before=deepcopy(state);protocol=output_protocols(state)
        self.assertEqual(protocol['data_output_ids'],['a/b']);self.assertEqual(protocol['source_changes_output_ids'],['code'])
        self.assertEqual(state,before)
        legacy=action_response_schema()
        plan=next(row for row in legacy['properties']['operation']['oneOf'] if row['properties']['capability']['enum']==['goal.plan'])
        implementation=[row for row in plan['properties']['arguments']['properties']['obligations']['items']['oneOf']
            if row['properties']['kind']['enum']==['IMPLEMENTATION']]
        self.assertTrue(any('paths' in row['properties'] for row in implementation))

    def test_explicit_legacy_source_metadata_does_not_gain_new_output_protocol_restrictions(self):
        criteria=[{'id':'metadata','description':'Preserved legacy source metadata','check':{
            'path':'/implementation/value/title','predicate':{'op':'equals','value':'legacy title'}}}]
        _,service,run=self.prepare(criteria=criteria,acceptance_policy=agenda.LEGACY)
        self.plan(run)
        run['artifacts']['implementation']={'id':'implementation','kind':'SOURCE_CHANGES',
            'value':{'title':'legacy title','changes':[]}}
        data=self.projection(service,run)
        self.assertEqual(data['operation_subjects']['data_output_ids'],[])
        self.assertIn('source.worker',data['allowed_action_ids'])
        self.assertEqual(self.schema(data)['source.worker']['properties']['artifact_id']['enum'],['implementation'])

    def test_after_valid_plan_visible_schemas_are_bounded_and_literal_inputs_survive(self):
        context={'artifact_id':'answer','numbers':[5,9,16]}
        criteria=[{'id':'mean','description':'Mean is ten','check':{'path':'/answer/value/mean',
            'predicate':{'op':'equals','value':10}}}]
        _,service,run=self.prepare(context,criteria)
        agenda.plan(run,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','artifact_id':'answer','description':'Return the requested result'},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'answer','description':'Observe exact arithmetic','criterion_ids':['mean']}]})
        incoming=solving.model_projection(run)
        literal='const original = "'+('x'*6500)+'";\n'
        incoming['recent_observations']=[{'read':'/observations/controlled-code/result','result':{'content':literal}}]
        incoming['repair_interface']={'id':'goal.revise','input_schema':{'redundant':'schema '*2000}}
        data=self.projection(service,run,incoming)
        self.assertNotIn('goal.plan',data['interfaces'])
        # R30 keeps correction of an unresolved model-derived plan visible;
        # this is the registered interface, not an incoming repair envelope.
        self.assertIn('goal.revise',data['interfaces'])
        self.assertIn('reason*',data['interfaces']['goal.revise'])
        self.assertNotIn('repair_interface',data)
        self.assertEqual(data['recent_observations'],incoming['recent_observations'])
        self.assertEqual(data['goal'],run['goal']);self.assertEqual(data['reference_frame']['criteria'],criteria)
        self.assertEqual(data['input_context']['operator_context'],context)
        from lion_studio.store import canonical
        self.assertLess(len(canonical(data['interfaces'])),3200)
        self.assertLess(len(run['calls'][-1]['prompt']),16000)
        self.assertEqual(data['interface_lookup'],{'capability':'capability.discover','argument':'id'})

    def test_legacy_schema_without_subject_projection_remains_unrestricted(self):
        schema=action_response_schema();options={row['properties']['capability']['enum'][0]:row['properties']['arguments'] for row in schema['properties']['operation']['oneOf']}
        self.assertNotIn('enum',options['source.check']['properties']['artifact_id'])
        self.assertNotIn('enum',options['artifact.propose']['properties']['kind'])
        self.assertIn('goal.evidence',options)

    def test_frozen_criterion_identity_remains_available_without_invented_ids(self):
        schema=action_response_schema(allowed_ids=['goal.plan','problem.defer'],strict_carrier=True,
            operation_subjects={'criterion_ids':['operator-bound']})
        plan=next(row for row in schema['properties']['operation']['oneOf'] if row['properties']['capability']['enum']==['goal.plan'])
        evidence=next(row for row in plan['properties']['arguments']['properties']['obligations']['items']['oneOf']
            if row['properties']['kind']['enum']==['EVIDENCE'])
        self.assertEqual(evidence['properties']['criterion_ids']['items']['enum'],['operator-bound'])
        self.assertNotIn('check',evidence['properties'])

    def test_runtime_measures_and_generates_the_same_owner_subject_grammar(self):
        import json
        import test_local_model_invocations_r16_9_2 as inv
        _,service,run=self.prepare();self.plan(run);data=self.projection(service,run)
        from lion_studio.cognitive_prompt import cognitive_prompt
        prompt,_=cognitive_prompt('Choose the next registered operation.',data,mission_id='mission-affordance',
            call_id='affordance-call',provider='LOCAL')
        runtime=inv.LocalModelInvocationTests();runtime.setUp();self.addCleanup(runtime.doCleanups);runtime.context_tokens=8192
        runtime.response['choices']=[{'message':{'content':json.dumps(fixtures.brief('source.read',{'path':'new.md'}))},'finish_reason':'stop'}]
        value=runtime.bridge.invoke_model({**runtime.arguments('affordance-call'),'message':prompt,'instruction_profile':'TIGER_NEXT_ACTION_V4'})
        self.assertEqual(value['status'],'COMPLETED')
        generated=runtime.generations()[0][2]['response_format']
        measured=next(payload for _,path,payload in runtime.requests if path=='/apply-template')['response_format']
        self.assertEqual(generated,measured)
        choices={row['properties']['capability']['enum'][0]:row['properties']['arguments']
            for row in generated['json_schema']['schema']['properties']['operation']['oneOf']}
        self.assertNotIn('source.check',choices);self.assertNotIn('artifact.propose',choices)
        self.assertEqual(choices['source.worker']['properties']['artifact_id']['enum'],['implementation'])


if __name__=='__main__':unittest.main()
