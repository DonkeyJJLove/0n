"""Role/owner plan ports, defaults and retained public model perspectives."""
from copy import deepcopy
from pathlib import Path
import json,shutil,subprocess,unittest
from types import SimpleNamespace

from lion_studio import problem_plan as plan,problem_agenda as agenda,problem_kernel as kernel
from lion_studio import problem_decision as decision,problem_context,problem_solving as solving
from lion_studio.communication_contracts import validate
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.store import digest
import test_problem_plan_r16_9_30 as groups
import test_problem_saas_r75 as delivery


class PlanPortTests(unittest.TestCase):
    def state(self):
        self.fixture=groups.InitialPlanGroupsTests('runTest')
        state=self.fixture.state();state['delivery_mode']='SOURCE_CHANGE'
        return state

    def packet(self):return {'source':self.fixture.source()}

    def generation(self):
        f=delivery.SaaSDeliveryTests('runTest');self.addCleanup(f.doCleanups)
        _,service,state=f.state();f.source(state)
        return service,state

    def test_source_only_omitted_data_has_same_canonical_plan_as_explicit_empty_list(self):
        state=self.state();supplied=self.packet();before=deepcopy(state)
        first,receipt=plan.compile(state,supplied,plan.bind(state))
        second,_=plan.compile(state,{**supplied,'data':[]},plan.bind(state))
        self.assertEqual(first,second);self.assertEqual(state,before)
        self.assertEqual(receipt['defaults_applied'],{'data':[]})
        self.assertEqual(receipt['raw_packet_digest'],digest(supplied))
        self.assertNotIn('data',supplied)
        self.assertFalse(receipt['goal_verified']);self.assertEqual(receipt['execution_effect'],'NONE')

    def test_schema_and_compiler_agree_on_the_optional_empty_source_only_data(self):
        state=self.state();binding=plan.bind(state);value=self.packet()
        schema=plan.schema(binding);self.assertEqual(schema['required'],['source'])
        validate(value,schema,'model.goal.plan')
        compiled,_=plan.compile(state,value,binding);agenda.plan(state,compiled)
        self.assertFalse(agenda.view(state)['planning_required'])
        self.assertEqual({r['artifact_id']for r in state['goal_agenda']['obligations']},{'implementation'})

    def test_default_is_not_used_for_legacy_or_frozen_independent_data_outputs(self):
        state=self.state();state.pop('delivery_mode')
        with self.assertRaisesRegex(ValueError,'FIELD_REQUIRED'):plan.compile(state,self.packet(),plan.bind(state))
        state=self.fixture.state([self.fixture.criterion('report-proof','report')]);state['delivery_mode']='SOURCE_CHANGE'
        self.assertEqual(plan.bind(state)['data_artifact_ids'],['report'])
        self.assertFalse(plan.empty_data_default(plan.bind(state)))
        with self.assertRaisesRegex(ValueError,'FIELD_REQUIRED'):plan.compile(state,self.packet(),plan.bind(state))

    def test_explicit_bad_data_is_not_replaced_and_missing_source_is_not_invented(self):
        state=self.state()
        for value in ({**self.packet(),'data':None},{**self.packet(),'data':'[]'},{'data':[]}):
            before=deepcopy(state)
            with self.assertRaises(ValueError):plan.compile(state,value,plan.bind(state))
            self.assertEqual(state,before)

    def test_active_model_schema_is_addressable_separately_from_public_schema(self):
        state=self.state();before=deepcopy(state)
        model=problem_context.read(state,{'pointer':'/problem/initial_plan_port/schema','offset':0,'limit':30,'keys':False})
        self.assertEqual(model['status'],'OBSERVED')
        self.assertEqual(model['value'],plan.port_view(state)['schema'])
        self.assertIn('source*',model['value']);self.assertIn('data',model['value'])
        self.assertNotIn('obligations*',model['value'])
        public=problem_context.read(state,{'pointer':'/problem/catalog/goal.plan/input_schema'})
        self.assertEqual(public['active_model_schema_read'],'/problem/initial_plan_port/schema')
        self.assertEqual(public['value'],next(r['input_schema']for r in state['catalog']if r['id']=='goal.plan'))
        self.assertIn('obligations',public['value']['properties'])
        self.assertEqual(state,before)

    def test_closed_initial_port_does_not_claim_to_be_a_revision_port(self):
        state=self.state();compiled,_=plan.compile(state,self.packet(),plan.bind(state));agenda.plan(state,compiled)
        self.assertIsNone(plan.port_view(state))

    def test_bound_generation_rejects_public_rows_before_reserving_an_operation(self):
        service,state=self.generation();binding=plan.bind(state)
        compiled,_=plan.compile(state,{'source':{'work':[{'description':'Implement the control','paths':['component.js']}],
            'evidence':[{'description':'Observe the candidate'}]}},binding)
        stored={'initial_plan_binding':binding,'decision_protocol':decision.POLICY}
        before=deepcopy(state)
        operation=service._reserve_reasoning(state,stored,{'focus':'root','reason':'A proposed plan',
            'operation':{'capability':'goal.plan','arguments':compiled,'role':'MODEL'}})
        self.assertIsNone(operation);self.assertIsNone(state['pending'])
        self.assertEqual(state['observations'][-1]['operation']['capability'],'decision_contract')
        self.assertIn('PROBLEM_PLAN_MODEL_PORT_REQUIRED',state['observations'][-1]['result']['reason'])
        self.assertEqual(state['artifacts'],before['artifacts']);self.assertEqual(state['source_pins'],before['source_pins'])

    def test_explicit_public_caller_retains_owner_port_without_model_binding(self):
        service,state=self.generation();compiled,_=plan.compile(state,
            {'source':{'work':[{'description':'Implement control','paths':['component.js']}],
                'evidence':[{'description':'Observe candidate'}]}},plan.bind(state))
        operation=service._reserve_reasoning(state,{'decision_protocol':decision.POLICY},
            {'focus':'root','reason':'Public owner arguments','operation':{'capability':'goal.plan','arguments':compiled,'role':'MODEL'}})
        self.assertEqual(operation['arguments'],compiled)

    def test_first_grouped_proposal_can_reserve_and_adopt_without_fabricating_evidence(self):
        service,state=self.generation();stored={'initial_plan_binding':plan.bind(state),'decision_protocol':decision.POLICY}
        value={'focus':'root','reason':'Implement and then test','hypothesis':'Shared style tokens can align both panels',
            'counter_hypothesis':'The panels have different style owners','falsifier':'Compare candidate computed styles',
            'operation':{'capability':'goal.plan','arguments':{'source':{'work':[{'description':'Align actual style owner','paths':['component.js']}],
                'evidence':[{'description':'Compare rendered candidate and reference'}]}},'role':'MODEL'}}
        operation=service._reserve_reasoning(state,stored,value)
        self.assertEqual(operation['capability'],'goal.plan')
        agenda.plan(state,operation['arguments'])
        self.assertFalse(agenda.view(state)['planning_required']);self.assertEqual(state['artifacts'],{})
        self.assertEqual(state['briefs'][-1]['value']['hypothesis'],value['hypothesis'])
        self.assertFalse(state['goal_verified'])

    def test_perspectives_are_advertised_in_both_full_and_smallest_transport_views(self):
        service,state=self.generation()
        for provider,level in [('LOCAL',0),('SAAS',8),('SAAS',12)]:
            instruction,data,_=service._cognitive_input(state,purpose='REASON',provider=provider,instruction='Inspect',
                data={'goal':state['goal']},representation_level=level)
            for field in ('hypothesis','counter_hypothesis','falsifier'):
                self.assertIn(field,data['decision_port']);self.assertNotIn(field+'*',data['decision_port'])
                self.assertIn('INFER',data['decision_port'][field])
            self.assertIn('hypothesis',instruction)

    def test_missing_optional_perspectives_are_not_fabricated_by_decoder(self):
        value={'focus':'root','reason':'Read an actual source','operation':{'capability':'source.read',
            'arguments':{'path':'component.js','limit':1500},'role':'MODEL'}}
        self.assertEqual(decision.decode(value),value)

    def test_ui_retains_last_model_perspective_after_rejection_and_new_plain_read(self):
        file=Path(__file__).resolve().parents[1]/'src/lion_studio/web/problem-solving.js'
        script="""const fs=require('fs'),vm=require('vm'),assert=require('assert');
const ctx=vm.createContext({});vm.runInContext(fs.readFileSync(process.argv[1],'utf8').replace(/^export /gm,''),ctx);
const view=run=>JSON.parse(JSON.stringify(ctx.problemPerspectives(run)));
const note={step:2,value:{reason:'Sketch',hypothesis:'H',counter_hypothesis:'C',falsifier:'F'}};
const rejected={step:3,rejected:{reason:'bad port'}};
let result=view({briefs:[note,rejected]});assert.equal(result.current.step,2);assert.equal(result.perspective.step,2);assert.equal(result.rejected.step,3);
result=view({briefs:[note,rejected,{step:4,value:{reason:'Read another owner'}}]});assert.equal(result.current.step,4);assert.equal(result.perspective.step,2);assert.equal(result.rejected,null);
assert.equal(view({briefs:[]}).perspective,null);assert.equal(view({briefs:[{step:1,value:{reason:'Another mission'}}]}).perspective,null);
console.log('PASS');"""
        result=subprocess.run([shutil.which('node'),'-e',script,str(file)],capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)


if __name__=='__main__':unittest.main()
