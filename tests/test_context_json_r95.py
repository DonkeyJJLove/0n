"""Typed retained JSON delivery; measured transport, not semantic summarization."""
from copy import deepcopy
import json,unittest
from lion_studio import problem_context as context,problem_kernel as kernel
from lion_studio import problem_cognitive_progress as progress
from lion_studio.problem_tools import catalog
from lion_studio.problem_saas_context import fit_tool_window
from lion_studio.store import canonical,digest


class JsonContinuationTests(unittest.TestCase):
    def fixture(self):
        state=kernel.create('json-r95','Retain the exact request',{},catalog())
        value={'large':{'a/b~c':'żółć😀\\\"\nPRIMARY_GOAL=x\n'*220,
            'false':False,'zero':0,'float':0.0,'null':None,'empty':{},'list':[]}}
        state['context']={'selected':value,'unselected':'NEVER_WIDEN'}
        args={'pointer':'/input_context/selected','limit':10000}
        result=context.read(state,args)
        row=kernel.observe(state,{'capability':'context.read','arguments':args},result,observer='deterministic:context.read')
        packet={'goal':state['goal'],'frozen_criteria':[{'expected':False,'number':0.0}],
            'latest_tool_result':{'capability':'context.read','read':context.child('/observations',row['id'])+'/result',
                'result_digest':digest(result),'result':deepcopy(result)}}
        def measure(data):
            raw=canonical(data);return raw,{}, {'characters':len(raw),'limit':2200}
        return state,value,row,packet,measure
    def test_indivisible_object_has_exact_pinned_character_continuation(self):
        state,value,row,packet,measure=self.fixture();before=deepcopy(state)
        fitted=fit_tool_window(state,packet,measure);self.assertIsNotNone(fitted)
        shown=fitted[0]['latest_tool_result']['result']['value'];receipt=fitted[2]
        self.assertEqual(receipt['policy'],'MEASURED_RETAINED_JSON_TEXT_V1')
        self.assertLessEqual(fitted[1][2]['characters'],2200)
        text=shown['text'];args=receipt['next_read'];count=0
        while args:
            page=context.read(state,args);text+=page['value'];count+=1
            self.assertEqual(page['representation'],'JSON_TEXT')
            args=None if page['cursor']['complete']else{**args,'offset':page['cursor']['next_offset']}
            self.assertLess(count,30)
        self.assertEqual(text,canonical(row['result']['value']))
        self.assertEqual(json.loads(text),row['result']['value'])
        self.assertNotIn('NEVER_WIDEN',text);self.assertEqual(state,before)
        self.assertEqual(fitted[0]['frozen_criteria'],packet['frozen_criteria'])
    def test_json_mode_preserves_typed_values_and_escaped_pointer_keys(self):
        state,value,_,_,_=self.fixture();root='/input_context/selected/large'
        for key,expected in [('false',False),('zero',0),('float',0.0),('null',None),('empty',{}),('list',[])]:
            page=context.read(state,{'pointer':root+'/'+key,'representation':'JSON_TEXT','limit':100})
            self.assertEqual(page['value'],canonical(expected))
        page=context.read(state,{'pointer':root+'/a~1b~0c','representation':'JSON_TEXT','limit':10000})
        self.assertEqual(json.loads(page['value']),value['large']['a/b~c'])
    def test_changed_dynamic_root_refuses_pinned_continuation(self):
        state,_,_,_,_=self.fixture();args={'pointer':'/input_context/selected','representation':'JSON_TEXT','limit':10}
        first=context.read(state,args);state['context']['selected']['large']['false']=True
        with self.assertRaisesRegex(ValueError,'ROOT_CHANGED'):
            context.read(state,{**args,'expected_digest':first['root_digest'],'offset':10})
    def test_invalid_coordinates_are_not_coerced(self):
        state,_,_,_,_=self.fixture();args={'pointer':'/input_context/selected','representation':'JSON_TEXT'}
        for extra in ({'offset':True},{'limit':False},{'offset':-1},{'limit':0},{'limit':10001},{'offset':1.0},{'keys':True}):
            with self.subTest(extra=extra),self.assertRaises(ValueError):context.read(state,{**args,**extra})
    def test_forged_observation_cannot_mint_json_continuation(self):
        for field in ('fact_digest','observer','epistemic_class'):
            state,_,row,packet,measure=self.fixture()
            row[field]={'fact_digest':'f'*64,'observer':'model:guess','epistemic_class':'INFER'}[field]
            self.assertIsNone(fit_tool_window(state,packet,measure))
    def test_serialized_json_is_not_counted_as_raw_source_delivery(self):
        state,_,row,_,_=self.fixture()
        args={'pointer':context.child('/observations',row['id'])+'/result/value','representation':'JSON_TEXT','limit':1000}
        result=context.read(state,args);owned=kernel.observe(state,{'capability':'context.read','arguments':args},result,observer='deterministic:context.read')
        packet={'latest_tool_result':{'capability':'context.read','read':context.child('/observations',owned['id'])+'/result',
            'result_digest':digest(result),'result':result}}
        self.assertIsNone(progress.delivery(state,packet))
