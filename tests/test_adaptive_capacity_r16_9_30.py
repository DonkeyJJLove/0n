import unittest
from copy import deepcopy

from lion_studio.local_model_capacity import adaptive_capacity_budget, capacity_budget


class AdaptiveCapacityTests(unittest.TestCase):
    def listing(self):
        return {'data':[{'id':'local','owned_by':'llamacpp','meta':{'n_ctx':8192}}]}

    def measure(self, medium=6826, low=5000, requested=3072):
        calls=[];messages=[{'role':'user','content':'complete immutable input'}]
        format={'type':'json_schema','json_schema':{'schema':{'type':'object'}}}
        original=deepcopy(messages)
        def request(service,path,data):
            self.assertEqual(service,'local_model');calls.append((path,deepcopy(data)))
            self.assertNotIn(path,('/v1/chat/completions','/completion'))
            if path=='/apply-template':
                self.assertEqual(data['messages'],original)
                self.assertEqual(data['model'],'local')
                self.assertEqual(data['response_format'],format)
                return {'prompt':data['reasoning_effort']}
            self.assertEqual(path,'/tokenize')
            self.assertFalse(data['add_special']);self.assertTrue(data['parse_special'])
            return {'tokens':[1]*(medium if data['content']=='medium' else low)}
        value=adaptive_capacity_budget(self.listing(),'local',messages,requested,request,response_format=format)
        self.assertEqual(messages,original)
        return value,calls

    def test_known_small_medium_budget_selects_measured_low_before_generation(self):
        (tokens,receipt,effort),calls=self.measure()
        self.assertEqual(effort,'low');self.assertEqual(tokens,3072)
        self.assertEqual(receipt['initial_medium_measurement']['effective_output_tokens'],1302)
        self.assertEqual(receipt['effective_output_tokens'],3072)
        self.assertEqual(receipt['requested_reasoning_effort'],'adaptive')
        self.assertEqual(receipt['effective_reasoning_effort'],'low')
        self.assertEqual([row[1]['reasoning_effort'] for row in calls if row[0]=='/apply-template'],['medium','low'])
        self.assertEqual(len(calls),4)

    def test_medium_retained_when_exact_measured_effective_budget_reaches_threshold(self):
        (tokens,receipt,effort),calls=self.measure(medium=6080)
        self.assertEqual(effort,'medium');self.assertEqual(tokens,2048)
        self.assertEqual(receipt['reasoning_effort_policy_threshold_tokens'],2048)
        self.assertEqual(len(calls),2)

    def test_requested_below_threshold_selects_low_even_if_medium_has_space(self):
        (tokens,receipt,effort),calls=self.measure(medium=1000,requested=1024)
        self.assertEqual(effort,'low');self.assertEqual(tokens,1024)
        self.assertEqual(len(calls),4)

    def test_effective_budget_and_context_are_not_enlarged(self):
        (tokens,receipt,effort),_=self.measure(low=6800)
        self.assertEqual(effort,'low');self.assertEqual(tokens,1328)
        self.assertEqual(receipt['context_tokens'],8192)
        self.assertEqual(receipt['requested_output_tokens'],3072)
        self.assertEqual(receipt['input_tokens']+tokens+receipt['reserve_tokens'],8192)

    def test_medium_context_exhaustion_can_measure_low_without_generation(self):
        (tokens,receipt,effort),calls=self.measure(medium=7900)
        self.assertEqual(effort,'low');self.assertEqual(tokens,3072)
        self.assertEqual(receipt['initial_medium_measurement']['status'],'CONTEXT_EXHAUSTED')
        self.assertEqual(len(calls),4)

    def test_both_context_exhausted_stop_before_generation(self):
        with self.assertRaisesRegex(ValueError,'CONTEXT_EXHAUSTED'):
            self.measure(medium=7900,low=7900)

    def test_unobserved_provider_selects_low_and_retains_honest_observation_fact(self):
        value=adaptive_capacity_budget({'data':[{'id':'local'}]},'local',[],3072,
            lambda *args:self.fail('undeclared provider measurement must not be invented'))
        tokens,receipt,effort=value
        self.assertEqual(effort,'low');self.assertEqual(tokens,3072)
        self.assertEqual(receipt['status'],'NOT_OBSERVED')
        self.assertEqual(receipt['initial_medium_measurement']['status'],'NOT_OBSERVED')

    def test_malformed_declared_capacity_does_not_silently_fallback(self):
        calls=[]
        def request(service,path,data):
            calls.append(path);return {'prompt':'exact'} if path=='/apply-template' else {'tokens':'invalid'}
        with self.assertRaisesRegex(ValueError,'CAPACITY_UNAVAILABLE'):
            adaptive_capacity_budget(self.listing(),'local',[],3072,request)
        self.assertEqual(calls,['/apply-template','/tokenize'])

    def test_legacy_low_and_medium_measurements_have_no_adaptive_policy(self):
        for effort in ('low','medium'):
            calls=[]
            def request(service,path,data):
                calls.append((path,data))
                if path=='/apply-template':
                    self.assertEqual(data['reasoning_effort'],effort);return {'prompt':'exact'}
                return {'tokens':[1]*6826}
            tokens,receipt=capacity_budget(self.listing(),'local',[],3072,request,reasoning_effort=effort)
            self.assertEqual(tokens,1302);self.assertNotIn('reasoning_effort_policy',receipt)
            self.assertEqual(len(calls),2)


if __name__=='__main__':unittest.main()
