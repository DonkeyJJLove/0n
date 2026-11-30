/* Trusted declarative runner; selected candidate assets never enter Node. */
const {app,BrowserWindow,session}=require('electron');
const fs=require('node:fs'),http=require('node:http'),crypto=require('node:crypto'),path=require('node:path');
const trace=[];const mark=phase=>{trace.push(phase);if(trace.length>32)trace.shift();fs.writeFileSync(path.join(__dirname,'trace.json'),JSON.stringify(trace));};
mark('ELECTRON_IMPORTED');
app.disableHardwareAcceleration();
app.commandLine.appendSwitch('js-flags','--max-old-space-size=256');
app.commandLine.appendSwitch('disable-background-networking');
app.commandLine.appendSwitch('disable-component-update');
app.commandLine.appendSwitch('dns-prefetch-disable');
app.commandLine.appendSwitch('host-resolver-rules','MAP * ~NOTFOUND, EXCLUDE 127.0.0.1');
app.setPath('userData',path.join(__dirname,'profile'));
mark('PRIVATE_PROFILE_SET');
let server,window;const output=path.join(__dirname,'result.json');
const finish=(code,value)=>{if(value)fs.writeFileSync(output,JSON.stringify(value));window?.destroy();server?.close();app.exit(code);};
setTimeout(()=>finish(3,{schema:'lion.declarative-ui-error/v1',reason:'bounded runner deadline'}),40000).unref();
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const expected=a=>Object.values(a.value)[0];
function compare(a,before,after,original){
 const value=expected(a);
 switch(a.op){
  case 'equals':return typeof after===typeof value&&after===value;
  case 'not_equals':return typeof after===typeof value&&after!==value;
  case 'contains':return typeof after==='string'&&after.includes(value);
  case 'not_contains':return typeof after==='string'&&!after.includes(value);
  case 'gte':return typeof after==='number'&&after>=value;
  case 'lte':return typeof after==='number'&&after<=value;
  case 'delta_gte':return typeof after==='number'&&typeof before==='number'&&after-before>=value;
  case 'abs_delta_gte':return typeof after==='number'&&typeof before==='number'&&Math.abs(after-before)>=value;
  case 'ratio_to_original_gte':return typeof after==='number'&&typeof original==='number'&&original!==0&&after/original>=value;
  default:throw Error('unsupported predicate');
 }
}
app.whenReady().then(async()=>{
 mark('APP_READY');
 const input=JSON.parse(fs.readFileSync(path.join(__dirname,'input.json'),'utf8'));
 if(input.schema!=='lion.declarative-ui-input/v1')throw Error('input schema');
 const observer=fs.readFileSync(path.join(__dirname,'declarative-ui-observer.js'),'utf8');
 const cadFixture=fs.readFileSync(path.join(__dirname,'cad-verification-fixture.js'),'utf8');
 const geometryContract=fs.readFileSync(path.join(__dirname,'cad-geometry-contract.mjs'),'utf8');
 const studioFixture=fs.readFileSync(path.join(__dirname,'studio-communication-fixture.js'),'utf8');
 const spec=input.specification,secret=crypto.randomBytes(24).toString('hex');
 const cad=spec.surface.kind==='CAD_CONTROLS';
 const studio=spec.surface.kind==='STUDIO_COMMUNICATION';
 const aliases=cad?{'controls.js':'src/lion_studio/web/scene-controls.js','controls.css':'src/lion_studio/web/scene-controls.css','renderer.js':'src/lion_studio/web/renderer.js'}:
  studio?{'communication.js':'src/lion_studio/web/communication-devices.js','communication.css':'src/lion_studio/web/communication-devices.css'}:null;
 const entry=cad||studio?'index.html':spec.surface.entry;
 let group='baseline',blocked=0,serial=0;
 server=http.createServer((req,res)=>{
  const prefix='/'+secret+'/';
  if(req.method!=='GET'||!req.url?.startsWith(prefix)||req.url.includes('?')){res.writeHead(404);return res.end();}
  let name;try{name=decodeURIComponent(req.url.slice(prefix.length));}catch{res.writeHead(404);return res.end();}
  res.setHeader('Content-Security-Policy',"default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'none'; img-src 'self' data:; font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-src 'none'; worker-src 'none'");
  res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');
  if(cad&&name==='index.html'){
   res.setHeader('Content-Type','text/html; charset=utf-8');
   return res.end('<!doctype html><meta charset="utf-8"><style>*{box-sizing:border-box}html,body{margin:0;background:#0b1729}#canvas-wrap{position:relative;width:1200px;height:700px}canvas{display:block;width:100%;height:100%}</style><link rel="stylesheet" href="controls.css"><div id="canvas-wrap"><canvas id="scene"></canvas></div><script type="module" src="fixture.js"></script>');
  }
  if(cad&&name==='fixture.js'){res.setHeader('Content-Type','text/javascript');return res.end(cadFixture);}
  if(studio&&name==='index.html'){
   res.setHeader('Content-Type','text/html; charset=utf-8');
   const style=Object.hasOwn(input[group],aliases['communication.css'])?'<link rel="stylesheet" href="communication.css">':'';
   return res.end('<!doctype html><meta charset="utf-8"><style>body{margin:0;background:#0b1729;font-family:Arial,sans-serif}button{min-height:32px}</style>'+style+'<button id="communication-devices-button" type="button">Otwórz konfigurator</button><script src="studio-fixture.js"></script><script type="module" src="communication.js"></script>');
  }
  if(studio&&name==='studio-fixture.js'){res.setHeader('Content-Type','text/javascript');return res.end(studioFixture);}
  if(cad&&name==='cad-geometry-contract.mjs'){res.setHeader('Content-Type','text/javascript');return res.end(geometryContract);}
  const selected=aliases?aliases[name]:name;
  if(!selected||!Object.hasOwn(input[group],selected)){res.writeHead(404);return res.end();}
  const suffix=name.toLowerCase();
  const type=suffix.endsWith('.css')?'text/css':suffix.endsWith('.html')||suffix.endsWith('.htm')?'text/html':suffix.endsWith('.json')?'application/json':suffix.endsWith('.svg')?'image/svg+xml':'text/javascript';
  res.setHeader('Content-Type',type+'; charset=utf-8');res.end(input[group][selected]);
 });
 // This asset server is also the session's non-forwarding proxy sink.
 // WebRTC TCP tunnels cannot escape through a system-configured proxy.
 server.on('connect',(_request,socket)=>socket.destroy());
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const origin='http://127.0.0.1:'+server.address().port,prefix=origin+'/'+secret+'/';
 const execute=code=>window.webContents.executeJavaScriptInIsolatedWorld(999,[{code}]);
 const call=async(name,args=[])=>{
  const value=await execute('globalThis.__lionUI.dispatch('+JSON.stringify(name)+','+JSON.stringify(args)+')');
  if(!value||value.ok!==true)throw Error(value?.error?.reason||'invalid isolated observer response');
  return value.value;
 };
 let surfaceObservation=null;const candidateSurfaces=[];
 async function open(){
  mark('OPEN_START');
  const previous=window;
  const isolated=session.fromPartition('declarative-ui-'+secret+'-'+(++serial),{cache:false});
  mark('BEFORE_PROXY');
  await isolated.setProxy({mode:'fixed_servers',proxyRules:'127.0.0.1:'+server.address().port,proxyBypassRules:'127.0.0.1'});
  mark('AFTER_PROXY');
  isolated.setPermissionCheckHandler(()=>false);isolated.setPermissionRequestHandler((w,p,callback)=>callback(false));
  isolated.on('will-download',event=>event.preventDefault());
  isolated.webRequest.onBeforeRequest((details,callback)=>{
   const denied=!details.url.startsWith(prefix);if(denied)blocked++;callback({cancel:denied});
  });
  mark('BEFORE_WINDOW');
  window=new BrowserWindow({show:false,width:spec.viewport.width,height:spec.viewport.height,frame:false,useContentSize:true,
   webPreferences:{session:isolated,sandbox:true,contextIsolation:true,nodeIntegration:false,webviewTag:false,
    devTools:false,backgroundThrottling:false,webSecurity:true,offscreen:true}});
  // Keep one native window alive across the asynchronous session setup.
  // The default Electron application quits when its last window closes.
  previous?.destroy();
  mark('AFTER_WINDOW');window.webContents.setWindowOpenHandler(()=>({action:'deny'}));
  mark('BEFORE_WEBRTC');
  window.webContents.setWebRTCIPHandlingPolicy('disable_non_proxied_udp');
  if(window.webContents.getWebRTCIPHandlingPolicy()!=='disable_non_proxied_udp')throw Error('unqualified WebRTC network policy');
  mark('AFTER_WEBRTC');
  window.webContents.on('will-attach-webview',event=>event.preventDefault());
  window.webContents.on('will-navigate',(event,url)=>{if(!url.startsWith(prefix))event.preventDefault();});
  mark('BEFORE_ZOOM');window.webContents.setZoomFactor(1);mark('AFTER_ZOOM');
  mark('BEFORE_LOAD');
  await window.loadURL(prefix+entry.split('/').map(encodeURIComponent).join('/'));
  mark('AFTER_LOAD');mark('BEFORE_EMULATION');
  // Chromium requires a live RenderViewHost; before the initial navigation
  // this native API can terminate the process before JavaScript can catch it.
  window.webContents.enableDeviceEmulation({screenPosition:'desktop',viewSize:spec.viewport,deviceScaleFactor:1,scale:1});
  mark('AFTER_EMULATION');mark('BEFORE_OBSERVER');await execute(observer);mark('AFTER_OBSERVER');
  const selector=spec.surface.ready_selector||(cad?'#scene-cad-panel':studio?'#communication-devices':'body');
  for(let i=0;i<100;i++){if(await call('exists',[selector]))break;if(i===99)throw Error('ready selector unavailable');await delay(20);}
  await delay(35);
  const viewport=await call('viewport');
  if(viewport.width!==spec.viewport.width||viewport.height!==spec.viewport.height)throw Error('unqualified native viewport');
  mark('OPEN_READY');
 }
 async function act(action){
  if(action.action==='wait')return delay(action.ms);
  if(action.action==='input'){await call('input',[action.selector,action.value]);return delay(35);}
  if(action.action==='key'){
   await call('focus',[action.selector]);window.webContents.sendInputEvent({type:'keyDown',keyCode:action.key});
   window.webContents.sendInputEvent({type:'keyUp',keyCode:action.key});return delay(35);
  }
  const start=await call('point',[action.selector]);
  window.webContents.sendInputEvent({type:'mouseMove',...start});
  window.webContents.sendInputEvent({type:'mouseDown',button:'left',clickCount:1,...start});
  if(action.action==='drag')for(let i=1;i<=8;i++){
   window.webContents.sendInputEvent({type:'mouseMove',button:'left',x:Math.round(start.x+action.dx*i/8),y:Math.round(start.y+action.dy*i/8)});await delay(10);
  }
  const end=action.action==='drag'?{x:Math.round(start.x+action.dx),y:Math.round(start.y+action.dy)}:start;
  window.webContents.sendInputEvent({type:'mouseUp',button:'left',clickCount:1,...end});await delay(50);
 }
 async function runCases(){
  const rows=[];
  for(const scenario of spec.cases){
   const row={case:scenario.id,status:'FAIL',before:[],after:[],completed_actions:0};
   let stage='OPEN',surface=null;
   try{
    await open();
    for(const a of scenario.assertions){
     try{row.before.push(await call('measure',[a]));}
     catch{row.before.push(null);}
    }
    stage='ACTION';
    for(const action of scenario.actions){await act(action);row.completed_actions++;}
    stage='MEASUREMENT';
    // Collect every declared observation. One unresolved selector must not
    // hide the remaining measurements or masquerade as a measured predicate.
    row.measurement_errors=[];
    for(const a of scenario.assertions){
     try{row.after.push(await call('measure',[a]));}
     catch(error){row.after.push(null);row.measurement_errors.push({id:a.id,selector:a.selector,
      reason:String(error.message).slice(0,500)});}
    }
    if(row.measurement_errors.length)throw Error('declared observation could not be measured: '+row.measurement_errors[0].reason);
    row.status='OBSERVED';
   }catch(error){row.reason=String(error.message).slice(0,500);
    row.failure_stage=stage;
   }
   const measured=row.after.length-(row.measurement_errors?.length||0);
   row.measurement_status=row.status==='OBSERVED'?'COMPLETE':measured>0?'PARTIAL':'NONE';
   if(group==='candidate'){
    try{surface={...await call('landmarks'),phase:stage==='MEASUREMENT'?'AFTER_ACTIONS':stage+'_FAILED',
     case:scenario.id,completed_actions:row.completed_actions};}catch{}
    candidateSurfaces.push(surface);
   }
   rows.push(row);
  }
  return rows;
 }
 const baseline=(cad?Object.keys(aliases).every(k=>Object.hasOwn(input.baseline,aliases[k])):studio?Object.hasOwn(input.baseline,aliases['communication.js']):Object.hasOwn(input.baseline,entry))?await runCases():[];
 group='candidate';const measured=await runCases(),cases=[],baselineEvaluation=[];
 for(let i=0;i<spec.cases.length;i++){
  const scenario=spec.cases[i],row=measured[i],old=baseline[i];
  const result={case:scenario.id,status:'FAIL',assertions:[],measurement_status:row.measurement_status,
   ...(row.reason?{reason:row.reason,failure_stage:row.failure_stage,measurement_errors:row.measurement_errors||[]}:{})};
  if(row.after.length===scenario.assertions.length){
   for(let j=0;j<scenario.assertions.length;j++){
    const a=scenario.assertions[j],before=row.before[j],after=row.after[j],original=old?.before?.[j];
    if(row.measurement_errors?.some(error=>error.id===a.id)){
     result.assertions.push({id:a.id,status:'UNMEASURED'});continue;
    }
    const okay=compare(a,before,after,original);
    result.assertions.push({id:a.id,status:okay?'PASS':'FAIL',observed:{before,after,...(original!==undefined?{original}:{})},expected:a.value,op:a.op});
   }
   result.status=row.measurement_status==='COMPLETE'&&result.assertions.every(a=>a.status==='PASS')?'PASS':'FAIL';
  }
  const originalResult={case:scenario.id,status:'FAIL',measurement_status:old?.measurement_status||'NONE',assertions:[]};
  if(old?.status==='OBSERVED'){
   originalResult.assertions=scenario.assertions.map((a,j)=>({id:a.id,
    status:compare(a,old.before[j],old.after[j],old.before[j])?'PASS':'FAIL',observed:old.after[j]}));
   originalResult.status=originalResult.assertions.every(a=>a.status==='PASS')?'PASS':'FAIL';
  }
  baselineEvaluation.push(originalResult);
  result.discrimination=row.measurement_status!=='COMPLETE'?'CANDIDATE_NOT_MEASURED':
   originalResult.measurement_status!=='COMPLETE'?'BASELINE_NOT_MEASURED':
   result.status!=='PASS'?'CANDIDATE_FAIL':originalResult.status==='FAIL'?'CANDIDATE_PASS_BASELINE_FAIL':'BOTH_PASS';
  cases.push(result);
 }
 const surfaceIndex=cases.findIndex(c=>c.status==='FAIL');
 surfaceObservation=candidateSurfaces[surfaceIndex<0?0:surfaceIndex]||null;
 finish(0,{schema:'lion.declarative-ui-result/v1',request_digest:input.request_digest,
  status:cases.every(c=>c.status==='PASS')?'PASS':'FAIL',cases,baseline_observations:baseline,baseline_evaluation:baselineEvaluation,
  measurement_status:cases.every(c=>c.measurement_status==='COMPLETE')?'COMPLETE':
   cases.some(c=>c.measurement_status!=='NONE')?'PARTIAL':'NONE',surface_observation:surfaceObservation,
  renderer_hidden:!window.isVisible(),sandbox:true,temporary_profile:true,external_network_allowed:false,isolated_observer:true,
  network_policy:'EXACT_LOOPBACK_ASSETS;NON_FORWARDING_PROXY;NO_EXTERNAL_DNS;NO_NON_PROXIED_UDP',
  blocked_request_count:blocked,engine:{electron:process.versions.electron,chromium:process.versions.chrome},
  input_methods:{click:'NATIVE_POINTER',drag:'NATIVE_POINTER',key:'NATIVE_KEYBOARD',input:'DOM_INPUT_AND_CHANGE'},
  qualification:'DECLARED_CASES_ONLY;REAL_CHROMIUM_DOM_AND_NATIVE_POINTER;ISOLATED_TRUSTED_OBSERVER;NO_BACKEND_OR_GENERAL_GOAL_PROOF'});
}).catch(error=>finish(2,{schema:'lion.declarative-ui-error/v1',reason:String(error.message).slice(0,800)}));
