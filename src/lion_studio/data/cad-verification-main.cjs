/* Trusted finite runner. No SaaS profile, shell, generated commands or preload. */
const {app,BrowserWindow,session}=require('electron');
const fs=require('node:fs'),http=require('node:http'),crypto=require('node:crypto');
const path=require('node:path');
app.disableHardwareAcceleration();
app.setPath('userData',path.join(__dirname,'profile'));
const output=path.join(__dirname,'result.json');
let server,window;
function finish(code,value){if(value)fs.writeFileSync(output,JSON.stringify(value));window?.destroy();server?.close();app.exit(code);}
const watchdog=setTimeout(()=>finish(3),40000);watchdog.unref();
app.whenReady().then(async()=>{
 const {assess}=await import('./cad-geometry-contract.mjs');
 const input=JSON.parse(fs.readFileSync(path.join(__dirname,'input.json'),'utf8'));
 const fixture=fs.readFileSync(path.join(__dirname,'cad-verification-fixture.js'),'utf8');
 const observer=fs.readFileSync(path.join(__dirname,'declarative-ui-observer.js'),'utf8');
 const geometryContract=fs.readFileSync(path.join(__dirname,'cad-geometry-contract.mjs'),'utf8');
 let surfaceObservation=null;
 const secret=crypto.randomBytes(24).toString('hex');
 let group='baseline';
 const assets={'controls.js':'src/lion_studio/web/scene-controls.js','controls.css':'src/lion_studio/web/scene-controls.css','renderer.js':'src/lion_studio/web/renderer.js'};
 server=http.createServer((req,res)=>{
   const name=req.url?.split('/').at(-1);
   if(req.method!=='GET'||req.url!==`/${secret}/${name}`){res.writeHead(404);return res.end();}
   res.setHeader('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'none'; img-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'");
   res.setHeader('Cache-Control','no-store');
   if(name==='index.html') {res.setHeader('Content-Type','text/html; charset=utf-8');return res.end(`<!doctype html><meta charset="utf-8"><style>*{box-sizing:border-box}html,body{margin:0;background:#0b1729}#canvas-wrap{position:relative;width:1200px;height:700px}canvas{display:block;width:100%;height:100%}</style><link rel="stylesheet" href="controls.css"><div id="canvas-wrap"><canvas id="scene"></canvas></div><script type="module" src="fixture.js"></script>`);}
   if(name==='fixture.js'){res.setHeader('Content-Type','text/javascript');return res.end(fixture);}
   if(name==='cad-geometry-contract.mjs'){res.setHeader('Content-Type','text/javascript');return res.end(geometryContract);}
   if(assets[name]){res.setHeader('Content-Type',name.endsWith('.css')?'text/css':'text/javascript');return res.end(input[group][assets[name]]);}
   res.writeHead(404);res.end();
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const origin=`http://127.0.0.1:${server.address().port}`;
 const isolated=session.fromPartition('cad-verification-'+secret,{cache:false});
 isolated.setPermissionCheckHandler(()=>false);isolated.setPermissionRequestHandler((w,p,callback)=>callback(false));
 isolated.webRequest.onBeforeRequest((details,callback)=>callback({cancel:!details.url.startsWith(origin+'/'+secret+'/')}));
 window=new BrowserWindow({show:false,width:1240,height:820,webPreferences:{session:isolated,sandbox:true,contextIsolation:true,nodeIntegration:false,backgroundThrottling:false,webSecurity:true,offscreen:true}});
 window.webContents.setZoomFactor(1);
 window.webContents.setWindowOpenHandler(()=>({action:'deny'}));
 window.webContents.on('will-navigate',(event,url)=>{if(!url.startsWith(origin+'/'+secret+'/'))event.preventDefault();});
 const results={};
 for(group of ['baseline','candidate']){
   await window.loadURL(`${origin}/${secret}/index.html`);
   window.webContents.enableDeviceEmulation({screenPosition:'desktop',viewSize:{width:1280,height:900},deviceScaleFactor:1,scale:1});
   const ready=await window.webContents.executeJavaScript(`new Promise((resolve,reject)=>{const end=performance.now()+8000;const poll=()=>window.cadCheck?resolve(true):performance.now()>end?reject(Error('fixture initialization timeout')):setTimeout(poll,20);poll()})`);
   if(!ready)throw Error('fixture unavailable');
   if(group==='candidate'){
     await window.webContents.executeJavaScriptInIsolatedWorld(999,[{code:observer}]);
     surfaceObservation=await window.webContents.executeJavaScriptInIsolatedWorld(999,[{code:'globalThis.__lionUI.landmarks()'}]);
   }
   results[group]=await window.webContents.executeJavaScript(`window.cadCheck(${JSON.stringify(input.specification)})`);
   for(const mode of ['orbit','pan','move','rotate','scale','cancel','picking','wheel']){
     try{
       const points=await window.webContents.executeJavaScript(`window.cadInputSetup(${JSON.stringify(mode)})`);
       window.webContents.sendInputEvent({type:'mouseMove',...points.start});
       if(mode==='wheel')window.webContents.sendInputEvent({type:'mouseWheel',deltaY:-120,deltaX:0,canScroll:true,...points.start});
       else{
       window.webContents.sendInputEvent({type:'mouseDown',button:'left',clickCount:1,...points.start});
       window.webContents.sendInputEvent({type:'mouseMove',button:'left',...points.end});
       if(mode==='cancel')window.webContents.sendInputEvent({type:'keyDown',keyCode:'Escape'});
       window.webContents.sendInputEvent({type:'mouseUp',button:'left',clickCount:1,...points.end});
       }
       await new Promise(resolve=>setTimeout(resolve,mode==='wheel'?150:30));
       results[group].cases.push(await window.webContents.executeJavaScript('window.cadInputResult()'));
     }catch(error){results[group].cases.push({case:'native_input_'+mode,status:'FAIL',reason:String(error.message).slice(0,500)});}
   }
 }
 const cases=[...results.candidate.cases];
 cases.push(assess(results.baseline.scene_geometry,results.candidate.scene_geometry));
 if(results.baseline.scene_geometry?.valid!==true)
  results.baseline.cases.push({case:'renderer_geometry_preserved',status:'FAIL',reason:'Baseline shared geometry is invalid',observed:results.baseline.scene_geometry});
 if(input.specification.width_ratio!==null){
   const before=results.baseline.desktop_width,after=results.candidate.desktop_width,ratio=after/before,expected=input.specification.width_ratio;
   cases.unshift({case:'desktop_width_ratio',status:Number.isFinite(ratio)&&Math.abs(ratio-expected)<.025?'PASS':'FAIL',
     observed:{baseline_px:before,candidate_px:after,ratio},expected:{ratio:expected,tolerance:.025}});
 }
 finish(0,{schema:'lion.cad-browser-result/v1',status:cases.some(c=>c.status==='FAIL')?'FAIL':'PASS',cases,surface_observation:surfaceObservation,
   baseline_status:results.baseline.cases.some(c=>c.status==='FAIL')?'FAIL':'PASS',
   baseline_failures:results.baseline.cases.filter(c=>c.status==='FAIL'),
   engine:{electron:process.versions.electron,chromium:process.versions.chrome},
   renderer_hidden:!window.isVisible(),sandbox:true,temporary_profile:true,external_network_allowed:false,
   qualification:'REAL_CHROMIUM_LAYOUT;PRODUCTION_RENDERER_AND_CONTROLS;FIXTURE_MODEL_UNDO_OWNER;NATIVE_WEB_CONTENTS_POINTER_INPUT;SYNTHETIC_DOM_KEYBOARD_CONTROLS'});
}).catch(error=>finish(2,{schema:'lion.cad-browser-error/v1',reason:String(error.message).slice(0,800)}));
