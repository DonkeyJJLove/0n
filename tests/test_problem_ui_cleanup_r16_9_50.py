"""An observed browser result and temporary-workspace cleanup are distinct."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import problem_ui_verification as ui
from test_problem_ui_verification_r16_9_29 import configuration, observed, run


def locked():
    error=OSError('controlled Windows sharing violation')
    error.winerror=32
    return error


class BrowserCleanupTests(unittest.TestCase):
    def test_duplicate_assertion_diagnostic_identifies_the_exact_invalid_port(self):
        config=configuration();config['cases'][0]['assertions'].append(dict(config['cases'][0]['assertions'][0]))
        with self.assertRaisesRegex(ValueError,r'cases/0/assertions/1/id; duplicate within case'):
            ui.specification(config)
        config['cases'][0]['assertions'][1]['id']='another_assertion'
        self.assertEqual(ui.specification(config),config)

    def test_cleanup_lock_retains_validated_pass_and_fail_with_confirmed_owned_exit(self):
        original=tempfile.TemporaryDirectory
        class CleanupLock:
            def __enter__(self):
                self.temporary=original(prefix='controlled-ui-cleanup-')
                return self.temporary.__enter__()
            def __exit__(self,*args):
                self.temporary.__exit__(*args)
                raise locked()
        for status in ('PASS','FAIL'):
            def execute(stage,request):
                payload=json.loads((stage/'input.json').read_text('utf-8'))
                result=observed(payload)
                if status=='FAIL':
                    result['status']='FAIL';result['cases'][0].update(status='FAIL',reason='actual negative predicate')
                (stage/'result.json').write_text(json.dumps(result),encoding='utf-8')
                return {'request_digest':request,'private_lifetime_scope':True,'scope_kind':'WINDOWS_PRIVATE_JOB',
                    'stop_reason':'COMPLETED','engine_exit_code':0}
            with self.subTest(status=status),patch.object(ui,'provider',return_value={'id':ui.POLICY}),\
                    patch.object(ui,'check_currentness'),patch.object(ui,'_execute',side_effect=execute),\
                    patch.object(ui.tempfile,'TemporaryDirectory',side_effect=lambda **kw:CleanupLock()):
                result=ui.verify(run(),configuration())
            self.assertEqual(result['status'],status)
            self.assertEqual(result['workspace_cleanup']['status'],'DEFERRED')
            self.assertEqual(result['workspace_cleanup']['reason'],'WINDOWS_FILE_LOCK')
            self.assertEqual(result['cases'][0]['status'],status)

    def test_lock_before_observed_result_remains_unavailable(self):
        with patch.object(ui,'provider',return_value={'id':ui.POLICY}),patch.object(ui,'check_currentness'),\
                patch.object(ui,'_execute',side_effect=locked()):
            result=ui.verify(run(),configuration())
        self.assertEqual(result['status'],'UNAVAILABLE')
        self.assertEqual(result['cases'],[])
        self.assertNotIn('workspace_cleanup',result)


if __name__=='__main__':unittest.main()
