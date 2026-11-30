"""Declarative native UI boundary tests. Protocol fakes are never browser proof."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import io
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lion_studio import problem_ui_verification as ui
from lion_studio import problem_verifiers as verifiers
from lion_studio.communication_contracts import schema_check
from lion_studio.store import ConflictError, digest


def configuration():
    return {'surface':{'kind':'HTML','entry':'web/index.html','assets':['web/index.html','web/app.js']},
        'viewport':{'width':800,'height':600},'cases':[{'id':'counter','actions':[{'action':'click','selector':'#increment'}],
        'assertions':[{'id':'value','selector':'#count','property':'text','op':'equals','value':{'text':'1'}}]}]}


def run(new=False):
    before={'web/index.html':'<!doctype html><button id="increment">+</button><output id="count">0</output><script src="app.js"></script>',
        'web/app.js':"document.getElementById('increment').onclick=()=>document.getElementById('count').textContent='1';"}
    if new:return {'id':'new-ui','description':'Build a useful UI','source_pins':[],'source_baseline':{},
        'candidate_changes':[{'path':p,'content':text,'expected_sha256':None} for p,text in before.items()]}
    return {'id':'ui','description':'Observe UI','source_pins':[{'path':p,'sha256':sha256(text.encode()).hexdigest()} for p,text in before.items()],
        'source_baseline':before,'candidate_changes':[{'path':'web/app.js','content':before['web/app.js']+'\n// Candidate',
            'expected_sha256':sha256(before['web/app.js'].encode()).hexdigest()}]}


def observed(payload):
    return {'schema':'lion.declarative-ui-result/v1','request_digest':payload['request_digest'],'status':'PASS',
        'cases':[{'case':c['id'],'status':'PASS','assertions':[{'id':a['id'],'status':'PASS',
            'observed':{'before':'0','after':'1'},'expected':a['value'],'op':a['op']} for a in c['assertions']]} for c in payload['specification']['cases']],
        'renderer_hidden':True,'sandbox':True,'temporary_profile':True,'external_network_allowed':False,'isolated_observer':True,
        'network_policy':'EXACT_LOOPBACK_ASSETS;NON_FORWARDING_PROXY;NO_EXTERNAL_DNS;NO_NON_PROXIED_UDP'}


class DeclarativeUIContractTests(unittest.TestCase):
    def test_schema_is_in_existing_bounded_vocabulary_and_exposes_data_not_code(self):
        schema_check(ui.configuration_schema())
        self.assertEqual(ui.specification(configuration()),configuration())
        self.assertNotIn('script',ui.configuration_schema()['properties'])

    def test_case_identity_accepts_every_bounded_goal_agenda_evidence_id(self):
        from lion_studio import problem_agenda as agenda, problem_kernel as kernel
        from lion_studio.problem_tools import catalog
        for identifier in ('proof.counter','proof:counter-v1','p'+'.:-_a'*15+'abcd'):
            self.assertLessEqual(len(identifier),80)
            state=kernel.create('id-compatibility','Observe actual counter behavior',{},catalog())
            state['acceptance_policy']=agenda.POLICY
            agenda.plan(state,{'obligations':[{'id':'implementation','kind':'IMPLEMENTATION','artifact_id':'code',
                'description':'Build the counter UI candidate'},{'id':identifier,'kind':'EVIDENCE',
                'artifact_id':'code','description':'Native counter click must produce the expected result'}]})
            spec=configuration();spec['cases'][0]['id']=identifier
            with self.subTest(identifier=identifier):
                self.assertEqual(ui.specification(spec)['cases'][0]['id'],identifier)
        for identifier in ('_bad','bad space','p'*81):
            spec=configuration();spec['cases'][0]['id']=identifier
            with self.subTest(invalid=identifier),self.assertRaises(ValueError):ui.specification(spec)

    def test_rejects_unbounded_code_and_mistyped_predicates(self):
        for mutate in [lambda c:c.update(script='process.exit()'),
                lambda c:c['cases'][0]['actions'][0].update(code='eval(1)'),
                lambda c:c['cases'][0]['assertions'][0].update(op='eval'),
                lambda c:c['cases'][0]['assertions'][0].update(value={'text':'1','number':1}),
                lambda c:c['cases'][0]['assertions'][0].update(op='gte')]:
            c=configuration();mutate(c)
            with self.subTest(config=c),self.assertRaises(ValueError):ui.specification(c)

    def test_paths_are_checked_before_any_asset_metadata_and_casefold_exclusion(self):
        for name in ['../secret.html','/secret.html','C:/secret.html','web\\secret.html','web/../secret.html',
                'TESTS/FIXTURES/AUTOMATIC_CONTEXT_R16_7_5.HTML','web/./index.html']:
            c=configuration();c['surface']['entry']=name;c['surface']['assets']=[name]
            with (self.subTest(path=name),patch.object(Path,'is_file',side_effect=AssertionError('metadata touched')),
                    self.assertRaises(ValueError)):ui.specification(c)

    def test_requires_nonempty_unique_case_assertions_and_exact_action_fields(self):
        mutations=[lambda c:c.update(cases=[]),lambda c:c['cases'][0].update(assertions=[]),
            lambda c:c['cases'].append(deepcopy(c['cases'][0])),
            lambda c:c['cases'][0]['actions'][0].update(dx=10),
            lambda c:c['cases'][0]['actions'].append({'action':'drag','selector':'#x','dx':10}),
            lambda c:c['cases'][0]['assertions'].append(deepcopy(c['cases'][0]['assertions'][0]))]
        for mutate in mutations:
            c=configuration();mutate(c)
            with self.subTest(config=c),self.assertRaises(ValueError):ui.specification(c)

    def test_wait_and_total_work_are_bounded(self):
        c=configuration();c['cases'][0]['actions']=[{'action':'wait','ms':500}]*3
        with self.assertRaisesRegex(ValueError,'BUDGET'):ui.specification(c)
        c=configuration();c['cases']=[{**deepcopy(c['cases'][0]),'id':str(i)} for i in range(8)]
        for case in c['cases']:case['actions']=[{'action':'click','selector':'#increment'}]*8
        with self.assertRaisesRegex(ValueError,'BUDGET'):ui.specification(c)

    def test_exact_candidate_assets_and_unrelated_changes_stay_outside_served_scope(self):
        r=run();r['source_baseline']['backend.py']='pass\n';r['source_pins'].append({'path':'backend.py','sha256':sha256(b'pass\n').hexdigest()})
        r['candidate_changes'].append({'path':'backend.py','expected_sha256':sha256(b'pass\n').hexdigest(),'content':'VALUE=2\n'})
        payload=ui.prepare_input(r,configuration())
        self.assertEqual(set(payload['candidate']),{'web/index.html','web/app.js'})
        self.assertEqual(payload['baseline']['web/app.js'],r['source_baseline']['web/app.js'])
        self.assertEqual(payload['candidate']['web/app.js'],r['candidate_changes'][0]['content'])

    def test_new_html_and_js_are_bound_candidate_inputs_with_no_imaginary_baseline(self):
        r=run(new=True);payload=ui.prepare_input(r,configuration())
        self.assertEqual(payload['baseline'],{})
        self.assertEqual(set(payload['candidate']),{'web/index.html','web/app.js'})
        c=configuration();c['cases'][0]['assertions'][0].update(op='ratio_to_original_gte',value={'number':2})
        with self.assertRaisesRegex(ValueError,'ORIGINAL_NOT_AVAILABLE'):ui.prepare_input(r,c)

    def test_registered_source_run_retains_missing_creation_pins_without_baseline(self):
        draft=run(new=True);calls=[]
        def missing(selected):calls.append(selected);raise FileNotFoundError(selected)
        state={'id':'new-registered-ui','goal':'Build UI','source_pins':{c['path']:None for c in draft['candidate_changes']}}
        bound=verifiers.source_run(state,SimpleNamespace(read=missing),draft['candidate_changes'])
        self.assertEqual(bound['source_baseline'],{})
        self.assertEqual(bound['source_pins'],[{'path':c['path'],'sha256':None} for c in draft['candidate_changes']])
        self.assertEqual(ui.prepare_input(bound,configuration())['candidate'],{c['path']:c['content'] for c in draft['candidate_changes']})
        self.assertEqual(calls,['web/index.html','web/app.js'])
        blocked={**state,'source_pins':{'safe.py':'a'*64,ui.EXCLUDED.upper():None}}
        with patch.object(SimpleNamespace(read=missing),'read') as reading:
            with self.assertRaisesRegex(ValueError,'EXCLUDED'):verifiers.source_run(blocked,SimpleNamespace(read=reading))
            reading.assert_not_called()

    def test_real_problem_tools_new_file_draft_discovers_and_reaches_registered_ui_adapter(self):
        from lion_studio.source_workspace import SourceWorkspace
        from lion_studio.problem_tools import ProblemTools,catalog
        from lion_studio import problem_kernel as kernel
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'project';root.mkdir();workspace=Path(directory)/'workspace';workspace.mkdir()
            source=SourceWorkspace(workspace,root);tools=ProblemTools(source)
            state=kernel.create('new-ui-tools','Build counter UI',{},catalog());draft=run(new=True)
            for row in draft['candidate_changes']:
                tools.run(state,{'capability':'source.edit','arguments':{'artifact_id':'code','path':row['path'],'old_text':'','new_text':row['content']}})
                tools.run(state,{'capability':'source.read','arguments':{'artifact_id':'code','path':row['path']}})
            self.assertEqual(state['source_pins'],{'web/index.html':None,'web/app.js':None})
            payloads=[]
            def unavailable(stage,request):
                payloads.append(json.loads((stage/'input.json').read_text('utf-8')))
                raise OSError('CONTROLLED_NATIVE_ENGINE_UNAVAILABLE;NO_BROWSER_EXECUTED')
            with patch.object(ui,'provider',return_value={'id':ui.POLICY}),patch.object(ui,'check_currentness'),patch.object(ui,'_execute',side_effect=unavailable):
                entries=verifiers.discover(state,source,artifact_id='code')
                selected=next(e for e in entries if e['id']==ui.POLICY)
                self.assertTrue(selected['available_for_current_pins']);self.assertEqual(selected['candidate_artifact_id'],'code')
                checked=tools.run(state,{'capability':'source.check','arguments':{'artifact_id':'code','behavior_provider':ui.POLICY,'configuration':configuration()}})
            self.assertEqual(checked['status'],'NEEDS_CAPABILITY');self.assertEqual(checked['behavior']['status'],'UNAVAILABLE')
            self.assertEqual(len(payloads),1);self.assertEqual(payloads[0]['baseline'],{})
            self.assertEqual(payloads[0]['candidate'],{c['path']:c['content'] for c in draft['candidate_changes']})
            self.assertEqual(list(root.iterdir()),[])

    def test_creation_pin_refuses_externally_created_destination_before_reading_it(self):
        from lion_studio.source_workspace import SourceWorkspace
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)/'project';root.mkdir();workspace=Path(directory)/'workspace';workspace.mkdir()
            (root/'web').mkdir();(root/'web/index.html').write_text('external controlled content',encoding='utf-8')
            source=SourceWorkspace(workspace,root)
            state={'id':'creation-conflict','goal':'Create UI','source_pins':{'web/index.html':None}}
            with patch.object(source,'read',side_effect=AssertionError('creation conflict must not read foreign bytes')):
                with self.assertRaisesRegex(ValueError,'CREATION_DESTINATION_CHANGED'):verifiers.source_run(state,source)
                state['source_pins']={}
                with self.assertRaisesRegex(ValueError,'CREATION_DESTINATION_CHANGED'):
                    verifiers.source_run(state,source,[run(new=True)['candidate_changes'][0]])

    def test_missing_or_changed_pin_and_foreign_unbound_asset_are_refused(self):
        r=run();r['source_pins'][0]['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'PIN_MISMATCH'):ui.prepare_input(r,configuration())
        c=configuration();c['surface']['assets'].append('web/unbound.js')
        with self.assertRaisesRegex(ValueError,'ASSET_NOT_BOUND'):ui.prepare_input(run(),c)
        r=run();r['candidate_changes']*=2
        with self.assertRaisesRegex(ValueError,'DUPLICATE_CHANGE'):ui.prepare_input(r,configuration())

    def test_asset_budget_checks_original_and_preserves_crlf_bytes(self):
        r=run();r['source_baseline']['web/index.html']='a\r\nb\r\n'
        r['source_pins'][0]['sha256']=sha256(b'a\r\nb\r\n').hexdigest()
        self.assertEqual(ui.prepare_input(r,configuration())['baseline']['web/index.html'],'a\r\nb\r\n')
        r=run();r['source_baseline']['web/index.html']='x'*(ui.MAX_FILE_BYTES+1)
        r['source_pins'][0]['sha256']=sha256(r['source_baseline']['web/index.html'].encode()).hexdigest()
        with self.assertRaisesRegex(ValueError,'FILE_BUDGET'):ui.prepare_input(r,configuration())

    def test_cad_preset_scope_cannot_be_changed_and_has_general_native_action_language(self):
        c=configuration();c['surface']={'kind':'CAD_CONTROLS'}
        c['cases'][0]['actions']=[{'action':'drag','selector':'.cad-heading','dx':60,'dy':20}]
        c['cases'][0]['assertions']=[{'id':'moved','selector':'#scene-cad-panel','property':'rect.x','op':'abs_delta_gte','value':{'number':30}}]
        self.assertEqual(ui.specification(c),c)
        c['surface']['entry']='anything.html'
        with self.assertRaisesRegex(ValueError,'CAD_SCOPE'):ui.specification(c)

    def test_engine_unavailable_is_not_pass_or_empty_success(self):
        with patch.object(ui,'provider',return_value=None):value=ui.verify(run(),configuration())
        self.assertEqual(value['status'],'UNAVAILABLE');self.assertEqual(value['cases'],[])

    def test_protocol_rejects_fake_pass_without_each_assertion_identity_and_request(self):
        payload=ui.prepare_input(run(),configuration());payload['request_digest']='request'
        good=observed(payload);self.assertEqual(ui._validate_observed(good,payload,'request'),good)
        for mutate in [lambda r:r.update(request_digest='other'),lambda r:r['cases'][0].update(assertions=[]),
                lambda r:r.update(external_network_allowed=True),lambda r:r['cases'][0]['assertions'][0].update(id='foreign')]:
            value=deepcopy(good);mutate(value)
            with self.subTest(value=value),self.assertRaisesRegex(ValueError,'INVALID'):ui._validate_observed(value,payload,'request')

    def test_protocol_invocation_binds_full_implementation_and_uses_fresh_temporary_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=Path(directory)/'engine';engine.write_bytes(b'controlled engine protocol')
            calls=[]
            provider={'id':ui.POLICY,'implementation_sha256':{'runner':'abc','observer':'def'},'engine_sha256':sha256(engine.read_bytes()).hexdigest()}
            def execute(stage,request):
                stage=Path(stage);calls.append({'cwd':str(stage),'files':sorted(p.name for p in stage.iterdir())})
                payload=json.loads((stage/'input.json').read_text('utf-8'));(stage/'result.json').write_text(json.dumps(observed(payload)),encoding='utf-8')
                return {'schema':'lion.bounded-ui-process/v1','request_digest':request,'private_lifetime_scope':True,'engine_exit_code':0}
            with patch.object(ui,'ENGINE',engine),patch.object(ui,'ENGINE_SHA256',sha256(engine.read_bytes()).hexdigest()),patch.object(ui,'provider',return_value=provider),patch.object(ui,'_execute',side_effect=execute):
                value=ui.verify(run(),configuration())
            self.assertEqual(value['status'],'PASS');self.assertEqual(value['provider_digest'],digest(provider))
            self.assertEqual(value['scenario_digest'],digest(configuration()))
            self.assertEqual(len(calls),1);self.assertFalse(Path(calls[0]['cwd']).exists())
            self.assertIn('declarative-ui-observer.js',calls[0]['files']);self.assertNotIn('runtime.json',calls[0]['files'])
            self.assertIn('owned_runtime.py',calls[0]['files']);self.assertIn('declarative-ui-guardian.py',calls[0]['files'])

    def test_engine_pin_failure_precedes_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            engine=Path(directory)/'engine';engine.write_bytes(b'changed')
            with patch.object(ui,'ENGINE',engine),patch.object(ui,'ENGINE_SHA256','0'*64),patch.object(ui,'provider',return_value={'id':ui.POLICY}),patch.object(ui,'_execute') as execute:
                with self.assertRaisesRegex(ConflictError,'ENGINE_CHANGED'):ui.verify(run(),configuration())
                execute.assert_not_called()

    def test_private_guardian_exit_code_is_not_engine_success_without_exact_durable_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            stage=Path(directory);calls=[]
            def start(command,**kwargs):
                calls.append((command,kwargs))
                return SimpleNamespace(stdin=io.BytesIO(),wait=lambda **k:1)
            with patch.object(subprocess,'Popen',side_effect=start):
                with self.assertRaisesRegex(ValueError,'EXIT_UNKNOWN'):ui._execute(stage,'request')
                receipt={'schema':'lion.bounded-ui-process/v1','request_digest':'request','private_lifetime_scope':True,
                    'stop_reason':'COMPLETED','engine_exit_code':0,'scope_kind':'WINDOWS_PRIVATE_JOB' if ui.os.name=='nt' else 'POSIX_PRIVATE_SESSION'}
                (stage/'process_exit.json').write_text(json.dumps(receipt),encoding='utf-8')
                self.assertEqual(ui._execute(stage,'request'),receipt)
                with self.assertRaisesRegex(ValueError,'EXIT_NOT_CONFIRMED'):ui._execute(stage,'foreign')
            command,kwargs=calls[0]
            self.assertEqual(command[1:3],['-I','-B']);self.assertEqual(command[-2:], [str(ui.ENGINE),str(stage/ui.ASSETS[0])])
            self.assertFalse(kwargs['shell']);self.assertTrue(kwargs['close_fds']);self.assertNotIn('NODE_OPTIONS',kwargs['env'])

    def test_private_guardian_deadline_closes_its_pipe_without_touching_other_processes(self):
        stream=io.BytesIO();waits=[];kills=[]
        def wait(**kwargs):
            waits.append(kwargs['timeout'])
            if len(waits)==1:raise subprocess.TimeoutExpired('owned guardian',45)
            return 1
        process=SimpleNamespace(stdin=stream,wait=wait,kill=lambda:kills.append(True))
        with tempfile.TemporaryDirectory() as directory,patch.object(subprocess,'Popen',return_value=process):
            with self.assertRaisesRegex(ValueError,'OWNED_PROCESS_DEADLINE'):ui._execute(Path(directory),'request')
        self.assertTrue(stream.closed);self.assertEqual(waits,[45,2]);self.assertEqual(kills,[])

    def test_nonzero_engine_exit_preserves_bounded_owner_and_browser_diagnostics(self):
        provider={'id':ui.POLICY,'implementation_sha256':{'runner':'abc'}}
        receipt={'schema':'lion.bounded-ui-process/v1','stop_reason':'COMPLETED','engine_exit_code':1,
            'engine_diagnostics':{'stdout':'','stderr':'controlled native startup error'}}
        def execute(stage,request):
            (stage/'result.json').write_text(json.dumps({'schema':'lion.declarative-ui-error/v1','reason':'controlled browser startup failure'}),encoding='utf-8')
            (stage/'trace.json').write_text(json.dumps(['BOOT','BEFORE_CONTROLLED_FAILURE']),encoding='utf-8')
            raise ui.OwnedProcessError('UI_SCENARIO_ENGINE_EXIT_NOT_CONFIRMED:COMPLETED;code=1',receipt)
        with patch.object(ui,'provider',return_value=provider),patch.object(ui,'check_currentness'),patch.object(ui,'_execute',side_effect=execute):
            value=ui.verify(run(),configuration())
        self.assertEqual(value['status'],'UNAVAILABLE');self.assertEqual(value['cases'],[])
        self.assertEqual(value['process_scope'],receipt)
        self.assertEqual(value['browser_diagnostic']['reason'],'controlled browser startup failure')
        self.assertEqual(value['runner_trace'],['BOOT','BEFORE_CONTROLLED_FAILURE'])
        self.assertIn('code=1',value['findings'][0])

    def test_native_device_emulation_waits_for_initial_renderer_navigation(self):
        # Exercise the installed runner's actual ordering. The native API can
        # abort Chromium before a renderer exists, bypassing JS rejection.
        runner=(ui.DATA/'declarative-ui-main.cjs').read_text('utf-8')
        load=runner.index('await window.loadURL(')
        emulate=runner.index('window.webContents.enableDeviceEmulation(')
        observe=runner.index('await execute(observer)')
        self.assertLess(load,emulate);self.assertLess(emulate,observe)
        self.assertIn("throw Error('unqualified native viewport')",runner)

    def test_fresh_case_keeps_previous_window_until_replacement_exists(self):
        runner=(ui.DATA/'declarative-ui-main.cjs').read_text('utf-8')
        begin=runner.index('async function open()')
        remember=runner.index('const previous=window;',begin)
        create=runner.index('window=new BrowserWindow(',begin)
        close=runner.index('previous?.destroy();',begin)
        self.assertLess(remember,create);self.assertLess(create,close)
        self.assertNotIn('window?.destroy();',runner[begin:create])

    def test_missing_browser_result_retains_trace_even_when_engine_exits_zero(self):
        def execute(stage,request):
            (stage/'trace.json').write_text(json.dumps(['OPEN_READY','OPEN_START']),encoding='utf-8')
            return {'schema':'lion.bounded-ui-process/v1','engine_exit_code':0}
        with patch.object(ui,'provider',return_value={'id':ui.POLICY}),patch.object(ui,'check_currentness'),patch.object(ui,'_execute',side_effect=execute):
            value=ui.verify(run(),configuration())
        self.assertEqual(value['status'],'UNAVAILABLE');self.assertEqual(value['cases'],[])
        self.assertIn('RESULT_MISSING',value['findings'][0])
        self.assertEqual(value['runner_trace'],['OPEN_READY','OPEN_START'])
        self.assertEqual(value['process_scope']['engine_exit_code'],0)

    def test_provider_registry_retains_existing_owners_and_new_file_allowance_is_explicit(self):
        from lion_studio import problem_python_verification as python
        entries=verifiers.providers();self.assertIn(ui.POLICY,entries)
        self.assertTrue(entries[ui.POLICY]['supports_new_files'])
        self.assertEqual({key for key,e in entries.items() if e.get('supports_new_files')},
            {ui.POLICY,python.POLICY})
        self.assertTrue(entries[python.POLICY]['supports_new_files'])
        self.assertEqual(entries[python.POLICY]['description']['qualification'],
            'BOUNDED_PURE_FUNCTION_SUBSET_SAMPLE_OBSERVATIONS;NOT_WHOLE_PYTHON_PROJECT_OR_GENERAL_GOAL_PROOF')
        self.assertEqual(entries[python.POLICY]['case_contract'],'EVIDENCE_MULTI_SAMPLE_V2')
        self.assertIn('scenario_digest',entries[python.POLICY]['description']['sample_binding'])
        self.assertEqual(entries[ui.POLICY]['description'],ui.CONTRACT)
        self.assertEqual(sum(bool(e.get('automatic_regression_paths')) for e in entries.values()),1)

    def test_cached_proof_checks_current_engine_and_scenario_identity_without_second_browser(self):
        original=run();pins={p['path']:p['sha256'] for p in original['source_pins']}
        source=SimpleNamespace(read=lambda p:{'text':original['source_baseline'][p],'sha256':pins[p]})
        state={'id':'cache-ui','goal':'Observe click behavior','source_pins':pins};calls=[];checks=[]
        identity={'engine':'pinned','observer':'full implementation'}
        def verify(bound,config):
            calls.append(deepcopy(config));return {'status':'PASS','cases':[{'case':config['cases'][0]['id'],'status':'PASS'}]}
        def entries():
            return {ui.POLICY:{'description':ui.CONTRACT,'configuration_schema':ui.configuration_schema(),
                'implementation_binding':identity,'supports_new_files':True,'supports':lambda r:True,
                'currentness_check':lambda:checks.append('engine identity observed'),'verify':verify}}
        with patch.object(verifiers,'providers',side_effect=entries):
            a=verifiers.verify(state,source,original['candidate_changes'],ui.POLICY,configuration())
            b=verifiers.verify(state,source,original['candidate_changes'],ui.POLICY,configuration())
            self.assertEqual(a,b);self.assertEqual(len(calls),1);self.assertEqual(len(checks),2)
            different=configuration();different['cases'][0]['id']='other-case'
            verifiers.verify(state,source,original['candidate_changes'],ui.POLICY,different)
            self.assertEqual(len(calls),2)
            identity['observer']='changed implementation'
            verifiers.verify(state,source,original['candidate_changes'],ui.POLICY,configuration())
            self.assertEqual(len(calls),3)


if __name__=='__main__':unittest.main()
