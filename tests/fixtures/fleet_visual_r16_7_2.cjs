const {app,BrowserWindow}=require('electron');
const fs=require('node:fs'),path=require('node:path');
const out=path.join(__dirname,'visual-result');fs.mkdirSync(out,{recursive:true});
app.setPath('userData',path.join(out,'isolated-profile'));app.disableHardwareAcceleration();
const pause=ms=>new Promise(r=>setTimeout(r,ms));
app.whenReady().then(async()=>{
 const win=new BrowserWindow({width:980,height:900,show:false,webPreferences:{offscreen:true,nodeIntegration:false,contextIsolation:true}});
 try{
  await win.loadFile(path.join(__dirname,'fleet_visual_r16_7_2.html'));
  let ready=false;for(let i=0;i<100;i++){if(await win.webContents.executeJavaScript('window.fixtureReady===true')){ready=true;break;}await pause(40);}
  if(!ready)throw Error('No fixture');
  const stable=await win.webContents.executeJavaScript(`(async()=>{
    const d=document.querySelector('#bd-progress > details');d.open=true;const summary=d.querySelector('summary');summary.focus();
    const pre=d.querySelector('pre');pre.scrollTop=15;const before=pre.scrollTop;
    const solid=document.querySelector('[data-scene-node="drone:builder-01"]');
    const scene=document.querySelector('.bd-scene-svg');
    let removed=0;const observer=new MutationObserver(records=>{for(const r of records)for(const n of r.removedNodes)if(n===d||n===scene||n===solid)removed++;});observer.observe(document.querySelector('#bd-progress'),{childList:true,subtree:true});
    await window.fixtureTick();await window.fixtureTick();await Promise.resolve();observer.disconnect();
    const stable=d===document.querySelector('#bd-progress > details')&&d.open&&document.activeElement===summary&&pre.scrollTop===before&&solid===document.querySelector('[data-scene-node="drone:builder-01"]')&&removed===0;
    solid.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}));await window.fixtureTick();
    const selected=document.querySelector('.bd-fleet-inspector').textContent.includes('Konstruktor 1');
    const detail=document.querySelector('.bd-fleet-inspector details');detail.open=true;await window.fixtureTick();
    return {stable,selected,inspectorOpen:detail.open,removed};})()`);
  const rows=[];
  for(const width of [980,540]){
   win.setContentSize(width,900);await pause(200);await win.webContents.executeJavaScript("document.querySelector('.bd-scene').scrollIntoView({block:'center'})");
   const row=await win.webContents.executeJavaScript(`(()=>{const g=document.querySelector('.bd-scene-svg');return {width:innerWidth,horizontalOverflow:document.documentElement.scrollWidth>innerWidth,sceneWidth:g.clientWidth,sceneHeight:g.clientHeight,artifacts:document.querySelectorAll('[data-kind="ARTIFACT"]').length,drones:document.querySelectorAll('[data-kind="DRONE"]').length,workers:document.querySelectorAll('[data-kind="WORKER"]').length,active:document.querySelectorAll('.bd-scene-working').length,flowAnimation:getComputedStyle(document.querySelector('.bd-scene-flow')).animationName};})()`);
   fs.writeFileSync(path.join(out,'fleet-'+width+'.png'),(await win.webContents.capturePage()).toPNG());rows.push(row);
  }
  const reduced=await win.webContents.executeJavaScript(`(()=>{const style=document.createElement('style');style.textContent='@media all {.bd-scene-flow,.bd-scene-pulse{animation:none!important}}';document.head.append(style);return true;})()`);
  const result={status:stable.stable&&stable.selected&&stable.inspectorOpen&&rows.every(x=>!x.horizontalOverflow&&x.artifacts===2&&x.drones===7&&x.workers===3&&x.active===4&&x.sceneHeight<=250&&x.flowAnimation==='bd-flow')?'PASS':'FAIL',qualification:'WINDOWS_PINNED_ELECTRON_OFFSCREEN_REAL_DOM_CONTROLLED_MISSION_NO_SAAS',stable,rows};
  fs.writeFileSync(path.join(out,'result.json'),JSON.stringify(result,null,2));
 }catch(e){fs.writeFileSync(path.join(out,'error.txt'),e.stack||String(e));process.exitCode=1;}finally{win.destroy();app.quit();}
});
