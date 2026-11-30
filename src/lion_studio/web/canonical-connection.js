/* Shared projection of the existing L7/LOCAL owners. Viewing never starts a
 * service, submits a question, resumes a queue or changes a session binding. */
const pins=['request_id','conversation_id','request_message_id','binding_epoch','lane_id','context_digest','shared_context_digest','projection_digest'];
const subscribers=new Set(),reads=new Map();
let observed=null,pending=null,timer=null,busy=false,lastAction='',panelNumber=0;
const element=(tag,text='',attrs={})=>{const n=document.createElement(tag);n.textContent=text;for(const [k,v]of Object.entries(attrs))n.setAttribute(k,String(v));return n;};
async function api(path,body){
 const state=globalThis.document?.querySelector('#studio')?.dataset?.supervision;
 const frozen=state && state!=='READY';
 if(!frozen && window.LionStudio?.apiWorkbench)return window.LionStudio.apiWorkbench(path,body);
 const options=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Lion-Token':(await(await fetch(frozen?'/api/supervision/session':'/api/state')).json()).token},body:JSON.stringify(body)};
 const response=await fetch(path,options),value=await response.json();if(!response.ok)throw Error(value.error||response.statusText);return value;
}
export function connectionView(canonical={},runtime={}){
 canonical=canonical.result||canonical;runtime=runtime.result||runtime;
 const browser=canonical.browser||{},session=canonical.session||{},local=runtime.services?.local_model||{};
 const blockers=Array.isArray(browser.blockers)?browser.blockers:[];
 return {canonical,session,blockers,ready:canonical.status==='READY',
  localConnected:local.status==='CONNECTED',localModels:local.models||[],
  summary:'SaaS: '+(canonical.status==='READY'?'gotowy':canonical.readiness_phase==='SESSION_STARTING'?'przygotowanie sesji':canonical.readiness_phase==='LOGIN_REQUIRED'?'wymaga logowania':canonical.reason||canonical.status||'nieodczytany')+
   ' · sesja: '+(session.session_observed||'nieodczytana')+' · oczekiwania: '+(browser.unresolved_count??blockers.length)+
   ' · LOCAL: '+(local.status==='CONNECTED'?'dostępny':local.status||'nieodczytany')};
}
export function waitingActionBody(row,action,now=Date.now()){
 const body={schema:'lion.canonical-saas-'+(action==='read'?'read':'close')+'-wait/v1'};
 if(!['read','close'].includes(action)||row?.recovery_eligible!==true)throw Error('EXACT_WAIT_NOT_RECOVERABLE');
 for(const key of [...pins,'dispatch_digest']){
  const value=row[key];if(key==='binding_epoch'?(!Number.isInteger(value)||value<1):(typeof value!=='string'||!value))throw Error('EXACT_WAIT_PIN_MISSING: '+key);
  body[key]=value;
 }
 if(row.synchronization_checkpoint_digest)body.synchronization_checkpoint_digest=row.synchronization_checkpoint_digest;
 body.expires_at=new Date(now+60000).toISOString();return body;
}
const visible=host=>host.isConnected&&!host.closest('[hidden]')&&(!host.closest('dialog')||host.closest('dialog').open);
function notify(){for(const item of [...subscribers]){if(!item.host.isConnected){subscribers.delete(item);continue;}item.render();}}
export async function readConnection(){
 if(pending)return pending;
 pending=(async()=>{
  const result=await Promise.allSettled([api('/api/canonical/status'),api('/api/runtime/status')]);
  observed=connectionView(result[0].status==='fulfilled'?result[0].value:{status:'UNAVAILABLE',reason:String(result[0].reason?.message||'STUDIO_CONNECTION_UNAVAILABLE')},result[1].status==='fulfilled'?result[1].value:{});
  notify();return observed;
 })();try{return await pending;}finally{pending=null;}
}
async function action(fn){if(busy)return;busy=true;notify();try{await fn();}catch(error){lastAction=error.message||String(error);}finally{busy=false;await readConnection();notify();}}
async function recover(row,kind){
 // Reacquire the exact owner row. An old screen selection cannot target a
 // successor request, and an unseen row never becomes a default candidate.
 const fresh=await readConnection(),current=fresh.blockers.find(value=>pins.every(key=>value[key]===row[key])&&value.dispatch_digest===row.dispatch_digest);
 if(!current)throw Error('Oczekiwanie zmieniło się. Odczytaj bieżący stan.');
 if(kind==='close'&&!reads.has(row.dispatch_digest))throw Error('Najpierw odczytaj wynik tej wysyłki.');
 if(kind==='close'&&!window.confirm('Zakończyć lokalne oczekiwanie na tę konkretną wysyłkę?\n'+row.request_id+'\nHistoria zostaje zachowana. To nie potwierdza wykonania misji i nie wysyła pytania ponownie.'))return;
 const result=await api('/api/runtime/conversations/'+(kind==='read'?'read':'close')+'-waiting',waitingActionBody(current,kind));
 reads.set(row.dispatch_digest,result);lastAction=(kind==='read'?'Odczyt: ':'Zakończenie oczekiwania: ')+(result.state||'UNKNOWN')+' · '+row.request_id+' · nowych wysłań: '+result.external_send_count;
}
export function mountConnection(host){
 const shell=element('details','',{'class':'lion-connection'}),summary=element('summary','Połączenie SaaS / LOCAL'),body=element('div','',{'class':'lion-connection-body'}),status=element('p','',{'role':'status'});
 const id='lion-connection-details-'+(++panelNumber);shell.id=id;
 shell.append(summary,body);host.append(shell);
 function button(label,fn,disabled=false){const n=element('button',label,{'type':'button'});n.disabled=busy||disabled;n.addEventListener('click',()=>action(fn));return n;}
 let rendered=null;
 function render(){
  const fingerprint=JSON.stringify([observed?.summary,observed?.session.surface,observed?.session.login_window_visible,observed?.canonical.components,observed?.canonical.login,observed?.canonical.mcp_return_transport,observed?.blockers,busy,lastAction,[...reads]]);
  if(fingerprint===rendered)return;rendered=fingerprint;
  summary.textContent=observed?.summary||'Połączenie SaaS / LOCAL · odczytywanie stanu';body.replaceChildren();
  const controls=element('div','',{'class':'lion-connection-actions'});
  controls.append(button('Sprawdź połączenie',()=>readConnection()),button('Uruchom most SaaS',async()=>{await api('/api/holomosaic/browser/start',{show:false});lastAction='Przygotowanie mostu zlecone; stan usług zostanie odczytany.';}),
   button('Zaloguj do SaaS',async()=>{const r=await api('/api/canonical/login',{});lastAction='Okno własnej sesji LION: '+(r.status||r.result?.status||'UNKNOWN')+'. Odczyt pokaże wynik otwarcia.';}),
   button('Uruchom LOCAL',async()=>{await api('/api/services/ensure',{service_ids:['local_model']});lastAction='Sprawdzono usługę LOCAL; nie uruchomiono inferencji.';}));
  body.append(controls);
  if(observed){
   const c=observed.canonical,s=observed.session;
   const services=Object.entries(c.components||{}).map(([id,value])=>id+': '+(value.listening?'działa':'nie odpowiada')).join(' · ');
   body.append(element('p',services||'Brak potwierdzenia usług mostu.'),element('p','Ekran SaaS: '+(s.surface||'UNKNOWN')+' · okno logowania: '+(s.login_window_visible?'widoczne':'ukryte')+' · '+(c.login?.reason||c.login?.status||'Logowanie nie zostało zlecone.')));
   const mcp=c.mcp_return_transport||{};
   body.append(element('p','Powrót odpowiedzi: SentinelX · '+(mcp.host_id||'host niepotwierdzony')+' · stan: '+(mcp.online||'UNKNOWN')+' · pełny obieg: '+(c.live_saas_roundtrip||'NOT_VERIFIED')+'. Gotowość lokalnych usług nie potwierdza odpowiedzi SaaS.'));
   for(const row of observed.blockers){
    const item=element('article','',{'class':'lion-connection-wait'});item.append(element('strong',row.request_id),element('small',row.conversation_id+' · '+row.state+' · '+row.admission_state));
    item.append(button('Odczytaj wynik tej wysyłki',()=>recover(row,'read'),row.recovery_eligible!==true),button('Zakończ to oczekiwanie',()=>recover(row,'close'),!reads.has(row.dispatch_digest)||row.recovery_eligible!==true));
    const read=reads.get(row.dispatch_digest);if(read)item.append(element('p','Ostatni odczyt: '+read.state+' · zamknięcie potwierdzone: '+String(read.closed===true)));
    body.append(item);
   }
  }
  status.textContent=lastAction;body.append(status,element('small','Widoczny ekran sesji nie potwierdza odpowiedzi modelu. LOCAL i SaaS zachowują przypięte rozmowy; odczyt nie ponawia pytań.'));
 }
 const item={host,render};subscribers.add(item);render();readConnection().catch(error=>{lastAction=error.message;notify();});
 if(!timer)timer=setInterval(()=>{for(const item of [...subscribers])if(!item.host.isConnected)subscribers.delete(item);if([...subscribers].some(item=>visible(item.host)))readConnection().catch(()=>{});if(!subscribers.size){clearInterval(timer);timer=null;}},5000);
 return {id,open(){shell.open=true;summary.focus();return readConnection();},
  destroy(){subscribers.delete(item);shell.remove();}};
}
globalThis.LionCanonicalConnection=Object.freeze({mount:mountConnection,read:readConnection});
