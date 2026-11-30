'use strict';
const {test}=require('node:test'),a=require('node:assert/strict');
const {readbackDocument}=require('../tools/holomosaic_browser/ui-readback.cjs');
const job={id:'fixture-exact',payload:'[0N_MESSAGE_ID=fixture-exact]\nPytanie?'};
function node(attrs={},text='',queries={},parent=null){return {innerText:text,textContent:text,getAttribute:k=>attrs[k]||null,querySelector:k=>queries[k]||null,closest:()=>parent}}
function fixture(profile='new'){
 const turn=node({'data-talvt-turn-state':'complete'}),bubble=node({},job.payload),selection=node({'data-chatgpt-selection-message-id':'native-answer'},'Odpowiedź');
 const user=profile==='new'?node({'data-chatgpt-search-unit-key':'turn:0:user','data-chatgpt-search-message-ids':'native-user'},job.payload,{'[data-user-message-bubble]':bubble},turn):node({'data-message-author-role':'user','data-message-id':'native-user'},job.payload);
 const answer=profile==='new'?node({'data-chatgpt-search-unit-key':'turn:2:assistant'},'ChatGPT powiedział: Odpowiedź',{'[data-chatgpt-selection-message-id]':selection},turn):node({'data-message-author-role':'assistant','data-message-id':'native-answer'},'Odpowiedź');
 const rows=[user,answer];const doc={querySelectorAll:s=>s==='[data-message-author-role]'?(profile==='new'?[]:rows):rows};return {doc,rows,user,answer,bubble};
}
test('observed 2026 search-unit schema returns exact native pair without heading text',()=>{const f=fixture(),r=readbackDocument(f.doc,job);a.equal(r.text,'Odpowiedź');a.equal(r.native_user_message_id,'native-user');a.equal(r.native_assistant_message_id,'native-answer');a.equal(r.turn_complete,true);a.equal(r.profile,'CHATGPT_SEARCH_UNIT_UI_20261019_R1')});
test('legacy schema remains explicit compatibility',()=>{a.equal(readbackDocument(fixture('old').doc,job).text,'Odpowiedź')});
test('duplicate carrier cannot select arbitrary answer',()=>{const f=fixture();f.rows.push(f.user);a.equal(readbackDocument(f.doc,job).matched,false)});
test('different payload under same marker is rejected',()=>{const f=fixture();f.bubble.innerText+=' other';f.bubble.textContent=f.bubble.innerText;a.equal(readbackDocument(f.doc,job).payload_mismatch,true)});
test('another user turn bounds answer search',()=>{const f=fixture();f.rows.splice(1,0,node({'data-chatgpt-search-unit-key':'next:0:user'},'other'));a.equal(readbackDocument(f.doc,job).text,null)});

test('message controls in an expanded bubble do not contaminate exact payload',()=>{const f=fixture();f.user.querySelector=k=>k==='[data-user-message-bubble] [data-search-result-target]'?node({},job.payload):k==='[data-user-message-bubble]'?node({},job.payload+' Show more'):null;a.equal(readbackDocument(f.doc,job).matched,true)});
