
import {readFileSync} from "node:fs";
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
 await call("Emulation.setEmulatedMedia",{features:[{name:"prefers-reduced-motion",value:"reduce"}]});
 await call("Fetch.enable",{patterns:[{urlPattern:"*/api/supervision/session",requestStage:"Request"},{urlPattern:"*/api/supervision",requestStage:"Request"}]});
 await call("Page.navigate",{url:conf.url});
 await wait("Number(document.querySelector('#live-status')?.dataset.generation)>0&&window.LionStudio?.state?.project?.artifacts?.some(a=>a.name==='run_core.py')&&!!window.LionCommunication","LIVE boot");
 const original=await js("LionStudio.state.project.artifacts.find(a=>a.name==='run_core.py').id");
 await js("LionStudio.executeAction('select',{id:"+JSON.stringify(original)+"})");
 await js("document.querySelector('.commandbar [data-action=\"simulate\"]').click()");
 await wait("!!LionStudio.scene.getSimulationFrame()&&!!document.querySelector('#simulation-playback')","simulation frame");
 console.log("SIMULATION_FRAME",JSON.stringify(await js("({state:document.querySelector('#simulation-playback')?.dataset.state,frame:!!LionStudio.scene.getSimulationFrame(),camera:document.querySelector('#scene')?.dataset.simulationCamera})")));
 await js("document.querySelector('[data-action=simulation-replay]').click()");
 await wait("document.querySelector('#simulation-playback')?.dataset.state==='playing'","active replay");
 console.log("SIMULATION_PLAYING");
 await js("LionCommunication.openDevelopment()");
 await wait("document.querySelector('#ps-bound-identity')?.dataset.selectionStatus==='READY'","Manual during simulation");
 console.log("MANUAL_ACTIVE",JSON.stringify(await js("({id:document.querySelector('#ps-bound-identity').dataset.primaryArtifactId,text:document.querySelector('#ps-bound-identity').textContent.slice(0,200),canvases:document.querySelectorAll('#communication-devices canvas').length})")));
 if(await js("document.querySelector('#ps-bound-identity').dataset.primaryArtifactId")!==original)throw Error("wrong primary");
 await js("document.querySelector('#communication-devices').close()");
 await js("LionStudio.executeAction('select',{id:"+JSON.stringify(original)+"})");
 await js("LionSourceExplorer.inspectArtifact(LionStudio.state.project.artifacts.find(a=>a.id==="+JSON.stringify(original)+"))");
 await wait("!!LionStudio.state.project.metadata.source_model?.live_parent&&LionStudio.state.project.artifacts.some(a=>a.name==='run')","source interior");
 await js("LionStudio.executeAction('select',{id:LionStudio.state.project.artifacts.find(a=>a.name==='run').id})");
 await js("LionCommunication.openDevelopment()");
 await wait("document.querySelector('#ps-bound-identity')?.dataset.selectionStatus==='READY'","Manual interior");
 console.log("MANUAL_INTERIOR",JSON.stringify(await js("({id:document.querySelector('#ps-bound-identity').dataset.primaryArtifactId,text:document.querySelector('#ps-bound-identity').textContent.slice(0,200)})")));
 const innerId=await js("document.querySelector('#ps-bound-identity').dataset.primaryArtifactId");
 await js("document.querySelector('#cm-pick-artifact').click()");
 await wait("[...document.querySelectorAll('#cm-artifact-picker .cm-picker-items button')].some(b=>b.textContent.startsWith('run · '))","Manual picker");
 await js("[...document.querySelectorAll('#cm-artifact-picker .cm-picker-items button')].find(b=>b.textContent.startsWith('run · ')).click()");
 await wait("!document.querySelector('#cm-artifact-picker')&&document.querySelector('#ps-bound-identity')?.dataset.selectionStatus==='READY'","Manual picker selection");
 if(await js("document.querySelector('#ps-bound-identity').dataset.primaryArtifactId")!==innerId)throw Error("picker changed identity");
 await js("(()=>{const q=s=>document.querySelector(s),g=q('#ps-goal');g.value='Przygotuj projekt rozwoju funkcji.';g.dispatchEvent(new Event('input',{bubbles:true}));const p=q('#ps-provider');p.value='LOCAL';p.dispatchEvent(new Event('change',{bubbles:true}));const d=q('#ps-delivery-mode');d.value='DESIGN';d.dispatchEvent(new Event('change',{bubbles:true}));})()");
 await wait("!document.querySelector('#ps-prepare')?.disabled","symbol prepare ready");
 await js("document.querySelector('#ps-prepare').click()");
 await wait("document.querySelector('#ps-start')&&!document.querySelector('#ps-start').disabled","symbol prepared");
 console.log("MANUAL_PICKER_PREPARED",innerId);

 await js("document.querySelector('#communication-devices').close()");
 await js("LionStudio.returnSourceView()");
 await wait("!!LionStudio.state.project.metadata.live_generation&&!LionStudio.state.project.metadata.source_model","return");
 if(await js("!!LionStudio.scene.getSimulationFrame()"))throw Error("old simulation camera retained after navigation");
 if(!await js("!!LionStudio.state.simulation?.source_process?.run_id"))throw Error("recorded simulation lost on return");
 console.log("CAMERA_RELEASE_HISTORY_RETAINED");
 await js("LionStudio.executeAction('select',{id:"+JSON.stringify(original)+"})");
 await js("LionCommunication.openDevelopment()");
 await wait("document.querySelector('#ps-bound-identity')?.dataset.selectionStatus==='READY'","Manual return");
 await js("(()=>{const q=s=>document.querySelector(s),g=q('#ps-goal');g.value='Przygotuj projekt rozwoju wybranego artefaktu bez wykonywania misji.';g.dispatchEvent(new Event('input',{bubbles:true}));const p=q('#ps-provider');p.value='LOCAL';p.dispatchEvent(new Event('change',{bubbles:true}));const d=q('#ps-delivery-mode');d.value='DESIGN';d.dispatchEvent(new Event('change',{bubbles:true}));})()");
 await wait("!document.querySelector('#ps-prepare')?.disabled","prepare ready");
 await js("document.querySelector('#ps-prepare').click()");
 await wait("document.querySelector('#ps-start')&&!document.querySelector('#ps-start').disabled","prepared, not launched");
 console.log("MANUAL_PREPARED",JSON.stringify(await js("({id:document.querySelector('#ps-bound-identity').dataset.primaryArtifactId,text:document.querySelector('#ps-bound-identity').textContent.slice(0,200),startEnabled:!document.querySelector('#ps-start').disabled})")));
 console.log("HTTP",JSON.stringify(responses));console.log("PASS");
}catch(e){console.error(String(e));console.error(JSON.stringify(responses));process.exitCode=1}
finally{ws.close()}
