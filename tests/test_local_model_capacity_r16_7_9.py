import unittest
from lion_studio.local_model_capacity import capacity_budget

class CapacityTests(unittest.TestCase):
    def measure(self,n,context=4096):
        calls=[]
        def request(service,path,data):
            calls.append(path)
            if path=='/apply-template':
                self.assertIs(data['add_generation_prompt'],True)
                self.assertEqual(data['reasoning_effort'],'low')
            return {'prompt':'rendered exact chat'} if path=='/apply-template' else {'tokens':[1]*n}
        result=capacity_budget({'data':[{'id':'local','owned_by':'llamacpp','meta':{'n_ctx':context,'n_ctx_train':131072}}]},'local',[{'role':'user','content':'prompt'}],2048,request,reasoning_effort='low')
        return result,calls
    def test_real_incident_budget_caps_output_without_truncating_input(self):
        (limit,receipt),calls=self.measure(2591)
        self.assertEqual(limit,1441);self.assertEqual(receipt['input_tokens'],2591)
        self.assertEqual(calls,['/apply-template','/tokenize'])
        self.assertEqual(receipt['input_tokens']+limit+receipt['reserve_tokens'],4096)
    def test_too_little_space_stops_before_inference(self):
        with self.assertRaisesRegex(ValueError,'CONTEXT_EXHAUSTED'):self.measure(3600)
    def test_other_provider_is_not_claimed_measured(self):
        limit,receipt=capacity_budget({'data':[{'id':'local'}]},'local',[],2048,lambda *args:self.fail('unexpected provider request'))
        self.assertEqual(limit,2048);self.assertEqual(receipt['status'],'NOT_OBSERVED')

if __name__=='__main__':unittest.main()
