"""Exact incident input, preserved source/version and pre-inference audit paths."""
from pathlib import Path
from copy import deepcopy
import json,unittest
from unittest.mock import patch
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.local_cognitive_capacity import admit,role_projection
from lion_studio.local_model_capacity import LocalContextCapacityError,capacity_budget
from lion_studio.problem_prompt_view import local_generation_projection
from lion_studio import problem_work_review
class ContextTests(unittest.TestCase):
 def setUp(self):
  self.source=json.loads((Path(__file__).parent/'fixtures/context_after_read_r68.json').read_bytes())['prompts'][1]
 def test_real_literal_goal_code_and_both_versioned_artifact_refs_survive(self):
  before=prompt_data(self.source);control=local_generation_projection(self.source,{})
  view=role_projection(control['message'],'TIGER_NEXT_ACTION_V5');after=prompt_data(view['message'])
  self.assertEqual(before['goal'],after['goal']);self.assertEqual(before['reference_frame'],after['reference_frame'])
  self.assertEqual(before['input_context']['operator_context'],after['input_context']['operator_context'])
  for key in ('ref','selected_artifact','origin','read'):self.assertEqual(before['subject_binding'][key],after['subject_binding'][key])
  old=before['latest_tool_result']['result'];new=after['latest_tool_result']['result']
  for key in old:
   if key!='source_navigation':self.assertEqual(old[key],new[key],key)
  self.assertEqual(new['source_navigation']['read'],old['source_navigation']['read'])
  self.assertNotIn('declarations',new['source_navigation'])
 def run_admission(self,counts):
  measured=[]
  def request(service,path,data):
   self.assertIn(path,{'/apply-template','/tokenize'})
   if path=='/apply-template':measured.append(deepcopy(data));return {'prompt':'exact template fixture'}
   return {'tokens':[1]*counts[len(measured)-1]}
  messages=[{'role':'system','content':'trusted system'},{'role':'user','content':self.source}]
  original=deepcopy(messages)
  try:return admit({'data':[{'id':'m','owned_by':'llamacpp','meta':{'n_ctx':4096}}]},'m',messages,3072,request,
    profile='TIGER_NEXT_ACTION_V5',effort='low',response_format={'type':'json_schema','json_schema':{'schema':{'type':'object'}}}),measured
  finally:self.assertEqual(messages,original)
 def test_finite_views_keep_one_grammar_and_full_role_output_floor(self):
  (tokens,receipt,effort,messages),requests=self.run_admission([4982,3767,2800])
  self.assertEqual(tokens,1232);self.assertEqual(receipt['minimum_output_tokens'],1024)
  self.assertEqual([x['stage']for x in receipt['attempts']],['ORIGINAL','GRAMMAR_CONTROL','ROLE_CONTEXT'])
  self.assertTrue(all(x['response_format']==requests[0]['response_format']for x in requests))
  self.assertEqual(prompt_data(messages[-1]['content'])['latest_tool_result']['result']['content'],prompt_data(self.source)['latest_tool_result']['result']['content'])
 def test_all_failed_measurements_survive_without_generation(self):
  with self.assertRaises(LocalContextCapacityError)as caught:self.run_admission([4982,3767,3500])
  r=caught.exception.local_capacity;self.assertEqual(len(r['attempts']),3);self.assertEqual(r['inference_count'],0)
  self.assertEqual(r['available_output_tokens'],532);self.assertEqual(r['minimum_output_tokens'],1024)
 def test_worker_and_review_reserve_are_independent_of_transport_char_limit(self):
  from lion_studio.local_cognitive_capacity import FLOORS
  self.assertEqual(FLOORS['SOURCE_WORKER_V6'],2048);self.assertEqual(FLOORS['TIGER_REVIEW_V1'],1024)
  with self.assertRaises(LocalContextCapacityError):capacity_budget({'data':[{'id':'m','owned_by':'llamacpp','meta':{'n_ctx':4096}}]},'m',[],3072,lambda s,p,d:{'prompt':'p'}if p=='/apply-template'else{'tokens':[1]*2500},minimum_output=2048)
 def test_first_no_change_without_candidate_returns_to_coordination(self):
  state={'coordination_policy':'GENERATION_WORK_FRONTIER_V1','goal_agenda':{'obligations':[{'id':'w','kind':'IMPLEMENTATION','artifact_id':'implementation','paths':['x.css']}]},'artifacts':{}}
  with patch('lion_studio.problem_generation.attempt',return_value={'result':{'status':'NO_CHANGES_PROPOSED','needs':[]}}),patch('lion_studio.problem_work_review.assessment',side_effect=AssertionError('no nonexistent candidate assessment')):
   self.assertIsNone(problem_work_review.pending(state))
if __name__=='__main__':unittest.main()
