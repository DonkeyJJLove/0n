"""Bounded collection pages through the actual file-bound repair carrier.

No project fixture, source tree, model or host service is accessed. The only
written files are the actual cognitive resource parts in a temporary folder.
"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import time
import unittest

from lion_studio import problem_agenda as agenda, problem_context
from lion_studio import problem_kernel as kernel
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_generation import POLICY as GENERATION_POLICY
from lion_studio.problem_plan_context import POLICY as REPAIR_POLICY
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_tools import catalog
from lion_studio.resource_transport import POLICY, HOST_ID, MAX_FILE_BYTES, verify
from lion_studio.store import canonical, digest


def create(rows,resource=True):
    context={'plan_repair_context_policy':REPAIR_POLICY}
    if resource:
        context['cognitive_resource_input']={'policy':POLICY,'host_id':HOST_ID}
    value=kernel.create('resource-page-r107','Correct a complete bounded artifact plan',context,catalog())
    value.update(acceptance_policy=agenda.POLICY,coordination_policy=GENERATION_POLICY,
        delivery_mode='SOURCE_CHANGE',source_pins={},calls=[],coordinator='SAAS',state='REASONING')
    agenda.plan(value,{'obligations':deepcopy(rows)})
    value['model_plan_reviews']={value['goal_agenda']['plan_digest']:{
        'verdict':'REVISE','assessment':'Correct the plan while preserving every required result'}}
    return value


def twelve_row_plan(resource=True):
    rows=[]
    for index in range(6):
        rows.extend([
            {'id':'work-'+str(index),'kind':'IMPLEMENTATION','artifact_id':'report-'+str(index),
                'description':'Describe the artifact and its observed source relations.'},
            {'id':'evidence-'+str(index),'kind':'EVIDENCE','artifact_id':'report-'+str(index),
                'description':'Verify this result against its bound observation.',
                'depends_on':['work-'+str(index)]}])
    # Match the incident's 12-row, 5104-character serialized plan shape without
    # copying any user-specific panel names or using an external fixture.
    first=create(rows,resource)
    needed=5104-len(canonical(first['goal_agenda']['obligations']))
    for row in rows:
        extra=min(needed,1200-len(row['description']))
        row['description']+='x'*extra
        needed-=extra
    if needed:raise AssertionError('The bounded sample plan cannot match 5104 characters')
    value=create(rows,resource)
    assert len(canonical(value['goal_agenda']['obligations']))==5104
    return value


def collection_state(values,resource=True):
    value=twelve_row_plan(resource)
    value['context']['values']=deepcopy(values)
    value['context_digest']=digest(value['context'])
    return value


class ResourceContextPageTests(unittest.TestCase):
    def test_twelve_row_plan_is_literal_in_next_repair_and_resource_file(self):
        with TemporaryDirectory(prefix='lion-resource-page-') as temporary:
            workspace=Path(temporary)
            value=twelve_row_plan()
            value['context']['cognitive_resource_input']['workspace']=str(workspace)
            value['context_digest']=digest(value['context'])
            value.update(source_root_binding='scope:test-source',request_digest='a'*64,
                program={'mission_id':'mission-resource-page'},deadline_unix=time.time()+600,
                conversation={'id':'conversation-resource-page','binding_epoch':1,
                    'transport':'CHATGPT_SENTINELX_MCP'})
            arguments={'pointer':'/problem/goal_agenda/obligations','offset':0,'limit':12,
                'representation':'VALUE'}
            result=problem_context.read(value,arguments)
            self.assertEqual(result['status'],'OBSERVED')
            self.assertEqual(result['value'],value['goal_agenda']['obligations'])
            self.assertEqual(result['cursor'],{'offset':0,'next_offset':12,'total':12,'complete':True})
            self.assertEqual(result['page_units'],'ARRAY_ITEMS')
            observed=kernel.observe(value,{'capability':'context.read','arguments':arguments,
                'origin':'BOUND_PLAN_REVISION_PROTOCOL'},result,observer='deterministic:context.read')
            owner=ProblemSolving.__new__(ProblemSolving)
            owner.o=SimpleNamespace(registry=SimpleNamespace(workspace=workspace))
            owner._current=lambda run:None
            owner._event=lambda *args,**kwargs:None
            call=owner._new_call(value,purpose='PLAN_REPAIR',provider='SAAS',
                role='Plan reviewer',instruction='',data={
                    'plan_review_focus':{'source_artifact_id':'implementation'},
                    'previous_assessment':value['model_plan_reviews'][value['goal_agenda']['plan_digest']]})
            self.assertNotIn('admission_failure',call)
            selected=prompt_data(call['prompt'])['latest_tool_result']
            self.assertEqual(selected['result']['value'],result['value'])
            self.assertEqual(selected['result_digest'],digest(observed['result']))
            self.assertNotIn('projection',selected['result']['value'][0])
            descriptor=call['cognitive_resource_input']
            chunks=[json.loads((Path(descriptor['directory'])/part['name']).read_text(encoding='utf-8'))
                for part in descriptor['chunks']]
            self.assertEqual(''.join(part['content'] for part in chunks),call['prompt'])
            self.assertEqual(verify(descriptor,workspace=workspace)['model_delivery'],'NOT_OBSERVED')
            self.assertLessEqual(call['transport_preflight']['characters'],7000)
        self.assertEqual(value['source_effect'],'NONE')
        self.assertEqual(value['artifacts'],{})

    def test_requested_subpage_does_not_expand_to_the_complete_plan(self):
        value=twelve_row_plan()
        rows=value['goal_agenda']['obligations']
        result=problem_context.read(value,{'pointer':'/problem/goal_agenda/obligations',
            'offset':3,'limit':2,'representation':'VALUE'})
        self.assertEqual(result['value'],rows[3:5])
        self.assertEqual(result['selection'],{'offset':3,'limit':2,'original_length':12})
        self.assertEqual(result['cursor'],{'offset':3,'next_offset':5,'total':12,'complete':False})
        self.assertEqual(result['root_digest'],digest(rows))

    def test_finite_utf8_boundary_and_oversized_index(self):
        # JSON [""] adds exactly four ASCII bytes around its one text item.
        for size in (MAX_FILE_BYTES,MAX_FILE_BYTES+1):
            with self.subTest(size=size):
                value=collection_state(['a'*(size-4)])
                result=problem_context.read(value,{'pointer':'/input_context/values',
                    'offset':0,'limit':1,'representation':'VALUE'})
                self.assertEqual(result['selected_page_utf8_bytes'],size)
                self.assertEqual(result['literal_page_budget_bytes'],16384)
                if size==MAX_FILE_BYTES:
                    self.assertEqual(result['status'],'OBSERVED')
                    self.assertEqual(result['value'],value['context']['values'])
                else:
                    self.assertEqual(result['status'],'INDEXED')
                    self.assertEqual(result['value']['projection'],'WINDOW_OF_RETAINED_VALUE')
        value=collection_state(['ż'*9000])
        result=problem_context.read(value,{'pointer':'/input_context/values','offset':0,'limit':1})
        self.assertLess(len(canonical(value['context']['values'])),16384)
        self.assertGreater(result['selected_page_utf8_bytes'],16384)
        self.assertEqual(result['status'],'INDEXED')

    def test_named_field_page_keeps_lexical_scope_and_unicode_bytes(self):
        mapping={'c':'UNSELECTED','a':'also unselected','b':'ż'*3000}
        value=collection_state(mapping)
        result=problem_context.read(value,{'pointer':'/input_context/values',
            'offset':1,'limit':1,'representation':'VALUE'})
        self.assertEqual(result['status'],'OBSERVED')
        self.assertEqual(result['value'],{'b':mapping['b']})
        self.assertEqual(result['page_units'],'OBJECT_FIELDS')
        self.assertEqual(result['selected_page_utf8_bytes'],len(canonical({'b':mapping['b']}).encode('utf-8')))
        self.assertEqual(result['cursor'],{'offset':1,'next_offset':2,'total':3,'complete':False})
        self.assertEqual(result['root_digest'],digest(mapping))

    def test_legacy_and_wrong_binding_keep_the_old_collection_index(self):
        for resource in (False,True):
            value=twelve_row_plan(resource)
            if resource:value['context']['cognitive_resource_input']['host_id']='another-host'
            result=problem_context.read(value,{'pointer':'/problem/goal_agenda/obligations',
                'offset':0,'limit':12,'representation':'VALUE'})
            self.assertEqual(result['status'],'INDEXED')
            self.assertLess(result['cursor']['next_offset'],12)
            self.assertNotIn('literal_page_budget_bytes',result)

    def test_keys_mode_remains_an_index_with_unchanged_limits(self):
        mapping={'field-'+str(index).zfill(2):'value' for index in range(30)}
        value=collection_state(mapping)
        legacy=collection_state(mapping,False)
        arguments={'pointer':'/input_context/values','offset':0,'limit':30,'keys':True}
        result=problem_context.read(value,arguments)
        old=problem_context.read(legacy,arguments)
        self.assertEqual(result['status'],'INDEXED')
        for key in ('value','cursor','read_mode','root_digest'):
            self.assertEqual(result[key],old[key])
        self.assertLess(result['cursor']['next_offset'],30)
        self.assertNotIn('literal_page_budget_bytes',result)

    def test_json_text_cursors_explicitly_count_serialized_characters(self):
        value=twelve_row_plan()
        result=problem_context.read(value,{'pointer':'/problem/goal_agenda/obligations',
            'offset':8,'limit':4,'representation':'JSON_TEXT',
            'expected_digest':digest(value['goal_agenda']['obligations'])})
        self.assertEqual(result['page_units'],'CANONICAL_JSON_CHARACTERS')
        self.assertEqual(result['value'],canonical(value['goal_agenda']['obligations'])[8:12])
        self.assertEqual(result['cursor'],{'offset':8,'next_offset':12,'total':5104,'complete':False})


if __name__=='__main__':
    unittest.main()
