/* Installed before the application modules, so startup failures remain visible. */
(() => {
'use strict';
const nativeFetch=window.fetch.bind(window), queue=[];
let token=null, flushing=false, opened=false, filter='', trace='', level='', report=null;
const apiURL=p=>new URL(p,location.href);
function record(event,details={}){queue.push({event,...details});if(queue.length>60)queue.shift();}
async function auth(){if(!token){const supervised=document.querySelector('#studio')?.dataset?.supervision;const r=await nativeFetch(supervised?'/api/supervision/session':'/api/state');const s=await r.json();token=s.token;if(!token)throw Error('DEBUG_SESSION_TOKEN_REQUIRED');}return token;}
async function call(path,body){const t=await auth();const r=await nativeFetch(path,{method:body===undefined?'GET':'POST',headers:{'X-Lion-Token':t,...(body===undefined?{}:{'Content-Type':'application/json'})},...(body===undefined?{}:{body:JSON.stringify(body)})});if(!r.ok){if(r.status===403)token=null;throw Error('DEBUG_HTTP_'+r.status);}return r.json();}
async function flush(){if(flushing||!queue.length)return;flushing=true;const batch=queue.splice(0,30);try{await call('/api/debug/client',{events:batch});}catch{queue.unshift(...batch);queue.splice(60);}finally{flushing=false;}}
window.fetch=async function(input,init){
 let request,path,traceId;
 try{const u=apiURL(input instanceof Request?input.url:String(input));if(u.origin!==location.origin||!u.pathname.startsWith('/api/')||u.pathname.startsWith('/api/debug/'))return nativeFetch(input,init);
 request=new Request(input instanceof Request?input:u.href,init);const headers=new Headers(request.headers);traceId=crypto.randomUUID().replaceAll('-','');headers.set('X-Lion-Trace',traceId);request=new Request(request,{headers});path=u.pathname;
 }catch{return nativeFetch(input,init);}
 const started=performance.now();
 try{const response=await nativeFetch(request);const frozen=response.status===503&&response.headers.get('X-Lion-Admission')==='frozen';if(!response.ok&&!frozen)record('HTTP_ERROR',{trace_id:response.headers.get('X-Lion-Trace')||traceId,route:path,http_status:response.status,duration_ms:Math.round(performance.now()-started)});return response;}
 catch(error){record('FETCH_FAILED',{trace_id:traceId,route:path,error_type:error?.name||'Error',error_code:'NETWORK_REQUEST_FAILED'});throw error;}
};
addEventListener('error',event=>record('UI_ERROR',{error_type:event.error?.name||'ResourceError',error_code:'USER_INTERFACE_ERROR'}));
addEventListener('unhandledrejection',event=>record('UI_REJECTION',{error_type:event.reason?.name||'Error',error_code:'UNHANDLED_PROMISE_REJECTION'}));
function node(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;}
function button(text,fn){const n=node('button',text);n.type='button';n.onclick=()=>Promise.resolve().then(fn).catch(e=>{status.textContent=e.message;});return n;}
const panel=node('dialog',undefined,'debug-dialog');panel.id='studio-diagnostics';panel.setAttribute('aria-label','Diagnostyka aplikacji');
const title=node('div',undefined,'debug-head'), status=node('p','Odczyt diagnostyki…','debug-status'), cards=node('div',undefined,'debug-topology'), controls=node('div',undefined,'debug-controls'), issues=node('div',undefined,'debug-issues'), list=node('div',undefined,'debug-events');
const heading=node('div');heading.append(node('small','0!n · REJESTRATOR APLIKACJI'),node('h2','Diagnostyka i śledzenie zapytań'));
title.append(heading,button('×',()=>panel.close()));
const traceInput=node('input');traceInput.placeholder='ID śladu lub misji';traceInput.setAttribute('aria-label','Filtr identyfikatora śladu');traceInput.onchange=()=>{trace=traceInput.value.trim();refreshEvents();};
const severity=node('select');severity.setAttribute('aria-label','Poziom zdarzeń');for(const [v,t]of [['','Wszystkie poziomy'],['ERROR','Błędy'],['WARN','Odmowy i ostrzeżenia']]){const o=node('option',t);o.value=v;severity.append(o);}severity.onchange=()=>{level=severity.value;refreshEvents();};
const pause=button('Wstrzymaj dziennik aplikacji',async()=>{await call('/api/debug/control',{enabled:!report?.recorder.enabled});await refresh();});
pause.title='Wstrzymuje dziennik UI i backendu; dziennik Node ma niezależną rotację.';
controls.append(button('Odczytaj stan',refresh),button('Połącz w tle',async()=>{await call('/api/holomosaic/browser/start',{show:false});await refresh();}),button('Pobierz raport JSON',async()=>{const value=await call('/api/debug/report');const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json;charset=utf-8'}));const a=node('a');a.href=url;a.download='0n-debug-report.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}),pause,button('Cała aplikacja',()=>{filter='';trace='';traceInput.value='';refreshEvents();}),severity,traceInput);
panel.append(title,status,cards,controls,issues,list);
async function refreshEvents(){const q=new URLSearchParams({limit:'200',...(filter?{component:filter}:{}),...(trace?(/^[a-f0-9]{32}$/.test(trace)?{trace_id:trace}:{request_id:trace}):{}),...(level?{level}:{})});const result=await call('/api/debug/events?'+q);list.replaceChildren();if(!result.items.length){list.append(node('p','Brak zdarzeń dla tego filtra. Rejestrator nie odtwarza zdarzeń sprzed instalacji.'));return;}
 for(const event of result.items){const d=node('details',undefined,'debug-event '+event.level.toLowerCase()), summary=node('summary');summary.append(node('span',event.at.slice(11,23)),node('strong',event.component+' · '+event.event),node('span',event.details.error_code||event.details.state||event.details.status||event.details.route||''));const b=button('Pokaż cały ślad',()=>{trace=event.trace_id;traceInput.value=trace;refreshEvents();});d.append(summary,b,node('pre',JSON.stringify(event,null,2)));list.append(d);}}
async function refresh(){report=await call('/api/debug/report');const v=report.versions;status.textContent=`Backend ${v.backend_loaded} · pliki ${v.files_release} · profil ${v.configured_profile} · ${report.recorder.events} zdarzeń · ${report.recorder.errors} błędów · pominięte ${report.recorder.dropped}`;pause.textContent=report.recorder.enabled?'Wstrzymaj dziennik aplikacji':'Wznów dziennik aplikacji';cards.replaceChildren();
 const states=[['http','UI → HTTP','Żądania i błędy UI'],['broker','Broker','Operacje i odmowy'],['runtime','Runtime',report.runtime.status||'UNKNOWN'],['browser','Sesja SaaS',v.running_matches_expected?'Zgodna wersja':'Wersja niepotwierdzona'],['mission','Misja → wynik','Przejścia i archiwizacja'],['service','Usługi','Uruchomienie i zależności'],['worker','Worker LOCAL','Wnioskowanie, walidacja i zapis źródeł']];
 for(const [key,label,value]of states){const card=button(label,()=>{filter=key;trace='';traceInput.value='';refreshEvents();});card.className='debug-card';card.append(node('small',value));cards.append(card);}
 issues.replaceChildren();for(const issue of report.issues){const row=node('div',undefined,'debug-issue');row.append(node('strong',issue.component+' · '+issue.code),node('p',issue.action));issues.append(row);}if(!report.issues.length)issues.append(node('p','Brak wykrytej blokady lokalnej. Utworzenie wątku i odpowiedź SaaS wymagają oddzielnego dowodu.'));
 await refreshEvents();}
function open(){if(!panel.isConnected)document.body.append(panel);panel.showModal();return refresh().catch(e=>{status.textContent=e.message;});}
addEventListener('DOMContentLoaded',()=>{document.body.append(panel);const trigger=button('Diagnostyka',open);trigger.id='diagnostics-button';trigger.setAttribute('aria-haspopup','dialog');trigger.setAttribute('aria-controls',panel.id);(document.querySelector('.top-actions')||document.body).append(trigger);document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b||panel.contains(b))return;const action=b.dataset.action||b.id;if(action&&/^[a-zA-Z0-9_.:-]{1,100}$/.test(action))record('UI_ACTION',{operation:action});},true);record('UI_BOOT');});
panel.addEventListener('close',()=>{opened=false;});panel.addEventListener('click',event=>{if(event.target===panel){const b=panel.getBoundingClientRect();if(event.clientX<b.left||event.clientX>b.right||event.clientY<b.top||event.clientY>b.bottom)panel.close();}});
setInterval(()=>{flush();if(panel.open)refreshEvents().catch(()=>{});},2500);
window.LionDiagnostics=Object.freeze({open,record});
})();
