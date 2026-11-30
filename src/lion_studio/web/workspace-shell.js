/* Shared Studio presentation. Owners retain nodes, listeners, selection and execution. */
let packet=null,observer=null,queued=false;
const copy=value=>structuredClone(value);
const symbol='<svg viewBox="0 0 32 32" aria-hidden="true"><path d="M9 3h14l7 13-7 13H9L2 16zM9 3l7 13L9 29M23 3l-7 13 7 13M2 16h28"/></svg>';
const addClass=(node,name)=>{if(!node.classList.contains(name))node.classList.add(name);};
const data=(node,key,value)=>{if(node.dataset[key]!==value)node.dataset[key]=value;};
function mark(header,doc){if(header.querySelector(':scope > .ui-module-mark'))return;const node=doc.createElement('span');node.className='ui-module-mark';node.setAttribute('aria-hidden','true');node.innerHTML=symbol;header.prepend(node);}
function group(container,key,label,className,doc){
 let node=[...container.children].find(item=>item.classList.contains(className)&&item.dataset.commandGroup===key);
 if(!node){node=doc.createElement('div');node.className=className;node.dataset.commandGroup=key;node.setAttribute('role','group');node.setAttribute('aria-label',label);
  if(className==='ui-command-group'){const caption=doc.createElement('small');caption.textContent=label;node.append(caption);}container.append(node);}
 return node;
}
function place(group,node,offset){const existing=group.children[offset];if(existing!==node)group.insertBefore(node,existing||null);}
function syncCommands(doc){
 for(const menu of packet?.application_navigation||[]){
  const container=doc.querySelector(menu.container);if(!container)continue;
  data(container,'workspaceNavigation','v2');addClass(container,'ui-application-navigation');
  for(const definition of menu.groups){
   const found=definition.selectors.map(selector=>doc.querySelector(selector)).filter(Boolean);if(!found.length)continue;
   const target=group(container,definition.id||definition.label,definition.label,'ui-command-group',doc);
   found.forEach((node,i)=>place(target,node,i+1));
  }
  for(const old of [...container.children])if(old.classList.contains('commands')&&!old.querySelector('button'))old.remove();
 }
}
function syncPanelNavigation(doc){
 const nav=doc.querySelector('#cm-tabs');if(!nav||!packet)return;
 for(const item of packet.main_navigation){
  const button=nav.querySelector('#cm-tab-'+item.id);if(!button)continue;
  const target=group(nav,item.group,item.group,'ui-nav-group',doc);
  if(button.dataset.workspaceLabel!==item.label){
   // A help control can be nested inside the button. Replace only its label.
   const text=[...button.childNodes].find(node=>node.nodeType===3);
   if(text)text.nodeValue=item.label;else{const label=doc.createElement('span');label.textContent=item.label;button.prepend(label);}
   data(button,'workspaceLabel',item.label);
  }
  data(button,'navigationGroup',item.group);
  if(button.parentElement!==target)target.append(button);
 }
 data(nav,'contractNavigation','v2');
}
export function setWindowControl(button,action){
 const paths={close:'M4 4l8 8M12 4l-8 8',refresh:'M12.7 5.5A5.1 5.1 0 1 0 13 9M9 5.5h4V1.8',
  collapse:'M4 10l8-1',expand:'M4 6l4 4 4-4',maximize:'M3 6V3h3M10 3h3v3M13 10v3h-3M6 13H3v-3',restore:'M6 3h7v7M3 6h7v7H3z'};
 if(!paths[action])return;
 addClass(button,'ui-window-control');data(button,'windowAction',action);
 if(button.dataset.windowRendered===action&&button.firstElementChild?.tagName.toLowerCase()==='svg')return;
 const doc=button.ownerDocument,svg=doc.createElementNS('http://www.w3.org/2000/svg','svg'),path=doc.createElementNS('http://www.w3.org/2000/svg','path');
 svg.setAttribute('viewBox','0 0 16 16');svg.setAttribute('aria-hidden','true');svg.setAttribute('focusable','false');path.setAttribute('d',paths[action]);svg.append(path);
 button.replaceChildren(svg);data(button,'windowRendered',action);
}
function windowControls(root,doc){
 const bars='header,.modal-head,.debug-head,.ma-caption,.se-source-heading,.se-dialog-heading,.ui-inspection-head,.panel-heading,.inspect-head';
 for(const button of root.querySelectorAll('button')){
  const label=button.textContent.trim(),declared=button.dataset.windowControl;
  if(!label&&!declared)continue;
  const refresh=declared==='refresh'||(/^Odśwież(?:\s|$)/i.test(label)&&button.closest(bars));
  const close=declared==='close'||(/^Zamknij(?:\s|$)/i.test(label)&&button.closest(bars))||(['×','✕','✖'].includes(label)&&
    (button.closest(bars)||/^Zamknij(?:\s|$)/i.test(button.getAttribute('aria-label')||'')));
  const action=['collapse','expand','maximize','restore'].includes(declared)?declared:refresh?'refresh':close?'close':null;
  if(!action)continue;
  if(!button.hasAttribute('aria-label'))button.setAttribute('aria-label',button.getAttribute('title')||
    (label.length>1?label:refresh?'Odśwież':'Zamknij panel'));
  if(!button.hasAttribute('title'))button.setAttribute('title',button.getAttribute('aria-label'));
  setWindowControl(button,action);
 }
}
export function decorateWorkspace(root=document){
 const doc=root.ownerDocument||root;
 for(const panel of root.querySelectorAll('dialog,#control-deck')){
  const spec=packet?.panels.find(item=>item.id===panel.id);
  let header=panel.querySelector(':scope > header,:scope > .modal-head,:scope > .debug-head');
  if(!header){const heading=panel.querySelector(':scope > h1,:scope > h2');if(!heading)continue;
   header=doc.createElement('header');panel.insertBefore(header,heading);header.append(heading);}
  data(panel,'workspaceShell','v2');addClass(panel,'ui-module');addClass(header,'ui-module-header');mark(header,doc);
  if(spec){data(panel,'workspaceGroup',spec.group);data(header,'workspaceGroup',spec.group);}
  for(const nav of panel.querySelectorAll('nav,[role=tablist]')){
   // A navigation inside a different nested dialog belongs to that owner.
   if(nav.closest('dialog,#control-deck')===panel)addClass(nav,'ui-navigation');
  }
 }
 const brand=doc.querySelector('.brand>svg');
 if(brand&&brand.dataset.studioSymbol!=='v1'){brand.setAttribute('viewBox','0 0 32 32');brand.innerHTML=symbol.slice(symbol.indexOf('<path'),symbol.lastIndexOf('</svg>'));data(brand,'studioSymbol','v1');}
 syncCommands(doc);syncPanelNavigation(doc);windowControls(root,doc);
}
export function workspaceContract(){return packet?copy(packet):null;}
function chrome(){const studio=document.querySelector('#studio'),bar=studio?.querySelector('.topbar'),commands=studio?.querySelector('.commandbar');if(!studio||!bar||!commands)return;
 const value=Math.ceil(bar.getBoundingClientRect().height+commands.getBoundingClientRect().height)+'px';if(studio.style.getPropertyValue('--studio-chrome-height')!==value)studio.style.setProperty('--studio-chrome-height',value);
}
async function start(){
 window.LionWorkspaceShell=Object.freeze({get contract(){return workspaceContract();},decorate:decorateWorkspace});
 try{const response=await fetch('/api/ui/contracts');if(!response.ok)throw Error('WORKSPACE_CONTRACT_UNAVAILABLE');packet=await response.json();if(packet.schema!=='lion.workspace-contracts/v1')throw Error('WORKSPACE_CONTRACT_SCHEMA');}
 catch(error){console.warn('Workspace contract:',error.message);}
 data(document.documentElement,'studioDesign',packet?.design_system?.id||'LION_STUDIO_DNA_V1');decorateWorkspace();chrome();
 observer=new MutationObserver(()=>{if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;decorateWorkspace();});});observer.observe(document.body,{childList:true,subtree:true});
 if(typeof ResizeObserver==='function'){const resize=new ResizeObserver(()=>chrome());for(const bar of document.querySelectorAll('.topbar,.commandbar'))resize.observe(bar);}
 window.dispatchEvent(new CustomEvent('lion:workspace-contract',{detail:workspaceContract()}));
}
if(typeof document!=='undefined'){if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',start,{once:true});else start();}
