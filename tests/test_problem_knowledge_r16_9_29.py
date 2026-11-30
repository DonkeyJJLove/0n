"""Canonical acquisition and source inventory; no models or user filesystem."""
from copy import deepcopy
from hashlib import sha256
import unittest

from lion_studio import problem_context as pc, problem_kernel as k
from lion_studio.problem_knowledge import view
from lion_studio.problem_recovery import frame
from lion_studio.problem_tools import catalog, ProblemTools
from lion_studio.store import digest


def brief(capability,arguments):
    return {'focus':'root','core':{name:'Bounded audit case' for name in k.CORE_FIELDS},
        'hypothesis':'The next literal page contains required information.',
        'counter_hypothesis':'The same payload is merely wrapped again.',
        'falsifier':'Compare source identity and acquired range with the prior observation.',
        'operation':{'capability':capability,'arguments':arguments,'role':'Reader'}}


class KnowledgeTests(unittest.TestCase):
    def state(self,context=None):
        s=k.create('knowledge','Resolve the supplied goal',context or {},catalog())
        s['state']='REASONING'
        return s

    def observe_read(self,state,args):
        result=pc.read(state,args)
        op={'capability':'context.read','arguments':deepcopy(args)}
        return k.observe(state,op,result,observer='deterministic:context.read')

    def settle_read(self,state,args):
        op=k.reserve(state,brief('context.read',args));self.assertIsNotNone(op)
        return k.settle(state,op['id'],pc.read(state,args),observer='deterministic:context.read')

    def source(self,state,path='module.js',text='const value = 1;\n',start=0,end=None):
        pin=digest(['original',path,text]);state.setdefault('source_pins',{})[path]=pin
        result={'status':'OBSERVED','path':path,'sha256':pin,'start_line':1,'end_line':1,
            'total_lines':1,'start_offset':start,'end_offset':len(text) if end is None else end,
            'content':text,'selection':{'offset':0,'length':len(text),'range_complete':True},
            'file_complete':True,'next_read':None}
        op={'capability':'source.read','arguments':{'path':path}}
        return k.observe(state,op,result,observer='deterministic:source.read')

    def test_result_of_read_aliases_return_the_payload_without_deeper_wrappers(self):
        state=self.state({'payload':{'a':'body','b':3}})
        row=self.observe_read(state,{'pointer':'/input_context/payload'})
        expected=row['result']['value'];root=row['result']['root_ref'];evidence=k.evidence_digest(state)
        acquired=[]
        for _ in range(8):
            row=self.observe_read(state,{'pointer':'/observations/'+row['id']+'/result'})
            self.assertEqual(row['result']['value'],expected)
            self.assertEqual(row['result']['root_ref'],root)
            acquired.append(row['knowledge_acquisition']['new_units'])
        self.assertEqual(acquired,[0]*8)
        self.assertEqual(k.evidence_digest(state),evidence)

    def test_normal_owner_reservation_refuses_the_first_repeat_and_bounds_stagnation(self):
        state=self.state({'payload':'Required source text'})
        row=self.settle_read(state,{'pointer':'/input_context/payload'})
        for expected in range(1,state['budget']['max_stalls']+1):
            op=k.reserve(state,brief('context.read',{'pointer':'/observations/'+row['id']+'/result'}))
            self.assertIsNone(op);self.assertEqual(state['stalls'],expected)
        self.assertEqual(state['state'],'DEFERRED')
        self.assertEqual(state['defer']['reason'],'NO_ADMISSIBLE_PROGRESS')
        self.assertEqual(len(state['knowledge_ledger']['roots']),1)

    def test_context_alias_and_explicit_input_context_have_one_signature(self):
        state=self.state({'text':'same literal'})
        one={'capability':'context.read','arguments':{'pointer':'/text'}}
        two={'capability':'context.read','arguments':{'pointer':'/input_context/text'}}
        self.assertEqual(k.action_signature(state,one),k.action_signature(state,two))

    def test_new_text_pages_are_useful_and_overlap_is_not_new_information(self):
        state=self.state({'text':'0123456789'*100})
        first=self.settle_read(state,{'pointer':'/text','offset':0,'limit':100})
        second=self.settle_read(state,{'pointer':'/text','offset':50,'limit':100})
        third=self.settle_read(state,{'pointer':'/text','offset':20,'limit':50})
        self.assertEqual([r['knowledge_acquisition']['new_units'] for r in [first,second,third]],[100,50,0])
        self.assertEqual(state['stalls'],1)
        self.assertEqual(state['knowledge_ledger']['acquired_units'],150)
        self.assertEqual(k.evidence_digest(state),digest([]),'Acquiring a page is not independent proof')

    def test_new_list_page_has_original_cursor_and_no_double_offset(self):
        state=self.state({'values':list(range(1000))})
        first=self.observe_read(state,{'pointer':'/values','offset':400,'limit':30})
        result=pc.read(state,{'pointer':'/observations/'+first['id']+'/result/value','offset':10,'limit':5})
        self.assertEqual(result['value'],list(range(410,415)))
        self.assertEqual(result['root_ref'],'/input_context/values')
        self.assertEqual(result['selection']['offset'],410)
        self.assertEqual(result['cursor'],{'offset':410,'next_offset':415,'total':1000,'complete':False})

    def test_reading_slice_alias_cannot_silently_expand_its_original_selection(self):
        state=self.state({'text':'abcdefghijklmnopqrstuvwxyz'})
        row=self.observe_read(state,{'pointer':'/text','offset':5,'limit':5})
        result=pc.read(state,{'pointer':'/observations/'+row['id']+'/result','offset':3,'limit':100})
        self.assertEqual(result['value'],'ij')
        with self.assertRaisesRegex(ValueError,'ALIAS_SLICE_RANGE'):
            pc.read(state,{'pointer':'/observations/'+row['id']+'/result','offset':6})

    def test_child_of_selected_list_value_uses_original_index(self):
        state=self.state({'values':list(range(1000))})
        row=self.observe_read(state,{'pointer':'/values','offset':400,'limit':30})
        result=pc.read(state,{'pointer':'/observations/'+row['id']+'/result/value/0'})
        self.assertEqual(result['value'],400)
        self.assertEqual(result['root_ref'],'/input_context/values/400')

    def test_child_of_keys_view_stays_a_key_entry_not_original_dictionary_value(self):
        state=self.state({'mapping':{'0':'literal zero','other':'body'}})
        row=self.observe_read(state,{'pointer':'/mapping','keys':True})
        result=pc.read(state,{'pointer':'/observations/'+row['id']+'/result/value/0'})
        self.assertEqual(result['value'],{'key':'0','read':'/input_context/mapping/0','type':'str'})

    def test_indexed_string_carries_literal_text_and_root_cursor(self):
        state=self.state({'text':'żółw\\"'*4000})
        row=self.observe_read(state,{'pointer':'/text'})
        result=row['result'];self.assertEqual(result['status'],'INDEXED')
        text=result['value']['text']
        self.assertTrue(text);self.assertEqual(text,state['context']['text'][:len(text)])
        self.assertEqual(result['cursor']['next_offset'],len(text))
        self.assertEqual(result['root_ref'],'/input_context/text')
        projection=pc.observation(row,900)
        self.assertEqual(projection['read'],'/input_context/text')
        self.assertNotIn('/result/value',str(projection))

    def test_next_original_page_after_indexed_result_advances_acquisition(self):
        state=self.state({'text':'abcdef'*4000})
        first=self.observe_read(state,{'pointer':'/text'})
        end=first['result']['cursor']['next_offset']
        next_row=self.observe_read(state,{'pointer':first['result']['root_ref'],'offset':end,'limit':400})
        self.assertEqual(next_row['result']['value'],state['context']['text'][end:end+400])
        self.assertEqual(next_row['knowledge_acquisition']['new_units'],400)

    def test_smaller_model_view_cursor_never_skips_the_hidden_text_tail(self):
        state=self.state({'text':'abcdefghijklmnopqrstuvwxyz'*500})
        row=self.observe_read(state,{'pointer':'/text','offset':4000,'limit':4000})
        small=pc.observation(row,900)['result'];payload=small['value']
        self.assertEqual(small['cursor']['offset'],4000)
        self.assertEqual(small['cursor']['next_offset'],4000+len(payload['text']))
        self.assertLess(small['cursor']['next_offset'],8000)
        next_result=pc.read(state,{'pointer':small['root_ref'],'offset':small['cursor']['next_offset'],'limit':100})
        self.assertEqual(next_result['value'],state['context']['text'][small['cursor']['next_offset']:small['cursor']['next_offset']+100])

    def test_dictionary_keys_page_reports_only_new_keys(self):
        state=self.state({'mapping':{str(i):{'v':i} for i in range(80)}})
        one=self.observe_read(state,{'pointer':'/mapping','keys':True,'offset':0,'limit':20})
        two=self.observe_read(state,{'pointer':'/mapping','keys':True,'offset':10,'limit':20})
        self.assertEqual(one['knowledge_acquisition']['new_units'],20)
        self.assertEqual(two['knowledge_acquisition']['new_units'],10)
        self.assertEqual(two['result']['cursor']['next_offset'],30)
        self.assertEqual(two['result']['root_ref'],'/input_context/mapping')

    def test_keys_read_result_alias_preserves_registered_keys_semantics(self):
        state=self.state({'mapping':{str(i):i for i in range(5)}})
        row=self.observe_read(state,{'pointer':'/mapping','keys':True})
        result=pc.read(state,{'pointer':'/observations/'+row['id']+'/result'})
        self.assertEqual(result['value'],row['result']['value'])
        self.assertEqual(result['read_mode'],'KEYS')

    def test_chained_keys_aliases_retain_mode_page_and_key_entry_children(self):
        state=self.state({'mapping':{str(i):i for i in range(12)}})
        row=self.observe_read(state,{'pointer':'/mapping','keys':True,'offset':4,'limit':3})
        expected=deepcopy(row['result']['value']);identity=row['knowledge_acquisition']['root_identity']
        for _ in range(8):
            row=self.observe_read(state,{'pointer':'/observations/'+row['id']+'/result'})
            self.assertEqual(row['result']['value'],expected)
            self.assertEqual(row['result']['read_mode'],'KEYS')
            self.assertEqual(row['result']['cursor'],{'offset':4,'next_offset':7,'total':12,'complete':False})
            self.assertEqual(row['knowledge_acquisition']['root_identity'],identity)
            self.assertEqual(row['knowledge_acquisition']['new_units'],0)
        child=pc.read(state,{'pointer':'/observations/'+row['id']+'/result/value/0'})
        self.assertEqual(child['value'],expected[0])

    def test_chained_keys_alias_page_offsets_are_relative_and_cannot_widen(self):
        state=self.state({'mapping':{str(i):i for i in range(12)}})
        first=self.observe_read(state,{'pointer':'/mapping','keys':True,'offset':4,'limit':3})
        second=self.observe_read(state,{'pointer':'/observations/'+first['id']+'/result'})
        sliced=pc.read(state,{'pointer':'/observations/'+second['id']+'/result','offset':1,'limit':100})
        self.assertEqual(sliced['value'],first['result']['value'][1:])
        self.assertEqual(sliced['cursor'],{'offset':5,'next_offset':7,'total':12,'complete':False})
        with self.assertRaisesRegex(ValueError,'ALIAS_SLICE_RANGE'):
            pc.read(state,{'pointer':'/observations/'+second['id']+'/result','offset':4})

    def test_changed_artifact_bytes_form_a_new_acquisition_basis(self):
        state=self.state();state['artifacts']['a']={'id':'a','value':{'answer':1}}
        one=self.observe_read(state,{'pointer':'/artifacts/a/value'})
        state['artifacts']['a']['value']['answer']=2
        two=self.observe_read(state,{'pointer':'/artifacts/a/value'})
        self.assertNotEqual(one['result']['root_digest'],two['result']['root_digest'])
        self.assertEqual(two['knowledge_acquisition']['new_units'],1)

    def test_capability_rediscovery_has_one_acquired_schema(self):
        state=self.state();tools=ProblemTools()
        op={'capability':'capability.discover','arguments':{'id':'source.worker'}}
        one=k.observe(state,op,tools.run(state,op),observer='deterministic:one')
        two=k.observe(state,op,tools.run(state,op),observer='deterministic:two')
        self.assertEqual(one['knowledge_acquisition']['new_units'],1)
        self.assertEqual(two['knowledge_acquisition']['new_units'],0)

    def test_source_reread_ignores_receipt_time_and_argument_spelling_for_evidence(self):
        state=self.state();row=self.source(state);before=k.evidence_digest(state)
        op={'capability':'source.read','arguments':{'path':'module.js','start_line':1,'end_line':1}}
        one=k.observe(state,op,deepcopy(row['result']),observer='deterministic:another-observer')
        self.assertEqual(k.evidence_digest(state),before)
        self.assertEqual(one['knowledge_acquisition']['new_units'],0)
        self.assertNotEqual(one['id'],row['id'],'History and provenance are retained')

    def test_duplicate_source_result_references_have_one_canonical_target(self):
        state=self.state();row=self.source(state);later=self.source(state)
        args=pc.canonical_arguments(state,{'pointer':'/observations/'+later['id']+'/result/content'})
        self.assertEqual(args['pointer'],'/observations/'+row['id']+'/result/content')

    def test_observation_status_remains_addressable_as_metadata(self):
        state=self.state({'text':'payload'})
        row=self.observe_read(state,{'pointer':'/text'})
        result=pc.read(state,{'pointer':'/observations/'+row['id']+'/result/status'})
        self.assertEqual(result['value'],'OBSERVED')

    def test_repeated_ledger_self_reads_do_not_manufacture_new_knowledge(self):
        state=self.state({'text':'payload'});self.observe_read(state,{'pointer':'/text'})
        first=self.observe_read(state,{'pointer':'/problem/knowledge'})
        after=[]
        for _ in range(6):after.append(self.observe_read(state,{'pointer':'/problem/knowledge'})['knowledge_acquisition']['new_units'])
        self.assertEqual(after,[0]*6)
        self.assertEqual(first['knowledge_acquisition']['new_units'],1)

    def test_reading_new_receipt_records_cannot_renew_stagnation_indefinitely(self):
        state=self.state({'text':'payload'});row=self.observe_read(state,{'pointer':'/text'})
        values=[]
        for _ in range(6):
            row=self.observe_read(state,{'pointer':'/observations/'+row['id']})
            values.append(row['knowledge_acquisition']['new_units'])
        self.assertEqual(values,[1,0,0,0,0,0])

    def test_history_root_does_not_gain_progress_from_its_own_growing_records(self):
        state=self.state({'text':'payload'});self.observe_read(state,{'pointer':'/text'})
        values=[self.observe_read(state,{'pointer':'/observations'})['knowledge_acquisition']['new_units'] for _ in range(6)]
        self.assertEqual(values,[1,0,0,0,0,0])

    def test_empty_pages_of_self_changing_problem_cannot_reset_stagnation(self):
        state=self.state({'text':'payload'})
        for i in range(state['budget']['max_stalls']):
            row=self.settle_read(state,{'pointer':'/problem','keys':True,'offset':100+i,'limit':1})
            self.assertEqual(row['result']['value'],[])
            self.assertEqual((row.get('knowledge_acquisition') or {}).get('new_units',0),0)
            self.assertEqual(state['stalls'],i+1)
        self.assertEqual(state['state'],'DEFERRED')

    def test_semantic_projection_changes_do_not_invent_read_progress(self):
        state=self.state();values=[]
        for i in range(6):
            state['semantic_cloud']={'reference_index':{'view':i}}
            values.append(self.observe_read(state,{'pointer':'/semantic'})['knowledge_acquisition']['new_units'])
        self.assertEqual(values,[1,0,0,0,0,0])

    def test_source_refresh_invalidates_old_current_evidence_but_preserves_history_read(self):
        state=self.state();old=self.source(state,text='OLD();\n');old_evidence=k.evidence_digest(state)
        fresh=self.source(state,text='CURRENT();\n')
        self.assertNotEqual(k.evidence_digest(state),old_evidence)
        only_current=deepcopy(state);only_current['observations']=[fresh]
        self.assertEqual(k.evidence_digest(state),k.evidence_digest(only_current))
        historical=self.observe_read(state,{'pointer':'/observations/'+old['id']+'/result/content'})
        self.assertEqual(historical['result']['value'],'OLD();\n')
        self.assertFalse(historical['result']['basis_current'])
        self.assertNotIn('knowledge_acquisition',historical)
        self.assertEqual(frame(state)['pinned_ranges'][-1]['content_read'],'/observations/'+fresh['id']+'/result/content')

    def test_stale_legacy_draft_hash_is_not_a_usable_window(self):
        state=self.state();old=self.source(state,text='ORIGINAL();\n')
        result=deepcopy(old['result']);result.update(artifact_id='draft',draft_sha256=sha256(b'OLD();\n').hexdigest(),content='OLD();\n')
        state['artifacts']['draft']={'id':'draft','kind':'SOURCE_CHANGES','value':{'changes':[{'path':'module.js','content':'CURRENT();\n'}]}}
        stale=k.observe(state,{'capability':'source.read','arguments':{'path':'module.js','artifact_id':'draft'}},result,observer='deterministic:source.read')
        state['observations']=[stale]
        recovery=frame(state)
        self.assertEqual(recovery['pinned_ranges'],[])
        self.assertEqual(recovery['source_count'],1)
        self.assertEqual(recovery['source_inventory'][0]['basis'],'PINNED_SOURCE;NO_CURRENT_USABLE_WINDOW')
        view=pc.read(state,{'pointer':'/observations/'+stale['id']+'/result/content'})
        self.assertEqual(view['value'],'OLD();\n');self.assertFalse(view['basis_current'])

    def test_search_receipt_identity_ignores_equivalent_offset_and_refresh_spelling(self):
        state=self.state();row=self.source(state);base={'status':'OBSERVED','path':'module.js','sha256':row['result']['sha256'],'matches':[],'next_offset':None}
        one=k.observe(state,{'capability':'source.search','arguments':{'path':'module.js','needle':'absent'}},base,observer='deterministic:source.search')
        before=k.evidence_digest(state)
        two=k.observe(state,{'capability':'source.search','arguments':{'path':'module.js','needle':'absent','offset':0,'refresh':False}},base,observer='deterministic:source.search')
        self.assertEqual(k.evidence_digest(state),before)
        self.assertEqual(two['knowledge_acquisition']['new_units'],0)

    def test_failed_or_model_inferred_data_never_populates_acquisition(self):
        state=self.state()
        row=k.observe(state,{'capability':'context.read','arguments':{'pointer':'/missing'}},
            {'status':'FAILED','reason':'missing'},observer='deterministic:context.read')
        inferred=k.observe(state,{'capability':'context.read','arguments':{'pointer':'/fake'}},
            {'status':'OBSERVED','value':'claimed'},observer='model:LOCAL',epistemic_class='INFER')
        self.assertNotIn('knowledge_acquisition',row);self.assertNotIn('knowledge_acquisition',inferred)
        self.assertNotIn('knowledge_ledger',state)

    def test_source_reread_moves_file_and_usable_range_to_latest_position(self):
        state=self.state();one=self.source(state,'one.js');self.source(state,'two.css');self.source(state,'three.js')
        self.source(state,'one.js')
        result=frame(state)
        self.assertEqual([x['path'] for x in result['source_files']],['two.css','three.js','one.js'])
        self.assertEqual(result['pinned_ranges'][-1]['selection']['path'],'one.js')
        self.assertIn('one.js',[r['selection']['path'] for r in result['pinned_ranges'][-2:]])

    def test_source_inventory_survives_bounded_window_omissions(self):
        state=self.state()
        for i in range(10):self.source(state,f'module-{i}.js')
        result=frame(state)
        self.assertEqual(len(result['pinned_ranges']),4)
        self.assertEqual(len(result['source_files']),8)
        self.assertEqual(len(result['source_inventory']),10)
        self.assertEqual(result['source_count'],10)
        self.assertEqual(pc.read(state,{'pointer':result['inventory_read']})['value'],result['source_inventory'])
        self.assertIn('OMISSION_DOES_NOT_REMOVE',result['range_policy'])

    def test_goal_agenda_and_ledger_are_readable_through_the_same_owner(self):
        state=self.state();state['goal_agenda']={'obligations':[{'id':'one','description':'Keep original constraints'}]}
        self.assertEqual(pc.read(state,{'pointer':'/problem/goal_agenda'})['value'],state['goal_agenda'])
        self.observe_read(state,{'pointer':'/problem/goal_agenda'})
        self.assertEqual(view(state)['root_count'],1)
        self.assertEqual(view(state)['qualification'],'ACQUIRED_LITERAL_UNITS;NOT_ACCEPTANCE_EVIDENCE')

    def semantic(self,state):
        from lion_studio.problem_semantics import build
        state.setdefault('created_at','2026-10-23T00:00:00+00:00')
        state.setdefault('source_root_binding',digest('synthetic-source-root'))
        return build(state)

    def test_semantic_views_remain_history_without_new_factual_anchors(self):
        state=self.state({'text':'retained source description'});before=self.semantic(state)
        row=self.observe_read(state,{'pointer':'/text'})
        for _ in range(6):row=self.observe_read(state,{'pointer':'/observations/'+row['id']+'/result'})
        for name in ('capability.discover','verification.discover','decision_contract'):
            k.observe(state,{'capability':name,'arguments':{}},{'status':'OBSERVED','value':'exact retained schema'},
                observer='deterministic:'+name)
        after=self.semantic(state)
        self.assertEqual(after['rag_context'],before['rag_context'])
        self.assertEqual(after['scaffold'],before['scaffold'])
        self.assertEqual(after['scaffold']['evidence_bindings'],[])
        self.assertEqual(after['retained_views']['count'],10)
        self.assertEqual(after['retained_views']['capabilities'],
            ['capability.discover','context.read','decision_contract','verification.discover'])
        self.assertEqual(after['retained_views']['history_read'],'/observations')
        self.assertIn('NOT_INDEPENDENT_FACTUAL_ANCHORS',after['retained_views']['qualification'])

    def test_semantic_source_receipt_reread_has_one_stable_factual_anchor(self):
        state=self.state();row=self.source(state);before=self.semantic(state)
        k.observe(state,{'capability':'source.read','arguments':{'path':'module.js','start_line':1}},
            deepcopy(row['result']),observer='deterministic:another-reader')
        after=self.semantic(state)
        self.assertEqual(after['rag_context'],before['rag_context'])
        self.assertEqual(after['scaffold']['evidence_bindings'],before['scaffold']['evidence_bindings'])
        self.assertEqual(len(after['scaffold']['evidence_bindings']),1)

    def test_semantic_refresh_omits_old_source_anchor_and_keeps_current_bytes(self):
        state=self.state();old=self.source(state,text='OLD();\n');fresh=self.source(state,text='CURRENT();\n')
        only_current=deepcopy(state);only_current['observations']=[fresh]
        with_history=self.semantic(state);current=self.semantic(only_current)
        self.assertEqual(with_history['rag_context'],current['rag_context'])
        self.assertEqual(with_history['scaffold']['evidence_bindings'],current['scaffold']['evidence_bindings'])
        self.assertEqual(with_history['source_currentness']['excluded_stale_count'],1)
        self.assertEqual(len(with_history['scaffold']['evidence_bindings']),1)
        self.assertEqual(pc.read(state,{'pointer':'/observations/'+old['id']+'/result/content'})['value'],'OLD();\n')

    def test_semantic_legacy_stale_draft_and_failed_receipt_are_not_factual(self):
        state=self.state();old=self.source(state,text='ORIGINAL();\n')
        result=deepcopy(old['result']);result.update(artifact_id='draft',draft_sha256=sha256(b'OLD();\n').hexdigest(),content='OLD();\n')
        state['artifacts']['draft']={'id':'draft','kind':'SOURCE_CHANGES','value':{'changes':[{'path':'module.js','content':'CURRENT();\n'}]}}
        stale=k.observe(state,{'capability':'source.read','arguments':{'path':'module.js','artifact_id':'draft'}},result,
            observer='deterministic:source.read')
        failed=k.observe(state,{'capability':'source.read','arguments':{'path':'missing.js'}},
            {'status':'FAILED','reason':'absent'},observer='deterministic:source.read')
        state['observations']=[stale,failed];projected=self.semantic(state)
        self.assertEqual(projected['scaffold']['evidence_bindings'],[])
        self.assertEqual(len(projected['rag_context']['sources']),1)
        self.assertEqual(projected['source_currentness']['excluded_stale_count'],1)

    def invalid_graph_cases(self):
        node=lambda key,parent='root',kind='TASK',goal='Synthetic graph hypothesis':{'id':key,'parent':parent,'kind':kind,'goal':goal}
        variants=[('duplicate',[node('new'),node('new')],'PROBLEM_DUPLICATE_SUBPROBLEM'),
            ('reused',[node('new'),node('verify_mean',kind='OTHER',goal='Changed model annotation')],'PROBLEM_SUBPROBLEM_ID_REUSED'),
            ('cycle',[node('new'),node('a','b'),node('b','a')],'PROBLEM_DEPENDENCY_CYCLE_OR_MISSING_PARENT'),
            ('missing_parent',[node('new'),node('orphan','absent')],'PROBLEM_DEPENDENCY_CYCLE_OR_MISSING_PARENT'),
            ('budget',[node('new')],'PROBLEM_NODE_BUDGET')]
        for name,rows,reason in variants:
            state=self.state();state['acceptance_policy']='GOAL_OBLIGATIONS_V1'
            state['nodes']['verify_mean']={**node('verify_mean'),'state':'OPEN'}
            if name=='budget':
                for index in range(126):state['nodes'][f'old{index}']={**node(f'old{index}'),'state':'OPEN'}
            yield name,state,rows,reason

    def test_optional_invalid_graph_preserves_full_metadata_and_exact_valid_operation(self):
        for name,state,rows,reason in self.invalid_graph_cases():
            with self.subTest(graph=name):
                proposal=brief('data.aggregate',{'values':[2,4,12],'operation':'mean'})
                proposal['subproblems']=rows;proposal['semantic_projection']={'model_annotation':'retained verbatim'}
                nodes=deepcopy(state['nodes']);evidence=k.evidence_digest(state);state['stalls']=1
                operation=k.reserve(state,proposal)
                self.assertIsNotNone(operation)
                self.assertEqual({key:operation[key] for key in ('capability','arguments','role')},proposal['operation'])
                self.assertEqual(state['nodes'],nodes,'No part of an invalid optional graph batch is adopted')
                stored=state['briefs'][-1];projection=stored['value']['semantic_projection']
                self.assertEqual(stored['epistemic_class'],'INFER')
                self.assertEqual(projection['original_proposal'],proposal)
                self.assertEqual(projection['supplied_annotation'],proposal['semantic_projection'])
                self.assertEqual(projection['metadata_diagnostics'][0]['reason'],reason)
                self.assertEqual(projection['metadata_diagnostics'][0]['status'],'UNADOPTED_OPTIONAL_METADATA')
                self.assertEqual(state['observations'],[])
                self.assertEqual(k.evidence_digest(state),evidence)
                self.assertEqual(state['stalls'],1)
                self.assertNotIn('knowledge_ledger',state)

    def test_optional_invalid_graph_never_bypasses_invalid_operation_contract(self):
        for arguments in ({'values':[1],'operation':'invented'}, {'values':[1],'operation':'mean','authority':'write'}):
            state=self.state();state['acceptance_policy']='GOAL_OBLIGATIONS_V1'
            proposal=brief('data.aggregate',arguments)
            proposal['subproblems']=[{'id':'orphan','parent':'absent','kind':'TASK','goal':'Model annotation'}]
            nodes=deepcopy(state['nodes'])
            self.assertIsNone(k.reserve(state,proposal))
            self.assertIsNone(state['pending']);self.assertEqual(state['nodes'],nodes)
            self.assertIn('operation.arguments',state['briefs'][-1]['diagnostic']['reason'])

    def test_optional_invalid_graph_still_requires_an_existing_focus(self):
        state=self.state();state['acceptance_policy']='GOAL_OBLIGATIONS_V1'
        proposal=brief('data.aggregate',{'values':[1],'operation':'mean'});proposal['focus']='proposed'
        proposal['subproblems']=[{'id':'proposed','parent':'root','kind':'TASK','goal':'Not an admitted focus'}]
        self.assertIsNone(k.reserve(state,proposal));self.assertIsNone(state['pending'])
        self.assertEqual(state['briefs'][-1]['diagnostic']['reason'],'PROBLEM_UNKNOWN_FOCUS')
        self.assertNotIn('proposed',state['nodes'])

    def test_legacy_invalid_optional_graph_keeps_whole_proposal_rejection(self):
        for name,state,rows,reason in self.invalid_graph_cases():
            with self.subTest(graph=name):
                state.pop('acceptance_policy');proposal=brief('data.aggregate',{'values':[1,3],'operation':'mean'})
                proposal['subproblems']=rows;nodes=deepcopy(state['nodes'])
                self.assertIsNone(k.reserve(state,proposal));self.assertIsNone(state['pending'])
                self.assertEqual(state['nodes'],nodes)
                self.assertEqual(state['briefs'][-1]['diagnostic']['reason'],reason)

    def test_goal_collapsed_hypotheses_preserve_valid_read_without_proving_or_progress(self):
        state=self.state();state['acceptance_policy']='GOAL_OBLIGATIONS_V1';state['stalls']=1
        state['criteria']=[{'id':'behavior','description':'A real behavior check remains necessary',
            'check':{'path':'/result/value/verified','predicate':{'op':'equals','value':True}}}]
        proposal=brief('source.read',{'path':'module.js','start_line':1,'end_line':2})
        proposal['hypothesis']='The current source may explain the implementation.'
        proposal['counter_hypothesis']='  '+proposal['hypothesis']+' '
        proposal['semantic_projection']={'literal_model_annotation':['unchanged']}
        original=deepcopy(proposal);evidence=k.evidence_digest(state)
        operation=k.reserve(state,proposal)
        self.assertIsNotNone(operation)
        self.assertEqual({key:operation[key] for key in ('capability','arguments','role')},proposal['operation'])
        stored=state['briefs'][-1];value=stored['value'];projection=value['semantic_projection']
        self.assertEqual(value['hypothesis'],proposal['hypothesis'])
        self.assertEqual(value['counter_hypothesis'],proposal['counter_hypothesis'])
        self.assertEqual(projection['supplied_annotation'],proposal['semantic_projection'])
        self.assertEqual(projection['metadata_diagnostics'][0]['reason'],'PROBLEM_COUNTER_HYPOTHESIS_COLLAPSED')
        self.assertEqual(projection['metadata_diagnostics'][0]['epistemic_class'],'INFER')
        self.assertEqual(stored['epistemic_class'],'INFER');self.assertEqual(projection['authority_effect'],'NONE')
        self.assertEqual(proposal,original,'Decoding must not mutate the model proposal')
        self.assertEqual(state['observations'],[]);self.assertEqual(k.evidence_digest(state),evidence)
        self.assertEqual(state['stalls'],1);self.assertEqual(state['progress_signatures'],[])
        self.assertEqual(k.criteria_status(state)[0]['status'],'UNKNOWN');self.assertFalse(state['goal_verified'])
        self.assertNotIn('knowledge_ledger',state)

    def test_collapsed_hypotheses_remain_rejected_by_public_decode_and_legacy_owner(self):
        proposal=brief('source.read',{'path':'module.js'})
        proposal['counter_hypothesis']=proposal['hypothesis']
        with self.assertRaisesRegex(ValueError,'PROBLEM_COUNTER_HYPOTHESIS_COLLAPSED'):
            k.decode(proposal)
        state=self.state()
        self.assertIsNone(k.reserve(state,proposal));self.assertIsNone(state['pending'])
        self.assertEqual(state['briefs'][-1]['diagnostic']['reason'],'PROBLEM_COUNTER_HYPOTHESIS_COLLAPSED')
        self.assertFalse(state['goal_verified'])

    def test_goal_unresolved_hypotheses_never_bypass_operation_or_focus_validation(self):
        for arguments,focus,reason in [({'path':'module.js','write':True},'root','operation.arguments'),
                ({'path':'module.js'},'invented','PROBLEM_UNKNOWN_FOCUS')]:
            with self.subTest(arguments=arguments,focus=focus):
                state=self.state();state['acceptance_policy']='GOAL_OBLIGATIONS_V1'
                proposal=brief('source.read',arguments);proposal['focus']=focus
                proposal['counter_hypothesis']=proposal['hypothesis']
                self.assertIsNone(k.reserve(state,proposal));self.assertIsNone(state['pending'])
                self.assertIn(reason,state['briefs'][-1]['diagnostic']['reason'])
                self.assertFalse(state['goal_verified']);self.assertEqual(state['artifacts'],{})

    def test_declared_check_reserves_exact_arguments_without_executing_or_proving(self):
        state=self.state();state['stalls']=1
        check={'path':'/result/value/mean','predicate':{'op':'equals','value':6},'criterion_id':'mean'}
        state['criteria']=[{'id':'mean','description':'Declared mean is six','check':{key:deepcopy(check[key]) for key in ('path','predicate')}}]
        state['artifacts']['result']={'id':'result','kind':'DATA','value':{'mean':6}}
        proposed={'capability':'evidence.check','arguments':{'checks':[check]},'role':'Declared arithmetic predicate'}
        arguments=deepcopy(proposed['arguments']);evidence=k.evidence_digest(state);limits=deepcopy(state['budget'])
        bound=k.reserve_declared_check(state,proposed)
        self.assertEqual(bound['arguments'],arguments);self.assertEqual(bound['capability'],'evidence.check')
        self.assertEqual(bound['origin'],'BOUND_DECLARED_EVIDENCE_PROTOCOL')
        self.assertEqual(bound['id'],state['id']+':step:1');self.assertEqual(state['step'],1)
        self.assertEqual(bound['catalog_digest'],state['catalog_digest'])
        self.assertEqual(bound['input_evidence_digest'],evidence)
        self.assertEqual(bound['signature'],k.action_signature(state,bound))
        self.assertEqual(state['pending'],bound);self.assertEqual(state['state'],'OPERATING')
        self.assertEqual(state['observations'],[]);self.assertEqual(k.evidence_digest(state),evidence)
        self.assertEqual(k.criteria_status(state)[0]['status'],'UNKNOWN')
        self.assertEqual(state['budget'],limits);self.assertEqual(state['stalls'],1)
        self.assertNotIn('knowledge_ledger',state)
        self.assertEqual(state['briefs'][-1]['epistemic_class'],'INFER')
        self.assertEqual(state['briefs'][-1]['operation'],bound)
        proposed['arguments']['checks'][0]['predicate']['value']=99
        self.assertEqual(bound['arguments'],arguments,'The reserved arguments are durable copies')
        restored=k.strict_json(state)
        self.assertEqual(restored['pending'],bound)
        result=ProblemTools().run(restored,restored['pending'])
        k.settle(restored,bound['id'],result,observer='deterministic:evidence.check')
        self.assertEqual(k.criteria_status(restored)[0]['status'],'PASS')
        self.assertIsNone(restored['pending'])

    def test_declared_check_rejects_wrong_capability_fields_schema_and_focus_atomically(self):
        cases=[({'capability':'data.aggregate','arguments':{'values':[1],'operation':'mean'}},'DECLARED_CHECK_CAPABILITY'),
            ({'capability':'evidence.check','arguments':{'checks':[]},'authority':'write'},'DECLARED_CHECK_OPERATION_FIELDS'),
            ({'capability':'evidence.check','arguments':{'checks':'invented'}},'declared_check.arguments'),
            ({'capability':'evidence.check','arguments':{'checks':[],'extra':True}},'declared_check.arguments'),
            ({'capability':'evidence.check','arguments':{'checks':[]},'focus':'absent'},'UNKNOWN_FOCUS')]
        for proposed,reason in cases:
            with self.subTest(reason=reason):
                state=self.state();before=deepcopy(state)
                with self.assertRaisesRegex((ValueError,TypeError),reason):k.reserve_declared_check(state,proposed)
                self.assertEqual(state,before)
        state=self.state();state['catalog']=[c for c in state['catalog'] if c['id']!='evidence.check'];before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'CAPABILITY_UNBOUND'):
            k.reserve_declared_check(state,{'capability':'evidence.check','arguments':{'checks':[]}})
        self.assertEqual(state,before)

    def test_declared_check_obeys_pending_and_terminal_owner_state(self):
        proposed={'capability':'evidence.check','arguments':{'checks':[]}}
        for terminal in sorted(k.TERMINAL):
            state=self.state();state['state']=terminal;before=deepcopy(state)
            with self.assertRaisesRegex(ValueError,'DECLARED_CHECK_TRANSITION_STATE'):k.reserve_declared_check(state,proposed)
            self.assertEqual(state,before)
        state=self.state();state['pending']={'id':'actual-owner-operation'};before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'DECLARED_CHECK_TRANSITION_STATE'):k.reserve_declared_check(state,proposed)
        self.assertEqual(state,before)

    def test_declared_check_exhausted_existing_step_budget_defers_without_operation_or_evidence(self):
        state=self.state();state['step']=state['budget']['max_steps'];limits=deepcopy(state['budget'])
        evidence=k.evidence_digest(state)
        self.assertIsNone(k.reserve_declared_check(state,{'capability':'evidence.check','arguments':{'checks':[]}}))
        self.assertEqual(state['state'],'DEFERRED');self.assertEqual(state['defer']['reason'],'STEP_BUDGET_EXHAUSTED')
        self.assertEqual(state['step'],limits['max_steps']);self.assertEqual(state['budget'],limits)
        self.assertIsNone(state['pending']);self.assertEqual(state['briefs'],[])
        self.assertEqual(state['observations'],[]);self.assertEqual(k.evidence_digest(state),evidence)


if __name__=='__main__':unittest.main()
