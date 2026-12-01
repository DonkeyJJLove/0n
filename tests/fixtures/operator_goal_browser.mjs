
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
const conf=JSON.parse(readFileSync(process.argv[2],"utf8"));
const ws=new WebSocket(conf.ws); let id=0; const pending=new Map(), responses=[];
await new Promise((ok,fail)=>{ws.addEventListener("open",ok,{once:true});ws.addEventListener("error",fail,{once:true})});
function call(method,params={}){return new Promise((resolve,reject)=>{const n=++id;pending.set(n,{resolve,reject});ws.send(JSON.stringify({id:n,method,params}))})}
ws.addEventListener("message",ev=>{const m=JSON.parse(ev.data);
 if(m.id){const x=pending.get(m.id);pending.delete(m.id);if(x)m.error?x.reject(Error(JSON.stringify(m.error))):x.resolve(m.result)}
 if(m.method==="Fetch.requestPaused"){
  const {requestId,request}=m.params;
  const body=request.url.endsWith("/api/supervision/session")?{token:conf.token}:{run_id:"live-manual-fixture",state:"READY",components:[{id:"studio",status:"PASS",summary:"fixture",evidence:{}}]};
  call("Fetch.fulfillRequest",{requestId,responseCode:200,responseHeaders:[{name:"Content-Type",value:"application/json"}],body:Buffer.from(JSON.stringify(body)).toString("base64")}).catch(console.error);
 }
 if(m.method==="Network.responseReceived"){const r=m.params.response;if(/\/api\/(simulate|development\/selection\/resolve|development\/problem\/prepare|source\/analyze)/.test(r.url))responses.push([new URL(r.url).pathname,r.status]);}
});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
async function js(expression){const r=await call("Runtime.evaluate",{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;}
async function wait(expression,label,timeout=14000){const t=Date.now();while(Date.now()-t<timeout){try{const x=await js(expression);if(x)return x}catch{}await sleep(100)}throw Error("TIMEOUT "+label+" "+JSON.stringify(await js("({live:document.querySelector('#live-status')?.textContent,manual:document.querySelector('#ps-bound-identity')?.textContent,status:document.querySelector('#cm-status')?.textContent,scene:window.LionStudio?.state?.selection})").catch(()=>null)))}

try{
 await call("Runtime.enable");await call("Network.enable");await call("Page.enable");
 await call("Fetch.enable",{patterns:[{urlPattern:"*/api/supervision/session",requestStage:"Request"},{urlPattern:"*/api/supervision",requestStage:"Request"}]});
 await call("Page.navigate",{url:conf.url});
 await wait("Number(document.querySelector('#live-status')?.dataset.generation)>0&&window.LionStudio?.state?.project?.artifacts?.some(a=>a.name==='run_core.py')&&!!window.LionCommunication","LIVE boot");
 const original=await js("LionStudio.state.project.artifacts.find(a=>a.name==='run_core.py').id");
 await js("LionStudio.executeAction('select',{id:"+JSON.stringify(original)+"})");
 await js("LionCommunication.openDevelopment()");
 await wait("document.querySelector('#ps-bound-identity')?.dataset.selectionStatus==='READY'","Manual");
 const paste="  Żółć 🦁\r\n"+("x".repeat(12000))+"\r\nFINAL  ";
 const testPaste=async value=>js("(()=>{const g=document.querySelector('#ps-goal'),d=new DataTransfer();d.setData('text/plain',"+JSON.stringify(value)+");g.select();g.dispatchEvent(new ClipboardEvent('paste',{clipboardData:d,bubbles:true,cancelable:true}));return g.value.length;})()");
 const plen=await testPaste(paste);
 if(plen<=6000)throw Error("paste truncated");
 await wait("!document.querySelector('#ps-prepare')?.disabled&&document.querySelector('#ps-goal-integrity')?.textContent.includes('SHA-256')","paste integrity");
 const pasteSha=createHash("sha256").update(paste,"utf8").digest("hex");
 const pasteNote=await js("document.querySelector('#ps-goal-integrity').textContent");
 if(!pasteNote.includes(pasteSha))throw Error("raw paste bytes changed: "+pasteNote+" expected "+pasteSha);
 console.log("PASTE",plen,pasteNote);
 // Oversized paste must preserve its visible content and never be admitted.
 await testPaste("x".repeat(65537));
 await wait("document.querySelector('#ps-prepare').disabled&&document.querySelector('#ps-goal').value.length===65537","oversize refusal");
 console.log("OVERSIZE_REFUSED");
 await call("DOM.enable");
 const root=await call("DOM.getDocument");
 const file=await call("DOM.querySelector",{nodeId:root.root.nodeId,selector:"#ps-goal-file"});
 await call("DOM.setFileInputFiles",{nodeId:file.nodeId,files:[conf.goal_file]});
 await wait("!document.querySelector('#ps-prepare')?.disabled&&document.querySelector('#ps-goal-integrity')?.textContent.includes("+JSON.stringify(conf.goal_pin.sha256)+")","full file imported");
 await js("(()=>{const q=s=>document.querySelector(s),p=q('#ps-provider');p.value='LOCAL';p.dispatchEvent(new Event('change',{bubbles:true}));const d=q('#ps-delivery-mode');d.value='DESIGN';d.dispatchEvent(new Event('change',{bubbles:true}));q('#ps-prepare').click();})()");
 await wait("document.querySelector('#ps-start')&&!document.querySelector('#ps-start').disabled","prepared full goal",22000);
 // A subsequent edit cannot activate the previously prepared program.
 await js("(()=>{const g=document.querySelector('#ps-goal');g.value+='changed';g.dispatchEvent(new Event('input',{bubbles:true}));})()");
 await wait("document.querySelector('#ps-start').disabled","changed draft start blocked");
 console.log("FULL_GOAL_BROWSER_PASS",JSON.stringify(conf.goal_pin));
 console.log("HTTP",JSON.stringify(responses));
}catch(e){console.error(String(e));console.error(JSON.stringify(responses));process.exitCode=1}
finally{ws.close()}
