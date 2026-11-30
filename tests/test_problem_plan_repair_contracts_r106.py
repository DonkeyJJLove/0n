"""Offline regressions for the actual R105 repair boundary failures.

No filesystem fixture, source adapter, transport, model or service is used.
The closed repair compiler is exercised against the registered context owner.
"""
from copy import deepcopy
import unittest

from lion_studio import problem_agenda as agenda
from lion_studio import problem_context
from lion_studio import problem_kernel as kernel
from lion_studio import problem_plan_context as repair_context
from lion_studio import problem_plan_revision as repair
from lion_studio.communication_contracts import validate
from lion_studio.problem_generation import POLICY as GENERATION_POLICY
from lion_studio.problem_tools import catalog
from lion_studio.store import canonical, digest


def state():
    value=kernel.create('problem-repair-r106','Explain the selected artifact',{
        'plan_repair_context_policy':repair_context.POLICY,
        'construction_contract':{'alpha':'first','beta':'second','gamma':'third'}},catalog())
    value.update(acceptance_policy=agenda.POLICY,coordination_policy=GENERATION_POLICY,
        delivery_mode='SOURCE_CHANGE',calls=[],source_pins={},coordinator='SAAS')
    agenda.plan(value,{'obligations':[
        {'id':'report-work','kind':'IMPLEMENTATION','artifact_id':'report',
            'description':'Describe the selected artifact'},
        {'id':'report-evidence','kind':'EVIDENCE','artifact_id':'report',
            'description':'Verify the report citations','depends_on':['report-work']}]})
    value['model_plan_reviews']={value['goal_agenda']['plan_digest']:{
        'verdict':'REVISE','assessment':'Clarify the report and its citations'}}
    return value


def compile_read(value,arguments):
    call={'id':'repair-read','plan_revision_contract':repair.bind(value)}
    operation,receipt=repair.compile_response(value,call,canonical({'read':arguments}))
    return operation,receipt


def accepted_note(value,identifier,note):
    binding=repair.bind(value)
    call={'id':identifier,'purpose':'PLAN_REPAIR','status':'COMPLETED',
        'proposal_status':'ACCEPTED_FOR_EXECUTION','plan_revision_contract':binding,
        'plan_revision_compilation':{'policy':repair.POLICY,
            'binding_digest':binding['binding_digest'],'read_inference':note}}
    value['calls'].append(call)
    return call


class PlanRepairReaderContractTests(unittest.TestCase):
    def test_role_uses_exact_registered_context_reader_schema(self):
        value=state()
        role=repair.schema(repair.controls(repair.bind(value)))['oneOf'][1]
        actual=next(row['input_schema'] for row in catalog() if row['id']=='context.read')
        self.assertEqual(role['properties']['read'],actual)
        with self.assertRaisesRegex(ValueError,'PORT_EXTRA'):
            compile_read(value,{'pointer':'/input_context','command':'whoami'})

    def test_host_keys_continuation_compiles_and_reads_actual_owner(self):
        value=state()
        arguments={'pointer':'/input_context/construction_contract','offset':2,'limit':3,'keys':True}
        operation,_=compile_read(value,arguments)
        self.assertEqual(operation,{'capability':'context.read','arguments':arguments})
        observed=problem_context.read(value,operation['arguments'])
        self.assertEqual(observed['read_mode'],'KEYS')
        self.assertEqual([row['key'] for row in observed['value']],['gamma'])
        self.assertEqual(observed['cursor']['next_offset'],3)

    def test_json_text_continuation_preserves_representation_and_pin(self):
        value=state()
        contract=value['context']['construction_contract']
        arguments={'pointer':'/input_context/construction_contract','offset':4,'limit':11,
            'representation':'JSON_TEXT','expected_digest':digest(contract)}
        operation,_=compile_read(value,arguments)
        observed=problem_context.read(value,operation['arguments'])
        self.assertEqual(observed['value'],canonical(contract)[4:15])
        self.assertEqual(observed['representation'],'JSON_TEXT')
        self.assertEqual(observed['root_digest'],digest(contract))
        stale={**arguments,'expected_digest':'0'*64}
        operation,_=compile_read(value,stale)
        with self.assertRaisesRegex(ValueError,'PROBLEM_JSON_TEXT_ROOT_CHANGED'):
            problem_context.read(value,operation['arguments'])
        with self.assertRaisesRegex(ValueError,'PORT_ENUM'):
            compile_read(value,{**arguments,'representation':'FILE'})

    def test_data_report_is_canonical_implementation_without_paths(self):
        value=state()
        self.assertIn('omit for DATA/REPORT (never kind DATA)',repair.COMPACT_REPAIR_PORT)
        call={'id':'repair-report','plan_revision_contract':repair.bind(value)}
        proposal={'reason':'Clarify the requested non-file report',
            'changes':[{'row':'r0','set':{'kind':'IMPLEMENTATION',
                'description':'Describe the artifact role and cite its source relations'}}]}
        operation,_=repair.compile_response(value,call,canonical(proposal))
        row=operation['arguments']['obligations'][0]
        self.assertEqual(row['kind'],'IMPLEMENTATION')
        self.assertNotIn('paths',row)
        self.assertEqual(agenda.revise(value,operation['arguments'])['status'],'PLAN_REVISED')
        invalid=deepcopy(proposal)
        invalid['changes'][0]['set']['kind']='DATA'
        with self.assertRaisesRegex(ValueError,'PORT_ENUM'):
            repair.compile_response(value,{'plan_revision_contract':repair.bind(value)},canonical(invalid))


class PlanRepairMemoryTests(unittest.TestCase):
    def test_prior_notes_are_paged_from_owner_without_prompt_replay(self):
        value=state()
        first='First read summary. '+('a'*300)
        second='Second read summary. '+('b'*300)
        last='Latest read summary. '+('c'*300)
        for index,note in enumerate((first,second,last)):
            accepted_note(value,'repair-'+str(index),note)
        binding=repair.bind(value)
        packet=repair_context.packet(value,{'input_context':{}},binding)
        memory=packet['prior_read_inference']
        self.assertEqual(memory['text'],last)
        self.assertEqual(memory['count'],3)
        self.assertNotIn(first,canonical(packet))
        self.assertNotIn(second,canonical(packet))
        self.assertLess(len(canonical(memory))-len(last),220)
        operation,_=compile_read(value,{'pointer':memory['history_read'],'offset':0,'limit':2})
        observed=problem_context.read(value,operation['arguments'])
        self.assertEqual([row['text'] for row in observed['value']],[first,second])
        self.assertEqual(observed['cursor'],{'offset':0,'next_offset':2,'total':3,'complete':False})
        self.assertTrue(all(row['epistemic_class']=='INFER' for row in observed['value']))

    def test_foreign_or_rejected_notes_are_not_current_memory(self):
        value=state()
        accepted_note(value,'current','Current summary')
        rejected=accepted_note(value,'rejected','Rejected summary')
        rejected['status']='REJECTED'
        foreign=accepted_note(value,'foreign','Foreign goal summary')
        foreign['plan_revision_contract']['goal_digest']=digest('Another goal')
        unbound=accepted_note(value,'unbound','Mismatched receipt summary')
        unbound['plan_revision_compilation']['binding_digest']='0'*64
        self.assertEqual([row['text'] for row in repair_context.read_notes(value,repair.bind(value))],
            ['Current summary'])
        value['model_plan_reviews'][value['goal_agenda']['plan_digest']]['assessment']='New assessment'
        self.assertEqual(repair_context.read_notes(value,repair.bind(value)),[])

    def test_corrected_port_error_stays_in_history_without_replaying(self):
        value=state()
        rejected={'id':'rejected-read','purpose':'PLAN_REPAIR','status':'COMPLETED'}
        value['calls'].append(rejected)
        value['plan_repair_feedback']={'plan_digest':value['goal_agenda']['plan_digest'],
            'call_id':rejected['id'],'reason':'PORT_EXTRA: plan_repair.read; unexpected=keys',
            'qualification':'REJECTED_MODEL_PROPOSAL;NOT_INSTRUCTION_OR_EVIDENCE'}
        original=deepcopy(value['plan_repair_feedback'])
        self.assertEqual(repair.feedback(value),original)
        accepted_note(value,'corrected-read','Corrected the continuation fields')
        self.assertIsNone(repair.feedback(value))
        self.assertEqual(value['plan_repair_feedback'],original)


if __name__=='__main__':
    unittest.main()
