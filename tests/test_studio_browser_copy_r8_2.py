import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / 'tools' / 'browser_bridge'
SPEC = importlib.util.spec_from_file_location('browser_scoped_builder_tests', TOOLS / 'build_scoped_browser.py')
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


class BrowserCopyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.source, self.workspace, self.assets = root / 'original', root / 'workspace', root / 'assets'
        self.source.mkdir(); self.assets.mkdir()
        main = "const readModel=createReadModel({root:path.resolve(__dirname,'..','..','..','..')});\n  const safeResume=async()=>{\n   canonicalConsumer.resume();\n  };\n  const knownRepos=[];\nserver=createHttp({store,token,status}).listen(8794);\nlabel:'Wznów relay po rozliczeniu turnów';\n  const browser=new EmbeddedBrowser(saas.webContents,PROJECT);\n  canonicalConsumer.stop('RECOVERY_OPERATOR_RESUME_REQUIRED');\n    {label:'Przejdź do ChatGPT SaaS',click:()=>selectRightTab('saas')}\n"
        consumer = "const sendA=()=>this.dispatchMap[rid]?.state==='PROVISIONING';\nconst sendB=()=>this.dispatchMap[rid]?.state==='DISPATCHING';\nmodule.exports={\n CanonicalConversationSaaSConsumer,\n};\n"
        # Synthetic upstream markers cover the current bounded relay patch;
        # actual pinned-source execution is verified separately on Windows.
        main += "const source={host:'fixture'};\n"
        main += "  const mediatorKey=process.env.LION_MEDIATOR_KEY_FILE?fs.readFileSync(process.env.LION_MEDIATOR_KEY_FILE,'utf8').trim():null;\n"
        main += "request(MC,mediatorKey?{'X-LION-Mediator-Key':mediatorKey}:{},route,method,body);\n"
        main += "const marker={mediator_credential_present:!!mediatorKey,signal:AbortSignal.timeout(5000)};\n"
        main += "try{await canonicalConsumer?.tick()}finally{}\n"
        consumer += "   context_snapshot_digest:candidate.context_digest,\n"
        consumer += "  'Target host: MOON.',\n"
        consumer += "  '1. Call SentinelX sentinel_exec on MOON with command exactly:',\n"
        consumer += "  '3. Call SentinelX sentinel_exec on MOON again with command:',\n"
        values = {'src/main.cjs': main.encode(), 'src/http.cjs': b'original-http', 'src/canonical-conversation-consumer.cjs': consumer.encode()}
        values.update({f'fixture/{i}.txt': str(i).encode() for i in range(35)})
        pins = []
        for name, data in values.items():
            file = self.source / name; file.parent.mkdir(parents=True, exist_ok=True); file.write_bytes(data)
            pins.append({'path': name, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
        pin_data = json.dumps({'file_count': 38, 'files': pins}).encode()
        (self.assets / 'installed_source_pins.json').write_bytes(pin_data)
        for name in ('scoped-dispatch.cjs', 'scoped-http.cjs', 'session-control.cjs', 'startup-preflight.cjs', 'exact-turn-lookup.cjs', 'exact-relay.cjs', 'owner-secret.cjs', 'owner-secret.py'):
            (self.assets / name).write_bytes((TOOLS / name).read_bytes())
        self.original = values
        self.patchers = [mock.patch.object(BUILDER, 'owner_guard'), mock.patch.object(BUILDER, 'HERE', self.assets),
                         mock.patch.object(BUILDER, 'EXPECTED_SOURCE', self.source), mock.patch.object(BUILDER, 'EXPECTED_WORKSPACE', self.workspace),
                         mock.patch.object(BUILDER, 'PIN_SHA', hashlib.sha256(pin_data).hexdigest())]
        for patcher in self.patchers: patcher.start()

    def tearDown(self):
        for patcher in reversed(self.patchers): patcher.stop()
        self.temp.cleanup()

    def test_plan_is_readonly_and_copy_is_paused_independent_45_file_profile(self):
        plan = BUILDER.prepare(self.workspace)
        self.assertEqual(plan['status'], 'PLANNED')
        self.assertFalse(self.workspace.exists())
        result = BUILDER.prepare(self.workspace, True)
        self.assertEqual(result['status'], 'PREPARED')
        self.assertEqual(result['file_count'], 45)
        copy = Path(result['copy_root'])
        main = (copy / 'src/main.cjs').read_text()
        self.assertIn("canonicalConsumer.stop('RECOVERY_OPERATOR_RESUME_REQUIRED')", main)
        self.assertNotIn('canonicalConsumer.resume()', main)
        self.assertIn('canonicalConsumer,ingressToken,source', main)
        self.assertTrue((copy / 'src/scoped-dispatch.cjs').is_file())
        self.assertFalse((copy / 'node_modules').exists())
        for name, data in self.original.items():
            self.assertEqual((self.source / name).read_bytes(), data)
        self.assertFalse(result['launch_performed'])
        self.assertFalse(result['credentials_read'])

    def test_repeat_is_noop_and_local_copy_drift_is_conflict(self):
        first = BUILDER.prepare(self.workspace, True)
        self.assertEqual(BUILDER.prepare(self.workspace, True)['status'], 'ALREADY_PREPARED')
        copy_file = Path(first['copy_root']) / 'src/main.cjs'
        copy_file.write_text('foreign local changes')
        with self.assertRaisesRegex(ValueError, 'COPY_DRIFT'):
            BUILDER.prepare(self.workspace, True)
        self.assertEqual(copy_file.read_text(), 'foreign local changes')

    def test_original_drift_blocks_before_target_creation(self):
        (self.source / 'src/main.cjs').write_text('drift')
        with self.assertRaisesRegex(ValueError, 'ORIGINAL_SOURCE_DRIFT'):
            BUILDER.prepare(self.workspace, True)
        self.assertFalse(self.workspace.exists())

    def test_unmanaged_original_private_paths_never_copied(self):
        (self.source / '.env').write_text('private')
        (self.source / 'node_modules').mkdir()
        (self.source / 'node_modules/private.txt').write_text('private')
        result = BUILDER.prepare(self.workspace, True)
        copy = Path(result['copy_root'])
        self.assertFalse((copy / '.env').exists())
        self.assertFalse((copy / 'node_modules').exists())

    def test_linked_original_or_destination_rejected(self):
        outside = self.source.parent / 'outside.txt'; outside.write_text('foreign')
        file = self.source / 'fixture/0.txt'; file.unlink(); file.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, 'LINKED'):
            BUILDER.prepare(self.workspace)

    def test_arbitrary_workspace_is_not_adopted(self):
        with self.assertRaisesRegex(ValueError, 'BOUND_0N_PROJECT'):
            BUILDER.prepare(self.workspace.parent / 'foreign', True)
        self.assertFalse((self.workspace.parent / 'foreign').exists())

    def test_extra_file_in_owned_copy_is_not_silently_deleted(self):
        result = BUILDER.prepare(self.workspace, True)
        foreign = Path(result['copy_root']) / 'foreign.txt'; foreign.write_text('user')
        with self.assertRaisesRegex(ValueError, 'FILE_SET_CHANGED'):
            BUILDER.prepare(self.workspace, True)
        self.assertEqual(foreign.read_text(), 'user')
