"""Exact profile migration retains old bytes and rejects custom identities."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import hashlib,json,unittest
from lion_studio import runtime_bootstrap as runtime,canonical_runtime as canonical

ROOT=Path(__file__).resolve().parents[1]

class ResponseProfileTests(unittest.TestCase):
    def templates(self):
        old=ROOT/runtime.KNOWN_R114_PREDECESSOR[0]
        self.assertEqual(hashlib.sha256(old.read_bytes()).hexdigest(),runtime.KNOWN_R114_PREDECESSOR[1])
        return json.loads(old.read_text(encoding='utf-8')),json.loads((ROOT/canonical.TEMPLATE).read_text(encoding='utf-8'))
    def test_new_template_pin_and_all_changed_imports_match_candidate_bytes(self):
        _,new=self.templates();self.assertEqual(canonical._template(ROOT),new)
        checked=[]
        for service in new['services']:
            for item in service.get('start',{}).get('source_manifest',[]):
                file=ROOT/item['path']
                if file.exists():
                    self.assertEqual(hashlib.sha256(file.read_bytes()).hexdigest(),item['sha256'],item['path']);checked.append(item['path'])
        self.assertIn('src/lion_studio/runtime_bootstrap.py',checked)
        self.assertIn('tools/browser_bridge/exact-relay.cjs',checked)
    def test_original_exact_owner_profile_migrates_but_custom_profile_is_refused(self):
        old,new=self.templates()
        # Preserve capture semantics while keeping this test independent of
        # the operator token, DPAPI, interpreter and configured services.
        with patch.object(runtime,'_captured_profile',side_effect=lambda value,*_:value):
            self.assertTrue(runtime._known_predecessor_matches(old,ROOT/'workspace',ROOT,new))
            changed=deepcopy(old);changed['autostart']['service_ids'].append('foreign')
            self.assertFalse(runtime._known_predecessor_matches(changed,ROOT/'workspace',ROOT,new))
            changed=deepcopy(old);changed['owner_identity']['id']='FOREIGN'
            self.assertFalse(runtime._known_predecessor_matches(changed,ROOT/'workspace',ROOT,new))

if __name__=='__main__':unittest.main()
