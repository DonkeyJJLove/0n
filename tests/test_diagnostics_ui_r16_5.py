from pathlib import Path
import subprocess
import unittest

class DiagnosticUIVMTests(unittest.TestCase):
    def test_boot_errors_http_trace_filters_and_export_without_payload_capture(self):
        source=Path(__file__).resolve().parents[1]/'src/lion_studio/web/diagnostics.js'
        script=r'''
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
class Element {
 constructor(tag){this.tagName=tag;this.children=[];this.attributes={};this.listeners={};this.dataset={};this.open=false;this.value='';}
 append(...items){for(const n of items){this.children.push(n);if(n instanceof Element)n.parent=this}}
 replaceChildren(...items){this.children=[];this.append(...items)}
 setAttribute(k,v){this.attributes[k]=v}
 addEventListener(k,v){this.listeners[k]=v}
 contains(n){return this===n||this.children.some(c=>c instanceof Element&&c.contains(n))}
 showModal(){this.open=true} close(){this.open=false;this.listeners.close?.()}
 click(){return this.onclick?.()}
}
const body=new Element('body'),top=new Element('div');body.append(top);
const document={body,createElement:t=>new Element(t),querySelector:s=>s==='.top-actions'?top:null,addEventListener:()=>{}};
const listeners={},intervals=[],calls=[];
const report={versions:{backend_loaded:'16.5-rc1',files_release:'R16.5',configured_profile:'moon-r16_2',running_matches_expected:false},recorder:{enabled:true,events:2,errors:1,dropped:0},runtime:{status:'BLOCKED'},issues:[{component:'browser',code:'RUNNING_BROWSER_VERSION_MISMATCH',action:'Zakończ stary broker'}]};
async function nativeFetch(input,options){const request=input instanceof Request?input:new Request(new URL(input,'http://127.0.0.1:18765'),options);calls.push({path:new URL(request.url).pathname,trace:request.headers.get('X-Lion-Trace'),body:request.method==='POST'?await request.text():null});
 const path=new URL(request.url).pathname;
 if(path==='/api/state')return Response.json({token:'LOCAL_TEST_TOKEN'});
 if(path==='/api/debug/report')return Response.json(report);
 if(path==='/api/debug/events')return Response.json({items:[{at:'2026-10-20T09:00:00.000Z',trace_id:'b'.repeat(32),component:'http',event:'EXCEPTION',level:'ERROR',details:{error_code:'SOURCE_CHANGED'}}]});
 if(path==='/api/guarded')return Response.json({error:'STUDIO_SUPERVISION_FROZEN'},{status:503,headers:{'X-Lion-Admission':'frozen'}});
 if(path==='/api/offline')return Response.json({error:'UPSTREAM_UNAVAILABLE'},{status:503});
 if(path==='/api/failure')return Response.json({error:'PRIVATE_PAYLOAD'},{status:400});
 return Response.json({status:'RECORDED'});
}
const context={window:null,document,location:{href:'http://127.0.0.1:18765/',origin:'http://127.0.0.1:18765'},fetch:nativeFetch,URL,URLSearchParams,Request,Response,Headers,Blob,crypto:require('node:crypto').webcrypto,performance,addEventListener:(k,v)=>listeners[k]=v,setInterval:f=>intervals.push(f),setTimeout:()=>{},console};context.window=context;vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),context);
(async()=>{
 listeners.DOMContentLoaded();
 await context.fetch('/api/guarded');
 await context.fetch('/api/offline');
 await context.fetch('/api/failure',{method:'POST',body:'PRIVATE_PROMPT'});
 assert.match(calls.find(c=>c.path==='/api/failure').trace,/^[a-f0-9]{32}$/);
 listeners.error({error:{name:'TypeError',message:'PRIVATE_KEY'}});
 listeners.unhandledrejection({reason:{name:'Error',message:'PRIVATE_KEY'}});
 intervals[0](); await new Promise(r=>setTimeout(r,30));
 const captured=calls.find(c=>c.path==='/api/debug/client');assert(captured);
 assert(!captured.body.includes('/api/guarded'));assert(captured.body.includes('/api/offline'));assert(!captured.body.includes('PRIVATE'));assert(captured.body.includes('UI_ERROR'));assert(captured.body.includes('HTTP_ERROR'));
 await top.children.find(n=>n.id==='diagnostics-button').click();
 const dialog=body.children.find(n=>n.id==='studio-diagnostics');assert(dialog.open);
 const cards=dialog.children.find(n=>n.className==='debug-topology');assert.equal(cards.children.length,7);
 await cards.children[3].click();assert(calls.some(c=>c.path==='/api/debug/events'));
 const controls=dialog.children.find(n=>n.className==='debug-controls');await controls.children.find(n=>n.textContent==='Pobierz raport JSON').click();
 assert(calls.filter(c=>c.path==='/api/debug/report').length>=2);
 assert(!calls.some(c=>c.path.includes('/login')||c.path.includes('/chat')||c.path.includes('/dispatch')));
 console.log('PASS');
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        result=subprocess.run(['node','-e',script,str(source)],capture_output=True,text=True,timeout=10)
        self.assertEqual(result.returncode,0,result.stderr);self.assertIn('PASS',result.stdout)
