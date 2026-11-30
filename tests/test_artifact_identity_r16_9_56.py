"""Actual selection owner -> bound mission -> cognition/result/history identity."""
from copy import deepcopy
import json
from unittest import TestCase
from unittest.mock import patch

from lion_studio import problem_selection as selected, problem_kernel as kernel
from lion_studio.problem_solving import model_projection
from lion_studio.development_history import DevelopmentHistory
from lion_studio.model import normalize_workspace
from lion_studio.self_model import SelfModel, load_component_catalog, definition_id
from lion_studio.store import Store, ConflictError
from lion_studio.operational_spaces import OperationalSpaces
import test_problem_loop_r16_9_24 as f


class ArtifactIdentityTests(TestCase):
    def setUp(self):
        self.h=f.ProblemLoopTests('runTest');self.h.setUp();self.addCleanup(self.h.doCleanups)
        self.owner=self.h.owner
        catalog=load_component_catalog();catalog['items']=[item for item in catalog['items'] if item['component_id'] in {'ui:studio.shell','ui:studio.scene','ui:studio.inspector'}]
        self.catalog_path=self.h.root/'ui_components.json';self.catalog_path.write_text(json.dumps(catalog))
        for item in catalog['items']:
            for source in item['source_refs']:
                path=self.h.root/source['path'];path.parent.mkdir(parents=True,exist_ok=True);path.write_text('// Controlled source declaration\n')
        (self.h.root/'a.py').write_text('value = 1\n');(self.h.root/'b.py').write_text('other = 3\n')
        self.owner.model=SelfModel(self.h.workspace,self.h.root,self.owner.registry,catalog_path=self.catalog_path,store=Store(self.h.workspace))
        self.project=normalize_workspace({'project_id':'identity-project','name':'Identity project','revision':1,
            'artifacts':[{'id':'A','name':'Artifact A','revision':1,'sources':[{'path':'a.py'}]},
                         {'id':'B','name':'Artifact B','revision':1,'sources':[{'path':'b.py'}]}],
            'relations':[{'id':'A-B','source':{'artifact_id':'A'},'target':{'artifact_id':'B'},'kind':'related_to'}]})

    def request(self,id='A'):
        return {'ref':{'kind':'ARTIFACT','id':id,'revision':1,'project_id':self.project['project_id']},
            'context':{'project':deepcopy(self.project),'project_revision':1},'origin':'SCENE'}

    def prepare(self,service,request=None,id='identity-one',**kwargs):
        request=request or self.request();packet=selected.resolve(self.owner,request)['selection']
        body={'id':id,'description':'Set value to 2','ref':request['ref'],'context':request.get('context',{}),
            'selection_policy':selected.POLICY,'selection':{key:packet[key] for key in ('origin','context_digest','selection_digest')},**kwargs}
        return service.prepare(body)['run'],packet,body

    def test_A_is_materialized_with_same_identity_relations_and_real_source_pins(self):
        packet=selected.resolve(self.owner,self.request())['selection']
        self.assertEqual(packet['artifact']['id'],'A');self.assertEqual(packet['ref']['id'],'A')
        self.assertEqual([row['id'] for row in packet['relations']],['A-B'])
        self.assertEqual([row['id'] for row in packet['dependencies']],['B'])
        self.assertEqual({row['path'] for row in packet['source_pins']},{'a.py','b.py'})
        self.assertEqual(packet['coverage']['scope'],'CLIENT_DRAFT_NOT_PERSISTED')
        self.assertNotEqual(packet['artifact']['id'],'selection')

    def test_B_preview_does_not_retarget_the_already_prepared_A_mission(self):
        service=self.h.service([]);run,packet,_=self.prepare(service)
        b=selected.resolve(self.owner,self.request('B'))['selection']
        self.assertEqual(b['artifact']['id'],'B');self.assertNotEqual(packet['selection_digest'],b['selection_digest'])
        kept=service.get(run['id'])['run'];self.assertEqual(kept['bound_subject'],packet)
        self.assertEqual(kept['reference']['id'],'A');self.assertEqual(kept['context']['bound_subject']['artifact']['id'],'A')

    def test_configuration_UI_materializes_definition_not_selection_wrapper(self):
        request={'ref':'ui:studio.scene','context':{},'origin':'CONFIGURATION'}
        packet=selected.resolve(self.owner,request)['selection']
        self.assertEqual(packet['ref']['id'],'ui:studio.scene')
        self.assertEqual(packet['artifact']['id'],definition_id('ui:studio.scene'))
        self.assertEqual(packet['origin'],'CONFIGURATION');self.assertTrue(packet['source_pins'])

    def test_absent_selection_refuses_before_preparing_any_program(self):
        service=self.h.service([])
        with self.assertRaisesRegex(ValueError,'SELECTION_REQUIRED'):
            service.prepare({'id':'none','description':'No implicit target','selection_policy':selected.POLICY})
        with self.assertRaises(KeyError):service._load('none')

    def test_deleted_and_stale_artifact_refs_do_not_fall_back_to_another_object(self):
        request=self.request();request['ref']['revision']=2
        with self.assertRaisesRegex(ConflictError,'STALE_REFERENCE'):selected.resolve(self.owner,request)
        request=self.request();request['context']['project']['artifacts']=[n for n in self.project['artifacts'] if n['id']!='A']
        request['context']['project']['relations']=[]
        with self.assertRaisesRegex(KeyError,'OBJECT_NOT_FOUND'):selected.resolve(self.owner,request)

    def test_source_change_after_preview_is_not_silently_accepted_on_prepare(self):
        service=self.h.service([]);_,packet,body=self.prepare(service)
        (self.h.root/'a.py').write_text('value = 8\n');body['id']='stale-new'
        with self.assertRaisesRegex(ConflictError,'SELECTION_STALE'):service.prepare(body)
        self.assertEqual(packet['artifact']['id'],'A')

    def test_registry_revision_change_blocks_start_without_source_effect(self):
        artifact=self.owner.registry.put({'id':'registryA','kind':'component','name':'Registry A','sources':[{'path':'a.py'}]})['artifact']
        request={'ref':{'kind':'REGISTRY','id':artifact['id'],'revision':artifact['revision']},'origin':'PANEL'}
        service=self.h.service([]);run,_,_=self.prepare(service,request)
        self.owner.registry.put({'id':artifact['id'],'description':'Independent later revision'},artifact['revision'])
        with self.assertRaises(ConflictError):service.start({'id':run['id'],'expected_digest':run['digest']})
        kept=service.get(run['id'])['run'];self.assertEqual(kept['state'],'PREPARED');self.assertEqual(kept['source_effect'],'NONE')

    def test_perception_semantics_and_actual_model_prompt_receive_same_A_pin(self):
        service=self.h.service([f.brief('source.read',{'path':'a.py'})]);run,packet,_=self.prepare(service)
        projection=model_projection(service._load(run['id'])['payload'])
        self.assertEqual(projection['perceptual_context']['selected_artifact']['id'],'A')
        self.assertEqual(projection['bound_subject']['selection_digest'],packet['selection_digest'])
        self.assertEqual(run['semantic_cloud']['selected_artifact']['selection_digest'],packet['selection_digest'])
        service.start({'id':run['id'],'expected_digest':run['digest']});service.advance(run['id'])
        self.assertEqual(len(self.h.models.calls),1);self.assertIn(packet['selection_digest'],self.h.models.calls[0]['prompt'])

    def test_real_source_change_completion_carries_goal_subject_and_observation_lineage(self):
        service=self.h.service([f.brief('source.read',{'path':'a.py'}),
            f.brief('source.edit',{'artifact_id':'code','path':'a.py','old_text':'value = 1','new_text':'value = 2'}),
            f.brief('problem.finish',{'artifact_id':'code','summary':'Controlled actual source result'})])
        run,packet,_=self.prepare(service,delivery_mode='SOURCE_CHANGE')
        service.start({'id':run['id'],'expected_digest':run['digest']})
        for _ in range(50):
            run=service.advance(run['id'])['run']
            if run['state'] in kernel.TERMINAL|{'OUTCOME_UNKNOWN'}:break
        self.assertEqual(run['state'],'RESULT_READY',run.get('reason'))
        self.assertEqual((self.h.root/'a.py').read_text(),'value = 2\n')
        self.assertEqual(run['source_effect'],'APPLIED_AND_READBACK_RECONCILED')
        binding=run['result_binding'];self.assertEqual(binding['problem_id'],run['id'])
        self.assertEqual(binding['mission_id'],run['mission_id']);self.assertEqual(binding['artifact_pin']['id'],'A')
        self.assertEqual(binding['subject_selection_digest'],packet['selection_digest'])
        self.assertEqual(binding['result']['artifact_id'],'code');self.assertFalse(binding['goal_verified'])

    def test_historical_stage_keeps_A_and_its_version_without_current_owner_reads(self):
        service=self.h.service([]);run,packet,_=self.prepare(service)
        first_revision=run['revision'];self.project['artifacts'][0]['name']='Changed A later'
        with patch.object(self.owner.model,'fresh_subject',side_effect=AssertionError('Current substitution')):
            snapshot=DevelopmentHistory(self.owner).snapshot(run['id'],first_revision)
        self.assertEqual(snapshot['run']['bound_subject'],packet)
        self.assertEqual(snapshot['run']['bound_subject']['artifact']['name'],'Artifact A')
        self.assertTrue(snapshot['basis']['historical'])

    def test_actual_functional_snapshot_materializes_old_bytes_and_cannot_launch_as_current(self):
        spaces=OperationalSpaces(self.h.workspace,self.h.root)
        node=spaces.index_sources(['a.py'])['items'][0]
        function=spaces.save({'name':'Historical input','kind':'FUNCTIONALITY','purpose':'Exact input','intent':'AS_IS','lifecycle':'ACTIVE'})['definition']
        scope=spaces.save({'name':'Scope','kind':'SCOPE','functionality_id':function['id'],'seeds':[node['id']],'profile':{'max_depth':0}})['definition']
        snap=spaces.capture(scope['id'])['snapshot'];member=snap['members'][0]
        request={'origin':'HISTORY','ref':{'kind':'FUNCTIONAL_OBJECT','id':member['artifact_id'],
            'revision':member['artifact']['revision'],'snapshot_id':snap['id'],'snapshot_digest':snap['digest']}}
        (self.h.root/'a.py').write_text('independent future bytes\n')
        packet=selected.resolve(self.owner,request)['selection'];self.assertTrue(packet['historical'])
        self.assertEqual(packet['ref']['snapshot_digest'],snap['digest'])
        self.assertEqual(packet['source_pins'][0]['sha256'],member['source']['sha256'])
        with self.assertRaisesRegex(ValueError,'HISTORY_READ_ONLY'):self.prepare(self.h.service([]),request)

    def test_tampered_bound_materialization_is_rejected_even_if_selection_ref_matches(self):
        service=self.h.service([]);run,_,_=self.prepare(service);raw=service._load(run['id'])['payload']
        raw['bound_subject']['artifact']['name']='Unbound substitute'
        with self.assertRaisesRegex(ConflictError,'BINDING_CHANGED'):selected.check(raw)


    def test_exact_primary_version_is_bound_even_when_semantic_context_did_not_change(self):
        subject=self.owner.model.subject('ui:studio.scene')
        old=selected.from_subject(subject,'CONFIGURATION')
        changed=deepcopy(subject);changed['artifact']['revision']+=1
        new=selected.from_subject(changed,'CONFIGURATION')
        self.assertEqual(old['context_digest'],new['context_digest'])
        self.assertNotEqual(old['selection_digest'],new['selection_digest'])
        body={'selection_policy':selected.POLICY,'selection':{key:old[key] for key in ('origin','context_digest','selection_digest')}}
        with self.assertRaisesRegex(ConflictError,'SELECTION_STALE'):selected.bind(body,changed)

    def test_changed_registry_target_blocks_initial_publication_even_in_FINISHING(self):
        artifact=self.owner.registry.put({'id':'publishA','kind':'component','name':'A','sources':[{'path':'a.py'}]})['artifact']
        request={'ref':{'kind':'REGISTRY','id':artifact['id'],'revision':artifact['revision']},'origin':'PANEL'}
        service=self.h.service([]);run,_,_=self.prepare(service,request)
        raw=service._load(run['id'])['payload'];raw['state']='FINISHING'
        self.owner.registry.put({'id':artifact['id'],'description':'Target changed during remote review'},artifact['revision'])
        with self.assertRaises(ConflictError):service._publish_sources(raw)
        self.assertEqual((self.h.root/'a.py').read_text(),'value = 1\n')
