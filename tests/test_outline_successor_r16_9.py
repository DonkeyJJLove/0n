"""A stopped LOCAL outline can contribute needs, never activation, to a new scope."""
from copy import deepcopy
import unittest
import test_development_r16_8_coordination as fixture
from lion_studio.development_coordination import prepare_coordination,precursor,retained_selection,source_requirements
from lion_studio.store import ConflictError


class OutlineSuccessorTests(unittest.TestCase):
    owner=fixture.CoordinationTests.owner
    body=fixture.CoordinationTests.body
    projected=fixture.CoordinationTests.projected
    save_waiting=fixture.CoordinationTests.save_waiting

    def test_stopped_outline_new_required_range_has_new_generation_without_activation(self):
        for state in ['OUTLINE_BLOCKED','OUTLINE_OUTCOME_UNKNOWN']:
            with self.subTest(state=state):
                owner=self.owner();old=self.save_waiting(owner,[{'kind':'READ_RANGE','path':'core.py',
                    'start_line':40,'end_line':50,'reason':'Brakuje wymaganej funkcji.'}])
                old['state']=state;old['operator_activation']={'event':'OLD_EXPLICIT_START'}
                old['task_outline']={'qualification':'OLD_PROPOSAL'}
                owner.registry.records['root']=deepcopy(old);before=deepcopy(owner.registry.records)
                body=self.body('next',predecessor_id='root')
                coord=prepare_coordination(owner,body,old['source_pins'],[self.projected(owner,40,50)])
                self.assertEqual(coord['state'],'READY');self.assertEqual(coord['generation'],2)
                self.assertEqual(coord['predecessor_id'],'root');self.assertNotIn('operator_activation',coord)
                self.assertNotIn('task_outline',coord);self.assertEqual(owner.registry.records,before)
                with self.assertRaisesRegex(ConflictError,'REQUIRED_SOURCE_DROPPED'):
                    retained_selection(owner,{**body,'source_selection':[]},[])

    def test_stopped_outline_repeated_input_is_still_deferred_and_active_outline_is_not_successor(self):
        owner=self.owner();old=self.save_waiting(owner,[{'kind':'READ_RANGE','path':'core.py',
            'start_line':40,'end_line':50,'reason':'Wymagany zakres.'}])
        old['state']='OUTLINE_BLOCKED';owner.registry.records['root']=deepcopy(old)
        body=self.body('next',predecessor_id='root')
        result=prepare_coordination(owner,body,old['source_pins'],[self.projected(owner)])
        self.assertEqual(result['state'],'DEFERRED');self.assertEqual(result['defer']['reason'],'NO_NEW_EVIDENCE')
        for state in ['LOCAL_OUTLINE_RUNNING','OUTLINE_READY']:
            owner.registry.records['root']['state']=state
            with self.assertRaisesRegex(ConflictError,'PREDECESSOR_NOT_TERMINAL'):precursor(owner,body)

    def test_explicitly_cancelled_outline_retains_model_needs_without_inheriting_activation(self):
        owner=self.owner();old=self.save_waiting(owner,[{'kind':'READ_RANGE','path':'core.py',
            'start_line':40,'end_line':50,'reason':'Lokalny analityk potrzebuje funkcji.'}])
        old['task_outline']={'normalized_needs':deepcopy(old['needs'])}
        old['coordination']['needs']=[];old['needs']=[];old['state']='CANCELLED'
        owner.registry.records['root']=deepcopy(old);body=self.body('next',predecessor_id='root')
        required=source_requirements(owner,body)
        self.assertEqual([(n['path'],n['start_line'],n['end_line']) for n in required],[('core.py',40,50)])
        result=prepare_coordination(owner,body,old['source_pins'],[self.projected(owner,40,50)])
        self.assertEqual(result['state'],'READY');self.assertEqual(result['generation'],2)
        self.assertNotIn('operator_activation',result);self.assertEqual(owner.registry.records['root'],old)


if __name__=='__main__':unittest.main()
