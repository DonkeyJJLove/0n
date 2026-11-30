"""A failed inference preserves bounded measurements without provider payloads."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from lion_studio.development_worker import invoke_worker


class WorkerNoFinalTests(unittest.TestCase):
    def setUp(self):
        self.run={'local_runtime_binding':{'binding_digest':'b'*64,'local_model_url':'http://127.0.0.1:8772'}}
        self.calls=[]

    def invoke(self,value,run=None):
        def dispatch(operation,arguments):
            self.calls.append((operation,arguments))
            return {'result':value}
        with patch('lion_studio.development_worker.worker_prompt',return_value='bounded LPCL prompt'):
            return invoke_worker(dispatch,None,run or self.run,{})

    def failure(self,value,run=None):
        with self.assertRaises(ValueError) as caught:self.invoke(value,run)
        reason=str(caught.exception)
        prefix='DEVELOPMENT_LOCAL_NO_FINAL_TEXT: '
        self.assertTrue(reason.startswith(prefix),reason)
        self.assertLessEqual(len(reason),1000)
        return reason,json.loads(reason[len(prefix):])

    def test_failure_preserves_capacity_usage_and_request_hash_without_model_payload(self):
        capacity={'input_tokens':2591,'context_tokens':4096,'requested_output_tokens':4096,
            'effective_output_tokens':1441,'reserve_tokens':64}
        value={'status':'NO_FINAL_TEXT','finish_reason':'length',
            'runtime_model_receipt':{'request_payload_sha256':'a'*64,
                'local_capacity':{**capacity,'qualification':'PRIVATE-PROVIDER-PAYLOAD'},'endpoint':'PRIVATE-PROVIDER-PAYLOAD'},
            'usage':{'prompt_tokens':2591,'completion_tokens':1441,'total_tokens':4032,
                'completion_tokens_details':{'reasoning_tokens':1400},'reasoning_content':'PRIVATE-PROVIDER-PAYLOAD'},
            'answer':'PRIVATE-PROVIDER-PAYLOAD','reasoning_content':'PRIVATE-PROVIDER-PAYLOAD',
            'result':{'message':'PRIVATE-PROVIDER-PAYLOAD'}}
        reason,details=self.failure(value)
        self.assertEqual(details,{'finish_reason':'length','local_capacity':capacity,
            'usage':{'prompt_tokens':2591,'completion_tokens':1441,'total_tokens':4032},'request_payload_sha256':'a'*64})
        self.assertNotIn('PRIVATE-PROVIDER-PAYLOAD',reason)
        self.assertNotIn('reasoning',reason)
        self.assertEqual(self.calls[0][1]['max_tokens'],2048)
        self.assertNotIn('reasoning_effort',self.calls[0][1])

    def test_untrusted_shapes_invalid_hash_and_nonfinite_or_unbounded_counts_are_omitted(self):
        value={'status':'NO_FINAL_TEXT','finish_reason':{'private':'do not serialize'},
            'runtime_model_receipt':{'request_payload_sha256':'not-a-hash','local_capacity':{
                'input_tokens':True,'context_tokens':-1,'requested_output_tokens':10**1000,
                'effective_output_tokens':'123','reserve_tokens':64}},
            'usage':{'prompt_tokens':float('nan'),'completion_tokens':float('inf'),'total_tokens':False}}
        reason,details=self.failure(value)
        self.assertEqual(details,{'finish_reason':None,'local_capacity':{'reserve_tokens':64},'usage':{}})
        self.assertNotIn('private',reason)
        self.assertNotIn('NaN',reason)
        self.assertNotIn('Infinity',reason)
        _,details=self.failure({'status':'NO_FINAL_TEXT','runtime_model_receipt':[],'usage':[]})
        self.assertEqual(details,{'finish_reason':None})

    def test_maximum_diagnostic_remains_complete_bounded_json_and_v2_controls_survive(self):
        capacity={k:10**12 for k in ('input_tokens','context_tokens','requested_output_tokens','effective_output_tokens','reserve_tokens')}
        value={'status':'NO_FINAL_TEXT','finish_reason':'\x00'*128,
            'runtime_model_receipt':{'request_payload_sha256':'A'*64,'local_capacity':capacity},
            'usage':{k:999999999999.9999 for k in ('prompt_tokens','completion_tokens','total_tokens')}}
        run=deepcopy(self.run);run.update(model_output_tokens=4096,model_reasoning_effort='low')
        _,details=self.failure(value,run)
        self.assertEqual(details['finish_reason'],'\x00'*64)
        self.assertEqual(details['local_capacity'],capacity)
        self.assertEqual(details['request_payload_sha256'],'A'*64)
        self.assertEqual(self.calls[0][1]['max_tokens'],4096)
        self.assertEqual(self.calls[0][1]['reasoning_effort'],'low')

    def test_completed_result_still_requires_bound_inference_receipt(self):
        with self.assertRaisesRegex(ValueError,'DEVELOPMENT_LOCAL_MODEL_RECEIPT_REQUIRED'):
            self.invoke({'status':'COMPLETED','provider':'local_model','answer':'{}'})


if __name__=='__main__':unittest.main()
