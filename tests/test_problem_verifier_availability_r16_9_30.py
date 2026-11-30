"""Observer-scope diagnostics are current metadata, never behavioral proof."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import problem_agenda as agenda, problem_kernel as kernel
from lion_studio import problem_python_verification as python, problem_verifiers as owners
from lion_studio.problem_tools import ProblemTools, catalog
from lion_studio.source_workspace import SourceWorkspace
from lion_studio.store import digest


PATH = 'utils/numbers.py'
CODE = 'def double(value):\n    return value * 2\n'


class AvailabilityMetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'project';self.root.mkdir()
        self.workspace=Path(self.temp.name)/'workspace';self.workspace.mkdir()
        self.source=SourceWorkspace(self.workspace,self.root)
        self.tools=ProblemTools(self.source)

    def candidate(self,code=CODE):
        state=kernel.create('availability','Create the requested doubling function',{},catalog(),criteria=[])
        state['acceptance_policy']=agenda.POLICY
        agenda.plan(state,{'obligations':[
            {'id':'build','kind':'IMPLEMENTATION','artifact_id':'code','description':'Create double','paths':[PATH]},
            {'id':'proof','kind':'EVIDENCE','artifact_id':'code','description':'Observe actual doubling','depends_on':['build']}]})
        self.tools.run(state,{'capability':'source.edit','arguments':{
            'artifact_id':'code','path':PATH,'old_text':'','new_text':code}})
        return state

    def selected(self,state):
        return next(row for row in owners.discover(state,self.source,artifact_id='code') if row['id']==python.POLICY)

    def test_actual_metadata_assignment_explains_unavailable_without_stripping_or_running_code(self):
        code=CODE+'\n__all__ = ["double"]\n';state=self.candidate(code);before=deepcopy(state)
        with patch.object(python.Interpreter,'call',side_effect=AssertionError('samples must not run')) as calls:
            row=self.selected(state)
        calls.assert_not_called();self.assertFalse(row['available_for_current_pins'])
        self.assertEqual(row['availability']['status'],'UNAVAILABLE')
        self.assertEqual(row['availability']['reason'],'PYTHON_FUNCTION_TOP_LEVEL_EFFECT:Assign')
        self.assertEqual(row['availability']['diagnostics'][0]['path'],PATH)
        self.assertEqual(state,before);self.assertFalse((self.root/PATH).exists())
        self.assertFalse(agenda.closure(state)['ready']);self.assertNotIn('cases',row['availability'])

    def test_import_effect_and_syntax_failures_keep_the_actual_bounded_parser_reason(self):
        for code,reason in [('import os\n'+CODE,'PYTHON_FUNCTION_TOP_LEVEL_EFFECT:Import'),
                ('open("unexpected", "w")\n'+CODE,'PYTHON_FUNCTION_TOP_LEVEL_EFFECT:Expr'),
                ('def double(value)\n    return value * 2\n',None)]:
            with self.subTest(reason=reason),patch('builtins.open',side_effect=AssertionError('source was executed')) as opening:
                row=self.selected(self.candidate(code));item=row['availability']['diagnostics'][0]
            opening.assert_not_called();self.assertFalse(row['available_for_current_pins'])
            self.assertLessEqual(len(item['reason']),200)
            if reason:self.assertEqual(item['reason'],reason)
            else:
                self.assertEqual(item['error_type'],'SyntaxError');self.assertEqual(item['line'],1)

    def test_valid_scope_is_available_without_observing_or_binding_evidence(self):
        state=self.candidate();before=deepcopy(state)
        with patch.object(python.Interpreter,'call',side_effect=AssertionError('samples must not run')) as calls:
            row=self.selected(state)
        calls.assert_not_called();self.assertTrue(row['available_for_current_pins'])
        self.assertEqual(row['availability']['status'],'AVAILABLE')
        self.assertEqual(row['availability']['reason'],'PYTHON_FUNCTION_SCOPE_AVAILABLE')
        self.assertIn('NOT_BEHAVIOR_PROOF',row['availability']['qualification'])
        self.assertEqual(state,before);self.assertFalse(agenda.closure(state)['ready'])

    def test_diagnostic_basis_changes_with_candidate_and_source_pins(self):
        state=self.candidate();first=self.selected(state)['availability']
        changes=state['artifacts']['code']['value']['changes']
        changes[0]['content']=CODE+'\n__all__ = ["double"]\n'
        second=self.selected(state)['availability']
        self.assertNotEqual(first['candidate_changes_digest'],second['candidate_changes_digest'])
        self.assertEqual(first['source_pins_digest'],second['source_pins_digest'])
        (self.root/'README.md').write_text('Original documentation\n',encoding='utf-8')
        operation={'capability':'source.read','arguments':{'path':'README.md'}}
        self.tools.run(state,operation)
        third=self.selected(state)['availability']
        self.assertNotEqual(second['source_pins_digest'],third['source_pins_digest'])
        self.assertEqual(second['candidate_changes_digest'],third['candidate_changes_digest'])
        self.assertEqual(third['contract_digest'],digest(python.CONTRACT))

    def test_unavailable_verify_preserves_same_scope_diagnostics_without_samples_or_receipts(self):
        state=self.candidate(CODE+'\n__all__ = ["double"]\n');row=self.selected(state)
        changes=[{**item,'expected_sha256':state['candidate_source_bases']['code'][item['path']]}
            for item in state['artifacts']['code']['value']['changes']]
        config={'path':PATH,'function':'double','cases':[
            {'id':'proof','args':[3],'predicate':{'op':'equals','value':6}}]}
        with patch.object(python,'verify',side_effect=AssertionError('unavailable observer must not run')) as verify:
            value=owners.verify(state,self.source,changes,python.POLICY,config)
        verify.assert_not_called();self.assertEqual(value['status'],'UNAVAILABLE')
        self.assertEqual(value['availability'],row['availability'])
        self.assertEqual(value['findings'],[row['availability']['reason']])
        self.assertNotIn('behavior_receipts',state);self.assertNotIn('cases',value)
        self.assertFalse(agenda.closure(state)['ready'])

    def test_legacy_provider_reports_only_declared_scope_without_invented_code_analysis(self):
        code='x = 1\n';pin=sha256(code.encode()).hexdigest()
        run={'source_baseline':{'logic.py':code},'source_pins':[{'path':'logic.py','sha256':pin}],
            'candidate_changes':[]}
        entry={'description':{'policy':'legacy'},'supports':lambda run:False}
        metadata=owners._availability(entry,run)
        self.assertEqual(metadata['status'],'UNAVAILABLE')
        self.assertEqual(metadata['reason'],'CHECKER_REQUIRES_ITS_DECLARED_PINNED_SOURCE_SCOPE')
        self.assertEqual(metadata['diagnostics'],[])
        entry['supports']=lambda run:True
        self.assertEqual(owners._availability(entry,run)['status'],'AVAILABLE')

    def test_new_file_limit_is_reported_before_unsupported_legacy_checker_is_called(self):
        entry={'description':{'policy':'legacy'},'supports':lambda run:(_ for _ in ()).throw(
            AssertionError('unsupported creation scope was evaluated'))}
        run={'source_pins':[{'path':PATH,'sha256':None}],'candidate_changes':[
            {'path':PATH,'expected_sha256':None,'content':CODE}]}
        metadata=owners._availability(entry,run)
        self.assertEqual(metadata['status'],'UNAVAILABLE')
        self.assertEqual(metadata['reason'],'CHECKER_DOES_NOT_COVER_NEW_FILE_CREATION')

    def test_excluded_path_is_rejected_lexically_before_any_source_owner_read_or_metadata(self):
        class UnreadableOwner:
            def read(self,*args,**kwargs):raise AssertionError('excluded source read')
            def _path(self,*args,**kwargs):raise AssertionError('excluded source metadata')
        state={'source_pins':{'TESTS/FIXTURES/AUTOMATIC_CONTEXT_R16_7_5.HTML':'never-read'}}
        with self.assertRaises(ValueError):owners.discover(state,UnreadableOwner())

    def test_invalid_owner_diagnostic_is_rejected_without_silent_availability_promotion(self):
        entry={'description':{'policy':'invalid'},'supports_new_files':True,
            'support_diagnostic':lambda run:{'status':'PASS','reason':'claimed','diagnostics':[]}}
        with self.assertRaisesRegex(ValueError,'SUPPORT_DIAGNOSTIC_CONTRACT'):
            owners._availability(entry,{'source_pins':[],'candidate_changes':[]})


if __name__=='__main__':unittest.main()
