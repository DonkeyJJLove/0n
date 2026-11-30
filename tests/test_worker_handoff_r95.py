"""Explicit recipient input and finite pre-dispatch provider alternatives."""
from copy import deepcopy
from unittest.mock import Mock,patch
import unittest
from lion_studio import problem_worker as worker,problem_worker_handoff as handoff
from lion_studio import problem_generation as generation,problem_context as context
from lion_studio.store import digest,canonical
import test_problem_worker_context_scope_r16_9_50 as scope


class HandoffTests(unittest.TestCase):
    def fixture(self):
        helper=scope.WorkerContextScopeTests('runTest');self.addCleanup(helper.doCleanups)
        return helper.source_case()
    def operation(self,fallbacks=None):
        args={'artifact_id':'implementation','obligation_id':'js','provider':'SAAS',
            'task':'Construct the bounded script using the explicit reference.',
            'sources':[{'path':'a.js','selection':'CURRENT_FILE'}],'completion':'CONTINUE'}
        if fallbacks is not None:args['provider_fallbacks']=fallbacks
        return {'capability':'source.worker','arguments':args,'role':'Worker'}
    def test_dependency_reference_has_exact_readonly_bytes_and_no_capture_widening(self):
        h,service,_,state,texts=self.fixture();work=state['goal_agenda']['obligations'][0]
        work['depends_on']=['reference'];state['goal_agenda']['obligations'].append(
            {'id':'reference','kind':'SOURCE','target':'b.css','description':'Reference style'})
        before=deepcopy(state);choices=handoff.references(state,work);self.assertEqual(len(choices),1)
        self.assertEqual(context.read(state,{'pointer':choices[0]['context_ref'],'limit':1000})['value'],texts['b.css'])
        op=self.operation();binding=worker.capture(state,op,h.owner.source);original=deepcopy(binding)
        data=worker.task_data(state,op,binding)
        self.assertEqual(data['unread_reference_inputs']['paths'],['b.css'])
        self.assertEqual(binding,original)
        op['arguments']['context_refs']=[choices[0]['context_ref']]
        binding=worker.capture(state,op,h.owner.source);data=worker.task_data(state,op,binding)
        self.assertNotIn('unread_reference_inputs',data)
        self.assertEqual([f['path']for f in binding['files']],['a.js'])
        self.assertEqual(data['refs'][choices[0]['context_ref']],texts['b.css'])
        self.assertEqual(state,before)
    def test_stale_reference_is_not_offered_as_recipient_knowledge(self):
        _,_,_,state,_=self.fixture();work=state['goal_agenda']['obligations'][0]
        work['depends_on']=['reference'];state['goal_agenda']['obligations'].append({'id':'reference','kind':'SOURCE','target':'b.css'})
        state['source_pins']['b.css']='f'*64
        self.assertEqual(handoff.references(state,work),[])
        self.assertEqual(handoff.index(state)['js']['reference_sources'],['b.css'])
    def test_provider_alternative_requires_explicit_typed_permission(self):
        self.assertEqual(handoff.provider_order({'provider':'SAAS'}),['SAAS'])
        self.assertEqual(handoff.provider_order({'provider':'SAAS','provider_fallbacks':['LOCAL']}),['SAAS','LOCAL'])
        for value in ('LOCAL',['SAAS'],['LOCAL','SAAS'],[None],[True],{}):
            with self.subTest(value=value),self.assertRaises(ValueError):
                handoff.provider_order({'provider':'SAAS','provider_fallbacks':value})
    def test_only_predispatch_input_refusal_allows_the_authorized_alternative(self):
        for failure,allowed,wanted in [('INPUT_BUDGET',True,2),('INPUT_BUDGET',False,1),
                ('CANONICAL_CONNECTION_BLOCKED',True,1),('OUTCOME_UNKNOWN',True,1),('TIMEOUT',True,1)]:
            with self.subTest(failure=failure,allowed=allowed):
                _,service,models,state,_=self.fixture();state['pending']=self.operation(['LOCAL']if allowed else None)
                dispatched=[]
                def prepare(run,**kwargs):
                    dispatched.append(deepcopy(kwargs))
                    return {'id':'prepared-'+str(len(dispatched)),'provider':kwargs['provider'],
                        **({'admission_failure':{'status':failure}}if len(dispatched)==1 else{})}
                with patch.object(service,'_new_call',side_effect=prepare),patch.object(service,'_event'):
                    call=service._prepare_call(state)
                self.assertEqual(len(dispatched),wanted);self.assertEqual(models.calls,[])
                if wanted==2:
                    self.assertEqual([d['provider']for d in dispatched],['SAAS','LOCAL'])
                    self.assertEqual(dispatched[0]['data'],dispatched[1]['data'])
                    self.assertEqual(call['provider_routing']['input_digest'],digest(dispatched[0]['data']))
                    self.assertEqual(call['recipient_input_manifest']['work_id'],'js')
                else:self.assertNotIn('provider_routing',call)
