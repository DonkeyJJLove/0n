"""R69 incident mechanisms; controlled owner observations, no external sends."""
from copy import deepcopy
import json,unittest
from lion_studio import problem_kernel as k,problem_knowledge as knowledge
from lion_studio import problem_generation as gen,problem_plan_review as plans
from lion_studio.problem_solving import initial_source_reads,model_plan_review_required
from lion_studio.problem_tools import catalog
from lion_studio.problem_source_navigation import indexed_object_context
from lion_studio.store import digest

class FrontierTests(unittest.TestCase):
 def state(self):
  s=k.create('r69','Style selected controls using the observed reference',{'source_index':[{'path':'src/theme.css'}]},catalog())
  s.update(state='REASONING',source_pins={'src/theme.css':'version'});return s
 def test_selected_file_and_original_cursor_survive_hundreds_of_discovered_reports(self):
  s=self.state();s['observations'].append({'operation':{'capability':'source.discover','arguments':{'path':'reports'}},'result':{'status':'OBSERVED','items':[{'kind':'file','path':f'reports/{i:04}.json'} for i in range(200)]}})
  s['observations'].append({'operation':{'capability':'source.read','arguments':{'path':'src/theme.css'}},'result':{'status':'OBSERVED','path':'src/theme.css','sha256':'version','start_offset':0,'end_offset':1500,'file_characters':18822,'file_complete':False,'next_read':{'path':'src/theme.css','offset':1500,'limit':1500,'start_line':1,'end_line':100}}})
  all_reads=initial_source_reads(s);scoped=initial_source_reads(s,paths=['src/theme.css'])
  self.assertEqual(all_reads[0],scoped[0]);self.assertEqual(scoped[0]['offset'],1500);self.assertEqual(scoped[0]['end_line'],100)
  self.assertEqual(len(scoped),1);self.assertEqual(len(all_reads),64);self.assertEqual(s['source_pins']['src/theme.css'],'version')
 def test_unread_scope_is_filtered_before_frontier_limit(self):
  s=self.state();s['context']['source_index']=[{'path':f'a/{i}.py'} for i in range(100)]+[{'path':'z/target.py'}]
  self.assertEqual(initial_source_reads(s,paths=['z/target.py']),[{'path':'z/target.py'}])
 def test_directory_receipts_query_labels_and_overlaps_do_not_create_progress(self):
  s=self.state();result={'status':'OBSERVED','path':'src','items':[{'path':'src/a.py','kind':'file','sha256':'one'}]}
  def observe(offset):
   s['pending']={'id':'dir-'+str(offset),'capability':'source.discover','arguments':{'path':'src','offset':offset,'q':'prose '+str(offset)}}
   return k.settle(s,s['pending']['id'],deepcopy(result),observer='deterministic:directory-'+str(offset))
  self.assertEqual(observe(0)['knowledge_acquisition']['new_units'],1);evidence=k.evidence_digest(s)
  for n in range(1,4):
   self.assertEqual(observe(n)['knowledge_acquisition']['new_units'],0);self.assertEqual(k.evidence_digest(s),evidence)
  self.assertEqual(s['state'],'DEFERRED');self.assertFalse(s['goal_verified']);self.assertEqual(s['source_effect'],'NONE')
 def test_actual_new_directory_entry_or_version_is_new_acquisition(self):
  s=self.state();op={'capability':'source.discover','arguments':{'path':'src'}}
  for pin,expected in [('one',1),('one',0),('two',1)]:
   r=knowledge.acquire(s,op,{'status':'OBSERVED','path':'src','items':[{'path':'src/a.py','kind':'file','sha256':pin}]},epistemic_class='OBS');self.assertEqual(r['new_units'],expected)
  for expected in (1,0):self.assertEqual(knowledge.acquire(s,op,{'status':'OBSERVED','path':'empty','items':[]},epistemic_class='OBS')['new_units'],expected)
 def test_indexing_preserves_literal_selected_input_and_frozen_identity(self):
  value={'goal':'literal full goal','reference_frame':{'criteria':['unchanged']},'subject_binding':{'ref':{'id':'A','revision':7}},'perceptual_context':{'read':'/input_context/bound_subject','selected_artifact':{'id':'A','revision':7},'relations':[{'details':'automatic '*2000}],'relation_count':1,'source_pins':{'src/a.py':'version'},'ui_locators':{'selectors':['#controls']}},'construction_contract':{'rules':['Keep exact identity'],'modules':['automatic module']},'latest_tool_result':{'result':{'content':'literal code // do not clip','sha256':'pin','next_read':{'offset':1500}}}}
  before=deepcopy(value);out=indexed_object_context(value,index_rules=True)
  for key in ('goal','reference_frame','subject_binding','latest_tool_result'):self.assertEqual(out[key],before[key])
  self.assertEqual(value,before);self.assertLess(len(json.dumps(out)),len(json.dumps(value))/5)
  self.assertEqual(out['perceptual_context']['relations']['delivery'],'UNREAD_RELATION_INDEX');self.assertEqual(out['perceptual_context']['ui_locators'],before['perceptual_context']['ui_locators'])
  self.assertEqual(out['construction_contract']['rules']['count'],1);self.assertEqual(indexed_object_context(out,index_rules=True),out)
 def test_negative_current_work_reopens_plan_once_without_changing_evidence(self):
  import test_problem_python_verification_r16_9_30 as f
  h=f.BoundedPythonOwnerTests('runTest');h.setUp();self.addCleanup(h.doCleanups);s=h.candidate()
  s.update(coordination_policy=gen.POLICY,planning_review_policy='MODEL_PLAN_REVIEW_V1');work=s['goal_agenda']['obligations'][0];pin=s['goal_agenda']['plan_digest']
  record={'plan_digest':pin,'epistemic_class':'INFER','authority_effect':'NONE','execution_effect':'NONE','verdict':'ACCEPT'}
  s['model_plan_reviews']={pin:record};self.assertFalse(model_plan_review_required(s))
  opinion={'approved_for_work_candidate':False,'binding':{'work_digest':digest(work),'artifact_id':work['artifact_id'],'candidate_digest':digest(s['artifacts'][work['artifact_id']])},'value':{'verdict':'REJECT','blocking_issues':['Declared read is not changed behavior.'],'unverified':[]}}
  s.setdefault('source_workflow',{})['work_assessments']={'negative':opinion};evidence=k.evidence_digest(s);self.assertTrue(model_plan_review_required(s))
  record['execution_obstacles_digest']=digest(plans.execution_obstacles(s));self.assertFalse(model_plan_review_required(s));self.assertEqual(k.evidence_digest(s),evidence)
  s['goal_agenda']['obligations'][0]['description']='Explicitly revised responsibility';self.assertEqual(plans.execution_obstacles(s),[])
 def test_only_exact_pre_submission_absence_can_constrain_provider_choices(self):
  from lion_studio.problem_provider_availability import saas_pre_submission_absence
  call={'id':'call-owned','provider':'SAAS'}
  value={'status':'REJECTED','reason':{'code':'CANONICAL_SCOPED_SAAS_TRANSPORT_UNAVAILABLE','type':'ValueError'},'receipt':{'request_id':'call-owned','state':'FAILED','send_count':0,'canonical_status':'REJECTED_BEFORE_SUBMISSION','canonical_request_id':None}}
  self.assertEqual(saas_pre_submission_absence(call,value)['external_send_count'],0)
  for key,other in [('request_id','other'),('send_count',1),('send_count',False),('canonical_request_id','existing-intent'),('canonical_status','OUTCOME_UNKNOWN'),('state','IN_PROGRESS')]:
   changed=deepcopy(value);changed['receipt'][key]=other;self.assertIsNone(saas_pre_submission_absence(call,changed))
  changed=deepcopy(value);changed['reason']='timeout';self.assertIsNone(saas_pre_submission_absence(call,changed))
 def test_stall_handoff_does_not_reselect_a_known_unavailable_provider(self):
  from lion_studio.problem_solving import ProblemSolving
  s=self.state();s.update(state='DEFERRED',deadline_unix=9999999999,defer={'reason':'NO_ADMISSIBLE_PROGRESS'},coordinator='LOCAL',active_call=None,known_provider_refusals={'SAAS':{'state':'TRANSPORT_UNAVAILABLE'}})
  before=deepcopy(s);ProblemSolving.__new__(ProblemSolving)._known_stall_handoff(s);self.assertEqual(s,before)
 def test_new_reasoning_role_uses_local_after_exact_known_refusal_without_dispatch(self):
  from unittest.mock import Mock
  import test_problem_source_navigation_r16_9_50 as f
  import test_problem_loop_r16_9_24 as loops
  from lion_studio.problem_solving import ProblemSolving
  h=f.SourceNavigationTests('runTest');self.addCleanup(h.doCleanups);state=h.prefix(29);owner=h.fixture(state)
  state['known_provider_refusals']={'SAAS':{'state':'TRANSPORT_UNAVAILABLE','call_id':'closed-refusal'}}
  models=loops.Models([]);service=ProblemSolving(owner.owner,models=models,background=False);service._current=Mock();service._event=Mock()
  call=service._new_call(state,purpose='REASON',provider='SAAS',role='Koordynator problemu',instruction='',data=h.supplied(state),allow_input_handoff=True)
  self.assertNotIn('admission_failure',call);self.assertEqual(call['provider'],'LOCAL');self.assertEqual(models.calls,[])
  self.assertEqual(state['reasoning_provider'],'LOCAL');self.assertEqual(state['source_effect'],'NONE')
if __name__=='__main__':unittest.main()
