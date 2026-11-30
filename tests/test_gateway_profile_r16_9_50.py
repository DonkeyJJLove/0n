"""The actual gateway wrapper must be admitted with its current source pins."""
from hashlib import sha256
import json
from pathlib import Path
import unittest
from lion_studio import canonical_runtime as runtime, runtime_bootstrap as bootstrap

ROOT=Path(__file__).resolve().parents[1]


class GatewayProfileTests(unittest.TestCase):
    def test_current_template_binds_lease_aware_gateway_and_all_declared_source_bytes(self):
        template=runtime._template(ROOT)
        gateway=next(r for r in template['services'] if r['id']=='gateway')
        self.assertEqual(gateway['health_equals']['store_observation_revision'],'SAME_OWNER_THREAD_LEASE_V1')
        start=gateway['start']
        self.assertEqual(start['script_sha256'],sha256((ROOT/'tools/runtime_gateway.py').read_bytes()).hexdigest())
        for entry in start['source_manifest']:
            self.assertNotEqual(entry['path'].casefold(),'tests/fixtures/automatic_context_r16_7_5.html')
            self.assertEqual(entry['sha256'],sha256((ROOT/entry['path']).read_bytes()).hexdigest(),entry['path'])
    def test_predecessor_remains_exact_and_requires_explicit_recognized_migration(self):
        relative,pin=bootstrap.KNOWN_R16_9_50_PREDECESSOR
        raw=(ROOT/relative).read_bytes();self.assertEqual(sha256(raw).hexdigest(),pin)
        previous=json.loads(raw);gateway=next(r for r in previous['services'] if r['id']=='gateway')
        self.assertNotIn('store_observation_revision',gateway['health_equals'])
        self.assertNotEqual(gateway['start']['script_sha256'],sha256((ROOT/'tools/runtime_gateway.py').read_bytes()).hexdigest())


if __name__=='__main__':unittest.main()
