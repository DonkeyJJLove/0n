const {app,BrowserWindow}=require('electron');const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const out=process.argv[2];app.setPath('userData',path.join(out,'isolated-ui'));app.disableHardwareAcceleration();
app.whenReady().then(async()=>{let win;try{
 win=new BrowserWindow({width:560,height:900,show:false,webPreferences:{offscreen:true,contextIsolation:true,backgroundThrottling:false}});
 await win.loadFile(path.join(__dirname,'functional_sources_r16_7_4.html'));
 for(let i=0;i<100;i++){if(await win.webContents.executeJavaScript('window.fixtureReady===true'))break;await new Promise(r=>setTimeout(r,30))}
 const result=await win.webContents.executeJavaScript(`(async()=>{
  if(!window.fixtureReady)throw Error('Source gap UI not ready');
  document.querySelector('#bd-resolve-source-gap').click();
  for(let i=0;i<100&&!document.querySelector('[data-source-path]');i++)await new Promise(r=>setTimeout(r,20));
  const panel=document.querySelector('#bd-functional-sources'),detail=panel.querySelector('details');detail.open=true;
  await window.controller.refresh();const stable=detail.open&&detail===panel.querySelector('details');
  const chosen=[...panel.querySelectorAll('input:checked')].map(x=>x.getAttribute('data-source-path'));
  const before=window.calls.prepare.length;document.querySelector('#bd-use-functional-sources').click();
  for(let i=0;i<100&&window.calls.prepare.length===before;i++)await new Promise(r=>setTimeout(r,20));
  return {chosen,stable,starts:window.calls.starts,discover:window.calls.discover,prepared:window.calls.prepare.at(-1),horizontalOverflow:document.documentElement.scrollWidth>innerWidth};})()`);
 assert.equal(result.starts,1);assert.equal(result.discover,1);assert.equal(result.stable,true);assert.equal(result.horizontalOverflow,false);
 assert.deepEqual(result.chosen,['src/lion_studio/development_observations.py']);assert.deepEqual(result.prepared.source_selection,[{path:'src/lion_studio/development_observations.py',sha256:'b'.repeat(64)}]);
 fs.writeFileSync(path.join(out,'ui-result.json'),JSON.stringify({status:'PASS',qualification:'PINNED_ELECTRON_NATIVE_DOM_CONTROLLED_MISSION_NO_SAAS',...result},null,2));
 }catch(e){fs.writeFileSync(path.join(out,'ui-result.json'),JSON.stringify({status:'FAIL',error:e.stack}));process.exitCode=1}finally{win?.destroy();app.quit()}});
