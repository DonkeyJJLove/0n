"""Captured LOCAL final outputs at the non-executable outline boundary.

The two final answers are incident evidence, not a live-model success claim.
Pure contract checks and real local journals run with controlled provider owners;
no SaaS, external model, user source tree or native process is contacted.
"""
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import unittest

import test_local_outline_integration_r16_9 as integration_fixture
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.development_coordination import need_schema, normalize_needs
from lion_studio.development_outline import (ATTEMPT_TOKENS, POLICY, RECOVERY_POLICY,
    SEMANTICS_POLICY, OUTPUT_BYTES, OutlineError, invoke_outline, prepare_attempt, prepare_outline,
    validate_outline_result)
from lion_studio.development_plan_format import PLAN_CODEC_POLICY
from lion_studio.development_sources import projected_file
from lion_studio.store import digest


FIXTURE = json.loads((Path(__file__).parent / 'fixtures' / 'outline_semantics_r16_9_6.json').read_text(encoding='utf-8'))
VERIFICATION_PROBE = json.loads((Path(__file__).parent / 'fixtures' / 'outline_verification_bound_r16_9_6.json').read_text(encoding='utf-8'))
CARDINALITY_PROBE = json.loads((Path(__file__).parent / 'fixtures' / 'outline_cardinality_bound_r16_9_6.json').read_text(encoding='utf-8'))


def fixture_run(*, semantics=True):
    run = {'id': FIXTURE['mission_id'], 'description': FIXTURE['description'],
        'execution_mode': 'IMPLEMENT', 'outline_policy': POLICY,
        'outline_recovery_policy': RECOVERY_POLICY,
        'source_pins': deepcopy(FIXTURE['source_pins']),
        'source_baseline': deepcopy(FIXTURE['source_baseline']),
        'coordination': {'generation': 2},
        'execution_capabilities': {'run_arbitrary_commands': False,
            'files': [{'path': 'run_studio.py', 'replace_existing': True}]},
        'local_runtime_binding': {'binding_digest': 'a' * 64, 'local_model_url': 'http://127.0.0.1:8772'},
        'budget': {'worker_seconds': 450}, 'planning_data': {'source_package': []}}
    if semantics:
        run['outline_semantics_policy'] = SEMANTICS_POLICY
    for pin in run['source_pins']:
        text = run['source_baseline'][pin['path']]
        run['planning_data']['source_package'].append(projected_file(pin['path'],
            {'text': text, 'sha256': pin['sha256'], 'bytes': pin['bytes']}, run['description']))
    return run


def attempt_for(run, ordinal=1, **extra):
    return {'id': run['id'] + '-local-outline-' + str(ordinal), 'ordinal': ordinal,
        'max_tokens': ATTEMPT_TOKENS[ordinal - 1], 'timeout_seconds': 300, **extra}


def primary_goal(prompt):
    return json.loads(next(line[len('PRIMARY_GOAL='):] for line in prompt.splitlines()
        if line.startswith('PRIMARY_GOAL=')))


def final_value(run, answer, arguments=None):
    value = {'status': 'COMPLETED', 'provider': 'local_model', 'answer': answer,
        'finish_reason': 'stop', 'response_sha256': sha256(answer.encode('utf-8')).hexdigest(),
        'runtime_model_receipt': {'requested_recipient': 'local_model',
            'endpoint': run['local_runtime_binding']['local_model_url'] + '/v1/chat/completions',
            'instruction_profile': 'LOCAL_TASK_OUTLINE_V1', 'model_inference_observed': True,
            'provider_response_observed': True, 'request_payload_sha256': digest(arguments or {})}}
    if arguments and arguments.get('_local_invocation_id'):
        value['local_invocation'] = {'schema': 'lion.local-model-invocation/v1',
            'invocation_id': arguments['_local_invocation_id'],
            'invocation_context_digest': arguments['_local_invocation_context_digest'],
            'runtime_binding_digest': arguments['_expected_runtime_binding_digest'],
            'status': 'COMPLETED', 'inference_attempt_count': 1,
            'provider_response_observed': True,
            'response_observed_at': datetime.now(timezone.utc).isoformat()}
    return value


class OutlineSemanticsContractTests(unittest.TestCase):
    def accepted(self, run, proposal=None, *, answer=None, prepared=None):
        prepared = prepared or prepare_outline(run)
        if answer is None:
            answer = json.dumps(proposal, ensure_ascii=False)
        calls = []
        def invoke(operation, arguments):
            self.assertEqual(operation, 'runtime.model.invoke')
            calls.append(deepcopy(arguments))
            return final_value(run, answer, arguments)
        return invoke_outline(invoke, run, prepared), calls, prepared

    def assert_review_only(self, result, index=0):
        self.assertEqual(result['authority_effect'], 'NONE')
        self.assertEqual(result['source_write_count'], 0)
        self.assertFalse(result['automatic_retry'])
        finding = result['semantic_findings'][0]
        self.assertEqual(set(finding), {'index', 'path', 'code', 'message', 'qualification'})
        self.assertEqual(finding['index'], index)
        self.assertEqual(finding['path'], 'needs/' + str(index))
        self.assertIn('NO_AUTHORITY', finding['qualification'])
        obligation = next(item for item in result['normalized_needs'] if item['kind'] == 'UNCLASSIFIED')
        self.assertFalse(set(obligation) & {'path', 'destination', 'capability', 'symbol', 'start_line', 'end_line'})
        self.assertIn('raw proposal digest=', obligation['predicate'])

    def test_captured_read_capability_with_destination_is_preserved_as_review_only(self):
        run = fixture_run(); before = deepcopy(run); captured = FIXTURE['attempts'][0]
        result, calls, prepared = self.accepted(run, answer=captured['answer'])
        self.assertEqual(result['proposal'], json.loads(captured['answer']))
        self.assertEqual(result['response_sha256'], captured['response_sha256'])
        self.assertEqual(result['semantic_findings'][0]['code'], 'COORDINATION_OUTPUT_DESTINATION_KIND')
        self.assert_review_only(result)
        self.assertEqual(validate_outline_result(run, prepared, result), result)
        self.assertEqual(len(calls), 1); self.assertEqual(run, before)

    def test_captured_arbitrary_command_proposal_never_grants_a_capability(self):
        run = fixture_run(); captured = FIXTURE['attempts'][1]
        result, calls, _ = self.accepted(run, answer=captured['answer'])
        self.assertEqual(result['proposal'], json.loads(captured['answer']))
        self.assertEqual(result['response_sha256'], captured['response_sha256'])
        self.assert_review_only(result)
        self.assertEqual([need['kind'] for need in result['normalized_needs']], ['UNCLASSIFIED'])
        self.assertFalse(run['execution_capabilities']['run_arbitrary_commands'])
        self.assertEqual(len(calls), 1)

    def test_real_local_probe_complete_conditions_are_preserved_as_advisory_not_completion(self):
        answer = VERIFICATION_PROBE['answer']; proposal = json.loads(answer)
        lengths = [len(step['verification'][0]) for step in proposal['steps']]
        self.assertEqual(lengths, [134, 114])
        self.assertTrue(all(100 < length <= 240 for length in lengths))
        run = fixture_run(); before = deepcopy(run)
        result, calls, _ = self.accepted(run, answer=answer)
        self.assertEqual(result['proposal'], proposal)
        self.assertEqual(result['response_sha256'], VERIFICATION_PROBE['response_sha256'])
        self.assertEqual(result['semantic_findings'], [])
        self.assertIn('SAAS_MUST_PLAN_INDEPENDENTLY', result['qualification'])
        self.assertEqual(result['authority_effect'], 'NONE'); self.assertEqual(result['source_write_count'], 0)
        self.assertEqual(len(calls), 1); self.assertEqual(run, before)
        # Historical missions keep the exact compact contract they admitted.
        legacy = fixture_run(semantics=False)
        with self.assertRaises(OutlineError) as error: self.accepted(legacy, answer=answer)
        self.assertEqual(error.exception.detail['validation_reason'], 'PORT_LENGTH: outline.steps/0.verification/0')
        # The exact later LOCAL final answer has two independent conditions in
        # its last step. Preserve it as advice without granting its capability.
        answer = CARDINALITY_PROBE['answer']; proposal = json.loads(answer)
        self.assertEqual(len(proposal['steps'][2]['verification']), 2)
        self.assertEqual(len(answer.encode('utf-8')), 1677)
        result, calls, _ = self.accepted(run, answer=answer)
        self.assertEqual(result['proposal'], proposal)
        self.assertEqual(result['response_sha256'], CARDINALITY_PROBE['response_sha256'])
        self.assertEqual(result['semantic_findings'], [])
        self.assertEqual(result['authority_effect'], 'NONE'); self.assertEqual(result['source_write_count'], 0)
        self.assertEqual(len(calls), 1); self.assertEqual(run, before)
        self.assertNotIn('read_write_file', run['execution_capabilities'])
        with self.assertRaises(OutlineError) as error: self.accepted(legacy, answer=answer)
        self.assertTrue(error.exception.detail['validation_reason'].startswith(('PORT_LENGTH:', 'PORT_MAX_ITEMS:')))

    def test_prose_field_envelopes_are_finite_metadata_limits_with_unchanged_total_allowance(self):
        run = fixture_run(); prepared = prepare_outline(run)
        schema = prepared['input']['output_schema']['properties']
        step = schema['steps']['items']['properties']
        self.assertEqual(schema['title']['maxLength'], 160)
        self.assertEqual(schema['summary']['maxLength'], 1200)
        self.assertEqual(step['description']['maxLength'], 600)
        self.assertEqual(step['verification']['items']['maxLength'], 240)
        self.assertEqual((schema['steps']['maxItems'], step['source_refs']['maxItems'],
            step['verification']['maxItems'], schema['needs']['maxItems'], schema['unknowns']['maxItems']), (6, 4, 4, 8, 8))
        self.assertEqual(schema['unknowns']['items']['maxLength'], 300)
        self.assertEqual(schema['needs']['items']['properties']['reason']['maxLength'], 1200)
        self.assertEqual(ATTEMPT_TOKENS, (2048, 4096)); self.assertEqual(OUTPUT_BYTES, 24000)
        self.assertIn('does not constrain the program output', schema['summary']['description'])
        proposal = json.loads(VERIFICATION_PROBE['answer'])
        proposal['steps'][0]['verification'] = ['x' * 240]
        result, _, _ = self.accepted(run, proposal)
        self.assertEqual(result['proposal']['steps'][0]['verification'], ['x' * 240])
        proposal['steps'][0]['verification'] = ['x' * 241]
        with self.assertRaises(OutlineError) as error: self.accepted(run, proposal)
        self.assertEqual(error.exception.detail['validation_reason'], 'PORT_LENGTH: outline.steps/0.verification/0')
        # Several independent proposed checks are advisory content, not an
        # executable plan or permission to run a command.
        conditions = ['Składnia pozostaje poprawna.', 'Podsumowanie pojawia się po zakończeniu.']
        proposal['steps'][0]['verification'] = conditions
        result, _, _ = self.accepted(run, proposal)
        self.assertEqual(result['proposal'], proposal)
        self.assertEqual(result['authority_effect'], 'NONE'); self.assertEqual(result['source_write_count'], 0)
        with self.assertRaises(OutlineError) as error: self.accepted(fixture_run(semantics=False), proposal)
        self.assertEqual(error.exception.detail['validation_reason'], 'PORT_MAX_ITEMS: outline.steps/0.verification')
        proposal['steps'][0]['verification'] = conditions + ['Warunek trzeci.', 'Warunek czwarty.', 'Warunek piąty.']
        with self.assertRaises(OutlineError) as error: self.accepted(run, proposal)
        self.assertEqual(error.exception.detail['validation_reason'], 'PORT_MAX_ITEMS: outline.steps/0.verification')
        proposal['steps'][0]['verification'] = 'malformed scalar instead of array'
        with self.assertRaises(OutlineError) as error: self.accepted(run, proposal)
        self.assertEqual(error.exception.detail['validation_reason'], 'PORT_TYPE: outline.steps/0.verification wymaga array')

    def test_schema_descriptions_do_not_leak_through_shared_need_property_aliases(self):
        prepared = prepare_outline(fixture_run())
        properties = prepared['input']['output_schema']['properties']['needs']['items']['properties']
        self.assertIn('Required for CAPABILITY', properties['capability']['description'])
        self.assertIn('Only OUTPUT_ARTIFACT', properties['destination']['description'])
        for name in ('reason', 'predicate', 'symbol'):
            self.assertNotIn('description', properties[name])
            self.assertIsNot(properties[name], properties['capability'])
        properties['capability']['description'] = 'test mutation of this prepared projection'
        fresh = prepare_outline(fixture_run())['input']['output_schema']['properties']['needs']['items']['properties']
        self.assertIn('Required for CAPABILITY', fresh['capability']['description'])
        for name in ('reason', 'predicate', 'symbol'):
            self.assertNotIn('description', fresh[name])
            self.assertNotIn('description', need_schema()['items']['properties'][name])

    def test_valid_typed_range_survives_alongside_an_unclassified_second_need(self):
        run = fixture_run(); proposal = json.loads(FIXTURE['attempts'][0]['answer'])
        valid = {'kind': 'READ_RANGE', 'path': 'run_studio.py', 'start_line': 1, 'end_line': 3, 'reason': 'Sprawdź importy.'}
        proposal['needs'].insert(0, valid)
        result, _, _ = self.accepted(run, proposal)
        self.assertEqual(result['proposal'], proposal)
        self.assertEqual(next(n for n in result['normalized_needs'] if n['kind'] == 'READ_RANGE'), normalize_needs([valid], run)[0])
        self.assert_review_only(result, index=1)
        self.assertEqual(len(result['semantic_findings']), 1)

    def test_well_typed_capability_and_output_requests_are_not_reclassified_or_granted(self):
        run = fixture_run(); before = deepcopy(run); proposal = json.loads(FIXTURE['attempts'][0]['answer'])
        proposal['needs'] = [{'kind': 'CAPABILITY', 'capability': 'trusted_summary_checker', 'reason': 'Potrzebny niezależny test.'},
            {'kind': 'OUTPUT_ARTIFACT', 'destination': 'STDOUT', 'reason': 'Podsumowanie po zakończeniu.'}]
        result, _, _ = self.accepted(run, proposal)
        self.assertEqual(result['semantic_findings'], [])
        self.assertEqual(result['normalized_needs'], normalize_needs(proposal['needs'], run))
        self.assertEqual(result['authority_effect'], 'NONE'); self.assertEqual(run, before)

    def test_semantic_errors_are_bounded_review_obligations_without_executable_fields(self):
        bad_needs = [
            {'kind': 'INPUT_FILE', 'reason': 'Brak ścieżki.'},
            {'kind': 'READ_RANGE', 'path': 'run_studio.py', 'start_line': 2, 'reason': 'Brak końca zakresu.'},
            {'kind': 'READ_RANGE', 'path': '../secret.py', 'symbol': 'main', 'reason': 'Niepoprawna ścieżka.'},
            {'kind': 'CAPABILITY', 'reason': 'Brak nazwy zdolności.'},
            {'kind': 'OUTPUT_ARTIFACT', 'destination': 'UI', 'path': 'run_studio.py', 'reason': 'Niezgodne miejsce wyniku.'}]
        for need in bad_needs:
            with self.subTest(need=need):
                run = fixture_run(); proposal = json.loads(FIXTURE['attempts'][0]['answer']); proposal['needs'] = [need]
                result, _, _ = self.accepted(run, proposal)
                self.assertEqual(result['proposal']['needs'], [need]); self.assert_review_only(result)

    def test_structural_schema_step_identity_and_selected_scope_still_reject(self):
        mutations = [lambda p: p.update(extra='forbidden'), lambda p: p.update(needs='not an array'),
            lambda p: p['needs'][0].update(kind='EXECUTE'),
            lambda p: p['steps'][1].update(id=p['steps'][0]['id']),
            lambda p: p['steps'][0].update(source_refs=['unselected.py']),
            lambda p: p['steps'][0].update(verification=[])]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                run = fixture_run(); proposal = json.loads(FIXTURE['attempts'][0]['answer']); mutate(proposal)
                with self.assertRaises(OutlineError) as error:
                    self.accepted(run, proposal)
                self.assertEqual(error.exception.detail['reason'], 'LOCAL_OUTLINE_INVALID_PROPOSAL')
                self.assertTrue(error.exception.detail['validation_reason'])

    def test_readback_recomputes_findings_and_rejects_warning_tampering(self):
        run = fixture_run(); result, _, prepared = self.accepted(run, answer=FIXTURE['attempts'][0]['answer'])
        for mutate in [lambda r: r.pop('semantic_findings'), lambda r: r.update(semantic_findings=[]),
                lambda r: r['semantic_findings'][0].update(index=1),
                lambda r: r['semantic_findings'][0].update(qualification='APPROVED')]:
            with self.subTest(mutate=mutate):
                changed = deepcopy(result); mutate(changed)
                with self.assertRaises(OutlineError) as error:
                    validate_outline_result(run, prepared, changed)
                self.assertEqual(error.exception.detail['reason'], 'LOCAL_OUTLINE_INVALID_READBACK')
                self.assertIn('SEMANTIC_FINDINGS_CHANGED', error.exception.detail['validation_reason'])

    def test_readback_cannot_replace_review_obligation_by_source_read_or_command_capability(self):
        run = fixture_run(); result, _, prepared = self.accepted(run, answer=FIXTURE['attempts'][1]['answer'])
        for need in [{'kind': 'CAPABILITY', 'capability': 'run_arbitrary_commands', 'reason': 'Forged authority.'},
                {'kind': 'READ_RANGE', 'path': 'run_studio.py', 'start_line': 1, 'end_line': 1, 'reason': 'Forged read.'}]:
            with self.subTest(need=need):
                changed = deepcopy(result); changed['normalized_needs'] = normalize_needs([need], run)
                with self.assertRaises(OutlineError): validate_outline_result(run, prepared, changed)

    def test_policy_and_owner_execution_mode_are_bound_before_inference(self):
        run = fixture_run(); prepared = prepare_outline(run); data = prompt_data(prepared['prompt'])
        self.assertEqual(data['execution_mode'], 'IMPLEMENT')
        self.assertEqual(data['operation_kind'], 'PROPOSE_EXISTING_SOURCE_CHANGE')
        self.assertEqual(data['outline_semantics_policy'], SEMANTICS_POLICY)
        for changed in [dict(run, execution_mode='PLAN'), {k: v for k, v in run.items() if k != 'outline_semantics_policy'}]:
            calls = []
            with self.assertRaises(OutlineError) as error:
                invoke_outline(lambda *args: calls.append(args), changed, prepared)
            self.assertEqual(error.exception.detail['reason'], 'LOCAL_OUTLINE_PREPARED_INPUT_CHANGED')
            self.assertEqual(calls, [])

    def test_legacy_runs_keep_strict_need_rejection_and_unchanged_prompt(self):
        run = fixture_run(semantics=False); prepared = prepare_outline(run)
        data = prompt_data(prepared['prompt'])
        self.assertNotIn('execution_mode', data); self.assertNotIn('operation_kind', data)
        self.assertNotIn('outline_semantics_policy', data)
        # Frozen pre-upgrade output for this exact source, identity and budget.
        self.assertEqual(prepared['prompt_sha256'], 'ebed77289b84c7d789a819e8a46671af760cb1e818361afa45b07a1ea166b512')
        first = prepare_attempt(run, attempt_for(run))
        self.assertEqual(first['prompt_sha256'], '1d09520dbd121258ceef2df2d7a8f3cecb4a69e8564ed66f4a4c5fbcd49537a1')
        for captured in FIXTURE['attempts']:
            with self.subTest(captured=captured['id']):
                with self.assertRaises(OutlineError) as error: self.accepted(run, answer=captured['answer'])
                self.assertIn('COORDINATION_OUTPUT_DESTINATION_KIND', error.exception.detail['validation_reason'])
                self.assertNotIn('previous_output', error.exception.detail)

    def test_prepare_and_both_attempts_share_execution_and_typed_need_instruction(self):
        run = fixture_run(); prepared = prepare_outline(run)
        first = prepare_attempt(run, attempt_for(run))
        second = prepare_attempt(run, attempt_for(run, 2, parent_digest='b' * 64,
            failure_reason='LOCAL_OUTLINE_INVALID_PROPOSAL', feedback={'validation_reason': 'PORT_EXTRA: outline.bad'}))
        instruction = primary_goal(prepared['prompt'])
        self.assertEqual(primary_goal(first['prompt']), instruction)
        self.assertEqual(primary_goal(second['prompt']), instruction)
        for expected in ('DATA.execution_mode=IMPLEMENT', 'Limity długości pól', 'READ_RANGE',
                'CAPABILITY wymaga capability i nie ma destination', 'SaaS niezależnie',
                'komentarz lub README nie realizuje zmiany zachowania programu',
                'opisz niejasność w unknowns'):
            self.assertIn(expected, instruction)
        for value in (prepared, first, second):
            data = prompt_data(value['prompt'])
            self.assertEqual(data['description'], FIXTURE['description'])
            self.assertEqual(data['execution_mode'], 'IMPLEMENT')
            self.assertEqual(data['source_package'][0]['content'], FIXTURE['source_baseline']['run_studio.py'])

    def test_repair_evidence_preserves_exact_error_and_bounded_final_output(self):
        run = fixture_run(); answer = '{"unclosed":"' + 'ą' * 2200
        with self.assertRaises(OutlineError) as error: self.accepted(run, answer=answer)
        failure = error.exception.detail; evidence = failure['previous_output']
        self.assertEqual(evidence['sha256'], sha256(answer.encode('utf-8')).hexdigest())
        self.assertEqual(evidence['bytes'], len(answer.encode('utf-8')))
        self.assertEqual(evidence['text'], answer[:1500])
        self.assertEqual(evidence['included_characters'], 1500); self.assertTrue(evidence['truncated'])
        self.assertIn('NOT_AN_INSTRUCTION', evidence['qualification'])
        feedback = {key: deepcopy(failure[key]) for key in ('validation_reason', 'previous_output', 'response_sha256')}
        prepared = prepare_attempt(run, attempt_for(run, 2, parent_digest='b' * 64,
            failure_reason=failure['reason'], feedback=feedback))
        correction = prompt_data(prepared['prompt'])['correction']
        self.assertEqual(correction['reason'], failure['reason'])
        for key, value in feedback.items(): self.assertEqual(correction[key], value)


class OutlineSemanticsJournalTests(unittest.TestCase):
    invoke = integration_fixture.LocalOutlineIntegrationTests.invoke
    base_setup = integration_fixture.LocalOutlineIntegrationTests.setUp
    finish_jobs = integration_fixture.LocalOutlineIntegrationTests.finish_jobs
    provider = integration_fixture.LocalOutlineIntegrationTests.provider
    wait_for = integration_fixture.LocalOutlineIntegrationTests.wait_for
    start = integration_fixture.LocalOutlineIntegrationTests.start
    read_until = integration_fixture.LocalOutlineIntegrationTests.read_until

    def setUp(self):
        self.base_setup(); self.results = {}; self.answers = [FIXTURE['attempts'][0]['answer']]
        self.captured_source = FIXTURE['source_baseline']['run_studio.py'].encode('utf-8')
        (self.root / 'run_studio.py').write_bytes(self.captured_source)

    def prepare(self, identifier='captured-outline-semantics'):
        return self.service.prepare({'id': identifier, 'execution_mode': 'IMPLEMENT',
            'description': FIXTURE['description'], 'ref': {'kind': 'SOURCE_FILE', 'id': 'run_studio.py'},
            'context': {}, 'source_selection': [{'path': 'run_studio.py',
                'sha256': sha256(self.captured_source).hexdigest()}]})['run']

    def local(self, operation, arguments):
        if operation == 'runtime.binding': return deepcopy(self.binding)
        if operation == 'runtime.model.readback':
            return deepcopy(self.results.get(arguments['invocation_id'], {'status': 'NOT_FOUND', 'provider': 'local_model'}))
        self.assertEqual(operation, 'runtime.model.invoke'); self.model_calls.append(deepcopy(arguments))
        answer = self.answers[min(len(self.model_calls) - 1, len(self.answers) - 1)]
        value = final_value({'local_runtime_binding': self.binding}, answer, arguments)
        self.results[arguments['_local_invocation_id']] = deepcopy(value)
        if getattr(self, 'drop_return', False): raise OSError('CONTROLLED_FINAL_ACK_LOST')
        return value

    def stopped(self, run):
        return self.read_until(run['id'], {'OUTLINE_READY', 'OUTLINE_BLOCKED', 'OUTLINE_OUTCOME_UNKNOWN'})

    def assert_source_unchanged(self):
        self.assertEqual((self.root / 'run_studio.py').read_bytes(), self.captured_source)
        self.assertEqual((self.root / 'core.py').read_bytes(), self.original)

    def test_captured_semantic_failure_reaches_independent_saas_handoff_without_local_permission(self):
        prepared = self.prepare(); capabilities = deepcopy(prepared['execution_capabilities'])
        self.assertEqual(prepared['outline_semantics_policy'], SEMANTICS_POLICY)
        self.start(prepared); ready = self.stopped(prepared)
        self.assertEqual(ready['state'], 'OUTLINE_READY', ready.get('reason'))
        self.assertEqual(len(self.model_calls), 1); self.assertEqual(self.provider_calls, [])
        self.assertEqual(self.owner.count('runtime.conversations.chat'), 0)
        self.assertEqual(ready['execution_capabilities'], capabilities)
        self.assertEqual(ready['planning_data']['local_task_outline']['semantic_findings'], ready['task_outline']['semantic_findings'])
        self.assertEqual(ready['planning_data']['local_task_outline']['proposal'], json.loads(self.answers[0]))
        self.assertNotIn('normalized_needs', ready['planning_data']['local_task_outline'])
        handoff = prompt_data(ready['prompt_preview'])
        self.assertEqual(handoff['description'], FIXTURE['description'])
        self.assertEqual(handoff['local_task_outline']['semantic_findings'], ready['task_outline']['semantic_findings'])
        instruction = primary_goal(ready['prompt_preview'])
        self.assertEqual(ready['plan_codec_policy'], PLAN_CODEC_POLICY)
        self.assertIn('DATA.description nadrzędne', instruction)
        self.assertIn('LOCAL i semantic_findings to hipotezy bez uprawnień', instruction)
        self.assertIn('Goal+integration+checks+rollback', instruction)
        self.assertIn('DAG depends_on', instruction)
        self.assertIn('execution_capabilities/local_input_contract/worker_output_contract', instruction)
        self.assertIn('verification_profile only at root: DATA.available_behavior_contracts;', instruction)
        self.assertIn('VERIFICATION.capability=same policy', instruction)
        self.assertIn('syntax/review is not behavior proof', instruction)
        self.assertIn('LOCAL proposes, checks verify, SaaS reviews, owner admits/writes/reads', instruction)
        # Render only an ephemeral legacy preview. The registered fresh program,
        # its frozen snapshot and its admissible continuation remain untouched.
        ready_digest = digest(ready)
        legacy_preview = deepcopy(ready)
        for key in ('plan_codec_policy', 'plan_codec_contract', 'plan_instruction_snapshot', 'program'):
            legacy_preview.pop(key, None)
        # The legacy instruction belongs to its exact historical output port.
        # This inert preview never changes the registered fresh program.
        from lion_studio.development_fleet_routes import ensure_route,receipt
        from lion_studio.communication_devices import ref
        from test_fleet_route_upgrade_r16_9_5 import R16_9_4_SCHEMA
        route=ensure_route(self.service.devices,legacy_preview['coordination_profile'],R16_9_4_SCHEMA)
        legacy_preview['route']={k:ref(v) for k,v in route.items()}
        legacy_preview['route_contract']=receipt(route,legacy_preview['coordination_profile'])
        legacy_instruction = self.service.fleet.instruction_for(legacy_preview)
        self.assertIn('Przygotuj niezależny pełny plan', legacy_instruction)
        self.assertIn('nie traktuj jako przyznanych zdolności', legacy_instruction)
        self.assertIn('VERIFICATION.capability wybiera tester z execution_capabilities.', legacy_instruction)
        self.assertEqual(digest(ready), ready_digest)
        self.start(ready); blocked = self.service.get(prepared['id'])['run']
        self.assertEqual(blocked['state'], 'OUTLINE_READY')
        self.assertIn('SAAS_CONTINUATION_BLOCKED', blocked['reason'])
        self.assertEqual(len(self.provider_calls), 1); self.assertEqual(len(self.model_calls), 1)
        self.assertEqual(blocked['execution_capabilities'], capabilities)
        self.assert_source_unchanged()
        # A separate controlled SaaS owner receives the original task and raw
        # advisory proposal, then supplies its own typed decision obligation.
        from lion_studio.development_fleet import COORDINATED_PLAN_ID
        seen = []
        def independent_plan(data):
            seen.append(deepcopy(data))
            return {'schema': COORDINATED_PLAN_ID, 'title': 'Niezależna ocena',
                'summary': 'Wymagana decyzja o miejscu podsumowania.', 'steps': [],
                'changes': [], 'unknowns': [], 'worker_tasks': [],
                'needs': [{'kind': 'INTENT_AMBIGUITY', 'reason': 'Wskaż moment publikacji.',
                    'predicate': 'Czy podsumowanie ma powstać przy zamknięciu serwera?'}]}
        self.owner.plan_factory = independent_plan
        self.service.ensure_provider = lambda: self.provider_calls.append('EXPLICIT_SAAS_START') or {'state': 'CANONICAL_NODE_READY'}
        self.start(blocked)
        planned = self.read_until(prepared['id'], {'NEEDS_DECISION', 'REJECTED', 'BLOCKED', 'OUTCOME_UNKNOWN'})
        self.assertEqual(planned['state'], 'NEEDS_DECISION', planned.get('reason'))
        self.assertTrue(seen); self.assertGreater(self.owner.count('runtime.conversations.chat'), 0)
        self.assertEqual(seen[-1]['description'], FIXTURE['description'])
        self.assertEqual(seen[-1]['local_task_outline']['proposal'], json.loads(self.answers[0]))
        self.assertEqual(seen[-1]['local_task_outline']['semantic_findings'], ready['task_outline']['semantic_findings'])
        self.assertEqual([need['kind'] for need in planned['needs']], ['INTENT_AMBIGUITY'])
        self.assertEqual(planned['execution_capabilities'], capabilities)
        self.assertEqual(len(self.model_calls), 1); self.assert_source_unchanged()

    def test_structural_repair_journal_carries_exact_validation_and_previous_final_output(self):
        invalid = json.loads(FIXTURE['attempts'][0]['answer']); invalid['unexpected'] = 'closed schema violation'
        first = json.dumps(invalid, ensure_ascii=False)
        self.answers = [first, FIXTURE['attempts'][1]['answer']]
        from unittest.mock import patch
        with patch('lion_studio.development_task_interpretation.contract',return_value=None):
            prepared = self.prepare('structural-then-semantic')
        self.start(prepared); ready = self.stopped(prepared)
        self.assertEqual(ready['state'], 'OUTLINE_READY', ready.get('reason'))
        self.assertEqual(len(self.model_calls), 2)
        self.assertEqual([call['max_tokens'] for call in self.model_calls], [2048, 4096])
        failure = ready['outline_attempts'][0]['outcome']['failure']
        second = prompt_data(self.model_calls[1]['message'])['correction']
        self.assertEqual(second['validation_reason'], failure['validation_reason'])
        self.assertTrue(second['validation_reason'].startswith('PORT_EXTRA: outline'))
        self.assertIn('outline.unexpected', second['validation_reason'])
        self.assertEqual(second['previous_output']['sha256'], sha256(first.encode('utf-8')).hexdigest())
        self.assertEqual(second['previous_output']['bytes'], len(first.encode('utf-8')))
        self.assertNotIn('text', second['previous_output'])
        self.assertEqual(failure['raw_response'], first)
        self.assertEqual(second['validation_issues'], failure['validation_issues'])
        self.assertTrue(any(issue['code']=='PORT_EXTRA' and issue['field_path']=='outline' for issue in second['validation_issues']))
        self.assertEqual(ready['task_outline']['response_sha256'], FIXTURE['attempts'][1]['response_sha256'])
        self.assertEqual(ready['task_outline']['proposal'], json.loads(FIXTURE['attempts'][1]['answer']))
        self.assertEqual(ready['task_outline']['normalized_needs'][0]['kind'], 'UNCLASSIFIED')
        self.assertEqual(primary_goal(self.model_calls[0]['message']), primary_goal(self.model_calls[1]['message']))
        self.assertEqual(self.provider_calls, []); self.assert_source_unchanged()

    def test_unknown_outcome_is_not_converted_to_semantic_warning_or_replayed(self):
        self.drop_return = True; prepared = self.prepare('unknown-semantic-result')
        self.start(prepared); unknown = self.stopped(prepared)
        self.assertEqual(unknown['state'], 'OUTLINE_OUTCOME_UNKNOWN', unknown.get('reason'))
        self.assertNotIn('task_outline', unknown)
        for _ in range(2): self.service.observe(prepared['id']); self.start(unknown)
        self.assertEqual(len(self.model_calls), 1); self.assertEqual(self.provider_calls, [])
        self.assertFalse(unknown['outline_control']['repair']['allowed'])
        self.assertTrue(unknown['outline_control']['readback']['allowed'])
        self.assert_source_unchanged()


if __name__ == '__main__': unittest.main()
