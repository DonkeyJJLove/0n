from pathlib import Path
import importlib.util
import subprocess
import sys
import tempfile
import unittest

class VersionedProcessGuardTests(unittest.TestCase):
    def test_scoped_and_versioned_runtime_arguments_block_installation_only_for_target(self):
        root=Path(__file__).resolve().parents[1]
        spec=importlib.util.spec_from_file_location('r165_runtime_guard',root/'tools/r16_2_upgrade/r16_5_runtime_guard.py')
        guard=importlib.util.module_from_spec(spec)
        sys.path.insert(0,str(root/'tools/r16_2_upgrade'));self.addCleanup(sys.path.pop,0)
        spec.loader.exec_module(guard)
        with tempfile.TemporaryDirectory() as temp:
            target=Path(temp)/'target';target.mkdir();other=Path(temp)/'other';other.mkdir()
            for relative in ['tools/browser_bridge/launch_scoped_browser_r16_2.py',
                             'tools/browser_bridge/launch_scoped_browser_r16_5.py',
                             'workspace/runtime/browser_bridge/'+'a'*24+'/browser_broker']:
                with self.subTest(relative=relative):
                    child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(20)',str(target/relative)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    try:
                        with self.assertRaisesRegex(ValueError,"Procesy:"):guard.check_runtime_stopped(target)
                        guard.check_runtime_stopped(other)
                    finally:child.terminate();child.wait(3)

class NodeDurableDebugTests(unittest.TestCase):
    def test_window_events_survive_process_exit_without_renderer_or_prompt_contents(self):
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            staged=Path(temp)
            for source,target in [('session-control-r16_5.cjs','session-control.cjs'),('scoped-dispatch.cjs','scoped-dispatch.cjs'),('exact-turn-lookup.cjs','exact-turn-lookup.cjs'),('exact-relay.cjs','exact-relay.cjs'),('claim-clock.cjs','claim-clock.cjs')]:
                (staged/target).write_bytes((root/'tools/browser_bridge'/source).read_bytes())
            script="""const fs=require('fs'),path=require('path');const {createSessionControl}=require(path.join(process.argv[1],'session-control.cjs'));const file=path.join(process.argv[1],'events.jsonl');const c=createSessionControl({browser:{inspect:async()=>({state:'AUTH_OR_UI_REQUIRED'})},contents:{isDestroyed:()=>false,getURL:()=>'',on:()=>{}},window:{isVisible:()=>false},projectUrl:'https://chatgpt.com/g/test/project',consumer:{},loginVisible:()=>false,debugFile:file});c.record('PANEL_SHOW_BLOCKED',{panel_visible:true});console.log(fs.readFileSync(file,'utf8'));"""
            result=subprocess.run(['node','-e',script,str(staged)],text=True,capture_output=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('PANEL_SHOW_BLOCKED',(staged/'events.jsonl').read_text())
            self.assertNotIn('chatgpt.com',(staged/'events.jsonl').read_text())
