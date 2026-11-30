"""Real mission/plan/source/check/publication owners, controlled model choices.

The tiny artifact project makes post-image semantics falsifiable without a
browser, SaaS call, shared DB, arbitrary Python execution, or Main writes.
Model replies are proposals. In particular APPROVE never makes a wrong style
pass: the existing bounded pure-function verifier decides from candidate IR.
Materialization and host-approval boundaries use the existing private fixture;
this does not attest live browser perception, remote PR checks or SaaS quality.
"""
from copy import deepcopy
from types import SimpleNamespace
import json,unittest

from lion_studio import problem_agenda as agenda,problem_generation as generation,problem_kernel as kernel
from lion_studio import problem_python_verification as python_checker
from lion_studio import problem_selection as selection, problem_context as context_reads
from lion_studio.problem_tools import catalog
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_solving import ProblemSolving
from lion_studio.store import canonical,digest
import test_problem_loop_r16_9_24 as base


GOAL='Unify Navigator, Compass and Context Menu appearances using the existing Compass style.'
ORIGINALS={'compass.py':'def appearance():\n    return "compass"\n',
    'navigator.py':'def appearance():\n    return "navigator-old"\n',
    'context_menu.py':'def appearance():\n    return "menu-old"\n'}
TARGETS=['navigator.py','context_menu.py']


class CognitiveBoundary(base.Models):
    def __init__(self,*,repair_wrong=True):
        super().__init__([]);self.repair_wrong=repair_wrong
        self.review_reads=0;self.repair_reads=0;self.worker_turns=0;self.final_reviews=0
    def submit(self,run,call):
        self.calls.append(deepcopy(call));purpose=call['purpose']
        if purpose=='PLAN_REVIEW':
            if not self.review_reads:
                self.review_reads+=1;answer={'source_read':{'path':'compass.py','limit':1500}}
            elif run['goal_agenda']['revision']==1:
                answer={'verdict':'REVISE','assessment':'The actual Compass owner is known. Add Context Menu to the source work; both changed consumers need post-image sample checks.'}
            else:
                answer={'verdict':'ACCEPT','assessment':'Both source consumers are planned against the Compass reference; current-candidate sample evidence still needs execution.'}
        elif purpose=='PLAN_REPAIR':
            if not self.repair_reads:
                self.repair_reads+=1;answer={'read':{'pointer':'/problem/goal_agenda','limit':1500}}
            else:
                answer={'reason':'Cover both source consumers, retaining the requested reference and evidence.',
                    'changes':[{'row':'r0','set':{'paths':TARGETS,
                        'description':'Use the existing Compass appearance in Navigator and Context Menu; preserve the reference owner.'}}]}
        elif purpose=='SOURCE_WORKER':
            self.worker_turns+=1
            style='wrong-style'if self.worker_turns==1 else'compass'
            edits=[]
            for index,row in enumerate(call['worker_binding']['files']):
                edits.append({'file':index,'match':row['content'],
                    'replacement':'def appearance():\n    return "'+style+'"\n'})
            answer={'edits':edits,'needs':[]}
        elif purpose in {'REVIEW','REVIEW_CLARIFICATION'}:
            if not call.get('work_review_binding'):self.final_reviews+=1
            answer={'verdict':'APPROVE','summary':'Controlled opinion on the current bounded proposal; does not replace executed samples.',
                'findings':[],'blocking_issues':[],'unverified':[]}
        elif purpose=='REASON':answer=self.reason(run,call)
        else:raise AssertionError('Unexpected controlled-model role '+purpose)
        value={'status':'COMPLETED','answer':json.dumps(answer),
            'receipt':{'id':call['id'],'qualification':'CONTROLLED_COGNITIVE_BOUNDARY;NO_LIVE_MODEL'}}
        self.results[call['id']]=deepcopy(value)
        return value
    def reason(self,run,call):
        observed=run.get('observations',[])
        if not run.get('goal_agenda'):
            acquired={o['operation']['arguments'].get('path')for o in observed if o['operation']['capability']=='source.read'}
            for name in ORIGINALS:
                if name not in acquired:return base.brief('source.read',{'path':name,'limit':1500})
            # Long legal future work/evidence descriptions make the
            # subsequent owner read a dictionary INDEXED response, reproducing
            # the troublesome repair boundary instead of a small scalar read.
            return base.brief('goal.plan',{'source':{'work':[{'description':
                ('Align Navigator with the existing Compass reference while preserving its public appearance function. '*11)[:1190],
                'paths':['navigator.py']}],'evidence':[{'description':
                    ('Observe each constructed consumer appearance against the Compass reference on the current candidate. '*11)[:1190]}]},'data':[]})
        checks=[o for o in observed if o['operation']['capability']=='source.check'and o['operation']['arguments'].get('behavior_provider')==python_checker.POLICY]
        last_check=checks[-1]if checks else None
        candidate=run.get('artifacts',{}).get('implementation')
        if (last_check is not None and last_check['result']['status']=='FAIL'and call['provider']=='SAAS'
                and last_check['result']['artifact_digest']==digest(candidate)):
            visible=canonical(prompt_data(call['prompt']))
            for required in ('wrong-style','compass',*TARGETS):
                if required not in visible:raise AssertionError('Active failed-candidate context was hidden: '+required)
        workers=[o for o in observed if o['operation']['capability']=='source.worker']
        needs_worker=(candidate is None or last_check is not None and last_check['result']['status']=='FAIL'
            and observed.index(last_check)>max([observed.index(o)for o in workers]or[-1]))
        if needs_worker:
            if last_check is not None and not self.repair_wrong:
                return base.brief('problem.defer',{'reason':'Current candidate failed actual appearance samples; preserve counterexample.',
                    'missing':{'result':'Both consumer functions must return the Compass reference'}})
            work=next(o for o in run['goal_agenda']['obligations']if o['kind']=='IMPLEMENTATION')
            return base.brief('source.worker',{'artifact_id':'implementation','provider':'LOCAL','obligation_id':work['id'],
                'task':'Implement both planned consumer appearance functions using the actual Compass reference.',
                'completion':'CONTINUE','sources':[{'path':p,'selection':'CURRENT_FILE'}for p in TARGETS]})
        evidence=[o['id']for o in run['goal_agenda']['obligations']if o['kind']=='EVIDENCE']
        if not last_check or last_check['result']['artifact_digest']!=digest(candidate):
            return base.brief('source.check',{'artifact_id':'implementation','behavior_provider':python_checker.POLICY,
                'configuration':{'path':'navigator.py','function':'appearance','cases':[
                    {'id':evidence[0],'path':p,'function':'appearance','args':[],
                        'predicate':{'op':'equals','value':'compass'}}for p in TARGETS]},'obligation_ids':evidence})
        if last_check['result']['status']=='PASS':
            return base.brief('problem.finish',{'artifact_id':'implementation','summary':'Both exact current source consumers match the pinned Compass reference in executed samples.'})
        raise AssertionError('The controller requested an unaccounted cognition state')


class CognitiveMissionTests(unittest.TestCase):
    def fixture(self,*,repair_wrong=True,coordinator='LOCAL'):
        h=base.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        for name,content in ORIGINALS.items():(h.root/name).write_text(content,encoding='utf-8',newline='')
        record={'id':'ui-test-three-panels','kind':'ui_component_definition',
            'name':'Three component appearance owners','description':GOAL}
        # Seven real private-registry versions, not an invented version number.
        # The materialization boundary below always rereads this actual owner.
        for revision in range(7):
            record['description']=GOAL if revision==6 else 'Prior component definition '+str(revision)
            record=h.owner.registry.put(record,expected_revision=revision)['artifact']
        def materialize(ref,context):
            current=h.owner.registry.get(record['id'])['artifact']
            return {'ref':deepcopy(ref),'artifact':current,'identity_ref':current['id'],
                'core':{'id':'ui:test.panels','function':'Three component appearance owners'},
                'relations':[],'dependencies':[],'projection_digest':digest(current),
                'coverage':'SOURCE_BOUND','context_digest':digest(context),
                'sources':[{'path':p,'sha256':h.owner.source.read(p)['sha256']}for p in ORIGINALS]}
        h.owner.model=SimpleNamespace(fresh_subject=materialize)
        reference={'kind':'UI_COMPONENT','id':'ui:test.panels','revision':7,'digest':record['digest']}
        operator_context={'instance_ref':'ui:three-actual-panels','project_id':'controlled-three-panel-project'}
        pinned=selection.from_subject(materialize(reference,operator_context),'CONFIGURATION')
        models=CognitiveBoundary(repair_wrong=repair_wrong)
        service=ProblemSolving(h.owner,models=models,background=False)
        prepared=service.prepare({'id':'cognitive-r86','description':GOAL,
            'ref':reference,'context':operator_context,
            'selection_policy':selection.POLICY,
            'selection':{k:pinned[k]for k in ('origin','context_digest','selection_digest')},
            'criteria':[],'coordinator':coordinator,'review_provider':coordinator,
            'work_dispatch_policy':'COORDINATOR_WORK_V1','planning_review_policy':'MODEL_PLAN_REVIEW_V1',
            'coordination_policy':generation.POLICY,'budget':{'max_steps':64,'max_model_calls':128}})['run']
        started=service.start({'id':prepared['id'],'expected_digest':prepared['digest']})['run']
        return h,service,models,started
    def drive(self,service,start):
        snapshots=[deepcopy(start)]
        for _ in range(180):
            run=service.advance(start['id'])['run'];snapshots.append(deepcopy(run))
            if run['state']in kernel.TERMINAL|{'OUTCOME_UNKNOWN'}:return run,snapshots
        self.fail('Finite controlled scenario did not settle')
    def test_source_acquisition_group_plan_review_repair_candidate_counterexample_and_real_publication(self):
        h,service,models,start=self.fixture();run,snapshots=self.drive(service,start)
        self.assertEqual(run['state'],'RESULT_READY',str(run.get('defer')))
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertFalse(run['goal_verified'],'No operator-frozen general predicate was supplied')
        self.assertTrue(run['declared_outcome_verified'])
        self.assertEqual(run['goal_agenda']['revision'],2)
        self.assertEqual({p for row in run['goal_agenda']['obligations']if row['kind']=='IMPLEMENTATION'for p in row['paths']},set(TARGETS))
        indexed=[o for o in run['observations']if o['operation']['capability']=='context.read'and o['result'].get('status')=='INDEXED']
        self.assertTrue(indexed,'A real dictionary/index repair read must cross this scenario')
        behavior=[o for o in run['observations']if o['operation']['capability']=='source.check'and o['operation']['arguments'].get('behavior_provider')==python_checker.POLICY]
        self.assertTrue(any(o['result']['status']=='FAIL'for o in behavior))
        self.assertTrue(any(o['result']['status']=='PASS'for o in behavior))
        failed=next(o for o in behavior if o['result']['status']=='FAIL');passed=next(o for o in behavior if o['result']['status']=='PASS')
        self.assertNotEqual(failed['result']['artifact_digest'],passed['result']['artifact_digest'])
        self.assertEqual(models.worker_turns,2);self.assertGreater(models.final_reviews,0)
        self.assertTrue(any(c['provider']=='LOCAL'and c['purpose']=='SOURCE_WORKER'for c in run['calls']))
        for state in snapshots:
            self.assertEqual(state['goal'],GOAL);self.assertEqual(state['context_digest'],start['context_digest'])
            self.assertEqual(state['bound_subject'],start['bound_subject'])
            self.assertEqual(state['bound_subject']['artifact']['revision'],7)
            self.assertEqual(state['bound_subject']['artifact']['id'],'ui-test-three-panels')
            if state['state']!='RESULT_READY':self.assertNotEqual(state.get('source_effect'),'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual((h.root/'compass.py').read_text(),ORIGINALS['compass.py'])
        for name in TARGETS:self.assertEqual((h.root/name).read_text(),'def appearance():\n    return "compass"\n')
        self.assertEqual({r['path']for r in run['publication']['receipts']},set(TARGETS))
        self.assertTrue(run['publication']['readback'])
    def test_saas_coordinator_keeps_real_failure_feedback_and_uses_local_worker_to_repair(self):
        h,service,models,start=self.fixture(coordinator='SAAS');run,states=self.drive(service,start)
        self.assertEqual(run['state'],'RESULT_READY',str(run.get('defer')))
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        self.assertEqual(models.worker_turns,2)
        checks=[o for o in run['observations']if o['operation']['capability']=='source.check'
            and o['operation']['arguments'].get('behavior_provider')==python_checker.POLICY]
        self.assertIn('FAIL',[o['result']['status']for o in checks])
        self.assertIn('PASS',[o['result']['status']for o in checks])
        self.assertTrue(any(c['provider']=='SAAS'and c['purpose']=='REASON'for c in run['calls']))
        self.assertTrue(any(c['provider']=='LOCAL'and c['purpose']=='SOURCE_WORKER'for c in run['calls']))
        for call in run['calls']:
            if call['provider']=='SAAS':
                self.assertLessEqual(call['transport_preflight']['characters'],7000)
        for state in states:
            self.assertEqual(state['goal'],GOAL)
            self.assertEqual(state['bound_subject'],start['bound_subject'])
        self.assertFalse(run['goal_verified'])
        self.assertTrue(run['declared_outcome_verified'])
        for name in TARGETS:self.assertEqual((h.root/name).read_text(),'def appearance():\n    return "compass"\n')

    def test_a_wrong_candidate_is_not_published_even_with_positive_model_opinions(self):
        h,service,models,start=self.fixture(repair_wrong=False);run,_=self.drive(service,start)
        self.assertEqual(run['state'],'DEFERRED',str(run.get('defer')))
        self.assertEqual(run['source_effect'],'NONE');self.assertFalse(run['goal_verified'])
        self.assertFalse(run.get('declared_outcome_verified',False));self.assertEqual(models.worker_turns,1)
        for name,content in ORIGINALS.items():self.assertEqual((h.root/name).read_text(),content)
        self.assertFalse(run.get('publication'))


class CognitiveAcquisitionAdversaries(unittest.TestCase):
    """Dictionary/index reads cannot turn aliases into fresh progress or proof."""
    def state(self,context):
        state=kernel.create('cognitive-alias-r86','Inspect the exact selected artifact',context,catalog())
        state.update(state='REASONING',coordination_policy=generation.POLICY)
        return state
    def read(self,state,arguments):
        operation={'capability':'context.read','arguments':deepcopy(arguments)}
        return kernel.observe(state,operation,context_reads.read(state,arguments),observer='deterministic:context.read')
    def test_indexed_dictionary_then_actual_child_and_chained_alias_preserves_literal_basis(self):
        literal='Exact selected component behavior; '+('do not replace this source meaning. '*100)
        state=self.state({'selected':{'owner/a~b':literal,'unrelated':'other value'}})
        parent=self.read(state,{'pointer':'/input_context/selected','limit':1500})
        self.assertEqual(parent['result']['status'],'INDEXED')
        self.assertEqual(parent['result']['root_ref'],'/input_context/selected')
        parent_alias=self.read(state,{'pointer':'/observations/'+parent['id']+'/result/value'})
        self.assertEqual(parent_alias['result']['value'],parent['result']['value'])
        self.assertEqual(parent_alias['knowledge_acquisition']['new_units'],0)
        indexed_owner=parent_alias['result']['value']['fields']['owner/a~b']
        self.assertEqual(indexed_owner['read'],'/input_context/selected/owner~1a~0b')
        self.assertNotIn('value',indexed_owner,'An index must not pretend to deliver the large source body')
        child=self.read(state,{'pointer':indexed_owner['read'],'offset':40,'limit':120})
        self.assertEqual(child['result']['value'],literal[40:160])
        self.assertEqual(child['knowledge_acquisition']['new_units'],120)
        root_identity=child['knowledge_acquisition']['root_identity']
        evidence=kernel.evidence_digest(state)
        for _ in range(6):
            child=self.read(state,{'pointer':'/observations/'+child['id']+'/result'})
            self.assertEqual(child['result']['value'],literal[40:160])
            self.assertEqual(child['result']['root_ref'],'/input_context/selected/owner~1a~0b')
            self.assertEqual(child['knowledge_acquisition']['root_identity'],root_identity)
            self.assertEqual(child['knowledge_acquisition']['new_units'],0)
        self.assertEqual(kernel.evidence_digest(state),evidence)
        self.assertFalse(state.get('goal_verified',False))
    def test_partial_dictionary_alias_cannot_read_a_sibling_outside_its_selection(self):
        state=self.state({'selected':{'a':'first owner','b':'hidden second owner','c':'third owner'}})
        page=self.read(state,{'pointer':'/input_context/selected','offset':1,'limit':1})
        self.assertEqual(page['result']['value'],{'b':'hidden second owner'})
        alias='/observations/'+page['id']+'/result/value'
        selected=self.read(state,{'pointer':alias+'/b'})
        self.assertEqual(selected['result']['value'],'hidden second owner')
        self.assertEqual(selected['result']['root_ref'],'/input_context/selected/b')
        with self.assertRaisesRegex(ValueError,'ALIAS_OBJECT_KEY_OUTSIDE_SELECTION'):
            context_reads.read(state,{'pointer':alias+'/a'})
        repeated=self.read(state,{'pointer':'/observations/'+page['id']+'/result'})
        self.assertEqual(repeated['result']['value'],page['result']['value'])
        self.assertEqual(repeated['knowledge_acquisition']['new_units'],0)
    def test_plan_metadata_parent_children_and_aliases_do_not_reset_progress_forever(self):
        state=self.state({})
        state['goal_agenda']={'schema':'owner agenda','revision':1,'obligations':[
            {'id':'work:one','kind':'IMPLEMENTATION','description':'Retained plan is future intent. '*90}]}
        first=self.read(state,{'pointer':'/problem/goal_agenda','limit':1500})
        self.assertEqual(first['knowledge_acquisition']['new_units'],1)
        child=self.read(state,{'pointer':'/problem/goal_agenda/obligations/0/description','offset':0,'limit':200})
        self.assertEqual(child['knowledge_acquisition']['new_units'],0)
        for reference in ('/problem/goal_agenda/obligations','/problem/goal_agenda/revision',
                '/observations/'+child['id']+'/result'):
            observed=self.read(state,{'pointer':reference})
            self.assertEqual(observed['knowledge_acquisition']['new_units'],0)
        self.assertEqual(state['knowledge_ledger']['acquired_units'],1)
        self.assertEqual(kernel.evidence_digest(state),digest([]))


if __name__=='__main__':unittest.main()
