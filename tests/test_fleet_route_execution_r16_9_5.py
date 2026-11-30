"""Captured populated configuration through production mission/source owners.

Replies are controlled; no real application, model or external account runs.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

import test_plan_requirements_chain_r16_9_4 as chain
from lion_studio.communication_devices import ref
from lion_studio.development_fleet import COORDINATION_PROFILE
from lion_studio.store import canonical, ConflictError


class ExistingRouteExecutionTests(unittest.TestCase):
    setUp=chain.PlanRequirementsChainTests.setUp
    invoke=chain.PlanRequirementsChainTests.invoke
    wait_for=chain.PlanRequirementsChainTests.wait_for
    ready=chain.PlanRequirementsChainTests.ready
    start=chain.PlanRequirementsChainTests.start
    until=chain.PlanRequirementsChainTests.until
    configure=chain.PlanRequirementsChainTests.configure
    result=chain.PlanRequirementsChainTests.result

    def seed_captured(self):
        fixture=json.loads((Path(__file__).parent/'fixtures/fleet_route_state_r16_9_5.json').read_text(encoding='utf-8'))
        with self.devices.db() as db:
            for row in fixture['records']:
                db.execute('INSERT OR REPLACE INTO objects VALUES(?,?,?,?)',
                    (row['kind'],row['id'],row['revision'],canonical(row)))
                db.execute('INSERT OR REPLACE INTO heads VALUES(?,?,?)',(row['kind'],row['id'],row['revision']))
        return fixture

    def test_actual_old_route_state_reaches_nine_checks_review_write_and_readback(self):
        frozen=self.seed_captured()
        run=self.configure(named=True)
        self.assertNotEqual(run['route']['contract']['id'],'contract-fleet-implementation-r16-8')
        self.assertEqual(run['route']['device'],ref(next(r for r in frozen['records'] if r['kind']=='DEVICE')))
        result=self.result(run)
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(result['behavior_verification']['status'],'PASS')
        self.assertEqual(len(result['behavior_verification']['cases']),9)
        self.assertEqual(len(self.local_calls),1)
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.after.encode())
        self.assertEqual(result['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        for row in frozen['records']:
            self.assertEqual(self.devices.get(row['kind'],row['id'],row['revision']),row)
            self.assertEqual(self.devices.get(row['kind'],row['id']),row)

    def test_prepared_instruction_is_frozen_and_tamper_is_rejected(self):
        self.seed_captured();run=self.configure(named=True)
        original=self.service.fleet.instruction_for(run)
        from unittest.mock import patch
        with patch.object(type(self.service.fleet),'plan_instruction',side_effect=AssertionError('Must not rerender')):
            self.assertEqual(self.service.fleet.instruction_for(run),original)
        broken=deepcopy(run);broken['plan_instruction_snapshot']['text']+=' changed'
        with self.assertRaisesRegex(ConflictError,'SNAPSHOT_CHANGED'):self.service.fleet.instruction_for(broken)

    def test_legacy_preview_uses_exact_stored_primary_goal_not_current_template(self):
        self.seed_captured();run=self.configure(named=True)
        old=deepcopy(run);old.pop('route_contract');old.pop('plan_instruction_snapshot')
        from unittest.mock import patch
        with patch.object(type(self.service.fleet),'plan_instruction',side_effect=AssertionError('Must not rerender legacy')):
            self.assertEqual(self.service.fleet.instruction_for(old),run['plan_instruction_snapshot']['text'])
        old['prompt_preview']+='changed'
        with self.assertRaises((ValueError,ConflictError)):self.service.fleet.instruction_for(old)

    def test_missing_new_instruction_snapshot_cannot_rerender_a_program(self):
        self.seed_captured();run=self.configure(named=True)
        run.pop('plan_instruction_snapshot')
        with self.assertRaisesRegex(ConflictError,'SNAPSHOT_REQUIRED'):self.service.fleet.instruction_for(run)

    def test_old_unstarted_program_requires_fresh_preparation_without_any_send(self):
        self.seed_captured();run=self.configure(named=True)
        old=deepcopy(run);old.pop('route_contract')
        record=self.service._load(run['id'])
        for state in ['PREPARED','OUTLINE_READY','OUTLINE_REPAIR_READY']:
            old['state']=state
            with self.assertRaisesRegex(ConflictError,'UPGRADE_REQUIRES_NEW_MISSION'):
                self.service.fleet.start({'expected_digest':old['digest']},record,old)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(self.local_calls,[])
        self.assertEqual((self.root/'run_studio.py').read_bytes(),self.before.encode())

    def test_old_mission_id_is_idempotent_and_is_never_rebound_to_new_route(self):
        self.seed_captured();run=self.configure(named=True)
        again=self.service.prepare({'id':run['id'],'execution_mode':'IMPLEMENT','description':run['description'],
            'ref':{'kind':'SOURCE_FILE','id':'run_studio.py'}})['run']
        self.assertEqual(again['digest'],run['digest'])
        self.assertEqual(again['route'],run['route'])
        self.assertEqual(again['route_contract'],run['route_contract'])
        self.assertEqual(len(self.local_calls),0)


if __name__=='__main__':unittest.main()
