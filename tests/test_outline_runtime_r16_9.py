"""The local outline uses its own system role at the real loopback HTTP boundary."""
import unittest
import test_runtime_bridge as fixture
from lion_studio.runtime_bridge import LOCAL_OUTLINE_SYSTEM,RuntimeBridgeError


class OutlineRuntimeTests(unittest.TestCase):
    setUp=fixture.RuntimeBridgeTests.setUp
    tearDown=fixture.RuntimeBridgeTests.tearDown

    def test_outline_role_and_receipt_preserve_bound_local_model(self):
        result=self.bridge.invoke_model({'provider':'local_model','message':'LPCL/1.2\nZarys oryginalnego zadania',
            'max_tokens':2048,'reasoning_effort':'low','response_format':'json_object','instruction_profile':'LOCAL_TASK_OUTLINE_V1'})
        posts=[row for row in self.requests if row[0]=='POST' and row[1]=='/v1/chat/completions']
        self.assertEqual(len(posts),1)
        payload=posts[0][2]
        self.assertEqual(payload['messages'][0],{'role':'system','content':LOCAL_OUTLINE_SYSTEM})
        self.assertEqual(payload['messages'][-1]['content'],'LPCL/1.2\nZarys oryginalnego zadania')
        self.assertEqual(payload['reasoning_effort'],'low')
        self.assertEqual(payload['response_format'],{'type':'json_object'})
        self.assertEqual(result['runtime_model_receipt']['instruction_profile'],'LOCAL_TASK_OUTLINE_V1')
        self.assertEqual(result['runtime_model_receipt']['requested_recipient'],'local_model')
        self.assertEqual(result['runtime_model_receipt']['upstream_model'],'fixture-model')
        self.assertFalse(result['runtime_model_receipt']['saas_delivery_observed'])

    def test_outline_role_cannot_route_through_unspecified_gateway_or_accept_truncation(self):
        with self.assertRaisesRegex(ValueError,'GATEWAY_SELECTS_CONFIGURED_MODEL'):
            self.bridge.invoke_model({'provider':'gateway','message':'goal','instruction_profile':'LOCAL_TASK_OUTLINE_V1'})
        self.assertFalse(self.requests)
        self.finish_reason='length'
        result=self.bridge.invoke_model({'provider':'local_model','message':'goal','max_tokens':2048,
            'response_format':'json_object','instruction_profile':'LOCAL_TASK_OUTLINE_V1'})
        self.assertEqual(result['status'],'TRUNCATED')
        self.assertEqual(result['reason'],'RUNTIME_MODEL_OUTPUT_TRUNCATED')
        self.assertEqual(sum(r[0]=='POST' and r[1]=='/v1/chat/completions' for r in self.requests),1)


if __name__=='__main__':unittest.main()
