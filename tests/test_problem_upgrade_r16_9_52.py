"""R52 counterexamples: epochs, source coordinates and honest observations."""
from copy import deepcopy
from hashlib import sha256
import unittest
from lion_studio import problem_ranges as ranges, problem_work_review as review
from lion_studio import problem_generation as gen, problem_workspace as workspace
from lion_studio import problem_recovery as recovery, problem_tools as tools
from lion_studio.communication_contracts import validate
from lion_studio.store import digest
import test_problem_work_review_r16_9_50 as fixtures


class RepairInputTests(unittest.TestCase):
    def candidate(self):
        old="const note='Panel A';\n"+"x"*2200+"\nel('h1',{id:'cm-title'},'Panel A');\n"
        new=old.replace("'Panel A'", "''")
        path='panel.js';work={'id':'header','artifact_id':'code','paths':[path]}
        artifact={'id':'code','kind':'SOURCE_CHANGES','value':{'changes':[{'path':path,'content':new}]}}
        state={'artifacts':{'code':artifact},'source_workflow':{'original_delta':[
            {'path':path,'candidate_sha256':sha256(new.encode()).hexdigest(),'edits':workspace.deltas(old,new)}]}}
        packet={'work':work,'goal':'Literal operator goal','frozen_criteria':[{'literal':'keep controls'}],
            'operator_context':{'literal':'full context'},'worker_delivery':{'receipt_read':'/observations/worker/result'},
            'selected_source':[{'path':path,'content':old,'start_offset':0,'end_offset':len(old)}],
            'proposal_edits':[{'old_text':old,'new_text':new}],
            'current_candidate_edits':deepcopy(state['source_workflow']['original_delta']),
            'current_candidate_sources':[{'path':path,'complete':False,'content_read':'/artifacts/code/value/changes/0/content'}],
            'current_candidate_windows':review.candidate_windows(state,work),
            'candidate_state':{'retained_artifact_digest':digest(artifact)}}
        return state,packet,old,new

    def test_current_review_cannot_mistake_retained_deleted_text_for_current_code(self):
        state,packet,old,new=self.candidate();before=deepcopy((state,packet))
        projected=review.current_packet(state,packet)
        for field in ('selected_source','proposal_edits','current_candidate_edits'):
            self.assertNotIn(field,projected)
        self.assertTrue(projected['current_candidate_windows'])
        for row in projected['current_candidate_windows']:
            self.assertEqual(row['content'],new[row['start_offset']:row['end_offset']])
            self.assertNotIn('Panel A',row['content'])
        for field in ('goal','frozen_criteria','operator_context'):
            self.assertEqual(projected[field],packet[field])
        self.assertEqual((state,packet),before)
        self.assertIn('UNREAD_PREIMAGES',projected['historical_input_index']['basis'])

    def test_bad_remaining_label_is_not_hidden_by_current_projection(self):
        state,packet,old,new=self.candidate()
        bad=new.replace("id:'cm-title'},''", "id:'cm-title'},'Panel A'")
        state['artifacts']['code']['value']['changes'][0]['content']=bad
        delta=state['source_workflow']['original_delta'][0]
        delta.update(candidate_sha256=sha256(bad.encode()).hexdigest(),edits=workspace.deltas(old,bad))
        projected=review.candidate_windows(state,packet['work'])
        self.assertTrue(any('Panel A' in row.get('content','') for row in projected))
        packet['candidate_state']['retained_artifact_digest']='stale'
        with self.assertRaisesRegex(ValueError,'CURRENT_BINDING_REQUIRED'):review.current_packet(state,packet)

    def test_current_review_does_not_approve_or_complete_work(self):
        helper=fixtures.WorkReviewTests('runTest');self.addCleanup(helper.doCleanups)
        state,work,attempt,_=helper.fixture()
        packet=review.packet(state,work,attempt,{'files':[]})
        review.current_packet(state,packet)
        self.assertEqual(review.pending(state),(work,attempt))
        self.assertNotIn('last_review',state);self.assertNotIn('publication_candidate',state)

    def test_search_read_cursor_roundtrips_a_late_minified_current_match(self):
        content='head\n'+'x'*16000+" el('h1',{},'label');"+'x'*200+'\nend\n'
        found=ranges.search(content,{'path':'panel.js','needle':"el('h1'"})
        cursor=found['matches'][0]['read']
        page=ranges.select(content,cursor)
        self.assertEqual(page['content'],found['matches'][0]['content'])
        self.assertEqual(content[page['start_offset']:page['end_offset']],page['content'])
        with self.assertRaisesRegex(ValueError,'relative to the selected LINE RANGE'):
            ranges.select(content,{'start_line':3,'end_line':3,'offset':found['matches'][0]['match_offset'],'limit':1250})

    def test_defer_port_is_owner_derived_and_missing_is_an_object(self):
        schema=next(row['input_schema'] for row in tools.catalog() if row['id']=='problem.defer')
        port=recovery.compact_interface('problem.defer',schema)
        self.assertEqual(port['missing*'],{'type':'object','additionalProperties':True})
        validate({'reason':'Unresolved current input','missing':{'path':'panel.js'}},schema)
        for value in ({'reason':'gap'},{'reason':'gap','missing':[]},{'missing':{}}):
            with self.assertRaises(ValueError):validate(value,schema)

    def test_post_action_semantic_landmark_survives_small_automatic_view(self):
        node=lambda tag,selector:{'tag':tag,'selector':selector,'visible':True,'label':'x'*80}
        observed={'schema':'lion.observed-ui-landmarks/v1','phase':'AFTER_ACTIONS','case':'header',
            'completed_actions':1,'total':81,'complete':False,
            'items':[node('div','#irrelevant-'+str(i)) for i in range(80)]+[node('h1','#actual-title')]}
        value=gen.surface_view(observed,'/observations/native/result/behavior/surface_observation')
        self.assertEqual(value['items'][0]['selector'],'#actual-title')
        self.assertEqual(value['phase'],'AFTER_ACTIONS');self.assertEqual(value['completed_actions'],1)
        self.assertFalse(value['complete'])


if __name__=='__main__':unittest.main()
