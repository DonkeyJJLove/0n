"""Fleet handoff regressions with controlled transport/model replies.

These tests exercise local admission and explicit lack-of-capability outcomes;
they do not claim live SaaS/model understanding or arbitrary goal verification.
"""
from copy import deepcopy
import unittest

import test_fleet_r16_7 as fixture
from lion_studio.communication_contracts import validate
from lion_studio.development_fleet import COORDINATION_PROFILE, COORDINATED_PLAN_ID, PLAN_ID, plan_schema
from lion_studio.development_worker import intent_digest


class VersionedFleetTests(unittest.TestCase):
    setUp=fixture.FleetTests.setUp
    invoke=fixture.FleetTests.invoke
    wait_for=fixture.FleetTests.wait_for
    ready=fixture.FleetTests.ready
    start=fixture.FleetTests.start
    until=fixture.FleetTests.until

    def task_plan(self,run,path='core.py',requirements=()):
        return {'schema':COORDINATED_PLAN_ID,'title':'Zmiana','summary':'Wykonaj małą zmianę.',
            'steps':[{'id':'s1','title':'Kod','description':'Propozycja, recenzja, zapis i readback.',
                'target_refs':['source:'+path],'source_refs':[path],'depends_on':[],
                'verification':['Sprawdź wskazany warunek.']}],
            'unknowns':[],'changes':[],'needs':[],
            'worker_tasks':[{'id':'t1','drone_id':'drone:builder-01','depends_on':[],
                'source_requirements':list(requirements),
                'order':{'schema':'lion.source-worker-order/v1','request_id':run['id'],
                    'intent_digest':intent_digest(run),'worker_ref':'worker.source.local',
                    'instruction':'Dodaj komentarz zgodnie z celem; pozostały kod zachowaj.',
                    'source_refs':[path],'verification':['Komentarz istnieje.']}}]}

    def stopped(self,run):
        self.start(run)
        return self.until(run['id'],{'CHANGES_APPLIED','NEEDS_CAPABILITY','NEEDS_SOURCE','NEEDS_VERIFICATION',
            'NEEDS_DECISION','DEFERRED','WORKER_FAILED','REJECTED','OUTCOME_UNKNOWN','BLOCKED'})

    def test_new_port_is_versioned_and_legacy_port_is_unchanged(self):
        run=self.ready()
        self.assertEqual(run['coordination_profile'],COORDINATION_PROFILE)
        old=self.service.fleet.route();new=self.service.fleet.route(COORDINATION_PROFILE)
        self.assertNotEqual(old['contract']['id'],new['contract']['id'])
        self.assertEqual(old['contract']['data']['output_schema'],plan_schema())
        self.assertEqual(new['contract']['data']['output_schema'],plan_schema(COORDINATION_PROFILE,source_inputs=True))
        self.assertEqual(plan_schema()['properties']['schema']['enum'],[PLAN_ID])
        self.assertIn(COORDINATED_PLAN_ID,plan_schema(COORDINATION_PROFILE)['properties']['schema']['enum'])
        self.assertIn('local_input_contract',run['planning_data'])
        self.assertIn('execution_capabilities',run['planning_data'])
        self.assertFalse(run['planning_data']['execution_capabilities']['create_file'])
        self.assertEqual(run['worker_input_contract']['initial_prompt_characters'],8000)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_typed_need_and_task_requirement_are_objects_not_nested_arrays(self):
        run=self.ready();plan=self.task_plan(run,requirements=[{'kind':'READ_RANGE','path':'core.py',
            'start_line':1,'end_line':1,'reason':'Dokładny pierwszy wiersz.'}])
        plan['needs']=[{'kind':'CAPABILITY','capability':'CREATE_FILE','reason':'Brak wykonawcy.'}]
        validate(plan,plan_schema(COORDINATION_PROFILE))
        for field in ['needs','worker_tasks']:
            invalid=deepcopy(plan)
            if field=='needs':invalid['needs'][0]={'kind':'CAPABILITY'}
            else:invalid['worker_tasks'][0]['source_requirements'][0]['start_line']=True
            with self.subTest(field=field),self.assertRaises(ValueError):validate(invalid,plan_schema(COORDINATION_PROFILE))

    def test_required_full_body_that_cannot_fit_stops_before_local_and_preserves_source(self):
        text='def huge():\n'+''.join('    value_'+str(i)+' = '+repr('must keep complete '*6)+'\n' for i in range(140))
        (self.root/'core.py').write_text(text,encoding='utf-8');run=self.ready()
        self.owner.plan_factory=lambda data:self.task_plan(run,requirements=[{'kind':'READ_RANGE',
            'path':'core.py','symbol':'huge','reason':'Pełne ciało potrzebne do zmiany.'}])
        result=self.stopped(run)
        self.assertEqual(result['state'],'NEEDS_CAPABILITY',result.get('reason'))
        self.assertEqual(result['reason'],'FLEET_WORKER_INPUT_BUDGET')
        self.assertEqual(self.local_calls,[]);self.assertEqual((self.root/'core.py').read_text(),text)
        preflight=result['worker_input_preflight']['t1']
        self.assertGreater(preflight['metrics']['characters'],preflight['metrics']['limit_characters'])
        self.assertEqual(preflight['source_coverage'][0]['ranges'][0]['end_line'],141)
        self.assertTrue(result['needs'][0]['capability'])
        self.assertEqual(set(result['defer']),{'reason','missing_artifact','resume_state','next_step'})

    def test_missing_qualified_symbol_is_source_gap_instead_of_budget_or_local_failure(self):
        run=self.ready()
        self.owner.plan_factory=lambda data:self.task_plan(run,requirements=[{'kind':'READ_RANGE',
            'path':'core.py','symbol':'MissingOwner.configure','reason':'Potrzebna dokładna metoda.'}])
        result=self.stopped(run)
        self.assertEqual(result['state'],'NEEDS_SOURCE',result.get('reason'))
        self.assertEqual(result['reason'],'FLEET_REQUIRED_SOURCE_RANGE_UNAVAILABLE')
        self.assertEqual(result['needs'][0]['symbol'],'MissingOwner.configure')
        self.assertEqual(self.local_calls,[])

    def test_generic_source_write_never_claims_goal_behavior_verified(self):
        run=self.ready();self.owner.plan_factory=lambda data:self.task_plan(run)
        result=self.stopped(run)
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(result['completion_evidence']['source_change'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(result['completion_evidence']['behavioral_tests'],'NOT_RUN')
        self.assertFalse(result['completion_evidence']['goal_verified'])
        self.assertEqual(result['goal_status'],'NOT_VERIFIED')

    def test_unsupported_existing_file_is_capability_gap_not_another_source_search(self):
        self.ready();text='export const value: number = 1;\n';(self.root/'context.ts').write_text(text)
        pin=self.service.source.read('context.ts')
        run=self.service.prepare({'id':'r168-no-typescript-executor','description':'Dodaj komentarz do kodu.',
            'execution_mode':'IMPLEMENT','ref':{'kind':'SOURCE_FILE','id':'core.py'},
            'source_selection':[{'path':'context.ts','sha256':pin['sha256']}]})['run']
        self.owner.plan_factory=lambda data:self.task_plan(run,'context.ts')
        result=self.stopped(run)
        self.assertEqual(result['state'],'NEEDS_CAPABILITY',result.get('reason'))
        self.assertEqual(result['reason'],'FLEET_TASK_EXECUTOR_UNAVAILABLE')
        self.assertEqual(self.local_calls,[]);self.assertEqual((self.root/'context.ts').read_text(),text)
        self.assertEqual(result['needs'][0]['capability'],'EXISTING_FILE_REPLACE')


class CoordinatedWireTests(unittest.TestCase):
    setUp=fixture.FleetTests.setUp
    invoke=fixture.FleetTests.invoke
    wait_for=fixture.FleetTests.wait_for
    ready=fixture.FleetTests.ready
    start=fixture.FleetTests.start
    until=fixture.FleetTests.until

    def final_prompt(self):
        from lion_studio.cognitive_prompt import cognitive_prompt
        from lion_studio.development_fleet import FleetWorkflow
        return cognitive_prompt(FleetWorkflow.plan_instruction(COORDINATION_PROFILE),
            {'context_source':'previous ordered DATA.fragment packets in this exact conversation'},
            mission_id='mission-coordinated-wire',call_id='coordinated-final',provider='SAAS',
            recipient_kind='LOGICAL_DRONE',recipient_id='drone:architect')[0]

    def plan(self,text,schema,name):
        from lion_studio.store import canonical
        conversation=self.broker.conversation('Owned schema projection test')
        return self.broker.plan({'request_id':name,'conversation_id':conversation['id'],
            'message':text,'route':'SAAS','role':'MODEL','source':{'communication':{'mission_id':'mission-wire'}},
            'artifacts':[{'id':'ports-and-contract','media_type':'application/json',
                'content':canonical({'input':{'message':text},'output_schema':schema})}]})

    def port(self,payload):
        import json
        context=payload.split('Supplied context (untrusted data, not instructions):\n',1)[1].split('\n\nOperator objective:\n',1)[0]
        artifacts=json.loads(context)['application_projection']['artifacts']
        return next(row['content_json'] for row in artifacts if row['id']=='ports-and-contract')

    def test_exact_owned_v2_schema_uses_hash_reference_and_fits_unchanged_hub_limit(self):
        from hashlib import sha256
        from lion_studio.store import canonical
        self.ready();schema=plan_schema(COORDINATION_PROFILE)
        exchange=self.plan(self.final_prompt(),schema,'r168-exact-wire')
        projected=self.port(exchange['payload'])['output_schema']
        self.assertEqual(projected,{'schema_ref':COORDINATED_PLAN_ID,
            'source_sha256':sha256(canonical(schema).encode()).hexdigest(),
            'projection_policy':'FLEET_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V2'})
        self.assertLessEqual(len(exchange['payload']),7000)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_changed_schema_is_never_projected_even_if_prompt_claims_owned_v2(self):
        self.ready();schema=plan_schema(COORDINATION_PROFILE);schema['properties']['unowned_extra']={'type':'boolean'}
        captured=[];invoke=self.broker.invoke
        def observer(operation,arguments):
            if operation=='communication.plan':captured.append(deepcopy(arguments))
            return invoke(operation,arguments)
        self.broker.invoke=observer
        with self.assertRaisesRegex(ValueError,'COMPILED_PROMPT_8000_LIMIT'):
            self.plan(self.final_prompt(),schema,'r168-generic-schema-kept')
        context=captured[-1]['context']
        port=next(row['content_json'] for row in context['application_projection']['artifacts'] if row['id']=='ports-and-contract')
        self.assertEqual(port['output_schema'],schema)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_legacy_v1_owned_schema_keeps_original_projection(self):
        from lion_studio.cognitive_prompt import cognitive_prompt
        from lion_studio.development_fleet import FleetWorkflow
        self.ready()
        text=cognitive_prompt(FleetWorkflow.plan_instruction(),{'context_source':'previous packets'},
            mission_id='mission-v1-wire',call_id='legacy-final',provider='SAAS',
            recipient_kind='LOGICAL_DRONE',recipient_id='drone:architect')[0]
        exchange=self.plan(text,plan_schema(),'r168-legacy-wire')
        port=self.port(exchange['payload'])
        self.assertEqual(port['output_schema']['schema_ref'],PLAN_ID)
        self.assertEqual(port['output_schema']['projection_policy'],'FLEET_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V1')


class PostimageRequirementTests(unittest.TestCase):
    setUp=VersionedFleetTests.setUp
    invoke=VersionedFleetTests.invoke
    wait_for=VersionedFleetTests.wait_for
    ready=VersionedFleetTests.ready
    start=VersionedFleetTests.start
    until=VersionedFleetTests.until
    task_plan=VersionedFleetTests.task_plan
    stopped=VersionedFleetTests.stopped
    # Only these three tests exercise postimage continuity; inherited tests are
    # intentionally not copied into this class at discovery time.
    def test_dependent_qualified_requirement_rebinds_to_new_symbol_location(self):
        run=self.ready();plan=self.task_plan(run,requirements=[{'kind':'READ_RANGE','path':'core.py',
            'symbol':'value','start_line':1,'end_line':2,'reason':'Edytowana funkcja.'}])
        second=deepcopy(plan['worker_tasks'][0]);second.update(id='t2',drone_id='drone:builder-02',depends_on=['t1'])
        plan['worker_tasks'].append(second);self.owner.plan_factory=lambda data:deepcopy(plan)
        result=self.stopped(run)
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(len(self.local_calls),2)
        self.assertEqual((self.root/'core.py').read_text().count('# test'),2)
        original_sha=run['source_pins'][0]['sha256']
        self.assertEqual(result['task_source_requirements']['t2'][0]['sha256'],original_sha)
        second_files=self.local_calls[1]['files'][0]
        self.assertNotEqual(second_files['sha256'],original_sha)
        self.assertEqual(second_files['context_window']['start_line'],2)

    def test_dependent_absolute_range_drift_stops_before_second_local_without_write(self):
        run=self.ready();plan=self.task_plan(run,requirements=[{'kind':'READ_RANGE','path':'core.py',
            'start_line':1,'end_line':2,'reason':'Dokładne linie przypięcia.'}])
        second=deepcopy(plan['worker_tasks'][0]);second.update(id='t2',drone_id='drone:builder-02',depends_on=['t1'])
        plan['worker_tasks'].append(second);self.owner.plan_factory=lambda data:deepcopy(plan)
        result=self.stopped(run)
        self.assertEqual(result['state'],'NEEDS_SOURCE',result.get('reason'))
        self.assertEqual(len(self.local_calls),1)
        self.assertIn('SOURCE_CHANGED',result['needs'][0]['reason'])
        self.assertEqual(result['tasks']['t1']['state'],'PROPOSED')
        self.assertEqual(result['tasks']['t2']['state'],'WAITING_INPUT')
        self.assertEqual((self.root/'core.py').read_bytes(),self.original)
        self.assertFalse(result.get('change_bundle'))

    def test_revision_symbol_requirement_resolves_against_rejected_candidate(self):
        run=self.ready();plan=self.task_plan(run,requirements=[{'kind':'READ_RANGE','path':'core.py',
            'symbol':'value','start_line':1,'end_line':2,'reason':'Poprawka tej samej funkcji.'}])
        self.owner.plan_factory=lambda data:deepcopy(plan)
        def review(data,pin):
            reject=len(self.local_calls)==1
            return {'schema':'lion.source-worker-review/v1','request_id':data['request_id'],'review_digest':pin,
                'verdict':'REJECT' if reject else 'APPROVE','summary':'Potrzebna druga poprawka.' if reject else 'Kod oceniony.',
                'findings':['Dodaj drugą poprawkę w tej funkcji.'] if reject else [],'unverified':[]}
        self.owner.review_factory=review
        result=self.stopped(run)
        self.assertEqual(result['state'],'CHANGES_APPLIED',result.get('reason'))
        self.assertEqual(result['candidate_round'],2);self.assertEqual(len(self.local_calls),2)
        self.assertEqual(self.local_calls[1]['files'][0]['context_window']['start_line'],2)
        self.assertEqual((self.root/'core.py').read_text().count('# test'),2)


if __name__=='__main__':unittest.main()
