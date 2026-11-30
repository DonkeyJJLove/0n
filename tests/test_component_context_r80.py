"""Semantic component discovery uses frozen owner declarations, not filenames."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from lion_studio import problem_component_context as components
from lion_studio import problem_context as context,problem_generation as generation
from lion_studio import problem_kernel as kernel
from lion_studio.self_model import SelfModel,load_component_catalog
from lion_studio.store import digest,canonical
import test_problem_loop_r16_9_24 as fixtures


class ComponentContextTests(unittest.TestCase):
    def owner(self, *, production_catalog=False):
        host=fixtures.ProblemLoopTests('runTest');host.setUp();self.addCleanup(host.doCleanups)
        if production_catalog:
            model=SelfModel(host.workspace,host.root,host.owner.registry)
        else:
            declaration=load_component_catalog()
            template=deepcopy(declaration['items'][0])
            target={**template,'component_id':'ui:test.target','name':'Target panel','role':'Controls target',
                'parent_component_id':None,'selectors':['#target'],'anchor':'#target',
                'source_refs':[{'path':'target.css','role':'implementation'}]}
            reference={**template,'component_id':'ui:test.reference','name':'Reference panel','role':'Existing style reference',
                'parent_component_id':None,'selectors':['#reference'],'anchor':'#reference',
                'source_refs':[{'path':'reference.css','role':'implementation'}]}
            declaration['items']=[target,reference]
            catalog_path=host.workspace/'owner-catalog.json'
            catalog_path.write_text(json.dumps(declaration),encoding='utf-8')
            (host.root/'target.css').write_bytes(b'#target { color: red; }\n')
            (host.root/'reference.css').write_bytes(b'#reference { color: blue; }\n')
            model=SelfModel(host.workspace,host.root,host.owner.registry,catalog_path=catalog_path)
        host.owner.model=model
        return host,model

    def test_real_catalog_reveals_named_reference_and_its_exact_declared_sources(self):
        host,model=self.owner(production_catalog=True)
        with patch.object(model,'catalog',wraps=model.catalog) as read:
            with patch.object(host.owner.source,'read',side_effect=AssertionError('No source body acquisition')):
                value=components.snapshot(host.owner,generation.POLICY,{'kind':'UI_COMPONENT','id':'ui:scene.controls'})
            read.assert_called_once_with()
        self.assertIn('ui:scene.compass\tKompas abstraktu',value['names'])
        self.assertIn('ui:scene.compass\tKompas abstraktu',value['nearby'])
        self.assertEqual(value['nearby_basis']['selection'],'SAME_DECLARED_PARENT')
        self.assertEqual(value['nearby_basis']['parent_component_id'],'ui:studio.scene')
        self.assertLess(len(value['nearby']),len(value['names']))
        actual=value['components']['ui:scene.compass']
        owner=next(row for row in model.catalog()['items'] if row['component_id']=='ui:scene.compass')
        self.assertEqual(actual['selectors'],owner['selectors'])
        self.assertEqual(actual['source_refs'],owner['source_refs'])
        self.assertEqual(actual['definition_digest'],owner['definition_digest'])
        self.assertIn('src/lion_studio/web/scene-clarity.css',[row['path'] for row in actual['source_refs']])
        self.assertEqual(value['authority_effect'],'NONE');self.assertIn('UNREAD',value['qualification'])
        # Fits alongside a context of the measured incident's order of size;
        # the full catalog and duplicate full definitions are not inlined.
        kernel.strict_json({'existing':'x'*87000,'ui_component_index':value})
        self.assertLess(len(canonical(value).encode()),150000)

    def test_no_selection_non_ui_and_legacy_missions_do_not_acquire_a_directory(self):
        host,model=self.owner()
        for policy,reference in ((None,{'kind':'UI_COMPONENT'}),(generation.POLICY,None),
                (generation.POLICY,{'kind':'FUNCTIONAL_OBJECT'}),(generation.POLICY,{})):
            with self.subTest(policy=policy,reference=reference),patch.object(model,'catalog',
                    side_effect=AssertionError('No eligible UI generation mission')):
                self.assertIsNone(components.snapshot(host.owner,policy,reference))
        self.assertIsNone(components.pointer({'context':{}}))

    def test_retained_directory_is_immutable_after_owner_catalog_changes(self):
        host,model=self.owner()
        frozen=components.snapshot(host.owner,generation.POLICY,{'kind':'UI_COMPONENT','id':'ui:test.target'})
        state={'context':{'ui_component_index':frozen},'bound_subject':{'id':'selected-target','revision':7}}
        before=deepcopy(state)
        raw=json.loads(model._catalog_path.read_text(encoding='utf-8'))
        raw['items'][1]['name']='Changed future reference'
        model._catalog_path.write_text(json.dumps(raw),encoding='utf-8')
        next_snapshot=components.snapshot(host.owner,generation.POLICY,{'kind':'UI_COMPONENT','id':'ui:test.target'})
        self.assertNotEqual(next_snapshot['catalog_digest'],frozen['catalog_digest'])
        self.assertEqual(frozen['components']['ui:test.reference']['name'],'Reference panel')
        with patch.object(model,'catalog',side_effect=AssertionError('No live catalog refresh')):
            hint=components.pointer(state)
        self.assertEqual(hint['read'],'/input_context/ui_component_index/nearby')
        self.assertEqual(state,before)

    def test_owner_catalog_and_definition_digests_cannot_be_substituted(self):
        host,model=self.owner()
        for mutation in ('definition','catalog'):
            value=model.catalog()
            if mutation=='definition':value['items'][0]['name']='Forged owner row'
            else:value['catalog_digest']='0'*64
            with self.subTest(mutation=mutation),patch.object(model,'catalog',return_value=value):
                with self.assertRaisesRegex(ValueError,'DIGEST_CHANGED'):
                    components.snapshot(host.owner,generation.POLICY,{'kind':'UI_COMPONENT'})
        foreign=SimpleNamespace(root=host.root/'other',model=model)
        with self.assertRaisesRegex(ValueError,'SOURCE_ROOT_CHANGED'):
            components.snapshot(foreign,generation.POLICY,{'kind':'UI_COMPONENT'})

    def test_prepared_mission_binds_owner_index_and_keeps_client_prose_separate(self):
        host,model=self.owner();service=host.service([])
        model.subject({'kind':'UI_COMPONENT','id':'ui:test.target'})
        client={'ui_component_index':{'components':{'ui:fake':{'name':'Client invented catalog'}}}}
        value=service.prepare({'id':'component-directory','description':'Use the real named reference',
            'coordinator':'SAAS','acceptance_policy':'GOAL_OBLIGATIONS_V1',
            'planning_review_policy':'MODEL_PLAN_REVIEW_V1','coordination_policy':generation.POLICY,
            'ref':{'kind':'UI_COMPONENT','id':'ui:test.target'},'context':client})['run']
        snapshot=value['context']['ui_component_index']
        self.assertEqual(snapshot['catalog_digest'],model.catalog()['catalog_digest'])
        self.assertNotIn('ui:fake',snapshot['components'])
        self.assertEqual(value['context']['operator_context'],client)
        self.assertEqual(value['context_digest'],digest(value['context']))
        self.assertNotIn('reference.css',value['source_pins'])
        self.assertEqual(value['artifacts'],{});self.assertEqual(value['source_effect'],'NONE')
        self.assertFalse(value['goal_verified']);self.assertEqual(host.models.calls,[])
        selected=deepcopy(value['context']['selection'])
        names=context.read(value,{'pointer':components.ROOT+'/names','offset':0,'limit':1500})
        detail=context.read(value,{'pointer':components.ROOT+'/components/ui:test.reference'})
        self.assertIn('Reference panel',names['value'])
        self.assertEqual(detail['value']['source_refs'],[{'path':'reference.css','role':'implementation'}])
        self.assertEqual(value['context']['selection'],selected)
        self.assertEqual(value['reference']['id'],'ui:test.target')


if __name__=='__main__':unittest.main()
