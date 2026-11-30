"""I57 advertised an invalid search field and hid actionable check failures."""
from copy import deepcopy
from hashlib import sha256
import json,re
from pathlib import Path
import unittest
from historical_ui_r50 import source_bytes
from unittest.mock import Mock
from lion_studio import problem_generation as gen,problem_intake as intake
from lion_studio import problem_plan_review as review,problem_kernel as kernel
from lion_studio import problem_context as context,problem_spans as spans
from lion_studio.communication_contracts import validate,pointer
from lion_studio.cognitive_prompt import prompt_data,cognitive_prompt
from lion_studio.problem_solving import saas_preflight
from lion_studio.problem_tools import ProblemTools,catalog
from lion_studio.store import digest
import test_problem_loop_r16_9_24 as loops

class ProtocolObservabilityTests(unittest.TestCase):
    def actual(self):
        raw=(Path(__file__).parent/'fixtures/problem_port_metadata_i57.json').read_bytes()
        self.assertEqual(sha256(raw).hexdigest(),'bdea1b037fb7f1ab7ef850d9dd70ecfd4a57aec2a657cbdfd44d3e0361025f64')
        return json.loads(raw)

    def packet(self,state):
        selected=gen.focus(state);self.assertIsNotNone(selected)
        supplied=gen.packet(state,{},'SAAS',selected,8)
        return gen.reference_packet(state,gen.direction_packet(state,supplied))

    def fields(self,port):
        if isinstance(port,dict):return {k.rstrip('*') for k in port}
        return {m.group(1) for p in port.split(';') if (m:=re.match(r'^([a-z_]+)\*?(?:[=><]|$)',p.strip()))}

    def fixture(self,text='export function entry(){return 1;}\nfunction adjustVector(v){return v;}\n'):
        h=loops.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        (h.root/'sample.js').write_bytes(text.encode())
        state=kernel.create('protocol-i58-private','Inspect one source without effects.',
            {'source_index':[{'path':'sample.js'}]},catalog())
        state['coordination_policy']=gen.POLICY
        return h,state,ProblemTools(h.owner.source),text

    def test_actual_advertised_invalid_limit_stays_rejected_while_new_ports_match_schema(self):
        w=self.actual();state=deepcopy(w['state']);before=deepcopy(state)
        call=next(a for a in w['attempts'] if a['id']=='tiger-5dedaed11b8b6327127008f93286333838b6984e')
        old=prompt_data(call['prompt']);args=json.loads(call['answer'])['operation']['arguments']
        self.assertIn('limit',old['interfaces']['source.search']);self.assertEqual(args['limit'],20)
        schema=next(c['input_schema'] for c in catalog() if c['id']=='source.search')
        with self.assertRaisesRegex(ValueError,'PORT_EXTRA'):validate(args,schema,'operation.arguments')
        value=self.packet(state)
        self.assertNotIn('limit',self.fields(value['interfaces']['source.search']))
        self.assertEqual(self.fields(value['interfaces']['source.search']),set(schema['properties']))
        self.assertEqual(state,before);self.assertEqual(state['source_effect'],'NONE')

    def test_both_direction_and_reference_source_ports_only_advertise_actual_fields(self):
        state=deepcopy(self.actual()['state'])
        value=gen.packet(state,{},'SAAS',gen.focus(state),8);direction=gen.direction_packet(state,value)
        for packet in (direction,gen.reference_packet(state,direction)):
            for name in ('source.read','source.search'):
                schema=next(c['input_schema'] for c in catalog() if c['id']==name)
                fields=self.fields(packet['interfaces'][name])
                self.assertLessEqual(fields,set(schema['properties']))
                self.assertLessEqual(set(schema['required']),fields)
        self.assertIn('limit',self.fields(direction['interfaces']['source.read']))

    def test_exact_failed_case_reasons_and_direct_reads_survive_non_evidence_work_role(self):
        w=self.actual();s=deepcopy(w['state']);before=deepcopy(s)
        observed=next(r for r in s['observations'] if r['operation']['capability']=='source.check')
        old=prompt_data(next(a for a in w['attempts'] if a['id']=='tiger-271e4ca591fdfcfe1f5c7aef4351597a81393fc1')['prompt'])
        self.assertNotIn('failed_case_index',old['candidate_observation'])
        data=self.packet(s);seen=data['candidate_observation']
        self.assertEqual(seen['status'],'FAIL');self.assertFalse(seen['applies_to_current_candidate'])
        self.assertEqual(seen['failed_case_count'],3);self.assertTrue(seen['index_complete'])
        for index,item in enumerate(seen['failed_case_index']):
            self.assertEqual(item['reason'],'ready selector unavailable')
            self.assertEqual(pointer(context.roots(s),gen.work_reference_binding(s)['refs'].get(item['read'],item['read'])),observed['result']['behavior']['cases'][index])
        self.assertEqual(pointer(context.roots(s),gen.work_reference_binding(s)['refs'].get(seen['findings_read'],seen['findings_read'])),observed['result']['behavior']['findings'])
        self.assertEqual(data['goal'],s['goal']);self.assertEqual(data['reference_frame']['criteria'],s['criteria'])
        self.assertEqual(data['input_context']['operator_context'],s['context']['operator_context'])
        self.assertEqual(s,before)

    def test_graphics_hints_are_exact_observed_nodes_and_not_acceptance_or_invented_selectors(self):
        s=deepcopy(self.actual()['state']);before=deepcopy(s);data=self.packet(s)
        seen=data['candidate_observation'];surface=pointer(context.roots(s),gen.work_reference_binding(s)['refs'].get(seen['surface_read'],seen['surface_read']))
        self.assertEqual(len(seen['graphics_index']),2)
        for row in seen['graphics_index']:
            source=next(r for r in surface['items'] if r['selector']==row['selector'])
            self.assertEqual(row,{k:source[k] for k in ('selector','tag','label','label_complete') if k in source})
        self.assertFalse(s.get('declared_outcome_verified',False));self.assertEqual(s,before)

    def test_reconstructed_exact_first_css_candidate_marks_the_same_observation_current(self):
        w=self.actual();s=deepcopy(w['state'])
        call=next(a for a in w['attempts'] if a['purpose']=='SOURCE_WORKER' and a.get('answer')
            and a.get('worker_binding',{}).get('files',[{}])[0].get('path','').endswith('scene-controls.css')
            and json.loads(a['answer']).get('edits'))
        binding=call['worker_binding'];edits,_=spans.resolve_literal(json.loads(call['answer']),binding['files'])
        for name,items in edits.items():
            text=source_bytes(name).decode()
            for lo,hi,new in sorted(items,reverse=True):text=text[:lo]+new+text[hi:]
            self.assertEqual(sha256(text.encode()).hexdigest(),'9a91373b9aa2971ef2d55bb7d1b13040c056f53ca07d4ca9372b9cd0578a3ef8')
            next(r for r in s['artifacts']['implementation']['value']['changes'] if r['path']==name)['content']=text
        observed=next(r for r in s['observations'] if r['operation']['capability']=='source.check')
        self.assertEqual(digest(s['artifacts']['implementation']),observed['result']['artifact_digest'])
        self.assertTrue(self.packet(s)['candidate_observation']['applies_to_current_candidate'])
        self.assertEqual(s['source_effect'],'NONE')

    def test_absent_literal_search_exposes_bounded_navigation_without_claiming_source_read_or_work(self):
        h,s,tools,text=self.fixture()
        op={'capability':'source.search','arguments':{'path':'sample.js','needle':'unseenName'}}
        result=tools.run(s,op);kernel.observe(s,op,result,observer='deterministic:source.search')
        self.assertEqual(result['matches'],[]);self.assertNotIn('content',result)
        self.assertTrue(any(r['needle']=='function adjustVector' for r in result['source_navigation']['items']))
        self.assertIn('NOT_BEHAVIOR_PROOF',result['source_navigation']['qualification'])
        self.assertTrue(gen.source_inspection_required(s))
        self.assertEqual(s['artifacts'],{});self.assertEqual(s['source_effect'],'NONE')
        self.assertEqual((h.root/'sample.js').read_bytes(),text.encode())

    def test_navigation_uses_current_draft_and_never_silently_reuses_original_symbols(self):
        h,s,tools,text=self.fixture();read={'capability':'source.read','arguments':{'path':'sample.js'}}
        tools.run(s,read);pin=s['source_pins']['sample.js'];draft='function revised(){return 7;}\n'
        s['artifacts']['code']={'id':'code','kind':'SOURCE_CHANGES','value':{'changes':[{'path':'sample.js','content':draft}]}}
        s['candidate_source_bases']={'code':{'sample.js':pin}}
        result=tools.run(s,{'capability':'source.search','arguments':{'path':'sample.js','artifact_id':'code','needle':'absent'}})
        self.assertEqual(result['draft_sha256'],sha256(draft.encode()).hexdigest())
        self.assertEqual([r['needle'] for r in result['source_navigation']['items']],['function revised'])
        self.assertEqual((h.root/'sample.js').read_bytes(),text.encode());self.assertEqual(s['source_effect'],'NONE')

    def test_matching_windows_and_legacy_empty_search_keep_existing_output_protocol(self):
        _,s,tools,_=self.fixture()
        found=tools.run(s,{'capability':'source.search','arguments':{'path':'sample.js','needle':'adjustVector'}})
        self.assertTrue(found['matches']);self.assertNotIn('source_navigation',found)
        s.pop('coordination_policy')
        absent=tools.run(s,{'capability':'source.search','arguments':{'path':'sample.js','needle':'unseenName'}})
        self.assertEqual(absent['matches'],[]);self.assertNotIn('source_navigation',absent)

    def test_excluded_fixture_is_refused_before_source_lookup_or_navigation(self):
        source=Mock();tools=ProblemTools(source);s=kernel.create('excluded-private','No excluded source.',{},catalog());s['coordination_policy']=gen.POLICY
        with self.assertRaisesRegex(ValueError,'EXCLUDED'):
            tools.run(s,{'capability':'source.search','arguments':{'path':'TESTS/FIXTURES/AUTOMATIC_CONTEXT_R16_7_5.HTML','needle':'unseen'}})
        source.read.assert_not_called();source.list.assert_not_called()

    def test_initial_and_direction_packets_fit_real_saas_transport_with_full_literal_meanings(self):
        w=self.actual();s=deepcopy(w['state'])
        # Reconstruct the exact first failed-check prefix, not the later
        # terminal packet with four additional literal search windows.
        at=next(i for i,r in enumerate(s['observations']) if r['operation']['capability']=='source.check')
        s['observations']=s['observations'][:at+1]
        s['source_workflow']['input_needs']={}
        worker=next(a for a in w['attempts'] if a['purpose']=='SOURCE_WORKER' and a.get('answer')
            and a.get('worker_binding',{}).get('files',[{}])[0].get('path','').endswith('scene-controls.css')
            and json.loads(a['answer']).get('edits'))
        edits,_=spans.resolve_literal(json.loads(worker['answer']),worker['worker_binding']['files'])
        for name,items in edits.items():
            text=source_bytes(name).decode()
            for lo,hi,new in sorted(items,reverse=True):text=text[:lo]+new+text[hi:]
            next(r for r in s['artifacts']['implementation']['value']['changes'] if r['path']==name)['content']=text
        self.assertEqual(digest(s['artifacts']['implementation']),s['observations'][-1]['result']['artifact_digest'])
        data=self.packet(s)
        self.assertTrue(data['candidate_observation']['applies_to_current_candidate'])
        def measure(instruction,value,role):
            message,contract=cognitive_prompt(instruction,value,mission_id=s['program']['mission_id'],
                call_id='tiger-'+'1'*40,provider='SAAS',recipient_kind='LOGICAL_DRONE',
                recipient_id='role:'+digest(role)[:24],operator_goal=s['goal'])
            preview=saas_preflight(s,{'id':'tiger-'+'1'*40,'purpose':'REASON','role':role,
                'prompt':message,'context_digest':digest({'data':value,'contract':contract})})
            self.assertLessEqual(preview['characters'],7000)
            self.assertEqual(prompt_data(message),value)
        measure(gen.REFERENCE_INSTRUCTION,data,'Koordynator problemu')
        initial=prompt_data(next(a for a in w['attempts'] if a['id']=='tiger-2e9b59b2cb90f56ee8d34c0af3d13a45d6b3436e')['prompt'])
        measure(intake.SAAS_INSTRUCTION,initial,'Koordynator problemu')
        assessed=prompt_data(next(a for a in w['attempts'] if a['purpose']=='PLAN_REVIEW')['prompt'])
        message,contract=cognitive_prompt(review.GENERATION_INSTRUCTION,assessed,mission_id=s['program']['mission_id'],
            call_id='tiger-'+'2'*40,provider='SAAS',operator_goal=s['goal'])
        preview=saas_preflight(s,{'id':'tiger-'+'2'*40,'purpose':'PLAN_REVIEW','role':'Recenzent planu',
            'prompt':message,'context_digest':digest({'data':assessed,'contract':contract})})
        self.assertLessEqual(preview['characters'],7000);self.assertEqual(prompt_data(message),assessed)
        self.assertEqual(s['source_effect'],'NONE')

if __name__=='__main__':unittest.main()
