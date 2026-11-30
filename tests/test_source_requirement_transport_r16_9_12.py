"""Exact schema references require all nested object levels and SHA semantics."""
from copy import deepcopy
from hashlib import sha256
import unittest
import test_fleet_schema_transport_r16_9_5 as prior
from lion_studio.store import canonical
from lion_studio.development_source_requirements import field_layouts


class SourceRequirementTransportTests(unittest.TestCase):
    setUp=prior.FleetSchemaTransportTests.setUp
    invoke=prior.FleetSchemaTransportTests.invoke
    wait_for=prior.FleetSchemaTransportTests.wait_for
    ready=prior.FleetSchemaTransportTests.ready
    plan=prior.FleetSchemaTransportTests.plan
    port=prior.FleetSchemaTransportTests.port
    prompt=prior.FleetSchemaTransportTests.prompt
    assert_not_projected=prior.FleetSchemaTransportTests.assert_not_projected

    def prepared(self):
        # This module qualifies the frozen R16.9.12 producer, not whichever
        # port a later release prepares. Its static incident instruction is an
        # inert historical input; no old program or mission is rewritten.
        import json
        from pathlib import Path
        from lion_studio.development_fleet import plan_schema,COORDINATION_PROFILE
        from lion_studio.development_fleet_routes import ensure_route,receipt
        from lion_studio.communication_devices import ref
        run=self.ready();fleet=self.service.fleet
        old=json.loads((Path(__file__).parent/'fixtures/fleet_plan_incident_r16_9_13.json').read_text(encoding='utf-8'))
        route=ensure_route(self.service.devices,COORDINATION_PROFILE,plan_schema(COORDINATION_PROFILE,source_identities=True))
        run['route']={k:ref(v) for k,v in route.items()};run['route_contract']=receipt(route,COORDINATION_PROFILE)
        return run,old['old_plan_instruction']['text'],fleet.schema_for(run)

    def test_fresh_schema_projects_with_its_full_recursive_field_layout_and_exact_digest(self):
        run,instruction,schema=self.prepared()
        for layout in field_layouts(schema):self.assertIn(layout,instruction)
        self.assertIn('sha256?=source_pins.sha256 całego pliku; zgodność obowiązkowa.',instruction)
        exchange=self.plan(self.prompt(instruction),schema,'hash-schema-complete')
        self.assertEqual(self.port()['output_schema'],{'schema_ref':'lion.fleet-implementation-plan/v2',
            'source_sha256':sha256(canonical(schema).encode()).hexdigest(),
            'projection_policy':'FLEET_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V3'})
        self.assertLessEqual(len(exchange['payload']),7000)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_mentioning_sha256_in_needs_does_not_substitute_requirement_field_ownership(self):
        run,instruction,schema=self.prepared()
        layout=next(v for v in field_layouts(schema) if v.startswith('$.worker_tasks[].source_requirements[]='))
        incomplete=instruction.replace(layout,'UNSPECIFIED_SOURCE_FIELDS')
        self.assertIn('sha256',incomplete)
        self.assert_not_projected(self.prompt(incomplete),schema,'missing-source-object-address')

    def test_missing_hash_identity_semantics_prevents_loss_of_full_schema(self):
        run,instruction,schema=self.prepared();incomplete=instruction.replace('sha256?=source_pins.sha256 całego pliku; zgodność obowiązkowa.','')
        self.assert_not_projected(self.prompt(incomplete),schema,'missing-whole-source-sha-semantics')

    def test_missing_step_object_is_detected_even_with_all_field_names_elsewhere(self):
        run,instruction,schema=self.prepared();layout=next(v for v in field_layouts(schema) if v.startswith('$.steps[]='))
        self.assert_not_projected(self.prompt(instruction.replace(layout,'UNSPECIFIED_STEP_FIELDS')),schema,'missing-step-address')

    def test_generic_modified_port_stays_complete_despite_valid_owned_instruction(self):
        run,instruction,schema=self.prepared();altered=deepcopy(schema)
        altered['properties']['worker_tasks']['items']['properties']['source_requirements']['maxItems']=25
        self.assert_not_projected(self.prompt(instruction),altered,'unregistered-source-port')

if __name__=='__main__':unittest.main()
