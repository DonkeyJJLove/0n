"""Stateful route upgrade tests: production SQLite owners, no provider sends.

R16.9.3 schema is the exact final port observed in the failing installation.
R16.9.4 schema is frozen separately: neither fixture comes from the code under
test, so a clean-database seed cannot conceal another incompatible upgrade.
"""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio.artifact_registry import ArtifactRegistry
from lion_studio.branch_development import BranchDevelopment
from lion_studio.canonical_saas import CanonicalSaaSBroker
from lion_studio.communication_devices import CommunicationDevices, TEXT_INPUT, ref
from lion_studio.communication_hub import CommunicationHub
from lion_studio.development_fleet import COORDINATION_PROFILE
from lion_studio.development_fleet_routes import ensure_route
from lion_studio.self_model import SelfModel
from lion_studio.store import Store, ConflictError, canonical

import test_branch_canonical_r16_1 as canonical_fixture

LEGACY_SCHEMA = json.loads("{\"additionalProperties\":false,\"properties\":{\"changes\":{\"items\":{\"additionalProperties\":false,\"properties\":{\"content\":{\"maxLength\":100000,\"type\":\"string\"},\"expected_sha256\":{\"maxLength\":64,\"minLength\":64,\"type\":\"string\"},\"path\":{\"maxLength\":1000,\"minLength\":1,\"type\":\"string\"}},\"required\":[\"path\",\"expected_sha256\",\"content\"],\"type\":\"object\"},\"maxItems\":16,\"type\":\"array\"},\"needs\":{\"items\":{\"additionalProperties\":false,\"properties\":{\"capability\":{\"maxLength\":1200,\"minLength\":1,\"type\":\"string\"},\"end_line\":{\"maximum\":10000000,\"minimum\":1,\"type\":\"integer\"},\"kind\":{\"enum\":[\"INPUT_FILE\",\"READ_RANGE\",\"CAPABILITY\",\"VERIFICATION\",\"OUTPUT_ARTIFACT\",\"INTENT_AMBIGUITY\",\"UNCLASSIFIED\"],\"type\":\"string\"},\"path\":{\"maxLength\":1000,\"minLength\":1,\"type\":\"string\"},\"predicate\":{\"maxLength\":1200,\"minLength\":1,\"type\":\"string\"},\"reason\":{\"maxLength\":1200,\"minLength\":1,\"type\":\"string\"},\"sha256\":{\"maxLength\":64,\"minLength\":64,\"type\":\"string\"},\"start_line\":{\"maximum\":10000000,\"minimum\":1,\"type\":\"integer\"},\"symbol\":{\"maxLength\":1200,\"minLength\":1,\"type\":\"string\"}},\"required\":[\"kind\",\"reason\"],\"type\":\"object\"},\"maxItems\":32,\"type\":\"array\"},\"schema\":{\"enum\":[\"lion.fleet-implementation-plan/v2\",\"lion.fleet-implementation-plan/v1\"],\"type\":\"string\"},\"steps\":{\"items\":{\"additionalProperties\":false,\"properties\":{\"depends_on\":{\"items\":{\"maxLength\":1000,\"minLength\":1,\"type\":\"string\"},\"maxItems\":64,\"type\":\"array\"},\"description\":{\"maxLength\":12000,\"minLength\":1,\"type\":\"string\"},\"id\":{\"maxLength\":100,\"minLength\":1,\"type\":\"string\"},\"source_refs\":{\"items\":{\"maxLength\":1000,\"minLength\":1,\"type\":\"string\"},\"maxItems\":64,\"type\":\"array\"},\"target_refs\":{\"items\":{\"maxLength\":1000,\"minLength\":1,\"type\":\"string\"},\"maxItems\":64,\"type\":\"array\"},\"title\":{\"maxLength\":250,\"minLength\":1,\"type\":\"string\"},\"verification\":{\"items\":{\"maxLength\":12000,\"type\":\"string\"},\"maxItems\":20,\"type\":\"array\"}},\"required\":[\"id\",\"title\",\"description\",\"target_refs\",\"source_refs\",\"depends_on\",\"verification\"],\"type\":\"object\"},\"maxItems\":32,\"type\":\"array\"},\"summary\":{\"maxLength\":12000,\"minLength\":1,\"type\":\"string\"},\"title\":{\"maxLength\":250,\"minLength\":1,\"type\":\"string\"},\"unknowns\":{\"items\":{\"maxLength\":12000,\"type\":\"string\"},\"maxItems\":32,\"type\":\"array\"},\"worker_tasks\":{\"items\":{\"additionalProperties\":false,\"properties\":{\"depends_on\":{\"items\":{\"maxLength\":40,\"type\":\"string\"},\"maxItems\":8,\"type\":\"array\"},\"drone_id\":{\"enum\":[\"drone:builder-01\",\"drone:builder-02\",\"drone:builder-03\",\"drone:builder-04\",\"drone:builder-05\",\"drone:builder-06\",\"drone:builder-07\",\"drone:builder-08\"],\"type\":\"string\"},\"id\":{\"maxLength\":40,\"minLength\":1,\"type\":\"string\"},\"order\":{\"additionalProperties\":false,\"properties\":{\"instruction\":{\"maxLength\":1200,\"minLength\":1,\"type\":\"string\"},\"intent_digest\":{\"maxLength\":64,\"minLength\":64,\"type\":\"string\"},\"request_id\":{\"maxLength\":100,\"minLength\":1,\"type\":\"string\"},\"schema\":{\"enum\":[\"lion.source-worker-order/v1\"],\"type\":\"string\"},\"source_refs\":{\"items\":{\"maxLength\":1000,\"type\":\"string\"},\"maxItems\":4,\"type\":\"array\"},\"verification\":{\"items\":{\"maxLength\":300,\"minLength\":1,\"type\":\"string\"},\"maxItems\":8,\"type\":\"array\"},\"worker_ref\":{\"enum\":[\"worker.source.local\"],\"type\":\"string\"}},\"required\":[\"schema\",\"request_id\",\"intent_digest\",\"worker_ref\",\"instruction\",\"source_refs\",\"verification\"],\"type\":\"object\"},\"source_requirements\":{\"items\":{\"additionalProperties\":false,\"properties\":{\"end_line\":{\"maximum\":10000000,\"minimum\":1,\"type\":\"integer\"},\"kind\":{\"enum\":[\"READ_RANGE\"],\"type\":\"string\"},\"path\":{\"maxLength\":1000,\"minLength\":1,\"type\":\"string\"},\"reason\":{\"maxLength\":1200,\"minLength\":1,\"type\":\"string\"},\"start_line\":{\"maximum\":10000000,\"minimum\":1,\"type\":\"integer\"},\"symbol\":{\"maxLength\":1200,\"minLength\":1,\"type\":\"string\"}},\"required\":[\"kind\",\"path\",\"reason\"],\"type\":\"object\"},\"maxItems\":24,\"type\":\"array\"}},\"required\":[\"id\",\"drone_id\",\"depends_on\",\"order\"],\"type\":\"object\"},\"maxItems\":8,\"type\":\"array\"}},\"required\":[\"schema\",\"title\",\"summary\",\"steps\",\"unknowns\",\"changes\",\"worker_tasks\"],\"type\":\"object\"}")
R16_9_4_SCHEMA = json.loads("{\"type\":\"object\",\"properties\":{\"schema\":{\"type\":\"string\",\"enum\":[\"lion.fleet-implementation-plan/v2\",\"lion.fleet-implementation-plan/v1\"]},\"title\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":250},\"summary\":{\"type\":\"string\",\"maxLength\":12000,\"minLength\":1},\"steps\":{\"type\":\"array\",\"maxItems\":32,\"items\":{\"type\":\"object\",\"properties\":{\"id\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":100},\"title\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":250},\"description\":{\"type\":\"string\",\"maxLength\":12000,\"minLength\":1},\"target_refs\":{\"type\":\"array\",\"maxItems\":64,\"items\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1000}},\"source_refs\":{\"type\":\"array\",\"maxItems\":64,\"items\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1000}},\"depends_on\":{\"type\":\"array\",\"maxItems\":64,\"items\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1000}},\"verification\":{\"type\":\"array\",\"maxItems\":20,\"items\":{\"type\":\"string\",\"maxLength\":12000}}},\"required\":[\"id\",\"title\",\"description\",\"target_refs\",\"source_refs\",\"depends_on\",\"verification\"],\"additionalProperties\":false}},\"unknowns\":{\"type\":\"array\",\"maxItems\":32,\"items\":{\"type\":\"string\",\"maxLength\":12000}},\"changes\":{\"type\":\"array\",\"maxItems\":16,\"items\":{\"type\":\"object\",\"properties\":{\"path\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1000},\"expected_sha256\":{\"type\":\"string\",\"minLength\":64,\"maxLength\":64},\"content\":{\"type\":\"string\",\"maxLength\":100000}},\"required\":[\"path\",\"expected_sha256\",\"content\"],\"additionalProperties\":false}},\"worker_tasks\":{\"type\":\"array\",\"maxItems\":8,\"items\":{\"type\":\"object\",\"properties\":{\"id\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":40},\"drone_id\":{\"type\":\"string\",\"enum\":[\"drone:builder-01\",\"drone:builder-02\",\"drone:builder-03\",\"drone:builder-04\",\"drone:builder-05\",\"drone:builder-06\",\"drone:builder-07\",\"drone:builder-08\"]},\"depends_on\":{\"type\":\"array\",\"maxItems\":8,\"items\":{\"type\":\"string\",\"maxLength\":40}},\"order\":{\"type\":\"object\",\"properties\":{\"schema\":{\"type\":\"string\",\"enum\":[\"lion.source-worker-order/v1\"]},\"request_id\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":100},\"intent_digest\":{\"type\":\"string\",\"minLength\":64,\"maxLength\":64},\"worker_ref\":{\"type\":\"string\",\"enum\":[\"worker.source.local\"]},\"instruction\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1200},\"source_refs\":{\"type\":\"array\",\"maxItems\":4,\"items\":{\"type\":\"string\",\"maxLength\":1000}},\"verification\":{\"type\":\"array\",\"maxItems\":8,\"items\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":300}}},\"required\":[\"schema\",\"request_id\",\"intent_digest\",\"worker_ref\",\"instruction\",\"source_refs\",\"verification\"],\"additionalProperties\":false},\"source_requirements\":{\"type\":\"array\",\"maxItems\":24,\"items\":{\"type\":\"object\",\"properties\":{\"kind\":{\"type\":\"string\",\"enum\":[\"READ_RANGE\"]},\"path\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1000},\"start_line\":{\"type\":\"integer\",\"minimum\":1,\"maximum\":10000000},\"end_line\":{\"type\":\"integer\",\"minimum\":1,\"maximum\":10000000},\"symbol\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1200},\"reason\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1200}},\"required\":[\"kind\",\"path\",\"reason\"],\"additionalProperties\":false}}},\"required\":[\"id\",\"drone_id\",\"depends_on\",\"order\"],\"additionalProperties\":false}},\"needs\":{\"type\":\"array\",\"maxItems\":32,\"items\":{\"type\":\"object\",\"properties\":{\"kind\":{\"type\":\"string\",\"enum\":[\"INPUT_FILE\",\"READ_RANGE\",\"CAPABILITY\",\"VERIFICATION\",\"OUTPUT_ARTIFACT\",\"INTENT_AMBIGUITY\",\"UNCLASSIFIED\"]},\"reason\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1200},\"path\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1000},\"sha256\":{\"type\":\"string\",\"minLength\":64,\"maxLength\":64},\"start_line\":{\"type\":\"integer\",\"minimum\":1,\"maximum\":10000000},\"end_line\":{\"type\":\"integer\",\"minimum\":1,\"maximum\":10000000},\"symbol\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1200},\"capability\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1200},\"predicate\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":1200},\"destination\":{\"type\":\"string\",\"enum\":[\"FILE\",\"STDOUT\",\"STDERR\",\"UI\",\"UNSPECIFIED\"]}},\"required\":[\"kind\",\"reason\"],\"additionalProperties\":false}},\"verification_profile\":{\"type\":\"string\",\"minLength\":1,\"maxLength\":100,\"description\":\"Exact policy from DATA.available_behavior_contracts; omit if none matches the intended behavior.\"}},\"required\":[\"schema\",\"title\",\"summary\",\"steps\",\"unknowns\",\"changes\",\"worker_tasks\"],\"additionalProperties\":false}")
LEGACY_IDS = {'contract':'contract-fleet-implementation-r16-8',
    'binding':'bind-fleet-implementation-r16-8',
    'function':'function-fleet-implementation-r16-8', 'device':'device-saas'}


R16_9_12_SCHEMA=deepcopy(R16_9_4_SCHEMA)
R16_9_12_SCHEMA['properties']['worker_tasks']['items']['properties']['source_requirements']['items']['properties']['sha256']={'type':'string','minLength':64,'maxLength':64,'description':'Optional lowercase SHA-256 of the complete original source_pins file; must match exactly, including when symbol is present. Not a fragment digest.'}


R16_9_13_SCHEMA=deepcopy(R16_9_12_SCHEMA)
R16_9_13_SCHEMA['properties']['worker_tasks']['items']['properties']['source_requirements']['items']['properties']['kind']['enum']=['INPUT_FILE','READ_RANGE']
R16_9_13_SCHEMA['properties']['worker_tasks']['items']['properties']['source_requirements']['items']['properties']['sha256']['description']='Optional whole pinned file SHA-256; exact match required.'


class FleetRouteStatefulUpgradeTests(unittest.TestCase):
    invoke = canonical_fixture.BranchCanonicalR161Tests.invoke

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='fleet-route-upgrade-1695-')
        self.addCleanup(temporary.cleanup)
        self.base=Path(temporary.name);self.workspace=self.base/'workspace'
        self.root=self.base/'source';self.root.mkdir()
        self.original=b'def value():\n    return 1\n'
        (self.root/'core.py').write_bytes(self.original)
        self.registry=ArtifactRegistry(self.workspace);self.store=Store(self.workspace)
        self.model=SelfModel(self.workspace,self.root,self.registry,store=self.store)
        self.owner=canonical_fixture.CanonicalOwner();self.hub=CommunicationHub(self.workspace,self.owner)
        self.broker=CanonicalSaaSBroker(self.workspace,self.root,self.invoke,
            poll_interval=.02,max_watch_seconds=5)
        self.addCleanup(self.broker.close)
        self.devices=self.open_devices()
        self.model_invocations=[]
        self.service=None

    def open_devices(self):
        return CommunicationDevices(self.workspace,self.broker,self.store,lambda:None,
            lambda:self.registry,lambda *args:None)

    def local_observation(self,operation,arguments):
        if operation=='runtime.binding':
            return {'enabled':True,'binding_digest':'a'*64,
                'local_model_url':'http://127.0.0.1:8772'}
        self.model_invocations.append((operation,deepcopy(arguments)))
        raise AssertionError('Route lifecycle must not invoke a model or provider: '+operation)

    def open_service(self, *, reopen_devices=False):
        if reopen_devices:self.devices=self.open_devices()
        self.service=BranchDevelopment(self.workspace,self.model,self.devices,self.registry,
            source_root=self.root,
            ensure_provider=lambda:(_ for _ in ()).throw(AssertionError('Unexpected provider start')),
            invoke=self.local_observation)
        return self.service

    def seed_legacy(self,schema):
        device=self.devices.get('DEVICE','device-saas')
        contract=self.devices.save('CONTRACT',LEGACY_IDS['contract'],'Plan implementacji · potrzeby i pokrycie',
            {'input_schema':TEXT_INPUT,'output_schema':deepcopy(schema)})
        binding=self.devices.save('BINDING',LEGACY_IDS['binding'],'Flota rozwoju · koordynacja R16.8',
            {'device':ref(device),'contract':ref(contract),
                'scope':{'kind':'PROJECT','source':'NONE'},'prompt_template':'{{input.message}}'})
        function=self.devices.save('FUNCTION',LEGACY_IDS['function'],'Implementacja przez flotę · koordynacja',
            {'binding':ref(binding),'defaults':{},'deck':False})
        return dict(device=device,contract=contract,binding=binding,function=function)

    def seed_custom(self):
        device=self.devices.get('DEVICE','device-saas')
        contract=self.devices.save('CONTRACT','operator-summary-contract','Operator contract',
            {'input_schema':TEXT_INPUT,'output_schema':{'type':'string','minLength':1}})
        binding=self.devices.save('BINDING','operator-summary-binding','Operator bind',
            {'device':ref(device),'contract':ref(contract),
                'scope':{'kind':'PROJECT','source':'NONE'},'prompt_template':'{{input.message}}',
                'description':'Keep this operator configuration intact.'})
        function=self.devices.save('FUNCTION','operator-summary-function','Operator action',
            {'binding':ref(binding),'defaults':{},'deck':True})
        return dict(device=device,contract=contract,binding=binding,function=function)

    def snapshot(self):
        with self.devices.db() as db:
            return {'objects':{(r['kind'],r['id'],r['revision']):r['body'] for r in db.execute(
                        'SELECT kind,id,revision,body FROM objects ORDER BY kind,id,revision')},
                    'heads':{(r['kind'],r['id']):r['revision'] for r in db.execute(
                        'SELECT kind,id,revision FROM heads ORDER BY kind,id')},
                    'sessions':{r['id']:r['body'] for r in db.execute('SELECT id,body FROM sessions ORDER BY id')},
                    'events':{r['seq']:r['body'] for r in db.execute('SELECT seq,body FROM events ORDER BY seq')}}

    def assert_preserved(self,before):
        after=self.snapshot()
        for table,records in before.items():
            for key,value in records.items():
                self.assertEqual(after[table].get(key),value,(table,key))

    def assert_no_send(self):
        self.assertEqual(self.owner.calls,[])
        self.assertEqual(self.model_invocations,[])
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)

    def prepare(self,name='new-stateful-route'):
        return self.service.prepare({'id':name,'execution_mode':'IMPLEMENT',
            'description':'Dodaj komentarz: test',
            'ref':{'kind':'SOURCE_FILE','id':'core.py'}})['run']

    def legacy_observation(self,prepared,old):
        # This is an observation/currentness check, not a fabricated admission
        # or an attempt to execute a historical program with a new authority.
        run=deepcopy(prepared)
        run['route']={kind:ref(row) for kind,row in old.items()}
        run.pop('route_contract',None)
        run.pop('plan_requirements_policy',None)
        return run

    def test_frozen_schemas_reproduce_the_actual_incompatible_port_change(self):
        self.assertEqual(sha256(canonical(LEGACY_SCHEMA).encode()).hexdigest(),
            '1cf7e5190cdf5bc593b84bfd0bd9f4ad4560e2dc1bc3650455935be4ff5dc49d')
        self.assertEqual(sha256(canonical(R16_9_4_SCHEMA).encode()).hexdigest(),
            '064644bb0f4198ed855fd6d030b18e657dd87f9431109aec22da60a447a05558')
        self.assertNotEqual(LEGACY_SCHEMA,R16_9_4_SCHEMA)

    def test_r1693_populated_workspace_upgrades_and_prepares_without_rewriting_old_graph(self):
        old=self.seed_legacy(LEGACY_SCHEMA)
        old_session=self.devices.create_session({'session_id':'historical-fleet-session',
            'function':ref(old['function']),'name':'Historical fleet'})
        historical_artifact=self.registry.put({'id':'historical-development-mission',
            'kind':'BRANCH_DEVELOPMENT_REQUEST','name':'Historical rejected mission','scope':'CANDIDATE',
            'payload':{'id':'historical-development-mission','state':'REJECTED',
                'workflow':'lion.fleet-development/v1','route_mode':'FLEET',
                'coordination_profile':COORDINATION_PROFILE,
                'route':{kind:ref(row) for kind,row in old.items()},
                'reason':'COORDINATION_NEED_PATH','authority_effect':'NONE','source_effect':'NONE'}},0)['artifact']
        custom=self.seed_custom();before=self.snapshot()
        self.open_service()
        run=self.prepare()
        self.assertEqual(run['state'],'PREPARED')
        self.assertEqual(run['route_contract']['policy'],'IMMUTABLE_FLEET_ROUTE_BUNDLE_V1')
        for kind in ('function','binding','contract'):
            self.assertNotEqual(run['route'][kind]['id'],old[kind]['id'])
        self.assertEqual(self.service.get(run['id'])['run']['route_contract'],run['route_contract'])
        self.assert_preserved(before)
        self.assertEqual(self.devices.session(old_session['id']),old_session)
        self.assertEqual(self.registry.get(historical_artifact['id'])['artifact'],historical_artifact)
        for kind,row in custom.items():
            self.assertEqual(self.devices.get(kind.upper(),row['id'],row['revision']),row)
        self.service._current(run)
        self.assert_no_send()

    def test_r1694_populated_workspace_gets_coherent_new_route_without_mutating_old_port(self):
        old=self.seed_legacy(R16_9_4_SCHEMA);before=self.snapshot()
        self.open_service()
        run=self.prepare('upgraded-r1694')
        resolved=self.service.fleet.route_for(run)
        self.assertEqual({k:ref(v) for k,v in resolved.items()},run['route'])
        self.assertEqual(resolved['binding']['data']['contract'],ref(resolved['contract']))
        self.assertEqual(resolved['function']['data']['binding'],ref(resolved['binding']))
        self.assertEqual(self.service.fleet.schema_for(run),R16_9_13_SCHEMA)
        self.assertNotEqual(resolved['contract']['id'],old['contract']['id'])
        self.assert_preserved(before)
        self.assert_no_send()

    def test_reopen_is_idempotent_and_keeps_exact_saved_route_receipt(self):
        self.seed_legacy(LEGACY_SCHEMA);self.open_service()
        run=self.prepare('reopen-route');route=deepcopy(run['route'])
        receipt=deepcopy(run['route_contract']);before=self.snapshot()
        for _ in range(2):
            self.open_service(reopen_devices=True)
            stored=self.service.get(run['id'])['run']
            self.assertEqual(stored['route'],route)
            self.assertEqual(stored['route_contract'],receipt)
            self.service._current(stored)
            self.assertEqual(self.snapshot(),before)
        self.assert_no_send()

    def test_legacy_currentness_and_schema_use_saved_refs_without_global_rebinding(self):
        old=self.seed_legacy(LEGACY_SCHEMA);self.open_service()
        current=self.prepare('legacy-observation')
        historical=self.legacy_observation(current,old)
        self.assertEqual(self.service.fleet.schema_for(historical),LEGACY_SCHEMA)
        self.assertEqual({k:ref(v) for k,v in self.service.fleet.route_for(historical).items()},historical['route'])
        self.service._current(historical)
        self.service._current(current)
        self.assertNotEqual(historical['route'],current['route'])
        self.assertEqual(self.service.fleet.schema_for(current),R16_9_13_SCHEMA)
        self.assert_no_send()

    def test_legacy_head_advance_blocks_old_run_but_does_not_rebind_it_to_current(self):
        old=self.seed_legacy(LEGACY_SCHEMA);self.open_service()
        current=self.prepare('head-advance')
        historical=self.legacy_observation(current,old)
        data=deepcopy(old['contract']['data']);data['description']='Operator revision'
        self.devices.save('CONTRACT',old['contract']['id'],old['contract']['name'],
            data,expected_revision=old['contract']['revision'])
        with self.assertRaises((ConflictError,ValueError)):
            self.service.fleet.route_for(historical)
        self.assertEqual(historical['route']['contract'],ref(old['contract']))
        self.service._current(current)
        self.assert_no_send()

    def test_archived_legacy_member_blocks_exact_old_route_and_preserves_new_route(self):
        old=self.seed_legacy(LEGACY_SCHEMA);self.open_service()
        current=self.prepare('archived-route')
        historical=self.legacy_observation(current,old)
        row=old['binding']
        self.devices.save('BINDING',row['id'],row['name'],row['data'],
            expected_revision=row['revision'],status='ARCHIVED')
        with self.assertRaises((ConflictError,ValueError)):
            self.service.fleet.route_for(historical)
        self.service._current(current)
        self.assert_no_send()

    def test_mixed_route_members_cannot_bypass_exact_graph_links(self):
        old=self.seed_legacy(LEGACY_SCHEMA);self.open_service()
        run=self.prepare('mixed-route')
        damaged=deepcopy(run);damaged['route']['binding']=ref(old['binding'])
        with self.assertRaises((ConflictError,ValueError)):
            self.service.fleet.route_for(damaged)
        self.service._current(run)
        self.assert_no_send()

    def test_missing_pinned_member_does_not_fall_back_to_global_route(self):
        old=self.seed_legacy(LEGACY_SCHEMA);self.open_service()
        current=self.prepare('missing-route')
        historical=self.legacy_observation(current,old)
        with self.devices.db() as db:
            db.execute('DELETE FROM objects WHERE kind=? AND id=? AND revision=?',
                ('BINDING',old['binding']['id'],old['binding']['revision']))
        with self.assertRaises((ConflictError,ValueError,KeyError)):
            self.service.fleet.route_for(historical)
        self.service._current(current)
        self.assert_no_send()

    def test_changed_route_receipt_cannot_authorize_a_different_bundle(self):
        self.open_service()
        run=self.prepare('changed-receipt')
        damaged=deepcopy(run)
        damaged['route_contract']['bundle_digest']='0'*64
        with self.assertRaises((ConflictError,ValueError)):
            self.service.fleet.route_for(damaged)
        self.service._current(run)
        self.assert_no_send()

    def test_second_graph_write_failure_rolls_back_contract_binding_function_and_outbox(self):
        before=self.snapshot();original=self.devices.save;attempted=[]
        def fail_second(kind,*args,**kwargs):
            attempted.append(kind)
            if len(attempted)==2:
                raise OSError('CONTROLLED_SECOND_ROUTE_WRITE_FAILURE')
            return original(kind,*args,**kwargs)
        with patch.object(self.devices,'save',side_effect=fail_second):
            with self.assertRaisesRegex(OSError,'CONTROLLED_SECOND_ROUTE_WRITE_FAILURE'):
                ensure_route(self.devices,COORDINATION_PROFILE,R16_9_4_SCHEMA)
        self.assertEqual(attempted,['CONTRACT','BINDING'])
        self.assertEqual(self.snapshot(),before)
        with self.devices.db() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM mirror WHERE id LIKE 'comm:%fleet-owned-%'").fetchone()[0],0)
        complete=ensure_route(self.devices,COORDINATION_PROFILE,R16_9_4_SCHEMA)
        self.assertEqual(complete['binding']['data']['contract'],ref(complete['contract']))
        self.assertEqual(complete['function']['data']['binding'],ref(complete['binding']))
        self.assert_no_send()

    def test_concurrent_separate_device_owners_publish_one_complete_identical_route(self):
        before=self.snapshot()
        owners=[self.devices,*[self.open_devices() for _ in range(3)]]
        with ThreadPoolExecutor(max_workers=4) as pool:
            routes=list(pool.map(lambda owner:ensure_route(owner,COORDINATION_PROFILE,R16_9_4_SCHEMA),owners))
        expected={k:ref(v) for k,v in routes[0].items()}
        for route in routes:
            self.assertEqual({k:ref(v) for k,v in route.items()},expected)
            self.assertEqual(route['binding']['data']['contract'],ref(route['contract']))
            self.assertEqual(route['function']['data']['binding'],ref(route['binding']))
        for kind in ('contract','binding','function'):
            history=self.devices.history(kind.upper(),routes[0][kind]['id'])['versions']
            self.assertEqual(len(history),1)
            self.assertEqual(history[0]['revision'],1)
        self.assert_preserved(before)
        self.assert_no_send()

    def test_same_owned_id_revision_change_never_silently_rebinds_or_overwrites_run(self):
        self.open_service();run=self.prepare('changed-owned-id')
        original=deepcopy(run['route']);contract=self.service.fleet.route_for(run)['contract']
        data=deepcopy(contract['data']);data['description']='Explicit local edit to the owned record'
        self.devices.save('CONTRACT',contract['id'],contract['name'],data,
            expected_revision=contract['revision'])
        before=self.snapshot()
        for _ in range(2):
            with self.assertRaises((ConflictError,ValueError)):
                self.service.fleet.route_for(run)
            with self.assertRaises((ConflictError,ValueError)):
                self.service.fleet.route(COORDINATION_PROFILE)
            self.assertEqual(self.snapshot(),before)
        self.assertEqual(self.service.get(run['id'])['run']['route'],original)
        self.assertEqual(self.devices.get('CONTRACT',contract['id'])['revision'],2)
        self.assert_no_send()


if __name__=='__main__':unittest.main()

