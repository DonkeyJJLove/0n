"""Fresh read/schema delivery and real data-product admission regressions.

Controlled owner observations only; no provider, workspace, fixture or source
filesystem access. A materializer input fact is distinct from its latest read.
"""
from copy import deepcopy
import unittest

from lion_studio import problem_agenda as agenda
from lion_studio import problem_context, problem_kernel as kernel
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_tools import catalog
from lion_studio.store import canonical, digest


def state():
    value=kernel.create('materializer-r107','Produce the requested non-file report',
        {'operator_context':{'format':'report','language':'pl'}},catalog())
    value.update(acceptance_policy=agenda.POLICY,coordinator='SAAS',source_pins={},
        calls=[],state='REASONING')
    agenda.plan(value,{'obligations':[
        {'id':'report-work','kind':'IMPLEMENTATION','artifact_id':'report',
            'description':'Retain the observed sum as a report'},
        {'id':'report-proof','kind':'EVIDENCE','artifact_id':'report',
            'description':'Compare the report with the observed sum','depends_on':['report-work']}]})
    kernel.observe(value,{'capability':'data.aggregate','arguments':{}},
        {'status':'OBSERVED','value':{'sum':3}},observer='deterministic:data.aggregate')
    return value


def service():
    value=ProblemSolving.__new__(ProblemSolving)
    value.packet=None
    def capture(run,**arguments):
        value.packet=deepcopy(arguments)
        return None  # Deliberately do not admit or dispatch a cognitive call.
    value._new_call=capture
    return value


def reserve(value,arguments):
    owner=service()
    stored={'id':'builder-read','decision_protocol':'BOUNDED_OPERATION_DECISION_V1',
        'artifact_materialization_contract':{'agenda_digest':digest(value['goal_agenda']),
            'artifact_ids':['report']}}
    answer=canonical({'focus':'root','reason':'Retain the actual observed sum',
        'operation':{'capability':'artifact.propose','role':'MODEL','arguments':arguments}})
    operation=owner._reserve_reasoning(value,stored,answer)
    return operation,stored


class MaterializerDeliveryTests(unittest.TestCase):
    def test_fresh_discovery_survives_old_activation_fact_and_final_role_projection(self):
        value=state()
        entry=next(row for row in value['catalog'] if row['id']=='artifact.propose')
        observed=kernel.observe(value,{'capability':'capability.discover',
            'arguments':{'id':'artifact.propose'}},
            {'status':'FOUND','capabilities':[deepcopy(entry)]},
            observer='deterministic:capability.discover')
        owner=service();owner._artifact_call(value)
        packet=owner.packet['data']
        self.assertEqual(packet['expected_artifact_ids'],['report'])
        self.assertEqual(packet['retained_tool_results'][0]['capability'],'data.aggregate')
        self.assertEqual(packet['latest_tool_result']['capability'],'capability.discover')
        interface=packet['latest_tool_result']['result']['capabilities'][0]['input']
        self.assertEqual(set(interface),{'id*','kind*','value*'})
        self.assertEqual(interface['id*'],'string[1, 100]')
        self.assertEqual(interface['kind*'],'string[1, 100]')
        self.assertEqual(packet['latest_tool_result']['result_digest'],digest(observed['result']))
        self.assertEqual(packet['interfaces']['artifact.propose'],entry['input_schema'])
        _,delivered,_=owner._cognitive_input(value,purpose='REASON',provider='SAAS',
            instruction=owner.packet['instruction'],data=packet)
        self.assertEqual(delivered['latest_tool_result'],packet['latest_tool_result'])
        self.assertEqual(delivered['interfaces'],packet['interfaces'])
        self.assertEqual(value['artifacts'],{})
        self.assertEqual(value['source_effect'],'NONE')

    def test_explicit_context_read_is_next_delivery_not_only_old_report_fact(self):
        value=state()
        arguments={'pointer':'/input_context/operator_context','offset':0,'limit':20}
        result=problem_context.read(value,arguments)
        observed=kernel.observe(value,{'capability':'context.read','arguments':arguments},
            result,observer='deterministic:context.read')
        owner=service();owner._artifact_call(value)
        selected=owner.packet['data']['latest_tool_result']
        self.assertEqual(selected['capability'],'context.read')
        self.assertEqual(selected['result']['value'],{'format':'report','language':'pl'})
        self.assertEqual(selected['result_digest'],digest(result))
        self.assertEqual(selected['read'],'/observations/'+observed['id']+'/result')

    def test_misspelled_id_gets_port_error_without_alias_or_scope_misdiagnosis(self):
        value=state()
        operation,stored=reserve(value,{'artifact_id':'report','value':{'sum':3}})
        self.assertIsNone(operation)
        reason=stored['artifact_materialization_rejection']['reason']
        self.assertEqual(reason,'PORT_REQUIRED: artifact.propose.arguments.id')
        self.assertNotIn('SUBJECT_BLOCKED',reason)
        self.assertIsNone(value['pending'])
        self.assertEqual(value['artifacts'],{})

    def test_missing_kind_is_a_distinct_owner_schema_error(self):
        value=state()
        operation,stored=reserve(value,{'id':'report','value':{'sum':3}})
        self.assertIsNone(operation)
        self.assertEqual(stored['artifact_materialization_rejection']['reason'],
            'PORT_REQUIRED: artifact.propose.arguments.kind')

    def test_valid_foreign_product_remains_blocked(self):
        value=state()
        operation,stored=reserve(value,{'id':'sibling','kind':'REPORT','value':{'sum':3}})
        self.assertIsNone(operation)
        self.assertIn('PROBLEM_DATA_BUILDER_SUBJECT_BLOCKED',
            stored['artifact_materialization_rejection']['reason'])
        self.assertIsNone(value['pending'])

    def test_valid_current_product_is_reserved_without_fabricating_result(self):
        value=state()
        operation,stored=reserve(value,{'id':'report','kind':'REPORT','value':{'sum':3}})
        self.assertEqual(operation['capability'],'artifact.propose')
        self.assertEqual(operation['arguments'],{'id':'report','kind':'REPORT','value':{'sum':3}})
        self.assertNotIn('artifact_materialization_rejection',stored)
        self.assertEqual(value['pending'],operation)
        self.assertEqual(value['artifacts'],{})
        self.assertFalse(value['goal_verified'])
        self.assertEqual(value['source_effect'],'NONE')


if __name__=='__main__':
    unittest.main()
