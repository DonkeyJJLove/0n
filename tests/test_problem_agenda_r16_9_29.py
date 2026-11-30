"""Derived work plans never replace operator predicates or owner evidence.

These are reducer/adapter tests. Deliberately seeded behavior observations
exercise receipt binding; native checker execution is qualified separately.
"""
from copy import deepcopy
import json
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import problem_agenda as agenda, problem_kernel as k
from lion_studio.problem_tools import ProblemTools, catalog
from lion_studio.problem_verifiers import providers
from lion_studio.store import digest
from lion_studio.communication_contracts import validate
from lion_studio.source_workspace import SourceWorkspace


class AgendaTests(unittest.TestCase):
    def state(self,criteria=None):
        self._test_artifact_id='report'
        state=k.create('agenda-test','Implement the complete, user described result',{},catalog(),criteria=criteria)
        state['acceptance_policy']=agenda.POLICY
        state['source_pins']={}
        return state

    def requirement(self, identifier='build', kind='IMPLEMENTATION', **fields):
        artifact={}
        if kind=='IMPLEMENTATION':artifact={'artifact_id':'report'}
        if kind=='EVIDENCE':
            path=fields.get('check',{}).get('path','/'+getattr(self,'_test_artifact_id','report'))
            artifact={'artifact_id':path.split('/')[1]}
        return {'id':identifier,'description':'A concrete requirement independent of task keywords','kind':kind,**artifact,**fields}

    def plan(self,state,*rows):
        return agenda.plan(state,{'obligations':list(rows)})

    def artifact(self,state,key='report',value=None):
        self._test_artifact_id=key
        state['artifacts'][key]={'id':key,'kind':'REPORT','value':value or {'n':3}}
        return state['artifacts'][key]

    def observed_check(self,state,path='/report/value/n',rule=None,epistemic='OBS'):
        operation={'capability':'evidence.check','arguments':{'checks':[{'path':path,'predicate':rule or {'op':'equals','value':3}}]}}
        result=ProblemTools().run(state,operation)
        return k.observe(state,operation,result,observer='deterministic:evidence.check',epistemic_class=epistemic)

    def behavior(self,state,status='PASS',epistemic='OBS'):
        artifact=state['artifacts']['code']
        op={'capability':'source.check','arguments':{'artifact_id':'code','behavior_provider':next(iter(providers())),
            'configuration':{},'obligation_ids':['proof']},
            'goal_evidence_binding':agenda.behavior_binding(state,['proof'],'code')}
        value={'status':status,'artifact_id':'code','artifact_digest':digest(artifact),
            'behavior':{'status':status,'cases':[{'case':'actual bounded scenario','status':status}]}}
        return k.observe(state,op,value,observer='deterministic:source.check',epistemic_class=epistemic)

    def source(self,state):
        self._test_artifact_id='code'
        state['artifacts']['code']={'id':'code','kind':'SOURCE_CHANGES','value':{'changes':[{'path':'view.js','content':'value = 2'}]}}
        state['source_workflow']={'artifact_id':'code'}

    def test_enabled_policy_requires_plan_legacy_remains_distinct(self):
        state=self.state();self.assertTrue(agenda.view(state)['planning_required']);self.assertFalse(agenda.closure(state)['ready'])
        state.pop('acceptance_policy');self.assertFalse(agenda.view(state)['planning_required'])
        self.assertEqual(agenda.closure(state)['status'],'LEGACY_PROPOSAL')

    def test_plan_retains_original_goal_criteria_and_qualified_identity(self):
        criteria=[{'id':'operator-n','description':'The supplied exact number','check':{'path':'/report/value/n','predicate':{'op':'equals','value':3}}}]
        state=self.state(criteria);before=deepcopy(state)
        value=self.plan(state,self.requirement(),self.requirement('proof','EVIDENCE',criterion_ids=['operator-n']))
        self.assertEqual(state['goal'],before['goal']);self.assertEqual(state['criteria'],before['criteria'])
        self.assertEqual(value['status'],'PLAN_RETAINED');self.assertEqual(value['revision'],1)
        self.assertFalse(agenda.view(state)['declared_outcome_verified'])

    def test_model_cannot_mark_its_obligation_passed(self):
        state=self.state()
        with self.assertRaisesRegex(ValueError,'PORT_EXTRA'):
            self.plan(state,self.requirement(status='PASS'))
        self.assertNotIn('goal_agenda',state)

    def test_duplicate_ids_missing_dependencies_and_cycles_are_atomic(self):
        for rows in [
            [self.requirement(),self.requirement()],
            [self.requirement(depends_on=['unknown'])],
            [self.requirement(depends_on=['proof']),self.requirement('proof','EVIDENCE',depends_on=['build'])],
        ]:
            state=self.state();before=deepcopy(state)
            with self.assertRaises(ValueError):self.plan(state,*rows)
            self.assertEqual(state,before)

    def test_plan_can_append_or_enrich_but_not_replace_previous_meaning(self):
        state=self.state();state['context']['source_index']=[{'path':'view.js'}]
        self.plan(state,self.requirement())
        self.plan(state,self.requirement(paths=['view.js']),self.requirement('proof','EVIDENCE'))
        self.assertEqual(agenda.view(state)['revision'],2)
        self.assertEqual(len(agenda.view(state)['obligations']),2)
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'BOUND_MEANING_CHANGED'):
            self.plan(state,{**self.requirement(),'description':'A different requirement'})
        self.assertEqual(state,before)

    def test_identical_plan_creates_no_revision_or_evidence(self):
        state=self.state();rows=[self.requirement()];self.plan(state,*rows);before=deepcopy(state)
        result=self.plan(state,*rows)
        self.assertEqual(result['status'],'PLAN_UNCHANGED');self.assertEqual(state,before)

    def test_new_plan_cannot_delete_prior_obligations_or_dependencies(self):
        state=self.state();self.plan(state,self.requirement('source','SOURCE',target='view.js'),self.requirement(depends_on=['source']))
        self.plan(state,self.requirement('proof','EVIDENCE'))
        self.assertEqual(len(agenda.view(state)['obligations']),3)
        with self.assertRaisesRegex(ValueError,'CANNOT_REMOVE_DEPENDENCY'):
            self.plan(state,self.requirement(depends_on=[]))

    def test_bound_predicate_and_artifact_identity_cannot_change_silently(self):
        state=self.state();self.plan(state,self.requirement(),self.requirement('proof','EVIDENCE',artifact_id='report',check={'path':'/report/value/n','predicate':{'op':'equals','value':3}}))
        for row in [self.requirement('proof','EVIDENCE',artifact_id='another'),
            self.requirement('proof','EVIDENCE',check={'path':'/report/value/n','predicate':{'op':'equals','value':999}})]:
            with self.assertRaisesRegex(ValueError,'BOUND_MEANING_CHANGED'):self.plan(state,row)

    def test_explicit_revision_corrects_source_hypothesis_and_retains_exact_history(self):
        state=self.state();self.plan(state,self.requirement('read','SOURCE',target='wrong.js'),
            self.requirement(depends_on=['read']),self.requirement('proof','EVIDENCE'))
        before=deepcopy(state);previous=state['goal_agenda']['plan_digest']
        replacement=self.requirement('read','SOURCE',target='actual.js')
        result=agenda.revise(state,{'reason':'Source discovery disproved the initial path','obligations':[replacement]})
        self.assertEqual(result['status'],'PLAN_REVISED');self.assertEqual(result['changed_obligation_ids'],['read'])
        self.assertEqual(state['goal'],before['goal']);self.assertEqual(state['criteria'],before['criteria'])
        self.assertEqual(len(state['goal_agenda']['obligations']),3)
        history=state['goal_agenda']['revision_history'][0]
        self.assertEqual(history['prior_plan_digest'],previous)
        self.assertEqual(history['prior_rows'],[before['goal_agenda']['obligations'][0]])
        self.assertEqual(history['replacement_rows'],[replacement]);self.assertIn('disproved',history['reason'])
        self.assertEqual(state['goal_agenda']['obligation_revisions']['read'],2)

    def test_revision_requires_existing_typed_ids_reason_and_acyclic_dependencies_atomically(self):
        state=self.state();self.plan(state,self.requirement(),self.requirement('proof','EVIDENCE'))
        bad=[{'reason':' ','obligations':[self.requirement(paths=['view.js'])]},
             {'reason':'new ids belong to goal.plan','obligations':[self.requirement('new')]},
             {'reason':'cycle','obligations':[self.requirement(depends_on=['proof']),self.requirement('proof','EVIDENCE',depends_on=['build'])]},
             {'reason':'cannot claim PASS','obligations':[self.requirement(status='PASS')]},
             {'reason':'cannot replace operator goal','obligations':[self.requirement()],'goal':'different'}]
        for arguments in bad:
            with self.subTest(arguments=arguments):
                before=deepcopy(state)
                with self.assertRaises(ValueError):agenda.revise(state,arguments)
                self.assertEqual(state,before)

    def test_explicit_revision_corrects_a_model_kind_without_deleting_ids_or_old_meaning(self):
        state=self.state();self.artifact(state)
        mistaken=self.requirement('aggregate','SOURCE',target='data.aggregate')
        self.plan(state,mistaken,self.requirement('proof','EVIDENCE',artifact_id='report'))
        corrected=self.requirement('aggregate','IMPLEMENTATION',artifact_id='report')
        value=agenda.revise(state,{'reason':'This is a data result to construct, not a source file to read',
            'obligations':[corrected]})
        self.assertEqual(value['status'],'PLAN_REVISED')
        rows={row['id']:row for row in agenda.view(state)['obligations']}
        self.assertEqual(set(rows),{'aggregate','proof'})
        self.assertEqual(rows['aggregate']['kind'],'IMPLEMENTATION')
        self.assertEqual(rows['aggregate']['status'],'PROPOSED')
        history=state['goal_agenda']['revision_history'][-1]
        self.assertEqual(history['prior_rows'],[mistaken])
        self.assertEqual(history['replacement_rows'],[corrected])
        self.assertFalse(agenda.closure(state)['ready'])

    def test_kind_revision_back_to_evidence_never_reuses_prior_receipts(self):
        state=self.state();self.source(state)
        original=self.requirement('proof','EVIDENCE')
        self.plan(state,self.requirement(artifact_id='code'),original)
        old=self.behavior(state);agenda.record_behavior(state,['proof'],old['id'])
        self.assertTrue(agenda.closure(state)['ready'])
        agenda.revise(state,{'reason':'Correct the current classification hypothesis',
            'obligations':[self.requirement('proof','CAPABILITY',target='source.check')]})
        self.assertFalse(agenda.closure(state)['ready'])
        agenda.revise(state,{'reason':'The original evidence kind is required after all',
            'obligations':[original]})
        self.assertEqual(state['goal_agenda']['obligation_revisions']['proof'],3)
        self.assertEqual(agenda.view(state)['obligations'][1]['status'],'UNKNOWN')
        with self.assertRaisesRegex(ValueError,'ASSIGNMENT_NOT_BOUND_BEFORE_EXECUTION'):
            agenda.record_behavior(state,['proof'],old['id'])
        current=self.behavior(state);agenda.record_behavior(state,['proof'],current['id'])
        self.assertTrue(agenda.closure(state)['ready'])

    def test_revision_noop_and_frozen_authority_binding(self):
        state=self.state();self.plan(state,self.requirement());before=deepcopy(state)
        value=agenda.revise(state,{'reason':'No factual change','obligations':[self.requirement()]})
        self.assertEqual(value['status'],'PLAN_UNCHANGED');self.assertEqual(state,before)
        state['goal']='a substituted operator goal'
        with self.assertRaisesRegex(ValueError,'AGENDA_BINDING_CHANGED'):
            agenda.revise(state,{'reason':'attempt after drift','obligations':[self.requirement(paths=['view.js'])]})

    def test_a_to_b_to_a_revision_cannot_revive_old_behavioral_receipt(self):
        state=self.state();self.source(state)
        original=self.requirement('proof','EVIDENCE')
        self.plan(state,self.requirement(artifact_id='code'),original)
        old=self.behavior(state);agenda.record_behavior(state,['proof'],old['id'])
        self.assertTrue(agenda.closure(state)['ready'])
        changed={**original,'description':'Corrected behavioral hypothesis'}
        agenda.revise(state,{'reason':'A to B','obligations':[changed]})
        intermediate=self.behavior(state);agenda.record_behavior(state,['proof'],intermediate['id'])
        agenda.revise(state,{'reason':'B to A after new discovery','obligations':[original]})
        self.assertEqual(state['goal_agenda']['obligation_revisions']['proof'],3)
        self.assertEqual(agenda.view(state)['obligations'][1]['status'],'UNKNOWN')
        for row in (old,intermediate):
            with self.assertRaisesRegex(ValueError,'ASSIGNMENT_NOT_BOUND_BEFORE_EXECUTION'):
                agenda.record_behavior(state,['proof'],row['id'])
        current=self.behavior(state);agenda.record_behavior(state,['proof'],current['id'])
        self.assertTrue(agenda.closure(state)['ready'])

    def test_a_to_b_to_a_revision_cannot_revive_old_data_predicate_observation(self):
        state=self.state();self.artifact(state)
        original=self.requirement('proof','EVIDENCE',check={'path':'/report/value/n','predicate':{'op':'equals','value':3}})
        self.plan(state,self.requirement(),original);self.observed_check(state)
        self.assertTrue(agenda.closure(state)['ready'])
        changed={**original,'check':{'path':'/report/value/n','predicate':{'op':'equals','value':7}}}
        agenda.revise(state,{'reason':'Correct a model check','obligations':[changed]})
        self.observed_check(state,rule={'op':'equals','value':7})
        agenda.revise(state,{'reason':'Return after discovering actual requirement','obligations':[original]})
        self.assertEqual(agenda.view(state)['obligations'][1]['status'],'UNKNOWN')
        self.assertFalse(agenda.closure(state)['ready'])
        self.observed_check(state);self.assertTrue(agenda.closure(state)['ready'])

    def test_local_grammar_separates_artifact_id_from_source_and_capability_target(self):
        for schema in (agenda.plan_grammar_schema(),agenda.revise_grammar_schema()):
            alternatives=schema['properties']['obligations']['items']['oneOf']
            self.assertEqual(len(alternatives),5)
            for row in alternatives:
                kind=row['properties']['kind']['enum'][0]
                field='artifact_id' if kind in {'IMPLEMENTATION','EVIDENCE'} else 'target'
                forbidden='target' if field=='artifact_id' else 'artifact_id'
                self.assertIn(field,row['required']);self.assertNotIn(forbidden,row['properties'])

    def test_local_implementation_grammar_disjoins_data_from_relative_unicode_source_destinations(self):
        for generator in (agenda.plan_grammar_schema,agenda.revise_grammar_schema):
            rows=generator()['properties']['obligations']['items']['oneOf']
            implementations=[row for row in rows if row['properties']['kind']['enum']==['IMPLEMENTATION']]
            self.assertEqual(len(implementations),2)
            data=next(row for row in implementations if 'paths' not in row['properties'])
            source=next(row for row in implementations if 'paths' in row['properties'])
            self.assertIn('paths',source['required'])
            data_row=self.requirement(artifact_id='result')
            source_row=self.requirement(artifact_id='code',paths=['nowy_żółw/liczby.py'])
            validate(data_row,data);validate(source_row,source)
            with self.assertRaisesRegex(ValueError,'PORT_REQUIRED'):validate(data_row,source)
            with self.assertRaisesRegex(ValueError,'PORT_EXTRA'):validate(source_row,data)
            pattern=source['properties']['paths']['items']['pattern']
            self.assertIsNotNone(re.fullmatch(pattern,'nowy_żółw/liczby.py'))
            for invalid in ('/artifacts/result','\\artifacts\\result','C:/result','utils\\result.py'):
                self.assertIsNone(re.fullmatch(pattern,invalid))
        state=self.state()
        self.plan(state,self.requirement(artifact_id='code',paths=['nowy_żółw/liczby.py']),
            self.requirement('proof','EVIDENCE',artifact_id='code'))
        self.assertEqual(state['artifacts'],{})

    def test_live_data_target_confusion_is_rejected_before_execution(self):
        state=self.state();before=deepcopy(state)
        bad=[{'id':'build','description':'Produce result','kind':'IMPLEMENTATION','target':'result'},
             {'id':'proof','description':'Observe result','kind':'EVIDENCE','target':'result'}]
        with self.assertRaisesRegex(ValueError,'PORT_REQUIRED.*artifact_id'):self.plan(state,*bad)
        self.assertEqual(state,before)
        for kind in ('IMPLEMENTATION','EVIDENCE'):
            with self.assertRaisesRegex(ValueError,'PORT_EXTRA'):
                self.plan(state,self.requirement('wrong',kind,target='result'))

    def test_legacy_malformed_artifact_plan_has_concrete_diagnostics_and_explicit_repair(self):
        state=self.state();self.artifact(state,'result',{'mean':10});self.source(state)
        build=self.requirement(artifact_id='result')
        proof=self.requirement('proof','EVIDENCE',artifact_id='result')
        self.plan(state,build,proof)
        for row in state['goal_agenda']['obligations']:
            row.pop('artifact_id');row['target']='result'
        value=agenda.view(state)
        self.assertEqual([row['status'] for row in value['obligations']],['UNKNOWN','UNKNOWN'])
        self.assertEqual([row['missing'] for row in value['obligations']],[['artifact_id'],['artifact_id']])
        self.assertTrue(all('goal.plan' in row['next'] for row in value['obligations']))
        proof['check']={'path':'/result/value/mean','predicate':{'op':'equals','value':10}}
        agenda.revise(state,{'reason':'Correct artifact identity fields and declare the actual result check','obligations':[build,proof]})
        self.observed_check(state,path='/result/value/mean',rule={'op':'equals','value':10})
        self.assertTrue(agenda.closure(state)['ready'])

    def test_data_artifact_cannot_use_source_paths_and_has_specific_revision_diagnostic(self):
        state=self.state();self.artifact(state,'result',{'mean':10})
        build=self.requirement(artifact_id='result',paths=['operator_context.numbers'])
        proof=self.requirement('proof','EVIDENCE',artifact_id='result',
            check={'path':'/result/value/mean','predicate':{'op':'equals','value':10}})
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'DATA_OBLIGATION_HAS_SOURCE_PATHS'):
            self.plan(state,build,proof)
        self.assertEqual(state,before)
        # Existing archived declarations keep their exact semantic annotation
        # and receive a correction diagnostic instead of silently losing it.
        valid=deepcopy(build);valid.pop('paths')
        self.plan(state,valid,proof);state['goal_agenda']['obligations'][0]['paths']=build['paths']
        self.observed_check(state,path='/result/value/mean',rule={'op':'equals','value':10})
        row=agenda.view(state)['obligations'][0]
        self.assertEqual(row['status'],'UNKNOWN')
        self.assertEqual(row['missing'],['paths_only_valid_for_SOURCE_CHANGES'])
        self.assertIn('goal.revise',row['next']);self.assertIn('without paths',row['next'])
        self.assertFalse(agenda.closure(state)['ready'])
        # A data payload shaped like a source change list is still not a source artifact.
        state['artifacts']['result']['value']['changes']=[{'path':'operator_context.numbers'}]
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')
        replacement=deepcopy(build);replacement.pop('paths')
        agenda.revise(state,{'reason':'The named artifact is data; paths describes source files only','obligations':[replacement]})
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'PROPOSED')

    def settle_selected_check(self,state,selected):
        operation=selected['operation']
        value=ProblemTools().run(state,operation)
        return k.observe(state,operation,value,observer='deterministic:declared_artifact_check')

    def test_owner_pending_checks_execute_exact_declaration_without_inventing_pass(self):
        state=self.state();self.artifact(state)
        check={'path':'/report/value/n','predicate':{'op':'equals','value':3}}
        self.plan(state,self.requirement(),self.requirement('proof','EVIDENCE',check=check))
        before=deepcopy(state);selected=agenda.pending_declarative_checks(state)
        self.assertEqual(state,before,'Selection has no operation, state or proof side effect')
        self.assertEqual(selected['operation'],{'capability':'evidence.check','arguments':{'checks':[check]}})
        self.assertEqual(selected['obligation_ids'],['proof'])
        self.assertFalse(agenda.closure(state)['ready'])
        observed=self.settle_selected_check(state,selected)
        self.assertEqual(observed['result']['status'],'PASS')
        self.assertTrue(agenda.closure(state)['ready'])
        self.assertIsNone(agenda.pending_declarative_checks(state)['operation'])

    def test_owner_check_failure_is_not_retried_until_candidate_or_hypothesis_changes(self):
        state=self.state();self.artifact(state,value={'n':2})
        proof=self.requirement('proof','EVIDENCE',check={'path':'/report/value/n','predicate':{'op':'equals','value':3}})
        self.plan(state,self.requirement(),proof)
        failed=self.settle_selected_check(state,agenda.pending_declarative_checks(state))
        self.assertEqual(failed['result']['status'],'FAIL')
        self.assertEqual(agenda.view(state)['obligations'][1]['status'],'FAIL')
        self.assertIsNone(agenda.pending_declarative_checks(state)['operation'])
        state['artifacts']['report']['value']['n']=3
        self.settle_selected_check(state,agenda.pending_declarative_checks(state))
        self.assertTrue(agenda.closure(state)['ready'])
        changed={**proof,'description':'An explicitly revised requirement after new understanding'}
        agenda.revise(state,{'reason':'Revise this hypothesis explicitly','obligations':[changed]})
        self.assertFalse(agenda.closure(state)['ready'])
        self.assertIsNotNone(agenda.pending_declarative_checks(state)['operation'])

    def test_owner_also_selects_exact_frozen_criteria_without_model_echoed_ids(self):
        check={'path':'/report/value/n','predicate':{'op':'equals','value':3}}
        criteria=[{'id':'operator','description':'The exact operator result','check':check}]
        state=self.state(criteria);self.artifact(state)
        self.plan(state,self.requirement(),self.requirement('proof','EVIDENCE',check=check))
        selected=agenda.pending_declarative_checks(state)
        self.assertEqual(len(selected['operation']['arguments']['checks']),1)
        self.assertEqual(selected['criterion_ids'],['operator'])
        self.settle_selected_check(state,selected)
        self.assertTrue(agenda.view(state)['operator_conditions_verified'])
        self.assertTrue(agenda.closure(state)['ready'])
        self.assertIsNone(agenda.pending_declarative_checks(state)['operation'])

    def test_owner_selection_waits_for_named_artifact_and_frozen_operator_pointer(self):
        check={'path':'/report/value/missing','predicate':{'op':'equals','value':3}}
        state=self.state([{'id':'operator','description':'A later property','check':check}])
        self.plan(state,self.requirement(),self.requirement('proof','EVIDENCE'))
        self.assertIsNone(agenda.pending_declarative_checks(state)['operation'])
        self.artifact(state)
        self.assertIsNone(agenda.pending_declarative_checks(state)['operation'])
        state['artifacts']['report']['value']['missing']=3
        selected=agenda.pending_declarative_checks(state)
        self.assertEqual(selected['operation']['arguments']['checks'],[{**check,'criterion_id':'operator'}])
        self.assertEqual(selected['obligation_ids'],['proof'],'The explicit default contract binds only frozen criteria for this exact artifact')

    def test_model_asserted_observation_does_not_suppress_real_owner_check(self):
        state=self.state();self.artifact(state)
        self.plan(state,self.requirement(),self.requirement('proof','EVIDENCE',
            check={'path':'/report/value/n','predicate':{'op':'equals','value':3}}))
        self.observed_check(state,epistemic='INFER')
        self.assertIsNotNone(agenda.pending_declarative_checks(state)['operation'])

    def test_source_inventory_does_not_whitelist_intended_output_destinations(self):
        for generator in (agenda.plan_grammar_schema,agenda.revise_grammar_schema):
            data=generator(source_paths=[])['properties']['obligations']['items']['oneOf'][0]
            self.assertNotIn('paths',data['properties'])
            source=generator(source_paths=['README.md'])['properties']['obligations']['items']['oneOf']
            self.assertNotIn('enum',source[1]['properties']['paths']['items'])
            self.assertEqual(source[3]['properties']['target']['enum'],['README.md'])
        state=self.state();state['context']['source_index']=[{'path':'README.md','sha256':'frozen'}]
        self.plan(state,self.requirement(artifact_id='code',paths=['new_package/arithmetic.py']),
            self.requirement('proof','EVIDENCE',artifact_id='code'))
        self.assertEqual(agenda.view(state)['obligations'][0]['paths'],['new_package/arithmetic.py'])
        self.assertEqual(state['artifacts'],{},'Declaring a new destination neither creates nor retains file contents')
        self.assertEqual(state['source_pins'],{},'Planning does not attest destination absence')
        self.assertFalse(agenda.closure(state)['ready'])

    def test_explicit_operator_creation_paths_are_known_before_files_exist_and_prioritized(self):
        state=self.state();state['context']['source_index']=[{'path':'README.md'}]
        state['context']['operator_context']={'paths':['utils/numbers.py']}
        paths=agenda.known_source_paths(state)
        self.assertEqual(paths,['utils/numbers.py','README.md'])
        grammar=agenda.plan_grammar_schema(source_paths=paths)
        self.assertNotIn('enum',grammar['properties']['obligations']['items']['oneOf'][1]['properties']['paths']['items'])
        self.assertEqual(grammar['properties']['obligations']['items']['oneOf'][3]['properties']['target']['enum'],paths)
        self.plan(state,self.requirement(artifact_id='code',paths=['utils/numbers.py']),
            self.requirement('proof','EVIDENCE',artifact_id='code'))
        self.assertEqual(agenda.view(state)['obligations'][0]['paths'],['utils/numbers.py'])

    def test_invalid_operator_paths_are_filtered_before_they_reach_local_grammar(self):
        state=self.state();state['context']['operator_context']={'paths':[
            'utils/numbers.py','../escape.py','/absolute.py','C:\\private.py',None,7,
            'tests/fixtures/automatic_context_r16_7_5.html','too-long-'+('x'*1001)]}
        self.assertEqual(agenda.known_source_paths(state),['utils/numbers.py'])
        grammar=agenda.plan_grammar_schema(source_paths=['../escape.py','utils/numbers.py',None])
        self.assertEqual(grammar['properties']['obligations']['items']['oneOf'][3]['properties']['target']['enum'],['utils/numbers.py'])
        state['context']['operator_context']['paths']='utils/numbers.py'
        self.assertEqual(agenda.known_source_paths(state),[])
        with self.assertRaisesRegex(ValueError,'SOURCE_PATH_LIST_REQUIRED'):
            agenda.plan_grammar_schema(source_paths='utils/numbers.py')

    def test_source_obligation_checks_use_real_source_changes_structure_atomically(self):
        state=self.state();state['context']['operator_context']={'paths':['utils/numbers.py']}
        build=self.requirement(artifact_id='code',paths=['utils/numbers.py'])
        wrong=self.requirement('proof','EVIDENCE',artifact_id='code',
            check={'path':'/code/result/value','predicate':{'op':'equals','value':10}})
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'SOURCE_EVIDENCE_CHECK_SHAPE.*omit check.*behavioral'):
            self.plan(state,build,wrong)
        self.assertEqual(state,before)
        proof=self.requirement('proof','EVIDENCE',artifact_id='code')
        self.plan(state,build,proof);before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'SOURCE_EVIDENCE_CHECK_SHAPE'):
            agenda.revise(state,{'reason':'The proposed check accidentally addressed a runtime result object',
                'obligations':[wrong]})
        self.assertEqual(state,before)
        valid={**wrong,'check':{'path':'/code/value/changes/0/content','predicate':{'op':'contains','value':'def mean'}}}
        agenda.revise(state,{'reason':'Observe actual source candidate structure','obligations':[valid]})
        self.assertEqual(state['goal_agenda']['obligations'][1]['check'],valid['check'])

    def test_multifile_plan_requires_one_shared_source_artifact_without_any_file_effect(self):
        state=self.state();before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'SINGLE_SOURCE_WORKSPACE.*one shared'):
            self.plan(state,self.requirement('a',artifact_id='code-a',paths=['a.py']),
                self.requirement('b',artifact_id='code-b',paths=['b.py']),
                self.requirement('proof','EVIDENCE',artifact_id='code-a'))
        self.assertEqual(state,before)
        self.plan(state,self.requirement('a',artifact_id='code',paths=['a.py']),
            self.requirement('b',artifact_id='code',paths=['b.py']),
            self.requirement('proof','EVIDENCE',artifact_id='code'))
        self.assertEqual(state['artifacts'],{})

    def test_full_record_revision_can_unify_an_archived_per_file_source_plan(self):
        state=self.state()
        self.plan(state,self.requirement('a',artifact_id='code',paths=['a.py']),
            self.requirement('proof','EVIDENCE',artifact_id='code'))
        prior=state['goal_agenda']
        prior['obligations'].extend([self.requirement('b',artifact_id='separate',paths=['b.py']),
            self.requirement('other-proof','EVIDENCE',artifact_id='separate')])
        result=agenda.revise(state,{'reason':'Both files belong to the existing single source workspace',
            'obligations':[self.requirement('b',artifact_id='code',paths=['b.py']),
                self.requirement('other-proof','EVIDENCE',artifact_id='code')]})
        self.assertEqual(result['status'],'PLAN_REVISED')
        self.assertEqual({row['artifact_id'] for row in state['goal_agenda']['obligations']},{'code'})
        state['source_workflow']={'artifact_id':'code'}
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'SINGLE_SOURCE_WORKSPACE'):
            self.plan(state,self.requirement('another',artifact_id='different',paths=['extra.py']))
        self.assertEqual(state,before)

    def test_evidence_defaults_to_all_exact_frozen_criteria_for_its_artifact(self):
        criteria=[{'id':'n','description':'n','check':{'path':'/report/value/n','predicate':{'op':'equals','value':3}}},
            {'id':'m','description':'m','check':{'path':'/report/value/m','predicate':{'op':'equals','value':5}}},
            {'id':'other','description':'another artifact','check':{'path':'/other/value/n','predicate':{'op':'equals','value':7}}}]
        state=self.state(criteria);self.artifact(state,value={'n':3,'m':5});self.artifact(state,'other',{'n':7})
        self.plan(state,self.requirement(),self.requirement('proof','EVIDENCE',artifact_id='report'))
        row=agenda.view(state)['obligations'][1]
        self.assertEqual(row['verification_mode'],'FROZEN_OPERATOR_CRITERIA_DEFAULT')
        self.assertEqual(row['effective_criterion_ids'],['n','m'])
        self.assertTrue(row['criterion_defaults_applied']);self.assertEqual(row['status'],'UNKNOWN')
        self.observed_check(state)
        self.assertEqual(agenda.view(state)['obligations'][1]['status'],'UNKNOWN','All same-subject criteria are required')
        self.observed_check(state,path='/report/value/m',rule={'op':'equals','value':5})
        self.assertEqual(agenda.view(state)['obligations'][1]['status'],'PASS')
        self.assertFalse(agenda.closure(state)['ready'],'Global frozen conditions remain mandatory')
        self.settle_selected_check(state,agenda.pending_declarative_checks(state))
        self.assertTrue(agenda.closure(state)['ready'])

    def test_default_frozen_criteria_need_real_current_owner_observations(self):
        criterion={'id':'n','description':'n','check':{'path':'/report/value/n','predicate':{'op':'equals','value':3}}}
        state=self.state([criterion]);self.artifact(state,value={'n':2})
        self.plan(state,self.requirement(),self.requirement('proof','EVIDENCE'))
        self.observed_check(state,epistemic='INFER')
        self.assertEqual(agenda.view(state)['obligations'][1]['status'],'UNKNOWN')
        selected=agenda.pending_declarative_checks(state)
        self.assertEqual(selected['obligation_ids'],['proof'])
        self.settle_selected_check(state,selected)
        self.assertEqual(agenda.view(state)['obligations'][1]['status'],'FAIL')
        self.assertFalse(agenda.closure(state)['ready'])
        self.assertIsNone(agenda.pending_declarative_checks(state)['operation'])

    def test_owner_rejects_wrong_evidence_subject_and_unplanned_artifact_atomically(self):
        state=self.state()
        wrong=self.requirement('proof','EVIDENCE',artifact_id='counter_evidence',
            check={'path':'/result/value/mean','predicate':{'op':'equals','value':10}})
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'CHECK_ARTIFACT_MISMATCH'):
            self.plan(state,self.requirement(artifact_id='result'),wrong)
        self.assertEqual(state,before)
        with self.assertRaisesRegex(ValueError,'EVIDENCE_ARTIFACT_NOT_PLANNED'):
            self.plan(state,self.requirement(),self.requirement('proof','EVIDENCE',artifact_id='missing'))
        self.assertEqual(state,before)
        self.plan(state,self.requirement(),self.requirement('proof','EVIDENCE'))
        before=deepcopy(state)
        with self.assertRaisesRegex(ValueError,'EVIDENCE_ARTIFACT_NOT_PLANNED'):
            agenda.revise(state,{'reason':'A mistaken evidence destination','obligations':[
                self.requirement('proof','EVIDENCE',artifact_id='missing')]})
        self.assertEqual(state,before)

    def test_implementation_revision_invalidates_transitive_data_proof_and_owner_attempt_floor(self):
        state=self.state();self.artifact(state)
        build=self.requirement()
        self.plan(state,build,self.requirement('middle','CAPABILITY',target='evidence.check',depends_on=['build']),
            self.requirement('proof','EVIDENCE',depends_on=['middle'],
                check={'path':'/report/value/n','predicate':{'op':'equals','value':3}}))
        self.observed_check(state);self.assertTrue(agenda.closure(state)['ready'])
        agenda.revise(state,{'reason':'Implementation meaning corrected after inspection',
            'obligations':[{**build,'description':'A corrected implementation requirement'}]})
        current=state['goal_agenda']
        self.assertEqual(current['obligation_revisions'],{'build':2,'middle':2,'proof':2})
        self.assertEqual(current['revision_history'][-1]['invalidated_obligation_ids'],['build','middle','proof'])
        self.assertEqual(agenda.view(state)['obligations'][2]['status'],'UNKNOWN')
        self.assertFalse(agenda.closure(state)['ready'])
        selected=agenda.pending_declarative_checks(state);self.assertIsNotNone(selected['operation'])
        self.settle_selected_check(state,selected);self.assertTrue(agenda.closure(state)['ready'])

    def test_implementation_revision_invalidates_transitive_bound_behavior_receipt(self):
        state=self.state();self.source(state);build=self.requirement(artifact_id='code')
        self.plan(state,build,self.requirement('middle','CAPABILITY',target='source.check',depends_on=['build']),
            self.requirement('proof','EVIDENCE',depends_on=['middle']))
        old=self.behavior(state);agenda.record_behavior(state,['proof'],old['id'])
        self.assertTrue(agenda.closure(state)['ready'])
        agenda.revise(state,{'reason':'A broader implementation is required',
            'obligations':[{**build,'description':'The corrected implementation meaning'}]})
        self.assertEqual(agenda.view(state)['obligations'][2]['status'],'UNKNOWN')
        with self.assertRaisesRegex(ValueError,'ASSIGNMENT_NOT_BOUND_BEFORE_EXECUTION'):
            agenda.record_behavior(state,['proof'],old['id'])
        fresh=self.behavior(state);agenda.record_behavior(state,['proof'],fresh['id'])
        self.assertTrue(agenda.closure(state)['ready'])

    def test_unknown_operator_criterion_and_invalid_predicate_are_rejected(self):
        state=self.state()
        for row in [self.requirement('proof','EVIDENCE',criterion_ids=['invented']),
            self.requirement('proof','EVIDENCE',check={'path':'/report/value/n','predicate':{'op':'invented'}}),
            self.requirement('proof','EVIDENCE',check={'path':'/report/value/n','predicate':{'op':'gte','value':'string'}})]:
            with self.assertRaises(ValueError):self.plan(state,row)

    def test_current_implementation_is_proposal_not_goal_evidence(self):
        state=self.state();self.source(state)
        self.plan(state,self.requirement(artifact_id='code',paths=['view.js']))
        view=agenda.view(state)
        self.assertEqual(view['obligations'][0]['status'],'PROPOSED');self.assertTrue(view['ready_for_review'])
        self.assertFalse(view['declared_outcome_verified']);self.assertFalse(agenda.closure(state)['ready'])

    def docs_postimage(self):
        directory=tempfile.TemporaryDirectory();self.addCleanup(directory.cleanup)
        root=Path(directory.name)/'source';root.mkdir()
        (root/'README.md').write_text('Old docs\n',encoding='utf-8')
        (root/'calculator.py').write_text('def mean(values):\n    return sum(values) / len(values)\n',encoding='utf-8')
        state=self.state();tools=ProblemTools(SourceWorkspace(Path(directory.name)/'workspace',root))
        read={'capability':'source.read','arguments':{'path':'README.md'}}
        k.observe(state,read,tools.run(state,read),observer='deterministic:worker_input_capture')
        tools.run(state,{'capability':'artifact.propose','arguments':{'id':'code','kind':'SOURCE_CHANGES',
            'value':{'changes':[{'path':'README.md','content':'Correct new docs\n'}]}}})
        self.plan(state,self.requirement(artifact_id='code',paths=['README.md','calculator.py']),
            self.requirement('proof','EVIDENCE',artifact_id='code'))
        return state,tools

    def test_source_postimage_includes_owner_read_unchanged_file_outside_delta_without_goal_proof(self):
        state,tools=self.docs_postimage()
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')
        read={'capability':'source.read','arguments':{'path':'calculator.py'}}
        result=tools.run(state,read)
        k.observe(state,read,result,observer='deterministic:worker_input_capture')
        value=agenda.view(state);implementation=value['obligations'][0]
        self.assertEqual(implementation['status'],'PROPOSED')
        self.assertEqual(implementation['unchanged_source_basis'],{'calculator.py':result['sha256']})
        self.assertEqual([row['path'] for row in state['artifacts']['code']['value']['changes']],['README.md'])
        self.assertTrue(value['ready_for_review'])
        self.assertEqual(value['obligations'][1]['status'],'UNKNOWN')
        self.assertFalse(value['evidence_complete']);self.assertFalse(agenda.closure(state)['ready'])

    def test_unchanged_source_availability_rejects_metadata_only_stale_missing_and_creation_pins(self):
        state,tools=self.docs_postimage()
        pin=tools.source.read('calculator.py')['sha256']
        state['source_pins']['calculator.py']=pin
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN','A pin without an actual owner observation is metadata only')
        read={'capability':'source.read','arguments':{'path':'calculator.py'}}
        k.observe(state,read,tools.run(state,read),observer='deterministic:worker_input_capture')
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'PROPOSED')
        for replacement in ('another hash',None):
            with self.subTest(pin=replacement):
                state['source_pins']['calculator.py']=replacement
                self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')
        state['source_pins'].pop('calculator.py')
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')
        state['source_pins']['calculator.py']=pin
        agenda.revise(state,{'reason':'A genuinely new module is also required','obligations':[
            self.requirement(artifact_id='code',paths=['README.md','calculator.py','new_module.py'])]})
        state['source_pins']['new_module.py']=None
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')

    def test_unchanged_source_uses_literal_original_hash_not_an_unrelated_draft_receipt(self):
        state,tools=self.docs_postimage()
        read={'capability':'source.read','arguments':{'path':'calculator.py','artifact_id':'code'}}
        observed=k.observe(state,read,tools.run(state,read),observer='deterministic:worker_input_capture')
        state['artifacts']['code']['value']['changes'][0]['content']='Another correct docs revision\n'
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'PROPOSED','Changing another file does not discard exact original calculator bytes')
        observed['result']['draft_sha256']='different draft content hash'
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')
        observed['result']['draft_sha256']=observed['result']['sha256']
        observed['epistemic_class']='INFER'
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')

    def test_owner_baseline_snapshot_is_usable_implementation_without_goal_proof(self):
        state=self.state()
        state['artifacts']['code']={'id':'code','kind':'SOURCE_CHANGES','value':{'changes':[]}}
        state['source_pins']={'view.js':'current','style.css':'current-style'}
        state['baseline_candidates']={'code':{'pins':deepcopy(state['source_pins'])}}
        self.plan(state,self.requirement(artifact_id='code',paths=['view.js']))
        value=agenda.view(state)
        self.assertEqual(value['obligations'][0]['status'],'PROPOSED')
        self.assertTrue(value['ready_for_review'])
        self.assertFalse(value['evidence_complete']);self.assertFalse(agenda.closure(state)['ready'])
        state['source_pins']['style.css']='changed outside named requirement'
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')

    def test_empty_candidate_requires_owner_baseline_and_all_current_required_pins(self):
        for owner,current,required in [({}, {'view.js':'pin'},['view.js']),
                ({'view.js':'pin'}, {},['view.js']),
                ({'view.js':'pin'}, {'view.js':'changed'},['view.js']),
                ({'view.js':None}, {'view.js':None},['view.js']),
                ({'view.js':'pin'}, {'view.js':'pin','style.css':'style'},['view.js','style.css'])]:
            with self.subTest(owner=owner,current=current,required=required):
                state=self.state();state['source_pins']=current
                state['artifacts']['code']={'id':'code','kind':'SOURCE_CHANGES','value':{'changes':[]}}
                state['baseline_candidates']={'code':{'pins':owner}}
                self.plan(state,self.requirement(artifact_id='code',paths=required))
                self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')

    def test_baseline_evidence_cannot_close_changed_pins_or_repaired_candidate(self):
        state=self.state()
        state['artifacts']['code']={'id':'code','kind':'SOURCE_CHANGES','value':{'changes':[]}}
        state['source_pins']={'view.js':'current'}
        state['baseline_candidates']={'code':{'pins':deepcopy(state['source_pins'])}}
        self.plan(state,self.requirement(artifact_id='code',paths=['view.js']),
            self.requirement('proof','EVIDENCE',artifact_id='code',depends_on=['build']))
        observed=self.behavior(state);agenda.record_behavior(state,['proof'],observed['id'])
        self.assertTrue(agenda.closure(state)['ready'])
        state['source_pins']['view.js']='changed'
        self.assertFalse(agenda.closure(state)['ready'])
        state['source_pins']['view.js']='current'
        state['artifacts']['code']['value']['changes']=[{'path':'view.js','content':'repaired code'}]
        value=agenda.view(state)
        self.assertEqual(value['obligations'][0]['status'],'PROPOSED')
        self.assertEqual(value['obligations'][1]['status'],'UNKNOWN')
        self.assertFalse(agenda.closure(state)['ready'])

    def test_declared_data_outcome_requires_actual_matching_current_evidence(self):
        state=self.state();self.artifact(state)
        self.plan(state,self.requirement(artifact_id='report'),self.requirement('proof','EVIDENCE',depends_on=['build'],check={'path':'/report/value/n','predicate':{'op':'equals','value':3}}))
        self.observed_check(state)
        view=agenda.view(state);self.assertTrue(view['declared_outcome_verified'])
        self.assertFalse(view['operator_conditions_verified'],'Derived scope cannot invent frozen operator predicates')
        self.assertNotIn('goal_verified',view)

    def test_model_or_unrelated_check_cannot_satisfy_requirement(self):
        for path,rule,epistemic in [('/report/value/n',{'op':'equals','value':3},'INFER'),
            ('/report/value/n',{'op':'gte','value':1},'OBS')]:
            state=self.state();self.artifact(state)
            self.plan(state,self.requirement(artifact_id='report'),self.requirement('proof','EVIDENCE',check={'path':'/report/value/n','predicate':{'op':'equals','value':3}}))
            self.observed_check(state,path,rule,epistemic)
            self.assertFalse(agenda.view(state)['declared_outcome_verified'])

    def test_artifact_drift_invalidates_old_evidence(self):
        state=self.state();self.artifact(state)
        self.plan(state,self.requirement(artifact_id='report'),self.requirement('proof','EVIDENCE',check={'path':'/report/value/n','predicate':{'op':'equals','value':3}}))
        self.observed_check(state);self.assertTrue(agenda.closure(state)['ready'])
        state['artifacts']['report']['value']['other']='new generation'
        self.assertFalse(agenda.closure(state)['ready'])

    def test_source_and_capability_observations_do_not_prove_output(self):
        state=self.state();state['source_pins']['view.js']='pin'
        self.plan(state,self.requirement('read','SOURCE',target='view.js'),self.requirement('tool','CAPABILITY',target='source.worker'))
        op={'capability':'source.read','arguments':{'path':'view.js'}}
        k.observe(state,op,{'status':'OBSERVED','path':'view.js','sha256':'pin'},observer='deterministic:source.read')
        view=agenda.view(state)
        self.assertEqual([r['status'] for r in view['obligations']],['OBSERVED','AVAILABLE'])
        self.assertFalse(view['ready_for_review']);self.assertFalse(view['declared_outcome_verified'])
        state['source_pins']['view.js']='changed'
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')

    def test_source_without_owner_pin_cannot_be_observed_by_vacuous_none_match(self):
        state=self.state();self.plan(state,self.requirement('read','SOURCE',target='new.js'))
        k.observe(state,{'capability':'source.read','arguments':{'path':'new.js'}},
            {'status':'OBSERVED','path':'new.js','sha256':None},observer='deterministic:source.read')
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')

    def test_draft_source_observation_tracks_the_exact_current_candidate(self):
        state=self.state();self.source(state);state['source_pins']['new.js']=None
        self.plan(state,self.requirement('read','SOURCE',target='new.js'))
        k.observe(state,{'capability':'source.read','arguments':{'path':'new.js','artifact_id':'code'}},
            {'status':'OBSERVED','path':'new.js','sha256':None,'artifact_id':'code',
                'candidate_digest':digest(state['artifacts']['code'])},observer='deterministic:source.read')
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'OBSERVED')
        state['artifacts']['code']['value']['changes'][0]['content']='new candidate'
        self.assertEqual(agenda.view(state)['obligations'][0]['status'],'UNKNOWN')

    def test_behavior_binding_rejects_syntax_model_and_wrong_candidate(self):
        state=self.state();self.source(state);self.plan(state,self.requirement(artifact_id='code'),self.requirement('proof','EVIDENCE'))
        op={'capability':'source.check','arguments':{'artifact_id':'code'}}
        static=k.observe(state,op,{'status':'PASS','artifact_id':'code','artifact_digest':digest(state['artifacts']['code']),'behavior':{'status':'NOT_RUN'}},observer='deterministic:source.check')
        with self.assertRaisesRegex(ValueError,'BEHAVIOR_ASSIGNMENT_NOT_BOUND_BEFORE_EXECUTION'):agenda.record_behavior(state,['proof'],static['id'])
        inferred=self.behavior(state,epistemic='INFER')
        with self.assertRaisesRegex(ValueError,'OWNER_OBSERVATION_REQUIRED'):agenda.record_behavior(state,['proof'],inferred['id'])
        observed=self.behavior(state)
        with self.assertRaisesRegex(ValueError,'CANDIDATE_CHANGED'):agenda.record_behavior(state,['proof'],observed['id'],'wrong')

    def test_behavior_binding_is_exact_current_and_deduplicated(self):
        state=self.state();self.source(state);self.plan(state,self.requirement(artifact_id='code'),self.requirement('proof','EVIDENCE'))
        observed=self.behavior(state);agenda.record_behavior(state,['proof'],observed['id'])
        agenda.record_behavior(state,['proof'],observed['id'])
        self.assertEqual(len(state['goal_agenda']['behavior_bindings']),1)
        self.assertTrue(agenda.view(state)['declared_outcome_verified'])
        state['artifacts']['code']['value']['changes'][0]['content']='value = 3'
        self.assertFalse(agenda.view(state)['declared_outcome_verified'])

    def test_current_negative_behavior_blocks_prior_positive(self):
        state=self.state();self.source(state);self.plan(state,self.requirement(artifact_id='code'),self.requirement('proof','EVIDENCE'))
        passed=self.behavior(state);agenda.record_behavior(state,['proof'],passed['id'])
        failed=self.behavior(state,'FAIL');agenda.record_behavior(state,['proof'],failed['id'])
        self.assertEqual(agenda.view(state)['obligations'][1]['status'],'FAIL');self.assertFalse(agenda.closure(state)['ready'])

    def test_old_behavior_cannot_be_retrobound_to_new_obligation(self):
        state=self.state();self.source(state);self.plan(state,self.requirement(artifact_id='code'),self.requirement('proof','EVIDENCE'))
        old=self.behavior(state)
        self.plan(state,self.requirement('new-proof','EVIDENCE'))
        with self.assertRaisesRegex(ValueError,'ASSIGNMENT_NOT_BOUND_BEFORE_EXECUTION'):
            agenda.record_behavior(state,['new-proof'],old['id'])

    def test_additive_plan_keeps_proof_for_unchanged_obligation_but_enrichment_invalidates_it(self):
        state=self.state();self.source(state);self.plan(state,self.requirement(artifact_id='code'),self.requirement('proof','EVIDENCE'))
        old=self.behavior(state);agenda.record_behavior(state,['proof'],old['id'])
        self.plan(state,self.requirement('other','SOURCE',target='other.js'))
        self.assertEqual(agenda.view(state)['obligations'][1]['status'],'PASS')
        self.plan(state,self.requirement('proof','EVIDENCE',criterion_ids=[]))
        self.assertEqual(agenda.view(state)['obligations'][1]['status'],'UNKNOWN')

    def generic_behavior(self,state,case_ids=('proof',),status='PASS'):
        cases=[{'id':key,'actions':[], 'assertions':[{'id':'visible','selector':'#result','property':'visible','op':'equals','value':True}]} for key in case_ids]
        configuration={'entry':'view.html','paths':['view.html'],'cases':cases}
        op={'capability':'source.check','arguments':{'artifact_id':'code','behavior_provider':agenda.DECLARATIVE_UI,
            'configuration':configuration,'obligation_ids':['proof']},
            'goal_evidence_binding':agenda.behavior_binding(state,['proof'],'code')}
        behavior={'status':status,'specification':deepcopy(configuration),'scenario_digest':digest(configuration),
            'cases':[{'case':key,'status':status,'assertions':[{'id':'visible','status':status}]} for key in case_ids]}
        value={'status':status,'artifact_id':'code','artifact_digest':digest(state['artifacts']['code']),'behavior':behavior}
        return k.observe(state,op,value,observer='deterministic:source.check')

    def test_generic_behavior_requires_matching_case_id_and_assertions(self):
        for variant in ['wrong-case','missing-case','missing-assertion','wrong-assertion','changed-scenario']:
            with self.subTest(variant=variant):
                state=self.state();self.source(state);self.plan(state,self.requirement(artifact_id='code'),self.requirement('proof','EVIDENCE'))
                row=self.generic_behavior(state)
                if variant=='wrong-case':row['result']['behavior']['cases'][0]['case']='unrelated-width'
                elif variant=='missing-case':row['result']['behavior']['cases']=[]
                elif variant=='missing-assertion':row['result']['behavior']['cases'][0]['assertions']=[]
                elif variant=='wrong-assertion':row['result']['behavior']['cases'][0]['assertions'][0]['id']='other'
                elif variant=='changed-scenario':row['result']['behavior']['scenario_digest']='different'
                with patch('lion_studio.problem_verifiers.providers',return_value={agenda.DECLARATIVE_UI:{}}):
                    with self.assertRaisesRegex(ValueError,'BEHAVIOR_(OBLIGATION|SCENARIO)'):
                        agenda.record_behavior(state,['proof'],row['id'])

    def test_generic_behavior_pass_is_specific_to_observed_obligation_case(self):
        state=self.state();self.source(state);self.plan(state,self.requirement(artifact_id='code'),self.requirement('proof','EVIDENCE'),self.requirement('second','EVIDENCE'))
        row=self.generic_behavior(state)
        with patch('lion_studio.problem_verifiers.providers',return_value={agenda.DECLARATIVE_UI:{}}):
            agenda.record_behavior(state,['proof'],row['id'])
        rows={r['id']:r for r in agenda.view(state)['obligations']}
        self.assertEqual(rows['proof']['status'],'PASS');self.assertEqual(rows['second']['status'],'UNKNOWN')
        self.assertFalse(agenda.view(state)['declared_outcome_verified'])

    def test_static_only_check_cannot_bind_even_with_preexecution_assignment(self):
        state=self.state();self.source(state);self.plan(state,self.requirement(artifact_id='code'),self.requirement('proof','EVIDENCE'))
        op={'capability':'source.check','arguments':{'artifact_id':'code','obligation_ids':['proof']},
            'goal_evidence_binding':agenda.behavior_binding(state,['proof'],'code')}
        row=k.observe(state,op,{'status':'PASS','artifact_id':'code','artifact_digest':digest(state['artifacts']['code']),'behavior':{'status':'NOT_RUN'}},observer='deterministic:source.check')
        with self.assertRaisesRegex(ValueError,'BEHAVIOR_RESULT_NOT_OBSERVED'):
            agenda.record_behavior(state,['proof'],row['id'])

    def test_frozen_operator_conditions_remain_mandatory(self):
        criteria=[{'id':'operator','description':'Additional frozen condition','check':{'path':'/report/value/n','predicate':{'op':'equals','value':9}}}]
        state=self.state(criteria);self.artifact(state)
        self.plan(state,self.requirement(artifact_id='report'),self.requirement('proof','EVIDENCE',check={'path':'/report/value/n','predicate':{'op':'equals','value':3}}))
        self.observed_check(state);view=agenda.view(state)
        self.assertEqual(view['obligations'][1]['status'],'PASS');self.assertFalse(view['declared_outcome_verified'])

    def test_goal_or_frozen_criteria_drift_invalidates_plan(self):
        for field,value in [('goal','a different goal'),('criteria',[{'id':'new','description':'changed'}])]:
            state=self.state();self.plan(state,self.requirement());state[field]=value
            with self.assertRaisesRegex(ValueError,'AGENDA_BINDING_CHANGED'):agenda.view(state)

    def test_excluded_fixture_is_rejected_as_metadata_target_without_access(self):
        state=self.state()
        for row in [self.requirement(paths=['TESTS/FIXTURES/AUTOMATIC_CONTEXT_R16_7_5.HTML']),
            self.requirement('input','SOURCE',target='tests/fixtures/automatic_context_r16_7_5.html')]:
            with self.assertRaisesRegex(ValueError,'EXCLUDED_HISTORICAL_FIXTURE'):self.plan(state,row)

    def test_ui_sends_new_policy_and_keeps_open_obligation_details(self):
        root=Path(__file__).resolve().parents[1]
        script=r'''
const fs=require('node:fs'),path=require('node:path');
const harness=fs.readFileSync(path.join(process.cwd(),'tests/fixtures/r13_self_model_ui.cjs'),'utf8');
const test=String.raw`
async function settle(){for(let n=0;n<100;n++)await Promise.resolve();}
(async()=>{
 document.createTextNode=text=>{const n=new Element('text');n.textContent=text;return n;};
 document.createElementNS=(namespace,tag)=>{const n=new Element(tag);n.namespaceURI=namespace;return n;};
 const timers=new Map();let serial=0,seen,run;
 const ctx=vm.createContext({document,structuredClone,URL,crypto:{randomUUID:()=>String(++serial)},console,
  setInterval:fn=>{timers.set(++serial,fn);return serial;},clearInterval:id=>timers.delete(id)});
 vm.runInContext(fs.readFileSync(path.join(root,'src/lion_studio/web/problem-solving.js'),'utf8').replace(/^export /gm,''),ctx);
 const client={
  async prepareProblem(args){seen=structuredClone(args);run={id:args.id,goal:args.description,state:'PREPARED',revision:1,
   step:0,model_calls:0,budget:{max_steps:24,max_model_calls:48},nodes:{root:{kind:'GOAL',goal:args.description}},
   acceptance_policy:args.acceptance_policy,artifacts:{},calls:[],events:[],digest:'prepared',
   goal_agenda_view:{enabled:true,planning_required:true,obligations:[]}};return structuredClone(run);},
  async startProblem(){run={...run,state:'REASONING',revision:2};return structuredClone(run);},
  async getProblem(){return structuredClone(run);},async listProblems(){return {items:[]};}
 };
 const host=e('div','agenda-host',body),controller=ctx.mountProblemSolving({host,client,initialGoal:'Create a usable result'});
 await settle();await host.querySelector('#ps-prepare').click();await settle();
 assert.equal(seen.acceptance_policy,'GOAL_OBLIGATIONS_V1');
 await host.querySelector('#ps-start').click();await settle();
 run={...run,revision:3,goal_agenda_view:{enabled:true,planning_required:false,declared_outcome_verified:false,
   obligations:[{id:'build',description:'Implement the result',kind:'IMPLEMENTATION',status:'PROPOSED'},
   {id:'proof',description:'Observe actual behavior',kind:'EVIDENCE',status:'UNKNOWN',depends_on:['build']}]}};
 for(const tick of timers.values())await tick();await settle();
 const node=host.querySelector('[data-obligation-id="proof"]');assert(node);node.open=true;
 const json=host.querySelector('#ps-json'),details=host.querySelector('#ps-details');details.open=true;json.textContent='reading retained JSON';
 run={...run,revision:4,goal_agenda_view:{...run.goal_agenda_view,declared_outcome_verified:true,
   obligations:run.goal_agenda_view.obligations.map(row=>row.id==='proof'?{...row,status:'PASS',evidence:[{ref:'owner-proof'}]}:row)}};
 for(const tick of timers.values())await tick();await settle();
 assert.strictEqual(host.querySelector('[data-obligation-id="proof"]'),node);assert(node.open);
 assert.equal(node.getAttribute('data-status'),'PASS');assert(node.textContent.includes('owner-proof'));
 assert.equal(json.textContent,'reading retained JSON');assert(details.open);
 const projected=ctx.problemAgenda(run);assert(projected.verified);assert.equal(projected.rows[0].label,'Szkic zachowany');
 controller.destroy();assert.equal(timers.size,0);console.log(JSON.stringify({status:'PASS',scope:'PRODUCTION_UI_WITH_DOM_DOUBLE'}));
})().catch(error=>{console.error(error.stack||error);process.exitCode=1;});
`;
Function('require','__dirname',harness.slice(0,harness.indexOf('const catalog='))+test)(require,path.join(process.cwd(),'tests/fixtures'));
'''
        result=subprocess.run([shutil.which('node'),'-e',script],cwd=root,capture_output=True,text=True,encoding='utf-8',timeout=25)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertEqual(json.loads(result.stdout.strip().splitlines()[-1])['status'],'PASS')


if __name__=='__main__':unittest.main()
