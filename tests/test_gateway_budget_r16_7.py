from pathlib import Path
import importlib.util,json,unittest

def module(path,name):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
ROOT=Path(__file__).resolve().parents[1]
gateway=module(ROOT/'tools/runtime_gateway.py','budget_gateway')
native=module(ROOT/'tests/fixtures/native_gateway_prompt_r16_7.py','native_prompt')

class GatewayBudgetTests(unittest.TestCase):
 def plan(self,message='CURRENT REVIEW '+('x'*6000)):
  return {'conversation_id':'conv-exact','binding_epoch':2,'causation_id':'cause-exact','correlation_id':'corr-exact','context_digest':'a'*64,'shared_context_digest':'b'*64,
    'message':message,'history':[{'role':'USER','content':'old full plan '+('OLD'*5000)},{'role':'ASSISTANT','content':'old implementation plan '+('ANSWER'*2000)}]}
 def leg(self):return {'lane_id':'lane-exact','message_id':'msg-exact'}
 def test_real_producer_history_overflow_is_reproduced_and_projected_without_losing_transcript(self):
  p=self.plan();history=json.dumps(p['history']);leg=self.leg()
  self.assertGreater(len(native._saas_prompt(p,leg)),8000)
  wrapped=gateway.wrap_saas_prompt(native._saas_prompt);token=gateway._REQUEST_TRANSPORT.set(gateway.TRANSPORT)
  try:question=wrapped(p,leg)
  finally:gateway._REQUEST_TRANSPORT.reset(token)
  self.assertLessEqual(len(question),8000);self.assertIn('CURRENT REVIEW',question);self.assertNotIn('old full plan',question)
  for key in ['conversation_id','binding_epoch','causation_id','correlation_id','context_digest','shared_context_digest']:
   self.assertIn(key+'='+str(p[key]),question)
  self.assertEqual(json.dumps(p['history']),history)
  self.assertIn('FULL_HISTORY_RETAINED_NOT_REPEATED',question)
 def test_non_studio_projections_keep_original_behavior(self):
  p=self.plan();leg=self.leg();self.assertEqual(gateway.wrap_saas_prompt(native._saas_prompt)(p,leg),native._saas_prompt(p,leg))
 def test_single_oversized_current_packet_refuses_instead_of_truncating(self):
  token=gateway._REQUEST_TRANSPORT.set(gateway.TRANSPORT)
  try:
   with self.assertRaisesRegex(ValueError,'CURRENT_PACKET_BUDGET'):gateway.wrap_saas_prompt(native._saas_prompt)(self.plan('x'*8000),self.leg())
  finally:gateway._REQUEST_TRANSPORT.reset(token)
 def test_capability_reports_both_limits_and_projection_version(self):
  value=gateway.capability();self.assertEqual(value['adapter_revision'],'CANONICAL_HTTP_ENVELOPE_V4')
  self.assertEqual(value['budget']['broker_question_characters'],8000)
 def test_working_tree_optional_scaffold_and_attachments_are_preserved(self):
  working=module(ROOT/'tests/fixtures/working_gateway_prompt_r16_7.py','working_prompt')
  wrapped=gateway.wrap_saas_prompt(working._saas_prompt);token=gateway._REQUEST_TRANSPORT.set(gateway.TRANSPORT)
  try:question=wrapped(self.plan('current'),self.leg(),('FULL ATTACHMENT',),mission_scaffold_prompt='EXACT SCAFFOLD')
  finally:gateway._REQUEST_TRANSPORT.reset(token)
  self.assertIn('FULL ATTACHMENT',question);self.assertIn('EXACT SCAFFOLD',question)
