"""Actual fixed-root reads, existing registry memory and real mission execution.

The interpretations/critic are controlled proposals. No live-model or universal
semantic-quality claim is made. Negative cases preserve source/evidence scope.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
from unittest import TestCase
from unittest.mock import patch

from lion_studio.artifact_analysis import ArtifactAnalysis,specification,profiles,BLOCKED
from lion_studio.problem_delivery import resolve_mode
from lion_studio.problem_solving import ProblemSolving
from lion_studio.problem_selection import resolve
from lion_studio.self_model import SelfModel
from lion_studio.source_inventory import local_repository_id
from lion_studio.source_workspace import SourceError
from lion_studio.store import ConflictError
import test_problem_loop_r16_9_24 as f


class ArtifactAnalysisTests(TestCase):
    def setUp(self):
        self.h=f.ProblemLoopTests('runTest');self.h.setUp();self.addCleanup(self.h.doCleanups)
        self.o=self.h.owner;self.o.model=SelfModel(self.h.workspace,self.h.root,self.o.registry)
        self.write('README.md','# Sample system\n\nArchitecture and user entry. See [guide](docs/guide.md) and [remote](https://example.invalid/spec).\n## Setup\nRun the configured app.\n')
        self.write('docs/guide.md','Start at [repository](../README.md).\n')
        self.write('pyproject.toml','[project]\nname="sample"\nreadme="README.md"\n')
        self.write('setup.py','from pathlib import Path\nROOT=Path(__file__).parent\nbody=(ROOT / "README.md").read_text()\n')
        self.write('other.py','"""A mere reference to README.md is not a runtime parser."""\nvalue=1\n')
        self.o.model.subject({'kind':'SOURCE_FILE','id':'README.md'})
        self.request={'ref':{'kind':'SOURCE_FILE','id':'README.md'},'origin':'PANEL'}
        self.packet=resolve(self.o,self.request)['selection'];self.a=ArtifactAnalysis(self.o)

    def write(self,path,text):
        p=self.h.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text,encoding='utf-8')

    def capture(self,options=None):
        receipt=self.a.capture(self.packet,specification(options));return receipt,self.a.evidence(receipt['record'])

    def interpretation(self,facts):
        refs=self.a.synthesis_packet(facts)['delivered_evidence_ids']
        return {'summary':'README pełni rolę wejścia dokumentacyjnego i jest powiązany ze źródłami badanego projektu.',
            'roles':[{'perspective':p,'role':'Wniosek kontrolowany na podstawie dostarczonych źródeł; uruchomienia programu nie obserwowano.',
                'evidence_ids':refs[:1],'certainty':'INFER','horizon':'AS_IS'} for p in facts['specification']['perspectives']],
            'recommendations':['Uzupełnij opis kontraktu w kolejnej generacji.'],
            'limitations':['Kontrolowana interpretacja, bez pomiaru jakości dowolnego modelu.']}

    def prepare(self,models=None,identifier='analysis-fixture',**overrides):
        models=models or f.Models([lambda run:self.interpretation(self.a.evidence(run['analysis_capture']['record']))])
        service=ProblemSolving(self.o,models=models,background=False)
        body={'id':identifier,'description':'Stwórz ocenę pliku README.md, chcę wiedzieć jaką rolę pełni.',
            'ref':self.packet['ref'],'selection_policy':'BOUND_ARTIFACT_V1',
            'selection':{k:self.packet[k] for k in ('origin','context_digest','selection_digest')},
            'delivery_mode':'AUTO','planning_review_policy':'MODEL_PLAN_REVIEW_V1','review_provider':'LOCAL',**overrides}
        run=service.prepare(body)['run'];return service,models,run

    def finish(self,service,run):
        service.start({'id':run['id'],'expected_digest':run['digest']})
        for _ in range(40):
            run=service.advance(run['id'])['run']
            if run['state'] in {'RESULT_READY','DEFERRED','CANCELLED','TIMED_OUT','OUTCOME_UNKNOWN'}:break
        return run

    def test_read_only_integrity_goal_and_operator_override(self):
        for goal in ('Sprawdź integralność procesów', 'Zweryfikuj integralność procesów w run_demo.py.'):
            self.assertEqual(resolve_mode('AUTO', goal)['mode'], 'ANALYSIS')
        for goal in ('Sprawdź integralność procesów i napraw błędy.', 'Sprawdź integralność procesów i popraw błędy.'):
            self.assertEqual(resolve_mode('AUTO', goal)['mode'], 'SOURCE_CHANGE')
        self.assertEqual(resolve_mode('SOURCE_CHANGE', 'Sprawdź integralność procesów')['mode'], 'SOURCE_CHANGE')

    def test_goal_product_is_independent_of_file_kind_and_explicit_mode_wins(self):
        self.assertEqual(resolve_mode('AUTO','Stwórz ocenę pliku README.md, chcę wiedzieć jaką rolę pełni.')['mode'],'ANALYSIS')
        self.assertEqual(resolve_mode('AUTO','Wyjaśnij rolę parser.py; nie zmieniaj kodu.')['mode'],'ANALYSIS')
        self.assertEqual(resolve_mode('AUTO','Przeanalizuj i napraw obsługę README.md')['mode'],'SOURCE_CHANGE')
        self.assertEqual(resolve_mode('SOURCE_CHANGE','Oceń README.md')['mode'],'SOURCE_CHANGE')
        self.assertEqual(resolve_mode('AUTO','Nie chcę żadnego napisu w nagłówku.')['mode'],'SOURCE_CHANGE')
        self.assertEqual(resolve_mode('AUTO','Oblicz średnią wartości')['mode'],'DATA')

    def test_polish_process_audit_selects_report_unless_changes_are_requested(self):
        goal = 'Przeprowadź audyt procesesów'
        _, _, run = self.prepare(description=goal)
        self.assertEqual(run['product_resolution']['requested'], 'AUTO')
        self.assertEqual(run['delivery_mode'], 'ANALYSIS')
        for wording in ('Audyt procesów', 'Wykonaj audyt procesów'):
            self.assertEqual(resolve_mode('AUTO', wording)['mode'], 'ANALYSIS')
        self.assertEqual(resolve_mode('AUTO', goal + ' i popraw kod')['mode'], 'SOURCE_CHANGE')
        self.assertEqual(resolve_mode('AUTO', 'Zaplanuj audyt procesów')['mode'], 'DESIGN')
        self.assertEqual(resolve_mode('SOURCE_CHANGE', goal)['mode'], 'SOURCE_CHANGE')

    def test_description_of_the_selection_is_a_report(self):
        goal = 'Opisz artefakt'
        _, _, run = self.prepare(description=goal)
        self.assertEqual(run['product_resolution']['requested'], 'AUTO')
        self.assertEqual(run['delivery_mode'], 'ANALYSIS')
        for wording in ('Stwórz opis artefaktu.', 'Przygotuj opis wskazanego pliku i jego roli.',
                        'Sporządź opis modułu.', 'Opisz mi wybrany artefakt.',
                        'Opisz ten plik i jego rolę.', 'Opisz moduł i jego działanie.'):
            self.assertEqual(resolve_mode('AUTO', wording)['mode'], 'ANALYSIS')
        for wording in ('Opisz artefakt w pliku README.md', 'Opisz artefakt i popraw kod.',
                        'Opisz artefakt i dodaj dokumentację.', 'Stwórz plik z opisem artefaktu.',
                        'Stwórz opis artefaktu i zapisz go w README.md.'):
            self.assertEqual(resolve_mode('AUTO', wording)['mode'], 'SOURCE_CHANGE')
        self.assertEqual(resolve_mode('SOURCE_CHANGE', goal)['mode'], 'SOURCE_CHANGE')

    def test_local_catalog_namespace_maps_to_same_source_root_only(self):
        local=local_repository_id(self.h.root)
        rows,omitted=self.o.model._sources_for_records([{'sources':[{'path':'README.md','repo':local}]}])
        self.assertEqual([row['path'] for row in rows],['README.md']);self.assertFalse(omitted)
        rows,omitted=self.o.model._sources_for_records([{'sources':[{'path':'README.md','repo':'local:foreign-root'}]}])
        self.assertFalse(rows);self.assertEqual(omitted[0]['reason'],'EXTERNAL_SOURCE_REQUIRES_PINNED_PROVIDER')

    def test_distinguishes_static_read_site_packaging_and_plain_reference(self):
        receipt,facts=self.capture();relations=facts['relations']
        self.assertTrue(any(r['source']=='setup.py' and r['predicate']=='STATIC_READ_SITE' for r in relations))
        self.assertTrue(any(r['source']=='pyproject.toml' and r['predicate']=='DECLARED_PACKAGING_DOCUMENT' for r in relations))
        self.assertTrue(any(r['source']=='other.py' and r['predicate']=='REFERENCE_CANDIDATE' for r in relations))
        self.assertFalse(any(r['source']=='other.py' and r['predicate']=='STATIC_READ_SITE' for r in relations))
        self.assertTrue(all(r['runtime_observed'] is False for r in relations))
        self.assertEqual(facts['coefficients']['semantic_truth_score'],None)
        self.assertEqual(facts['source_pins']['README.md'],sha256((self.h.root/'README.md').read_bytes()).hexdigest())
        self.assertEqual(receipt['selection_digest'],self.packet['selection_digest'])

    def test_internal_sections_incoming_links_and_external_boundary_are_distinct(self):
        _,facts=self.capture()
        self.assertTrue(any(e['predicate']=='DOCUMENT_SECTION' for e in facts['evidence']))
        self.assertTrue(any(r['source']=='docs/guide.md' and r['target']=='README.md' and r['predicate']=='LINKS_TO_SELECTED_DOCUMENT' for r in facts['relations']))
        self.assertEqual(facts['external_links'],['https://example.invalid/spec'])
        self.assertEqual(facts['coverage']['external_content'],'NOT_FETCHED')

    def test_nested_same_named_document_is_not_a_confirmed_root_packaging_relation(self):
        self.write('nested/pyproject.toml','[project]\nreadme="README.md"\n')
        self.write('nested/README.md','# Different document\n')
        _,facts=self.capture()
        self.assertFalse(any(r['source']=='nested/pyproject.toml' and r['target']=='README.md' and r['predicate']=='DECLARED_PACKAGING_DOCUMENT' for r in facts['relations']))

    def test_profile_is_versioned_nested_and_configurable_without_callbacks(self):
        spec=specification({'profile':'documentation','perspectives':['HUMAN','AGENT'],'limits':{'max_files':12}})
        self.assertEqual(spec['extends'],'base');self.assertEqual(spec['limits']['max_files'],12)
        self.assertEqual(spec['definition_digest'],profiles()['digest'])
        with self.assertRaises(ValueError):specification({'execute':'shell'})
        with self.assertRaises(ValueError):specification({'limits':{'max_files':True}})
        with self.assertRaises(ValueError):specification({'perspectives':['UNKNOWN']})

    def test_partial_project_scan_reports_denominator_and_never_claims_global_complete(self):
        _,facts=self.capture({'limits':{'max_files':2}})
        self.assertFalse(facts['coverage']['inventory_complete']);self.assertFalse(facts['coverage']['scan_complete'])
        self.assertTrue(facts['coverage']['selected_complete'])
        self.assertEqual(facts['coefficients']['source_coverage']['denominator'],facts['coverage']['eligible_files'])

    def test_excluded_fixture_and_secret_names_are_skipped_before_metadata_or_read(self):
        self.write(BLOCKED,'DO NOT READ\n');self.write('.env','password=DO_NOT_READ\n')
        original=Path.lstat;read=self.o.source._file;seen=[]
        def safe_lstat(path,*args,**kwargs):
            self.assertNotEqual(path.as_posix().casefold(),(self.h.root/BLOCKED).as_posix().casefold())
            self.assertNotEqual(path,self.h.root/'.env')
            return original(path,*args,**kwargs)
        def safe_read(path,*args,**kwargs):
            seen.append(path);self.assertNotEqual(path.casefold(),BLOCKED);self.assertNotEqual(path,'.env')
            return read(path,*args,**kwargs)
        with patch.object(Path,'lstat',safe_lstat),patch.object(self.o.source,'_file',safe_read):self.capture()
        self.assertNotIn(BLOCKED,seen)
        with self.assertRaisesRegex(SourceError,'QUARANTINED'):self.o.source.read(BLOCKED)

    def test_stale_subject_and_changed_dependency_fail_before_current_report(self):
        bad=deepcopy(self.packet);bad['artifact']['name']='Other'
        with self.assertRaises(ValueError):self.a.capture(bad)
        _,facts=self.capture();self.write('setup.py','changed=1\n')
        with self.assertRaisesRegex(ConflictError,'SOURCE_VERSION_CHANGED'):self.a.revalidate(facts)
        self.write('README.md','changed root\n')
        with self.assertRaisesRegex(ConflictError,'SELECTED_SOURCE_CHANGED'):self.capture()

    def test_report_cannot_invent_evidence_or_promote_model_claim_to_observation(self):
        _,facts=self.capture();proposal=self.interpretation(facts);proposal['roles'][0]['evidence_ids']=['Enotseen']
        with self.assertRaisesRegex(ValueError,'EVIDENCE_REFERENCE'):self.a.compile_report(facts,proposal)
        proposal=self.interpretation(facts);proposal['roles'][0]['certainty']='OBS'
        with self.assertRaisesRegex(ValueError,'QUALIFICATION'):self.a.compile_report(facts,proposal)
        proposal=self.interpretation(facts);proposal['roles'].pop()
        with self.assertRaisesRegex(ValueError,'PERSPECTIVE_COVERAGE'):self.a.compile_report(facts,proposal)

    def test_undelivered_evidence_is_not_model_input_or_a_valid_citation(self):
        _,facts=self.capture();proposal=self.interpretation(facts)
        with self.assertRaisesRegex(ValueError,'EVIDENCE_REFERENCE'):
            self.a.compile_report(facts,proposal,allowed_evidence=[])

    def test_report_memory_is_existing_registry_history_and_has_no_source_effect(self):
        receipt,facts=self.capture();report=self.a.compile_report(facts,self.interpretation(facts));before=(self.h.root/'README.md').read_bytes()
        saved=self.a.save_report(report,mission={'problem_id':'one'})
        again=self.a.save_report(report,mission={'problem_id':'one'});self.assertEqual(saved['record'],again['record'])
        self.assertEqual(again['status'],'ALREADY_RETAINED');self.assertEqual((self.h.root/'README.md').read_bytes(),before)
        history=self.a.history(self.packet['identity_ref']);self.assertEqual(history['owner'],'ArtifactRegistry');self.assertEqual(len(history['items']),1)
        retained=self.a.get(saved['record']['id'])['record'];self.assertEqual(retained['payload']['subject']['selection_digest'],self.packet['selection_digest'])
        self.assertIn('## Role i perspektywy',retained['payload']['markdown'])
        self.write('README.md','new version\n')
        self.assertEqual(self.a.get(saved['record']['id'])['record']['payload']['markdown'],report['markdown'])
        self.assertEqual(self.a.history(self.packet['identity_ref'])['items'][0]['currentness'],'PINNED_HISTORY_NOT_REVALIDATED')

    def test_actual_mission_finishes_report_in_four_steps_with_no_code_changes(self):
        service,models,run=self.prepare();self.assertEqual(run['delivery_mode'],'ANALYSIS');self.assertFalse(run['publish_sources'])
        self.assertEqual(run['analysis_contract']['requirements_owner'],'FROZEN_ANALYSIS_PROFILE')
        before=(self.h.root/'README.md').read_bytes();run=self.finish(service,run)
        self.assertEqual(run['state'],'RESULT_READY',run.get('defer'));self.assertEqual(run['step'],4)
        self.assertEqual([c['purpose'] for c in models.calls],['ANALYSIS_REPORT','REVIEW'])
        self.assertFalse(any(c['purpose']=='SOURCE_WORKER' for c in models.calls))
        self.assertEqual(run['source_effect'],'NONE');self.assertEqual(before,(self.h.root/'README.md').read_bytes())
        self.assertFalse(run['goal_verified']);self.assertTrue(run['declared_outcome_verified'])
        self.assertEqual(run['analysis_report'],run['result']['analysis_report'])
        self.assertEqual(len(self.a.history(self.packet['identity_ref'])['items']),1)

    def test_current_analysis_contract_refuses_all_source_mutation_tools(self):
        service,_,run=self.prepare();raw=service._load(run['id'])['payload']
        for name in ['source.edit','source.worker','artifact.propose','goal.revise']:
            with self.assertRaisesRegex(ValueError,'READ_ONLY'):
                service.tools.run(raw,{'capability':name,'arguments':{}})

    def test_failed_evidence_acquisition_does_not_loop_discovery_or_report_success(self):
        service,models,run=self.prepare();service.start({'id':run['id'],'expected_digest':run['digest']})
        with patch.object(ArtifactAnalysis,'capture',side_effect=ValueError('CONTROLLED_BOUNDARY')):
            for _ in range(4):
                run=service.advance(run['id'])['run']
                if run['state']=='DEFERRED':break
        self.assertEqual(run['state'],'DEFERRED');self.assertEqual(run['defer']['reason'],'ANALYSIS_ACQUISITION_FAILED')
        self.assertEqual(models.calls,[]);self.assertFalse(run.get('analysis_report'))

    def test_invalid_model_output_retries_are_bounded_and_never_published(self):
        service,models,run=self.prepare(f.Models([{}, {}, {}]))
        run=self.finish(service,run);self.assertEqual(run['state'],'DEFERRED');self.assertEqual(run['defer']['reason'],'ANALYSIS_REPORT_REQUIRES_REPAIR')
        self.assertEqual(len(models.calls),3);self.assertFalse(self.a.history(self.packet['identity_ref'])['items'])

    def test_local_catalog_selection_preserves_readme_source_through_real_project_owner(self):
        from lion_studio.source_inventory import index_directory
        from lion_studio.architecture import project_view
        catalog=index_directory(str(self.h.root),include_symbols=False)
        node=next(n for n in catalog['nodes'] if n.get('source',{}).get('path')=='README.md' and n['kind']=='file')
        project=project_view(catalog,node['id'],depth=0)
        saved=self.o.model.store.create(project,actor='controlled-analysis-QA')
        packet=resolve(self.o,{'ref':{'kind':'ARTIFACT','id':node['id']},'context':{'project_id':saved['project_id']},'origin':'SCENE'})['selection']
        self.assertEqual(packet['artifact']['name'],'README.md')
        self.assertTrue(any(p['path']=='README.md' for p in packet['source_pins']))
        receipt=self.a.capture(packet,specification());self.assertEqual(receipt['selection_digest'],packet['selection_digest'])

    def test_vanished_or_long_path_child_is_diagnostic_and_does_not_abort_source_listing(self):
        self.write('unavailable.md','Unstable child')
        original=Path.lstat
        def observe(path,*args,**kwargs):
            if path==self.h.root/'unavailable.md':raise FileNotFoundError('controlled disappearing / Windows long-path child')
            return original(path,*args,**kwargs)
        with patch.object(Path,'lstat',observe):result=self.o.source.list()
        bad=next(r for r in result['items'] if r['name']=='unavailable.md')
        self.assertEqual(bad['kind'],'unavailable');self.assertTrue(bad['readonly'])
        self.assertIn('METADATA_UNAVAILABLE',bad['reason']);self.assertTrue(any(r['name']=='README.md' and r.get('sha256') for r in result['items']))

    def test_separate_critic_is_required_even_without_the_software_planning_policy(self):
        service,models,run=self.prepare(planning_review_policy='NONE')
        run=self.finish(service,run);self.assertEqual(run['state'],'RESULT_READY')
        self.assertEqual([c['purpose'] for c in models.calls],['ANALYSIS_REPORT','REVIEW'])

    def test_source_version_drift_after_acquisition_stops_before_model_send(self):
        service,models,run=self.prepare();service.start({'id':run['id'],'expected_digest':run['digest']})
        service.advance(run['id']);service.advance(run['id'])
        self.write('setup.py','changed_dependency=2\n');run=service.advance(run['id'])['run']
        self.assertEqual(run['state'],'DEFERRED');self.assertEqual(run['defer']['reason'],'ANALYSIS_SOURCE_OR_INPUT_CHANGED')
        self.assertFalse(models.calls);self.assertFalse(self.a.history(self.packet['identity_ref'])['items'])

    def test_cancelled_pending_analysis_does_not_read_or_publish_late_answer(self):
        models=f.Models([{'status':'IN_PROGRESS'}]);service,_,run=self.prepare(models)
        service.start({'id':run['id'],'expected_digest':run['digest']})
        for _ in range(5):
            run=service.advance(run['id'])['run']
            if run.get('active_call'):break
        self.assertTrue(run['active_call']);cancelled=service.cancel({'id':run['id'],'expected_revision':run['revision']})['run']
        self.assertEqual(cancelled['state'],'CANCELLED');self.assertEqual(service.advance(run['id'])['run']['state'],'CANCELLED')
        self.assertFalse(models.reads);self.assertFalse(self.a.history(self.packet['identity_ref'])['items'])

    def test_publication_reconciliation_restores_exact_report_pointer_without_callback(self):
        service,_,run=self.prepare();run=self.finish(service,run)
        expected=run['analysis_report'];raw=deepcopy(service._load(run['id'])['payload']);raw['state']='FINISHING'
        raw.pop('analysis_report');raw['result'].pop('analysis_report')
        with patch.object(ArtifactAnalysis,'save_report',side_effect=AssertionError('must not replay publication')):
            reconciled=service._reconcile_publication(raw)['payload']
        self.assertEqual(reconciled['analysis_report'],expected);self.assertEqual(reconciled['result']['analysis_report'],expected)
        self.assertEqual(reconciled['state'],'RESULT_READY');self.assertEqual(len(self.a.history(self.packet['identity_ref'])['items']),1)

    def test_analysis_api_requires_exact_selection_and_returns_existing_memory_records(self):
        from lion_studio.artifact_analysis import post_api,get_api
        self.assertEqual(post_api(self.o,'analysis/intent',{'goal':'Oceń README.md'})['mode'],'ANALYSIS')
        with self.assertRaisesRegex(ConflictError,'SELECTION_CHANGED'):post_api(self.o,'analysis/capture',self.request)
        receipt=post_api(self.o,'analysis/capture',{**self.request,'expected_selection_digest':self.packet['selection_digest']})
        facts=self.a.evidence(receipt['record']);saved=self.a.save_report(self.a.compile_report(facts,self.interpretation(facts)))
        self.assertEqual(get_api(self.o,'analysis/report',{'id':[saved['record']['id']]})['record']['id'],saved['record']['id'])
        self.assertEqual(len(get_api(self.o,'analysis/history',{'identity_ref':[self.packet['identity_ref']]})['items']),1)

    def test_oversize_authored_semantics_is_not_silently_summarized_as_model_knowledge(self):
        _,facts=self.capture();facts['authored_model']={'future':'Plan '+('x'*50000),'purpose':'Krótki cel opisany przez autora.'}
        packet=self.a.synthesis_packet(facts)
        self.assertLess(len(json.dumps(packet,ensure_ascii=False)),6500)
        self.assertEqual(packet['authored_model']['future']['delivery'],'NOT_DELIVERED_OVERSIZE')
        self.assertEqual(packet['authored_model']['purpose'],facts['authored_model']['purpose'])

    def test_configured_facets_control_extraction_without_inventing_missing_analysis(self):
        _,facts=self.capture({'facets':['content']})
        self.assertFalse(facts['relations']);self.assertFalse(facts['history']);self.assertFalse(facts['prior_analyses'])
        self.assertTrue(any(e['predicate']=='SELECTED_CONTENT' for e in facts['evidence']))

    def test_unavailable_inventory_metadata_is_partial_coverage_not_complete(self):
        self.write('vanished.md','gone')
        original=Path.lstat
        def observe(path,*args,**kwargs):
            if path==self.h.root/'vanished.md':raise FileNotFoundError('controlled inventory gap')
            return original(path,*args,**kwargs)
        with patch.object(Path,'lstat',observe):_,facts=self.capture()
        self.assertFalse(facts['coverage']['inventory_complete']);self.assertFalse(facts['coverage']['scan_complete'])
        self.assertGreater(facts['coverage']['gap_count'],0)

    def test_local_catalog_excludes_synthetic_quarantined_name_before_entry_type_query(self):
        import os
        from lion_studio.source_inventory import index_directory
        self.write(BLOCKED,'SYNTHETIC TEST MARKER;NOT THE EXCLUDED MAIN FIXTURE')
        original=os.scandir;root=self.h.root
        class Entry:
            def __init__(self,entry):self.entry=entry;self.name=entry.name
            def is_dir(self,*args,**kwargs):
                relative=Path(self.entry.path).relative_to(root).as_posix()
                if relative.casefold()==BLOCKED:raise AssertionError('Forbidden metadata call')
                return self.entry.is_dir(*args,**kwargs)
        class Stream:
            def __init__(self,path):self.stream=original(path)
            def __enter__(self):return (Entry(entry) for entry in self.stream)
            def __exit__(self,*args):self.stream.close()
        with patch.object(os,'scandir',Stream):catalog=index_directory(str(root),include_symbols=False)
        self.assertFalse(any(n.get('path','').casefold()==BLOCKED for n in catalog['nodes']))
