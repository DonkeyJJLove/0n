'use strict';
const REVISION='CHATGPT_SEARCH_UNIT_UI_20261019_R1';
function readbackDocument(document,job){
 const normalize=x=>String(x||'').replace(/\s+/gu,' ').trim();
 let rows=[...document.querySelectorAll('[data-message-author-role]')];
 let profile='LEGACY_ROLE_ATTRIBUTE';
 if(!rows.length){rows=[...document.querySelectorAll('[data-chatgpt-search-unit-key$=":user"],[data-chatgpt-search-unit-key$=":assistant"]')];profile='CHATGPT_SEARCH_UNIT_UI_20261019_R1'}
 const role=n=>n.getAttribute('data-message-author-role')||(n.getAttribute('data-chatgpt-search-unit-key')||'').split(':').at(-1);
 const userContent=n=>n.querySelector('[data-user-message-bubble] [data-search-result-target]')||n.querySelector('[data-user-message-bubble] .whitespace-pre-wrap')||n.querySelector('[data-user-message-bubble]')||n;
 const marker='[0N_MESSAGE_ID='+job.id+']';
 const matches=rows.map((n,i)=>({n,i})).filter(({n})=>role(n)==='user'&&(userContent(n).textContent||userContent(n).innerText||'').includes(marker));
 if(matches.length!==1)return {matched:false,count:matches.length,row_count:rows.length,profile};
 const {n,i}=matches[0],user=userContent(n).textContent||userContent(n).innerText||'';
 if(normalize(user)!==normalize(job.payload))return {matched:false,payload_mismatch:true,profile};
 let answer=null;for(let j=i+1;j<rows.length;j++){if(role(rows[j])==='user')break;if(role(rows[j])==='assistant')answer=rows[j]}
 if(!answer)return {matched:true,text:null,profile};
 const selection=answer.querySelector('[data-chatgpt-selection-message-id]');
 const content=answer.querySelector('.markdown')||selection||answer;
 const text=(content.innerText||content.textContent||'').trim();
 const turn=n.closest('[data-talvt-turn-state]');
 const userId=n.getAttribute('data-message-id')||(n.getAttribute('data-chatgpt-search-message-ids')||'').split(' ')[0]||null;
 const assistantId=answer.getAttribute('data-message-id')||selection?.getAttribute('data-chatgpt-selection-message-id')||null;
 return {matched:true,text,user_marker:job.id,native_user_message_id:userId,native_assistant_message_id:assistantId,turn_complete:turn?turn.getAttribute('data-talvt-turn-state')==='complete':null,profile};
}
const readbackScript=job=>'('+readbackDocument.toString()+')(document,'+JSON.stringify({id:job.id,payload:job.payload})+')';
module.exports={REVISION,readbackDocument,readbackScript};
