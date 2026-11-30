"""Production canonical envelopes require complete per-field type contracts."""
from copy import deepcopy
from hashlib import sha256
import unittest
import test_fleet_schema_transport_r16_9_5 as prior
from lion_studio.development_plan_contract import sheet,SEMANTICS
from lion_studio.store import canonical


class TypedPlanTransportTests(unittest.TestCase):
    setUp=prior.FleetSchemaTransportTests.setUp
    invoke=prior.FleetSchemaTransportTests.invoke
    wait_for=prior.FleetSchemaTransportTests.wait_for
    ready=prior.FleetSchemaTransportTests.ready
    plan=prior.FleetSchemaTransportTests.plan
    port=prior.FleetSchemaTransportTests.port
    prompt=prior.FleetSchemaTransportTests.prompt
    assert_not_projected=prior.FleetSchemaTransportTests.assert_not_projected

    def prepared(self):
        run=self.ready();fleet=self.service.fleet
        return fleet.instruction_for(run),fleet.schema_for(run)

    def test_fresh_wire_contains_the_complete_typed_port_and_exact_schema_reference(self):
        instruction,port=self.prepared();self.assertIn(sheet(port),instruction)
        exchange=self.plan(self.prompt(instruction),port,'typed-port-wire')
        self.assertEqual(self.port()['output_schema'],{'schema_ref':'lion.fleet-implementation-plan/v2',
            'source_sha256':sha256(canonical(port).encode()).hexdigest(),
            'projection_policy':'FLEET_SCHEMA_DERIVED_TYPED_PORT_V4'})
        self.assertLessEqual(len(exchange['payload']),7000)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_missing_task_enum_cannot_borrow_the_full_need_enum(self):
        instruction,port=self.prepared()
        changed=instruction.replace('e[INPUT_FILE|READ_RANGE]','e[READ_RANGE]')
        self.assertIn('CAPABILITY|VERIFICATION',changed)
        self.assert_not_projected(self.prompt(changed),port,'typed-missing-task-enum')

    def test_wrong_nested_type_prevents_schema_projection(self):
        instruction,port=self.prepared()
        self.assert_not_projected(self.prompt(instruction.replace('verification!:a8<s(1,300)>','verification!:s(1,300)')),port,'typed-wrong-verification-type')

    def test_wrong_optional_marker_prevents_projection(self):
        instruction,port=self.prepared()
        self.assert_not_projected(self.prompt(instruction.replace('sha256?:s(64,64)','sha256!:s(64,64)')),port,'typed-wrong-optional-marker')

    def test_missing_semantic_rules_prevents_projection_even_with_complete_field_types(self):
        instruction,port=self.prepared()
        self.assert_not_projected(self.prompt(instruction.replace(SEMANTICS,'')),port,'typed-missing-source-meaning')

    def test_unregistered_port_keeps_full_schema_even_with_exact_owned_text(self):
        instruction,port=self.prepared();changed=deepcopy(port)
        changed['properties']['worker_tasks']['items']['properties']['source_requirements']['maxItems']=25
        self.assert_not_projected(self.prompt(instruction),changed,'typed-unregistered-port')


if __name__=='__main__':unittest.main()
