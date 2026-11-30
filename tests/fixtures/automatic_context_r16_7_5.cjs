const {app,BrowserWindow}=require('electron');const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const out=process.argv[2];app.setPath('userData',path.join(out,'isolated-ui'));app.disableHardwareAcceleration();
app.whenReady().then(async()=>{let win;try{
 win=new BrowserWindow({width:560,height:900,show:false,webPreferences:{offscreen:true,contextIsolation:true,backgroundThrottling:false}});
 await win.loadFile(path.join(__dirname,'automatic_context_r16_7_5.html'));
 for(let i=0;i<100;i++){if(await win.webContents.executeJavaScript('window.fixtureReady===true'))break;await new Promise(r=>setTimeout(r,30))}
 const result=await win.webContents.executeJavaScript(`(async()=>{
  if(!window.fixtureReady)throw Error('Automatic context preview not ready');
  const scope=document.querySelector('.bd-functional-context'),visiblePaths=[...scope.querySelectorAll('li')].map(n=>n.textContent);
  const detail=scope.querySelector('details');detail.open=true;
  await window.controller.refresh();const stable=detail.open&&detail===document.querySelector('.bd-functional-context details');
  const startsBefore=window.calls.starts,prepared=window.calls.prepare.at(-1);
  document.querySelector('#bd-start').click();
  for(let i=0;i<100&&window.calls.starts===0;i++)await new Promise(r=>setTimeout(r,20));
  return {visiblePaths,stable,startsBefore,starts:window.calls.starts,prepared,horizontalOverflow:document.documentElement.scrollWidth>innerWidth};})()`);
 assert.equal(result.startsBefore,0);assert.equal(result.starts,1);assert.equal(result.stable,true);assert.equal(result.horizontalOverflow,false);
 assert.deepEqual(result.visiblePaths,['run_studio.py','src/lion_studio/development_observations.py']);assert.equal(result.prepared.source_selection,undefined);
 fs.writeFileSync(path.join(out,'ui-result.json'),JSON.stringify({status:'PASS',qualification:'PINNED_ELECTRON_NATIVE_DOM_CONTROLLED_MISSION_NO_SAAS',...result},null,2));
 }catch(e){fs.writeFileSync(path.join(out,'ui-result.json'),JSON.stringify({status:'FAIL',error:e.stack}));process.exitCode=1}finally{win?.destroy();app.quit()}});
