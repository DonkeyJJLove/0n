'use strict';
// All https requests in this isolated partition are fulfilled locally. No SaaS
// account, cookie store, or external request is used by this regression.
const {app,BrowserWindow,session}=require('electron');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const [bundle,originalPath,out]=process.argv.slice(2);
app.setPath('userData',path.join(out,'isolated-send-profile'));app.disableHardwareAcceleration();
const url='https://chatgpt.com/c/local-fixture',project='https://chatgpt.com/g/g-p-fixture/project';
const html=delay=>`<form><textarea id="prompt-textarea"></textarea><button type="button" data-testid="send-button" disabled>Send</button></form><script>window.clicks=0;const p=document.querySelector('textarea'),b=document.querySelector('button');p.addEventListener('input',()=>setTimeout(()=>{b.disabled=false},${delay}));b.addEventListener('click',()=>{window.clicks++;b.disabled=true;p.value=''})</script>`;
app.whenReady().then(async()=>{
 const results=[];let win;
 try{
  const isolated=session.fromPartition('readiness-fixture');let body=html(350);
  await isolated.protocol.handle('https',()=>new Response(body,{headers:{'content-type':'text/html'}}));
  win=new BrowserWindow({show:false,webPreferences:{session:isolated,offscreen:true,contextIsolation:true,backgroundThrottling:false}});
  const legacy=require(originalPath).EmbeddedBrowser,current=require(path.join(bundle,'src/browser.cjs')).EmbeddedBrowser;
  await win.loadURL(url);let oldError;try{await new legacy(win.webContents,project).sendToConversation(url,'delayed readiness',()=>true)}catch(e){oldError=e.message}
  assert.equal(oldError,'SEND_UNKNOWN');assert.equal(await win.webContents.executeJavaScript('window.clicks'),0);results.push('REPRODUCED_LEGACY_FALSE_SEND_UNKNOWN_ZERO_CLICKS');
  await win.loadURL(url);await new current(win.webContents,project).sendToConversation(url,'delayed readiness',()=>true);
  assert.equal(await win.webContents.executeJavaScript('window.clicks'),1);results.push('DELAYED_BUTTON_ONE_CLICK');
  body=html(0);await win.loadURL(url);const browser=new current(win.webContents,project);const execute=win.webContents.executeJavaScriptInIsolatedWorld.bind(win.webContents);
  win.webContents.executeJavaScriptInIsolatedWorld=async(world,scripts)=>{const result=await execute(world,scripts);if(scripts[0].code.includes('s.click();return true;'))throw Error('ACK_LOST_AFTER_ACTUAL_CLICK');return result};
  let error;try{await browser.sendToConversation(url,'lost ack',()=>true)}catch(e){error=e}
  assert.equal(error?.message,'ACK_LOST_AFTER_ACTUAL_CLICK');assert.notEqual(error.no_send_attempt,true);assert.equal(await win.webContents.executeJavaScript('window.clicks'),1);results.push('ACK_LOSS_ONE_CLICK_REMAINS_UNKNOWN');
  fs.writeFileSync(path.join(out,'sender-result.json'),JSON.stringify({status:'PASS',results,qualification:'PINNED_ELECTRON_REAL_RENDERER_ISOLATED_LOCAL_HTTP_FIXTURE_NO_SAAS'},null,2));
 }catch(e){fs.writeFileSync(path.join(out,'sender-result.json'),JSON.stringify({status:'FAIL',error:e.stack},null,2));process.exitCode=1}
 finally{win?.destroy();app.quit()}
});
