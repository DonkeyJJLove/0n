"""Exact historical/current fleet ports through production canonical planning.

Historical instruction text is frozen from R16.9.3, not synthesized by the
current implementation. No provider execution or external model call occurs.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest

import test_fleet_r16_7 as fixture
from test_fleet_route_upgrade_r16_9_5 import LEGACY_SCHEMA, R16_9_4_SCHEMA
from lion_studio.cognitive_prompt import cognitive_prompt
from lion_studio.development_fleet import COORDINATION_PROFILE, COORDINATED_PLAN_ID, FleetWorkflow
from lion_studio.store import canonical

LEGACY_INSTRUCTION = "FLEET_TYPED_OUTPUT_V2; schema=lion.fleet-implementation-plan/v2. Tylko JSON według dołączonego output_schema. Zaplanuj cel i integrację z istniejącym kodem, sprawdzenia i rollback; changes=[]. verification zawsze tablica. 1..limits.max_tasks zadań, różne drone_id, acykliczny depends_on; wspólny plik wymaga kolejności. Dokładne request_id/intent_digest i refs z DATA. order.instruction do1200 znaków, verification1..8 tekstów do300, do4 plików. Respektuj execution_capabilities i local_input_contract: pełny LOCAL prompt to LPCL+order+metadane+kod. Dziel zadania tak, aby kompletne potrzebne fragmenty zmieściły się. W task.source_requirements podaj READ_RANGE,path,reason i qualified symbol albo start_line/end_line. Nie wymagaj całej klasy zamiast edytowanej metody. Braki blokujące: worker_tasks=[], needs=[{kind,reason,...}]. INPUT_FILE to nieobecne wejście; READ_RANGE to brak zakresu wybranego pliku; CAPABILITY brak wykonawcy; VERIFICATION brak sprawdzenia; OUTPUT_ARTIFACT planowany wynik; INTENT_AMBIGUITY niejasny cel. unknowns to zastrzeżenia. Nie pytaj ponownie o obecne zakresy. Tylko dopuszczone istniejące pliki; bez tworzenia, testów, narzędzi i nowych usług. Zachowaj niezmieniane ustawienia. LOCAL proponuje minimalne podmiany; aplikacja weryfikuje, SaaS recenzuje, owner zapisuje i odczytuje. Nie utożsamiaj recenzji/składni z dowodem zachowania. Wynik jest propozycją. needs: kind,reason oraz zależnie od rodzaju path,sha256,start_line,end_line,symbol,capability,predicate; kind: INPUT_FILE,READ_RANGE,CAPABILITY,VERIFICATION,OUTPUT_ARTIFACT,INTENT_AMBIGUITY,UNCLASSIFIED. steps/unknowns/needs do32; task.source_requirements do24.\nWZÓR JSON:\n{\"changes\":[],\"needs\":[],\"schema\":\"lion.fleet-implementation-plan/v2\",\"steps\":[{\"depends_on\":[],\"description\":\"Implementacja, weryfikacja i rollback\",\"id\":\"s1\",\"source_refs\":[\"<ścieżka z source_package>\"],\"target_refs\":[\"<id z targets>\"],\"title\":\"Zmiana\",\"verification\":[\"Sprawdzalny warunek\"]}],\"summary\":\"Cel i integracja\",\"title\":\"Plan\",\"unknowns\":[],\"worker_tasks\":[{\"depends_on\":[],\"drone_id\":\"drone:builder-01\",\"id\":\"t1\",\"order\":{\"instruction\":\"Minimalne podmiany istniejącego kodu\",\"intent_digest\":\"<DATA.intent_digest>\",\"request_id\":\"<DATA.request_id>\",\"schema\":\"lion.source-worker-order/v1\",\"source_refs\":[\"<ścieżka>\"],\"verification\":[\"Warunek do sprawdzenia, a nie deklaracja PASS\"],\"worker_ref\":\"worker.source.local\"},\"source_requirements\":[{\"kind\":\"READ_RANGE\",\"path\":\"<ścieżka z source_package>\",\"reason\":\"Pełne ciało potrzebne do tej zmiany\",\"symbol\":\"<qualified_name z symbols>\"}]}]}"
LEGACY_V1_INSTRUCTION = "FLEET_TYPED_OUTPUT_V1; schema=lion.fleet-implementation-plan/v1. Sporządź pełny plan implementacji celu. Zwróć wyłącznie JSON według wzoru; zamień placeholders na dokładne wartości DATA. verification ZAWSZE jest tablicą tekstów, również dla jednego warunku. depends_on, source_refs, target_refs, unknowns, steps, changes, worker_tasks są tablicami. Podziel realne zmiany na 1..limits.max_tasks zadań dla różnych drone_id i jawnego DAG depends_on. Zadania wspólnego pliku muszą być uporządkowane zależnością. Nie deklaruj zadań, które nie mogą proponować zmian w wybranych istniejących plikach. Gdy brak potrzebnych źródeł, zwróć worker_tasks=[] i opisz braki w unknowns; nie wymyślaj źródeł, API ani gotowych workerów. W source_refs tylko source_package. Workers LOCAL zwracają minimalne podmiany kodu; nie piszą plików ani nie uruchamiają testów. Aplikacja kontroluje propozycje, przekazuje scalony wynik recenzentowi i osobno zapisuje dopuszczony bundle. Order.instruction maks.1200 znaków, verification 1..8 tekstów po maks.300 znaków; do 4 plików i 5000 znaków kodu łącznie na zadanie. Pełny plan obejmuje integrację, sprawdzenie i rollback. Wynik jest propozycją, changes=[].\nWZÓR JSON:\n{\"changes\":[],\"schema\":\"lion.fleet-implementation-plan/v1\",\"steps\":[{\"depends_on\":[],\"description\":\"Implementacja, weryfikacja i rollback\",\"id\":\"s1\",\"source_refs\":[\"<ścieżka z source_package>\"],\"target_refs\":[\"<id z targets>\"],\"title\":\"Zmiana\",\"verification\":[\"Sprawdzalny warunek\"]}],\"summary\":\"Cel i integracja\",\"title\":\"Plan\",\"unknowns\":[],\"worker_tasks\":[{\"depends_on\":[],\"drone_id\":\"drone:builder-01\",\"id\":\"t1\",\"order\":{\"instruction\":\"Minimalne podmiany istniejącego kodu\",\"intent_digest\":\"<DATA.intent_digest>\",\"request_id\":\"<DATA.request_id>\",\"schema\":\"lion.source-worker-order/v1\",\"source_refs\":[\"<ścieżka>\"],\"verification\":[\"Warunek do sprawdzenia, a nie deklaracja PASS\"],\"worker_ref\":\"worker.source.local\"}}]}"


class FleetSchemaTransportTests(unittest.TestCase):
    setUp=fixture.FleetTests.setUp
    invoke=fixture.FleetTests.invoke
    wait_for=fixture.FleetTests.wait_for
    ready=fixture.FleetTests.ready

    def prompt(self,instruction,call_id='final'):
        return cognitive_prompt(instruction,
            {'data_digest':'a'*64,'part_count':5,
             'context_source':'previous ordered DATA.fragment packets in this exact conversation'},
            mission_id='mission-route-transport',call_id=call_id,provider='SAAS',
            recipient_kind='LOGICAL_DRONE',recipient_id='drone:architect')[0]

    def plan(self,text,schema,name):
        self.capture=[]
        invoke=self.broker.invoke
        def observer(operation,arguments):
            if operation=='communication.plan':
                self.capture.append(deepcopy(arguments))
            return invoke(operation,arguments)
        self.broker.invoke=observer
        try:
            conversation=self.broker.conversation('Frozen schema transport')
            return self.broker.plan({'request_id':name,'conversation_id':conversation['id'],
                'message':text,'route':'SAAS','role':'MODEL',
                'source':{'communication':{'mission_id':'mission-route-transport'}},
                'artifacts':[{'id':'ports-and-contract','media_type':'application/json',
                    'content':canonical({'input':{'message':text},'output_schema':schema})}]})
        finally:
            self.broker.invoke=invoke

    def port(self):
        context=self.capture[-1]['context']
        rows=context['application_projection']['artifacts']
        return next(row['content_json'] for row in rows if row['id']=='ports-and-contract')

    def assert_not_projected(self,text,schema,name):
        try:
            self.plan(text,schema,name)
        except ValueError as error:
            self.assertIn('COMPILED_PROMPT_8000_LIMIT',str(error))
        self.assertEqual(self.port()['output_schema'],schema)
        self.assertNotIn('schema_ref',self.port()['output_schema'])
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),0)

    def assert_projected(self,text,schema,name):
        exchange=self.plan(text,schema,name)
        self.assertEqual(self.port()['output_schema'],{
            'schema_ref':COORDINATED_PLAN_ID,
            'source_sha256':sha256(canonical(schema).encode()).hexdigest(),
            'projection_policy':'FLEET_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V2'})
        self.assertLessEqual(len(exchange['payload']),7000)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)
        self.assertEqual(self.owner.count('runtime.conversations.dispatch'),0)
        return exchange

    def test_old_exact_port_projects_without_requiring_fields_added_in_r1694(self):
        self.ready()
        self.assertNotIn('destination',LEGACY_INSTRUCTION)
        self.assertNotIn('verification_profile',LEGACY_INSTRUCTION)
        self.assert_projected(self.prompt(LEGACY_INSTRUCTION),LEGACY_SCHEMA,'old-exact-schema')

    def test_current_exact_port_projects_with_its_full_declared_shape(self):
        self.ready()
        instruction=FleetWorkflow.plan_instruction(COORDINATION_PROFILE)
        self.assertIn('destination',instruction)
        self.assertIn('verification_profile',instruction)
        self.assert_projected(self.prompt(instruction),R16_9_4_SCHEMA,'current-exact-schema')

    def test_legacy_v1_exact_port_retains_original_projection_and_schema_digest(self):
        self.ready()
        path=Path(__file__).parents[1]/'src/lion_studio/data/fleet_plan_schema_v1_r16_9_3.json'
        schema=json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(sha256(canonical(schema).encode()).hexdigest(),
            '43a1ad9b4be9fa4600d31583b6d972e7a2831aea344732ae2d735a51930021e3')
        exchange=self.plan(self.prompt(LEGACY_V1_INSTRUCTION),schema,'legacy-v1-schema')
        projected=self.port()['output_schema']
        self.assertEqual(projected['source_sha256'],sha256(canonical(schema).encode()).hexdigest())
        self.assertEqual(projected['schema_ref'],'lion.fleet-implementation-plan/v1')
        self.assertEqual(projected['projection_policy'],'FLEET_SCHEMA_DESCRIBED_IN_OPERATOR_REQUEST_V1')
        self.assertLessEqual(len(exchange['payload']),7000)
        self.assertEqual(self.owner.count('runtime.conversations.chat'),0)

    def test_unknown_or_modified_port_is_not_projected_despite_claimed_owned_instruction(self):
        self.ready()
        text=self.prompt(FleetWorkflow.plan_instruction(COORDINATION_PROFILE))
        altered=deepcopy(R16_9_4_SCHEMA)
        altered['properties']['worker_tasks']['maxItems']=9
        extended=deepcopy(LEGACY_SCHEMA)
        extended['properties']['unowned_extra']={'type':'boolean'}
        for index,schema in enumerate((altered,extended)):
            with self.subTest(index=index):
                self.assert_not_projected(text,schema,'modified-schema-'+str(index))

    def test_old_port_missing_normative_kind_description_is_not_projected(self):
        self.ready()
        instruction=LEGACY_INSTRUCTION.replace('UNCLASSIFIED','UNRESOLVED')
        self.assertNotIn('UNCLASSIFIED',instruction)
        self.assert_not_projected(self.prompt(instruction),LEGACY_SCHEMA,'old-description-incomplete')

    def test_current_port_requires_new_field_descriptions_before_compression(self):
        self.ready()
        instruction=FleetWorkflow.plan_instruction(COORDINATION_PROFILE)
        for index,field in enumerate(('destination','verification_profile')):
            with self.subTest(field=field):
                altered=instruction.replace(field,'omitted_field')
                self.assertNotIn(field,altered)
                self.assert_not_projected(self.prompt(altered),R16_9_4_SCHEMA,
                    'new-description-incomplete-'+str(index))

    def test_stored_old_final_call_preserves_bytes_and_schema_when_admitted_after_reopen(self):
        self.ready()
        # A final call can be durable before it has a broker exchange. The
        # upgraded adapter must not rerender it from the latest instruction.
        final=self.prompt(LEGACY_INSTRUCTION,'stored-r1693-final')
        calls=[{'kind':'context','text':'Frozen context packet '+str(index)}
            for index in range(5)]
        calls.append({'kind':'final','text':final,'schema':deepcopy(LEGACY_SCHEMA)})
        sequence=json.loads(json.dumps({'kind':'plan','index':5,'calls':calls}))
        before=canonical(sequence)
        call=sequence['calls'][sequence['index']]
        self.assert_projected(call['text'],call['schema'],'old-final-new-admission')
        self.assertEqual(canonical(sequence),before)
        context=self.capture[-1]['context']
        self.assertEqual(context['operator_request'],final)
        self.assertEqual(context['operator_request_sha256'],sha256(final.encode()).hexdigest())
        self.assertEqual(self.port()['input']['message'],
            {'context_ref':'operator_request','sha256':sha256(final.encode()).hexdigest()})
        self.assertEqual(self.port()['output_schema']['source_sha256'],
            '1cf7e5190cdf5bc593b84bfd0bd9f4ad4560e2dc1bc3650455935be4ff5dc49d')


if __name__=='__main__':unittest.main()
