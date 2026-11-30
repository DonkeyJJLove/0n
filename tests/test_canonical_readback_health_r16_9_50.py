"""A pending transport must expose a failed observation and recover by read."""
import unittest
from unittest.mock import patch
import test_canonical_saas_r16_1 as canonical


class CanonicalReadbackHealthTests(unittest.TestCase):
    def test_failed_transcript_read_is_visible_and_successful_read_clears_it_without_resend(self):
        fixture=canonical.CanonicalSaaSR16_1Tests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        plan=fixture.plan('readback-observation');fixture.execute(plan)
        fixture.wait(lambda:fixture.owner.count('runtime.conversations.dispatch')==1)
        fixture.broker.close()
        original=fixture.hub.invoke
        def unavailable(operation,arguments):
            if operation=='runtime.conversations.messages':raise ValueError('RUNTIME_UNAVAILABLE:gateway')
            return original(operation,arguments)
        with patch.object(fixture.hub,'invoke',side_effect=unavailable):
            value=fixture.broker.get(plan['id'])
        self.assertEqual(value['canonical_readback_status'],'UNAVAILABLE')
        self.assertEqual(value['canonical_observation_error']['code'],'RUNTIME_UNAVAILABLE')
        self.assertEqual(value['error'],value['canonical_observation_error'])
        self.assertNotEqual(value['state'],'DELIVERED')
        value=fixture.broker.get(plan['id'])
        self.assertEqual(value['canonical_readback_status'],'OBSERVED')
        self.assertIsNone(value['canonical_observation_error'])
        fixture.owner.answer='Only the exact canonical response completes this request.'
        result=fixture.broker.get(plan['id'])
        self.assertEqual(result['state'],'DELIVERED')
        self.assertEqual(result['canonical_readback_status'],'OBSERVED')
        self.assertIsNone(result['canonical_observation_error'])
        self.assertEqual(fixture.owner.count('runtime.conversations.chat'),1)
        self.assertEqual(fixture.owner.count('runtime.conversations.dispatch'),1)

    def test_structured_owner_503_is_reported_without_copying_untrusted_detail(self):
        from lion_studio.communication_hub import _safe_error
        value=_safe_error(ValueError('RUNTIME_HTTP_503:gateway:STUDIO_CANONICAL_THREAD_STORE_UNAVAILABLE'))
        self.assertEqual(value['owner_error'],'STUDIO_CANONICAL_THREAD_STORE_UNAVAILABLE')
        value=_safe_error(ValueError('RUNTIME_HTTP_503:gateway:SECRET_CONTROLLED'))
        self.assertEqual(value['code'],'RUNTIME_HTTP_503');self.assertNotIn('owner_error',value)
        self.assertNotIn('SECRET_CONTROLLED',str(value))


if __name__=='__main__':unittest.main()
