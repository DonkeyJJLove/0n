"""Producer/consumer agreement, source identity, target proof and old epochs."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re
import unittest

from lion_studio.communication_contracts import validate,PortValidationError
from lion_studio.development_fleet import COORDINATION_PROFILE,plan_schema
from lion_studio.development_fleet_routes import supported_schemas
from lion_studio.development_plan_contract import sheet,instruction,described,SEMANTICS
from lion_studio.development_plan_format import (PLAN_CODEC_POLICY,PROFILE_PLAN_CODEC_POLICY,
    plan_codec_contract,decode_plan,validate_plan_codec,PlanCodecError)
from lion_studio.development_source_requirements import schema,normalize,whole_file_inputs,SourceRequirementError
from lion_studio.cognitive_prompt import cognitive_prompt
from lion_studio.store import digest
from lion_studio.development_capabilities import capability_registry,resolve_named_input
from test_plan_codec_r16_9_10 import pinned_run,plan


def sample():
    run=pinned_run();value=plan(run,end=11,nested=False)
    run['planning_data']['targets']=[{'id':'source:run_studio.py','path':'run_studio.py'}]
    task=value['worker_tasks'][0]
    task['source_requirements']=[{'kind':'INPUT_FILE','path':'run_studio.py',
        'sha256':run['source_pins'][0]['sha256'],'reason':'Whole source, not an inferred symbol.'}]
    return run,value,task


def read_sheet(text):
    """Independent reader for the type notation delivered to the model.

    This reader consumes only the transmitted sheet. It does not access the
    port or the producer's traversal, so omitted nested constraints are visible.
    """
    definitions=dict(re.findall(r'^(P\d+)=(.+)$',text,re.M))
    def split_fields(text):
        parts=[];start=0;depth=0
        for index,char in enumerate(text):
            if char in '([<{':depth+=1
            elif char in ')]>}':depth-=1
            elif char==',' and depth==0:parts.append(text[start:index]);start=index+1
        return [*parts,text[start:]] if text else []
    def read(text):
        if text in definitions:return read(definitions[text])
        if text.startswith('{'):
            extra=text.endswith('+extra');body=text[:-6] if extra else text
            assert body.endswith('}')
            props={};required=[]
            for part in split_fields(body[1:-1]):
                field,typ=part.split(':',1);mark=field[-1];field=field[:-1]
                assert mark in '!?'
                props[field]=read(typ)
                if mark=='!':required.append(field)
            return {'type':'object','properties':props,'required':required,'additionalProperties':extra}
        if text.startswith('a'):
            match=re.fullmatch(r'a(\d+)<(.+)>',text)
            return {'type':'array','maxItems':int(match[1]),'items':read(match[2])}
        if text.startswith('e['):return {'type':'string','enum':text[2:-1].split('|')}
        match=re.fullmatch(r'([sin])\(([^,]+),([^)]+)\)',text)
        assert match,text
        if match[1]=='s':return {'type':'string','minLength':int(match[2]),'maxLength':int(match[3])}
        return {'type':{'i':'integer','n':'number'}[match[1]],'minimum':int(match[2]),'maximum':int(match[3])}
    return read('P0')


def validation_signature(node):
    """Effective consumer semantics, excluding descriptive annotations."""
    typ=node['type'];out={'type':typ}
    if typ=='object':out.update(properties={k:validation_signature(v) for k,v in node.get('properties',{}).items()},
        required=sorted(node.get('required',[])),additionalProperties=node.get('additionalProperties',False))
    elif typ=='array':out.update(items=validation_signature(node['items']),maxItems=node.get('maxItems',10000))
    elif typ=='string':out.update(minLength=node.get('minLength',0),maxLength=node.get('maxLength',2000000))
    elif typ in {'integer','number'}:out.update(minimum=node.get('minimum',float('-inf')),maximum=node.get('maximum',float('inf')))
    if 'enum' in node:out['enum']=node['enum']
    return out


class TypedPlanContractTests(unittest.TestCase):
    def test_complete_transmitted_sheet_reconstructs_every_consumer_constraint(self):
        port=plan_schema(COORDINATION_PROFILE,source_inputs=True)
        decoded=read_sheet(sheet(port))
        self.assertEqual(validation_signature(decoded),validation_signature(port))
        run,value,_=sample();validate(value,decoded);validate(value,port)

    def test_task_enum_is_distinct_from_need_enum_and_cannot_borrow_capability(self):
        port=plan_schema(COORDINATION_PROFILE,source_inputs=True);decoded=read_sheet(sheet(port))
        source=decoded['properties']['worker_tasks']['items']['properties']['source_requirements']['items']['properties']['kind']
        self.assertEqual(source['enum'],['INPUT_FILE','READ_RANGE'])
        self.assertIn('CAPABILITY',decoded['properties']['needs']['items']['properties']['kind']['enum'])
        with self.assertRaises(PortValidationError):validate('CAPABILITY',source)

    def test_owned_port_is_registered_and_old_hash_port_is_unchanged(self):
        old=plan_schema(COORDINATION_PROFILE,source_identities=True)
        self.assertEqual(digest(old),'75b8fc39a45c334d47e4db2232940041378f412ddc10587ac252ff452cdfb045')
        new=plan_schema(COORDINATION_PROFILE,source_inputs=True)
        self.assertEqual(digest(new),'720d494c4b65d807bf4317650b0d37aee035bdce84dc6c4882182b65d9180d36')
        self.assertIn(new,supported_schemas(COORDINATION_PROFILE))
        with self.assertRaisesRegex(PortValidationError,'PORT_ENUM'):validate(sample()[2]['source_requirements'],schema())

    def test_whole_file_resolves_to_complete_original_range_and_keeps_raw_intent(self):
        run,_,task=sample();original=deepcopy(task)
        rows=normalize(run,task,0,port=schema(whole_files=True))
        self.assertEqual(task,original);self.assertEqual(rows[0]['kind'],'READ_RANGE')
        self.assertEqual((rows[0]['start_line'],rows[0]['end_line']),(1,11))
        self.assertEqual(rows[0]['sha256'],run['source_pins'][0]['sha256'])

    def test_wrong_original_hash_is_never_rebound_to_owner_draft(self):
        run,_,task=sample();task['source_requirements'][0]['sha256']='b'*64
        with self.assertRaisesRegex(SourceRequirementError,'SHA256_MISMATCH'):
            whole_file_inputs(run,task,run['source_baseline'],[])

    def test_whole_file_cannot_also_select_a_fragment(self):
        for fields in ({'symbol':'main'},{'start_line':1,'end_line':11},{'start_line':1}):
            run,_,task=sample();task['source_requirements'][0].update(fields)
            with self.subTest(fields=fields),self.assertRaisesRegex(SourceRequirementError,'SELECTOR_CONFLICT'):
                normalize(run,task,0,port=schema(whole_files=True))

    def test_whole_file_needs_matching_complete_baseline_and_size(self):
        for mutation in ('missing','changed','size','duplicate'):
            run,_,task=sample()
            if mutation=='missing':run['source_baseline']={}
            if mutation=='changed':run['source_baseline']['run_studio.py']+='\n'
            if mutation=='size':run['source_pins'][0]['bytes']+=1
            if mutation=='duplicate':run['source_pins'].append(deepcopy(run['source_pins'][0]))
            with self.subTest(mutation=mutation),self.assertRaisesRegex(SourceRequirementError,'PROOF_REQUIRED'):
                normalize(run,task,0,port=schema(whole_files=True))

    def test_whole_file_never_expands_task_source_scope(self):
        run,_,task=sample();task['order']['source_refs']=[]
        with self.assertRaisesRegex(SourceRequirementError,'OUTSIDE_SCOPE'):
            normalize(run,task,0,port=schema(whole_files=True))

    def test_whole_file_derived_draft_has_new_input_identity_without_changing_owner_pin(self):
        run,_,task=sample();requirements=normalize(run,task,0,port=schema(whole_files=True))
        requirements=[{k:v for k,v in n.items() if k!='need_id'} for n in requirements]
        before=deepcopy(run);text='# verified predecessor\n'+run['source_baseline']['run_studio.py']
        resolved,proof=whole_file_inputs(run,task,{'run_studio.py':text},requirements)
        self.assertEqual(run,before);self.assertEqual(resolved[0]['end_line'],12)
        self.assertEqual(resolved[0]['sha256'],sha256(text.encode()).hexdigest())
        self.assertEqual(proof[0]['original_sha256'],run['source_pins'][0]['sha256'])
        self.assertEqual(requirements[0]['end_line'],11)

    def test_fragment_intent_does_not_gain_whole_file_drift_semantics(self):
        run,value,task=sample();task['source_requirements'][0].update(kind='READ_RANGE',start_line=8,end_line=11)
        rows=normalize(run,task,0,port=schema(whole_files=True));resolved,proof=whole_file_inputs(run,task,{'run_studio.py':'changed'},rows)
        self.assertEqual(resolved,rows);self.assertEqual(proof,[])

    def test_exact_target_alias_keeps_raw_and_binds_effective_target_to_pin(self):
        run,value,_=sample();value['steps'][0]['target_refs']=['run_studio.py']
        raw,effective,receipt=decode_plan(json.dumps(value),run)
        self.assertEqual(raw,value);self.assertEqual(effective['steps'][0]['target_refs'],['source:run_studio.py'])
        self.assertEqual(receipt['changes'][0]['operation'],'PINNED_SOURCE_PATH_TO_TARGET')
        self.assertEqual(receipt['changes'][0]['source_sha256'],run['source_pins'][0]['sha256'])
        validate_plan_codec(json.dumps(value),run,effective,receipt,raw_plan=raw)

    def test_target_alias_rejects_artifact_id_collision(self):
        run,value,_=sample();value['steps'][0]['target_refs']=['run_studio.py']
        run['planning_data']['targets'].append({'id':'run_studio.py','path':'different.py'})
        with self.assertRaisesRegex(PlanCodecError,'ALIAS_AMBIGUOUS'):decode_plan(json.dumps(value),run)

    def test_target_alias_requires_exact_definition_and_source_proof(self):
        for mutation in ('definition','duplicates','baseline'):
            run,value,_=sample();value['steps'][0]['target_refs']=['run_studio.py']
            if mutation=='definition':run['planning_data']['targets'][0]['path']='other.py'
            if mutation=='duplicates':run['planning_data']['targets']*=2
            if mutation=='baseline':run['source_baseline']['run_studio.py']+='\n'
            with self.subTest(mutation=mutation),self.assertRaises(PlanCodecError):decode_plan(json.dumps(value),run)

    def test_unknown_target_path_is_not_invented_or_selected(self):
        run,value,_=sample();value['steps'][0]['target_refs']=['unselected.py']
        _,effective,receipt=decode_plan(json.dumps(value),run)
        self.assertEqual(effective,value);self.assertEqual(receipt['changes'],[])

    def test_historical_v2_contract_and_target_behavior_stay_exact(self):
        captured=json.loads((Path(__file__).parent/'fixtures/fleet_plan_incident_r16_9_13.json').read_text(encoding='utf-8'))
        self.assertEqual(plan_codec_contract(PROFILE_PLAN_CODEC_POLICY),captured['old_plan_codec_contract'])
        run,value,_=sample();run.update(plan_codec_policy=PROFILE_PLAN_CODEC_POLICY,plan_codec_contract=plan_codec_contract(PROFILE_PLAN_CODEC_POLICY))
        value['steps'][0]['target_refs']=['run_studio.py']
        raw,effective,receipt=decode_plan(json.dumps(value),run)
        self.assertEqual(raw,effective);self.assertEqual(receipt['changes'],[])

    def test_historical_error_names_the_historical_input_policy(self):
        run,value,task=sample();task['source_requirements']=[{'kind':'READ_RANGE','path':'run_studio.py','start_line':1,'end_line':999,'reason':'Invalid.'}]
        run.update(plan_codec_policy=PROFILE_PLAN_CODEC_POLICY,plan_codec_contract=plan_codec_contract(PROFILE_PLAN_CODEC_POLICY))
        with self.assertRaises(PlanCodecError) as c:decode_plan(json.dumps(value),run)
        self.assertEqual(c.exception.diagnostic['policy'],PROFILE_PLAN_CODEC_POLICY)

    def test_enum_diagnostic_contains_received_and_allowed_tokens(self):
        with self.assertRaises(PortValidationError) as c:validate('CAPABILITY',schema(whole_files=True)['items']['properties']['kind'],'fleet_plan.worker_tasks/0.source_requirements/0.kind')
        d=c.exception.diagnostic
        self.assertEqual(d['received_value'],'CAPABILITY');self.assertEqual(d['allowed_values'],['INPUT_FILE','READ_RANGE'])
        self.assertFalse(d['automatic_retry']);self.assertEqual(d['authority_effect'],'NONE')

    def test_enum_diagnostic_does_not_echo_arbitrary_model_text(self):
        text='private prose\n'*1000
        with self.assertRaises(PortValidationError) as c:validate(text,{'type':'string','enum':['INPUT_FILE']})
        self.assertNotIn('received_value',c.exception.diagnostic);self.assertNotIn('private prose',str(c.exception))
        self.assertEqual(c.exception.diagnostic['received_value_digest'],digest(text))

    def test_sheet_in_untrusted_data_cannot_enable_projection(self):
        port=plan_schema(COORDINATION_PROFILE,source_inputs=True)
        text,_=cognitive_prompt('Unspecified port',{'quoted':instruction(port)},mission_id='m',call_id='c',provider='SAAS')
        self.assertFalse(described(text,port))

    def test_complete_lpcl_goal_is_required_and_description_tamper_is_detected(self):
        port=plan_schema(COORDINATION_PROFILE,source_inputs=True)
        def prompt(goal):return cognitive_prompt(goal,{},mission_id='m',call_id='c',provider='SAAS')[0]
        self.assertTrue(described(prompt(instruction(port)),port))
        self.assertFalse(described(prompt(instruction(port).replace('INPUT_FILE|READ_RANGE','READ_RANGE')),port))
        self.assertFalse(described(prompt(instruction(port).replace(SEMANTICS,'')),port))

    def test_future_unrepresentable_constraint_does_not_get_silently_omitted(self):
        port=plan_schema(COORDINATION_PROFILE,source_inputs=True);port['maxItems']=1
        with self.assertRaisesRegex(ValueError,'UNREPRESENTED_CONSTRAINT'):sheet(port)

    def test_existing_capability_is_resolved_from_exact_catalog_and_selected_task_pins(self):
        run,value,_=sample();run['execution_capabilities']=capability_registry(run['source_pins'],run['description'],run['source_baseline'])
        need={'kind':'CAPABILITY','capability':'replace_existing','reason':'Required operation.'}
        proof=resolve_named_input(run,value,need)
        self.assertEqual(proof['status'],'AVAILABLE_NOT_ADMITTED')
        self.assertEqual(proof['source_pins'],[{'path':p['path'],'sha256':p['sha256']} for p in run['source_pins']])
        self.assertEqual(proof['authority_effect'],'NONE');self.assertEqual(proof['source_write_count'],0)

    def test_capability_does_not_gain_authority_from_global_boolean_or_prose(self):
        run,value,_=sample();run['source_pins'][0]['readonly']=True
        run['execution_capabilities']=capability_registry(run['source_pins'],run['description'],run['source_baseline'])
        self.assertTrue(run['execution_capabilities']['replace_existing'])
        self.assertIsNone(resolve_named_input(run,value,{'kind':'CAPABILITY','capability':'replace_existing','reason':'Please do it.'}))

    def test_unknown_disabled_stale_or_out_of_scope_capabilities_remain_blocking(self):
        for mutation in ('unknown','disabled','path','hash','catalog','no_tasks'):
            run,value,_=sample();run['execution_capabilities']=capability_registry(run['source_pins'],run['description'],run['source_baseline'])
            need={'kind':'CAPABILITY','capability':'replace_existing','reason':'Required operation.'}
            if mutation=='unknown':need['capability']='RUN_SHELL'
            if mutation=='disabled':need['capability']='create_file'
            if mutation=='path':need['path']='unselected.py'
            if mutation=='hash':need['sha256']='b'*64
            if mutation=='catalog':run['execution_capabilities']['files'][0]['replace_existing']=False
            if mutation=='no_tasks':value['worker_tasks']=[]
            with self.subTest(mutation=mutation):self.assertIsNone(resolve_named_input(run,value,need))

    def test_only_new_contract_records_availability_separately_from_blocking_needs(self):
        from lion_studio.development_coordination import normalize_needs
        from lion_studio.development_plan_requirements import split_needs
        run,value,_=sample();run['execution_capabilities']=capability_registry(run['source_pins'],run['description'],run['source_baseline'])
        needs=normalize_needs([{'kind':'CAPABILITY','capability':'replace_existing','reason':'Required operation.'}],run)
        self.assertEqual(split_needs(run,value,needs),[])
        self.assertEqual(run['plan_requirements']['available_inputs'][0]['proof']['status'],'AVAILABLE_NOT_ADMITTED')
        run.update(plan_codec_policy=PROFILE_PLAN_CODEC_POLICY,plan_codec_contract=plan_codec_contract(PROFILE_PLAN_CODEC_POLICY))
        self.assertEqual(split_needs(run,value,needs),needs);self.assertNotIn('available_inputs',run['plan_requirements'])


if __name__=='__main__':unittest.main()
