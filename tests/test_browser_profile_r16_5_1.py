"""Execute the exact transformed main at controlled Electron/module boundaries.

No Electron, profile, network request or SaaS send is performed. The pinned
upstream entrypoint itself runs; only its external capabilities are replaced.
"""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools/browser_bridge"
UPSTREAM = ROOT / "tests/fixtures/browser_upstream_pr432"

HARNESS = r"""
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const crypto=require('node:crypto');
const transformed=fs.readFileSync(process.argv[1],'utf8'),tools=process.argv[2];
const expected=new Map(JSON.parse(fs.readFileSync(path.join(tools,'installed_source_pins.json'),'utf8')).files.map(x=>[path.basename(x.path),x.sha256]));
const calls={windows:[],views:[],stop:[],resume:0,tick:0,requests:[],errors:[],intervals:[],handlers:{},quits:0};
let ready,session,httpOptions,consumer;
class Contents {
 constructor(prefs){this.prefs=prefs;this.url='';this.loads=[];this.session={setPermissionRequestHandler(){},setPermissionCheckHandler(){},on(){}}}
 on(){} setWindowOpenHandler(){} isDestroyed(){return false} isLoading(){return false}
 getURL(){return this.url} close(){this.closes=(this.closes||0)+1} reloadIgnoringCache(){}
 loadURL(url){this.url=url;this.loads.push(url);return Promise.resolve()}
 executeJavaScript(){return Promise.resolve(null)}
}
class View {
 constructor({webPreferences}){this.webContents=new Contents(webPreferences);calls.views.push(this)}
 setBounds(){}
}
class Window {
 constructor(options){this.options=options;this.shows=0;this.focuses=0;this.hides=0;this.handlers={};this.visible=options.show!==false;this.destroyed=false;this.contentView={children:[],addChildView(v){this.children.push(v)},removeChildView(v){this.children=this.children.filter(x=>x!==v)}};calls.windows.push(this)}
 on(event,handler){this.handlers[event]=handler} isDestroyed(){return this.destroyed} isVisible(){return this.visible} destroy(){this.destroyed=true;this.visible=false} getContentBounds(){return {width:1500,height:960}}
 setTitle(){} show(){this.shows++;this.visible=true;this.handlers.show?.()} focus(){this.focuses++} hide(){this.hides++;this.visible=false}
}
class Consumer {
 constructor(options){this.options=options;this.enabled=false;this.running=false;this.dispatchMap={};consumer=this}
 stop(reason){this.enabled=false;calls.stop.push(reason)} status(){return {state:'PAUSED',enabled:this.enabled}}
 resume(){calls.resume++;this.enabled=true} tick(){calls.tick++;return Promise.resolve()}
}
class Store {recover(){} stop(){} stopped(){return true} rows(){return []} shutdown(){} close(){}}
class Browser {
 constructor(contents,project){this.contents=contents;this.project=project}
 inspect(){return Promise.resolve({state:'COMPOSER_OBSERVED_MCP_UNVERIFIED'})} bindingReport(){return {}}
}
const app={setPath(){},getPath(){return '/controlled/profile'},enableSandbox(){},requestSingleInstanceLock(){return true},quit(){calls.quits++},
 on(event,handler){calls.handlers[event]=handler},whenReady(){return {then(fn){ready=Promise.resolve().then(fn);return ready}}}};
const electron={app,BaseWindow:Window,WebContentsView:View,Menu:{buildFromTemplate:x=>x,setApplicationMenu(){}},
 dialog:{showMessageBox(){return Promise.resolve()},showErrorBox(){calls.errors.push('dialog')}},ipcMain:{handle(){},removeHandler(){}},shell:{openExternal(){throw Error('UNEXPECTED_EXTERNAL_OPEN')}}};
const fakeFs={mkdirSync(){},writeFileSync(){},renameSync(){},existsSync(name){return !String(name).replace(/\\/g,'/').endsWith('/services.json')},
 readFileSync(name,encoding){return encoding?'controlled-existing-token':Buffer.from(String(name))}};
const originalSession=require(path.join(tools,'session-control-r16_5.cjs'));
const modules={
 electron,'node:fs':fakeFs,'node:path':path,'node:crypto':crypto,'node:url':require('node:url'),'node:os':{hostname:()=> 'CONTROLLED_HOST'},
 './store.cjs':{Store},'./canonical-conversation-consumer.cjs':{CanonicalConversationSaaSConsumer:Consumer},
 './conversation.cjs':{projectInfo(){}},'./browser.cjs':{EmbeddedBrowser:Browser},
 './http.cjs':{createHttp(options){httpOptions=options;return {listen(){return this},on(){},close(){}}}},
 './contract.cjs':{webPreferences:partition=>({partition}),hash:data=>expected.get(path.basename(String(data)))||crypto.createHash('sha256').update(data).digest('hex')},
 './desktop-read-model.cjs':{createReadModel(){return {observe:async()=>({endpoints:{}})}}},
 './local-advisory.cjs':{createLocalAdvisory(){return {status:async()=>({authority_effect:'NONE'})}}},
 './owner-secret.cjs':{createMediatorHeaders:()=>()=>({})},
 './claim-clock.cjs':require(path.join(tools,'claim-clock.cjs')),
 './session-control.cjs':{createSessionControl(options){session=originalSession.createSessionControl(options);return session}}
};
const context={require(name){if(!(name in modules))throw Error('UNEXPECTED_MODULE_'+name);return modules[name]},
 __dirname:'/controlled/browser/src',__filename:'/controlled/browser/src/main.cjs',
 process:{env:{LION_PROJECT_URL:'https://chatgpt.com/g/g-p-fixture-project/project',LION_BROWSER_DATA:'/controlled/profile',LION_INGRESS_TOKEN_FILE:'/controlled/existing-token',LION_STUDIO_MEDIATOR_DPAPI_FILE:'/controlled/mediator',LION_BROWSER_CONTROL_PORT:'8794'},versions:{electron:'controlled',node:process.versions.node},platform:'controlled'},
 URL,AbortSignal,Buffer,console,performance:require('node:perf_hooks').performance,
 setInterval(fn,ms){calls.intervals.push({fn,ms});return 1},clearInterval(){},
 fetch:async(url,options)=>{calls.requests.push({url:String(url),method:options.method});return {ok:true,headers:{get:()=>new Date().toUTCString()},json:async()=>String(url).endsWith('/claim')?{claim_expires_at:new Date(Date.now()+300000).toISOString()}:{ok:true,state:'READY',pending_count:0}}}
};
(async()=>{
 vm.runInNewContext(transformed,context,{filename:'pinned-transformed-main.cjs',timeout:2000});
 await ready;
 assert.deepEqual(calls.errors,[],'full startup must finish without its error path');
 assert.equal(calls.quits,0);
 assert.equal(calls.windows.length,1);
 const win=calls.windows[0];
 assert.equal(win.options.show,false,'startup must create an invisible real window');
 assert.equal(win.shows,0);assert.equal(win.focuses,0);
 assert.equal(calls.views.length,8,'the original renderer/view composition must remain alive');
 const saas=calls.views.find(v=>v.webContents.prefs.partition==='persist:lion-saas-r19');
 assert.ok(saas);assert.equal(saas.webContents.prefs.backgroundThrottling,false);
 const project='https://chatgpt.com/g/g-p-fixture-project/project';
 assert.deepEqual(saas.webContents.loads,[project],'hidden startup still loads the original SaaS renderer');
 assert.equal(consumer.options.browser.contents,saas.webContents);
 assert.equal(consumer.enabled,false);assert.ok(calls.stop.includes('RECOVERY_OPERATOR_RESUME_REQUIRED'));
 assert.equal(calls.resume,0);assert.equal(calls.tick,0);
 assert.ok(calls.intervals.length===1,'the existing bounded background loop is retained');
 assert.equal(httpOptions.source.background_revision,'HIDDEN_SAAS_COUPLED_LEDGER_ARCHIVE_V1');
 assert.equal(httpOptions.sessionControl,session);
 calls.handlers['second-instance']?.();
 assert.equal(win.shows,0,'a repeated start must not reveal the window');
 assert.equal(win.focuses,0);
 assert.equal(calls.requests.some(r=>r.method!=='GET'),false,'startup must not submit a prompt');
 const startupRequests=calls.requests.length;
 for(const target of ['project','login']){
  const result=await session.open({target});await new Promise(setImmediate);
  assert.equal(result.status,'OPEN_REQUESTED');assert.equal(result.external_send_count,0);
  assert.equal(saas.webContents.loads.at(-1),target==='login'?'https://chatgpt.com/auth/login':project);
 }
 assert.equal(win.shows,0);assert.equal(win.focuses,0,'login never focuses the Mission/LPCL panel');
 assert.equal(calls.windows.length,2);const login=calls.windows[1];
 assert.equal(login.shows,1);assert.equal(login.focuses,1);assert.equal(login.isVisible(),true);
 assert.deepEqual(login.contentView.children,[saas]);assert.ok(!win.contentView.children.includes(saas));
 assert.equal((await session.observe()).panel_visible,false);
 assert.equal((await session.observe()).login_window_visible,true);
 let loginClosePrevented=false;login.handlers.close({preventDefault(){loginClosePrevented=true}});
 assert.equal(loginClosePrevented,true);assert.equal(login.isVisible(),false);
 assert.ok(win.contentView.children.includes(saas));assert.equal(saas.webContents.closes,undefined);
 assert.equal((await session.observe()).login_window_visible,false);
 assert.equal(calls.views.length,8,'login reuses the exact same SaaS renderer and cookie partition');
 assert.equal(calls.requests.length,startupRequests,'explicit viewing performs no control-plane request or prompt submission');
 assert.equal(consumer.enabled,false);assert.equal(consumer.running,false);assert.equal(calls.resume,0);assert.equal(calls.tick,0);
 let userClosePrevented=false;
 win.handlers.close({preventDefault(){userClosePrevented=true}});
 assert.equal(userClosePrevented,true,'ordinary X must preserve the background owner');
 assert.equal(win.hides,1);assert.equal(calls.quits,0);
 assert.ok(calls.views.every(v=>!v.webContents.closes),'hiding keeps all renderers alive');
 assert.equal(consumer.enabled,false);assert.equal(calls.windows.length,2);
 win.show();assert.equal(win.isVisible(),false,'even an OS show event must hide the technical panel');
 const debug=await session.observe();assert(debug.debug_events.some(e=>e.event==='PANEL_SHOW_BLOCKED'));assert(debug.debug_events.some(e=>e.event==='LOGIN_WINDOW_SHOWN'));
 const claim=await consumer.options.mc('/api/v3/saas-broker/requests/saas-controlled/claim','POST',{});
 assert(require(path.join(tools,'claim-clock.cjs')).validateClaimLease(claim).remaining_ms>297000,'the actual transformed HTTP wrapper attaches its private clock receipt');
 app.quit();calls.handlers['before-quit']();
 let quitClosePrevented=false;
 win.handlers.close({preventDefault(){quitClosePrevented=true}});
 assert.equal(quitClosePrevented,false,'explicit application quit must allow the window to close');
 win.handlers.closed();
 assert.equal(calls.quits,1,'closed during quit must not start another quit cycle');
 assert.equal(win.hides,2);assert.equal(login.isDestroyed(),true);assert.ok(calls.views.every(v=>v.webContents.closes===1));
 console.log(JSON.stringify({status:'PASS',windows:calls.windows.length,views:calls.views.length,hidden_startup:true,second_instance_hidden:true,background_throttling:false,panel_show_attempt_blocked:true,login_window_count:1,user_close_hides:true,explicit_quit_closes:true,external_send_count:0}));
})().catch(error=>{console.error(error);process.exitCode=1});
"""


class BrowserBackgroundR162Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("browser_background_builder_r16_5", TOOLS / "build_scoped_browser_r16_5_1.py")
        cls.builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.builder)

    def upstream_files(self):
        pins = json.loads((TOOLS / "installed_source_pins.json").read_text())
        expected = {item["path"]: item["sha256"] for item in pins["files"]}
        files = {}
        for name in ("main.cjs", "canonical-conversation-consumer.cjs", "browser.cjs"):
            raw = (UPSTREAM / name).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), expected["src/" + name])
            files["src/" + name] = raw
        files["src/http.cjs"] = b"// Replaced by the pinned scoped HTTP adapter.\n"
        return files

    def test_actual_pinned_main_starts_hidden_and_explicit_open_reuses_session(self):
        transformed = self.builder.patch_sources(self.upstream_files())
        with tempfile.TemporaryDirectory(prefix="browser-background-r16-2-") as temp:
            main = Path(temp) / "main.cjs"
            main.write_bytes(transformed["src/main.cjs"])
            result = subprocess.run(["node", "-e", HARNESS, str(main), str(TOOLS)],
                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["external_send_count"], 0)

    def test_changed_upstream_window_constructor_fails_closed(self):
        for before, after in ((b"show:true", b"show:unknown"),
                              (b"win.on('closed',()=>app.quit());", b"win.on('closed',()=>unknown());")):
            with self.subTest(context=before):
                files = self.upstream_files()
                files["src/main.cjs"] = files["src/main.cjs"].replace(before, after, 1)
                with self.assertRaisesRegex(ValueError, "BROWSER_PATCH_CONTEXT_MISMATCH"):
                    self.builder.patch_sources(files)


if __name__ == "__main__":
    unittest.main()
