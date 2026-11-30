"""I48 final review: exact candidate/eight samples, no model or source effect."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from lion_studio import problem_review as review,problem_review_content as content
from lion_studio import problem_semantics
from lion_studio.cognitive_prompt import prompt_data
from lion_studio.problem_solving import ProblemSolving,saas_preflight
import test_problem_loop_r16_9_24 as loop


class ReviewContentTests(unittest.TestCase):
    def private(self,literal=None):
        x=json.loads((Path(__file__).with_name('fixtures')/'problem_final_review_i48.json').read_text(encoding='utf-8'))
        h=loop.ProblemLoopTests('runTest');h.setUp();self.addCleanup(h.doCleanups)
        historical=deepcopy(x['state'])
        if literal is not None:historical['context']['operator_context']['literal']=literal
        for path,text in x['original_sources'].items():
            self.assertEqual(sha256(text.encode()).hexdigest(),historical['source_pins'][path])
            (h.root/path).write_bytes(text.encode())
        subject=deepcopy(historical['context']['subject']);subject['sources']=deepcopy(historical['context']['source_index'])
        h.owner.model=SimpleNamespace(fresh_subject=lambda ref,context:deepcopy(subject))
        service=ProblemSolving(h.owner,models=loop.Models([]),background=False)
        fresh=service.prepare({'id':historical['id'],'description':historical['goal'],
            'ref':historical['context']['selection'],'context':historical['context']['operator_context'],
            'acceptance_policy':historical['acceptance_policy'],'coordination_policy':historical['coordination_policy'],
            'planning_review_policy':historical['planning_review_policy'],'coordinator':historical['coordinator'],
            'review_provider':'SAAS','publish_sources':historical['publish_sources'],
            'work_dispatch_policy':historical['work_dispatch_policy'],'default_worker_provider':historical['default_worker_provider'],
            'criteria':[],'budget':historical['budget']})['run']
        fresh=service.start({'id':fresh['id'],'expected_digest':fresh['digest']})['run']
        state=historical
        for key in ('adapter_contract_digest','source_root_binding','local_runtime_binding','deadline_unix','program',
                'context','context_digest','semantic_intent_digest'):
            state[key]=deepcopy(fresh[key])
        state.update(briefs=[],active_call=None,pending=deepcopy(x['operation']),state='REASONING',step=20)
        state['semantic_cloud']=problem_semantics.build(state)
        return h,service,state,x

    def prepare_review(self,service,state,x):
        with patch.object(service,'_save',side_effect=lambda s:s),patch.object(service,'_load',side_effect=lambda _:state),patch.object(service,'view',side_effect=lambda s:s):
            return service._prepare_review(state,x['operation'])

    def packet(self):
        h,service,state,x=self.private();self.prepare_review(service,state,x)
        call=state['calls'][-1];self.assertEqual(call['purpose'],'REVIEW')
        return h,service,state,x,call,prompt_data(call['prompt'])

    def test_actual_eight_sample_review_fits_exact_saas_wire_without_dispatch_or_writes(self):
        h,service,state,x,call,data=self.packet()
        measured=saas_preflight(state,call)
        self.assertLessEqual(measured['characters'],7000);self.assertEqual(measured,call['transport_preflight'])
        self.assertEqual(call['provider'],'SAAS');self.assertEqual(call['status'],'ADMISSION_PENDING')
        self.assertEqual(data['goal'],state['goal']);self.assertEqual(data['frozen_criteria'],state['criteria'])
        self.assertEqual(data['input_context']['operator_context'],state['context']['operator_context'])
        self.assertEqual(service.models.calls,[]);self.assertEqual(state['source_effect'],'NONE')
        self.assertNotIn('last_review',state)
        for path,text in x['original_sources'].items():self.assertEqual((h.root/path).read_bytes(),text.encode())
        self.assertEqual(state['budget']['max_steps'],24);self.assertEqual(state['budget']['max_model_calls'],64)

    def test_join_inverse_retains_every_config_expected_observed_status_and_repeated_id(self):
        _,_,state,x,_,data=self.packet()
        original=next(o['result']['behavior'] for o in state['observations'] if o['operation']['capability']=='source.check' and o['result'].get('behavior',{}).get('cases'))
        expanded=content.expand_samples(data['behavior'][0]['behavior'])
        expected=review.compact_source_packet(state,{'behavior':[{'behavior':original}]})
        expected=expected['behavior'][0]['behavior']
        expanded=review.expand_shared_receipt_packet({'behavior':[{'behavior':expanded}]})['behavior'][0]['behavior']
        self.assertEqual(expanded['cases'],expected['cases']);self.assertEqual(expanded['specification'],expected['specification'])
        self.assertEqual(len(expanded['cases']),8)
        failed=deepcopy(data['behavior'][0]['behavior']);failed=content.expand_samples(failed)
        failed['cases']=review._expand_case_table(failed['cases']) if isinstance(failed['cases'],dict) else failed['cases']
        failed['cases'][3].update(status='FAIL',observed='counterexample')
        joined=content.join_samples(failed);self.assertIsNotNone(joined)
        self.assertEqual(content.expand_samples(joined),failed)

    def test_case_tables_apply_to_one_distinct_receipt_and_round_trip(self):
        _,_,state,_,_,_=self.packet()
        raw=next(o['result']['behavior'] for o in state['observations'] if o['operation']['capability']=='source.check' and o['result'].get('behavior',{}).get('cases'))
        supplied={'behavior':[{'behavior':raw,'full_receipt_read':'/observations/test/result'}]}
        table=review.shared_receipt_packet(supplied)
        self.assertIsInstance(table['behavior'][0]['behavior']['cases'],dict)
        self.assertEqual(review.expand_shared_receipt_packet(table),supplied)

    def test_historical_partial_window_stays_partial_and_all_current_code_is_literal(self):
        _,_,state,x,_,data=self.packet()
        expected={c['path']:c['content'] for c in state['publication_candidate']['checks']['changes']}
        for change in data['candidate_changes']:
            if 'after' in change:self.assertEqual(change['after'],expected[change['path']])
            else:
                before=x['original_sources'][change['path']]
                for edit in reversed(change['edits']):
                    self.assertEqual(before[edit['start_offset']:edit['end_offset']],edit['old_text'])
                    before=before[:edit['start_offset']]+edit['new_text']+before[edit['end_offset']:]
                self.assertEqual(before,expected[change['path']])
        historical=data['source_context'][0]
        self.assertEqual(historical['snapshot'],'HISTORICAL');self.assertFalse(historical['file_complete'])
        self.assertEqual(historical['characters'],[1,67,68,False])
        self.assertTrue(historical['content'].startswith('UBLIC_TAG'))
        for window in data['source_context'][1:]:
            self.assertEqual(window['snapshot'],'CURRENT')
            if 'content_ref' in window:
                reference=window['content_ref'].split('/');index=int(reference[2])
                self.assertEqual(data['candidate_changes'][index]['after'],expected[window['path']])
            else:self.assertEqual(window['content'],expected[window['path']])

    def test_mismatched_sample_or_unbound_packet_is_not_factored(self):
        _,_,state,_,_,data=self.packet();behavior=content.expand_samples(data['behavior'][0]['behavior'])
        behavior['cases']=review._expand_case_table(behavior['cases']) if isinstance(behavior['cases'],dict) else behavior['cases']
        behavior['cases'][1]['path']='other.py';self.assertIsNone(content.join_samples(behavior))
        supplied={'candidate_digest':'not-current','candidate_changes':[{'path':'api.py','before_sha256':'a','after_sha256':'b'}],
            'input_context':{'operator_context':{'literal':'keep all literal input'}}}
        before=deepcopy(supplied);self.assertEqual(content.packet(state,supplied),before);self.assertEqual(supplied,before)

    def test_shared_receipt_and_sample_encodings_compose_without_merging_observations(self):
        _,_,state,_,_,data=self.packet()
        behavior=content.expand_samples(data['behavior'][0]['behavior'])
        supplied={'candidate_digest':state['publication_candidate']['artifact_digest'],'source_context':[],
            'behavior':[{'behavior':deepcopy(behavior),'status':'PASS','full_receipt_read':'/observations/'+str(i)+'/result'} for i in range(2)]}
        before=deepcopy(supplied);shared=review.shared_receipt_packet(supplied)
        self.assertIn('behavior_ref',shared['behavior'][1])
        compact=content.packet(state,shared)
        for entry in compact['behavior']:
            if 'behavior' in entry:entry['behavior']=content.expand_samples(entry['behavior'])
        self.assertEqual(review.expand_shared_receipt_packet(compact)['behavior'],supplied['behavior'])
        self.assertEqual(supplied,before)

    def test_unfit_explicit_review_defers_without_dispatching_more_workers(self):
        _,service,state,x=self.private(literal='Essential literal input. '*600)
        artifacts=deepcopy(state['artifacts']);calls=len(state['calls']);self.prepare_review(service,state,x)
        self.assertEqual(state['state'],'DEFERRED');self.assertEqual(state['defer']['reason'],'FINAL_REVIEW_INPUT_BUDGET')
        self.assertEqual(state['artifacts'],artifacts);self.assertEqual(len(state['calls']),calls)
        self.assertEqual(service.models.calls,[]);self.assertEqual(state['source_effect'],'NONE')
        self.assertTrue(any(o['result'].get('status')=='INPUT_BUDGET' for o in state['observations']))


if __name__=='__main__':unittest.main()
