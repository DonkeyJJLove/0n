/* State/metric DOM surrogate. This does not certify native font rendering. */
import fs from 'node:fs';
import assert from 'node:assert/strict';
const code = fs.readFileSync(new URL('../../src/lion_studio/web/source-editor.js', import.meta.url), 'utf8');
const {mountSourceEditor, editorPosition} = await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'));
let doc;
class Element {
  constructor(tag) {
    this.tagName = tag.toUpperCase(); this.children = []; this.listeners = new Map(); this.style = {setProperty(k,v){this[k]=v}};
    this.attrs = {}; this.parentElement = null; this.ownerDocument = doc;
    this._value = ''; this._text = ''; this.selectionStart = this.selectionEnd = 0;
    this.readOnly = false; this.checked = false; this.hidden = false; this.disabled = false;
    this.scrollTop = this.scrollLeft = 0; this.clientHeight = 210;
    this.classList = {toggle:()=>{}};
  }
  set value(next) { this._value = String(next); if(this.tagName === 'TEXTAREA') this.selectionStart = this.selectionEnd = this._value.length; }
  get value(){return this._value}
  set textContent(next){this._text=String(next);this.children=[]}
  get textContent(){return this._text+this.children.map(n=>n.textContent).join('')}
  append(...nodes){for(const n of nodes){n.parentElement=this;this.children.push(n)}}
  remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(n=>n!==this)}
  setAttribute(k,v){this.attrs[k]=String(v);if(k==='id')this.id=String(v)}
  addEventListener(type,fn){if(!this.listeners.has(type))this.listeners.set(type,[]);this.listeners.get(type).push(fn)}
  removeEventListener(type,fn){this.listeners.set(type,(this.listeners.get(type)||[]).filter(f=>f!==fn))}
  fire(type,detail={}){
    const event={type,target:this,defaultPrevented:false,preventDefault(){this.defaultPrevented=true},stopPropagation(){this.stopped=true},...detail};
    for(let el=this;el;el=el.parentElement){for(const fn of el.listeners.get(type)||[])fn(event);if(event.stopped)break}
    return event;
  }
  click(){if(!this.disabled)this.fire('click')}
  focus(options){this.focusOptions=options;doc.activeElement=this}
  select(){this.setSelectionRange(0,this.value.length)}
  setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b}
  setRangeText(text,start,end,mode){this.value=this.value.slice(0,start)+text+this.value.slice(end);this.setSelectionRange(start+text.length,start+text.length)}
  find(id){if(this.id===id)return this;for(const child of this.children){const found=child.find(id);if(found)return found}}
}
doc={activeElement:null,listeners:new Map(),createElement:tag=>new Element(tag),createTextNode:text=>{const e=new Element('#text');e.textContent=text;return e},
 addEventListener:Element.prototype.addEventListener,removeEventListener:Element.prototype.removeEventListener};
globalThis.document=doc;
globalThis.getComputedStyle=el=>({...{fontFamily:'TestMono',fontSize:'13px',fontWeight:'400',letterSpacing:'0px',lineHeight:'21px',paddingTop:'12px'},...el.metrics});
let checks=0;
const host=new Element('main'),changes=[],navigation=[];
const text=Array.from({length:1000},(_,i)=>`line ${i+1}`).join('\n');
const controller=mountSourceEditor({host,value:text,onChange:value=>changes.push(value),onNavigate:value=>navigation.push(value)});
const q=id=>{const e=host.find(id);assert(e,'Missing '+id);return e};
const textarea=controller.textarea;
assert.equal(textarea.selectionStart,0);assert.equal(textarea.scrollTop,0);assert.equal(controller.getState().line,1);checks++;
assert(q('se-position').textContent.startsWith('Wiersz 1, kolumna 1'));assert.equal(q('se-viewport').textContent,'Widok 1–10 / 1000');checks++;
assert.equal(q('se-line-numbers').tagName,'DIV');assert.equal(q('se-line-numbers').style.top,'12px');checks++;
assert.equal(q('se-line-numbers').style.lineHeight,'21px');assert.equal(q('se-line-numbers').style.fontFamily,'TestMono');checks++;
textarea.scrollTop=12+499*21;textarea.fire('scroll');
assert.equal(controller.getState().firstVisibleLine,500);assert.equal(controller.getState().line,1);
assert(q('se-viewport').textContent.startsWith('Widok 500–'));assert(q('se-position').textContent.startsWith('Wiersz 1,'));checks++;
const renderedNumbers=q('se-line-numbers').textContent.split('\n').map(Number);
assert(renderedNumbers.length<20);assert(renderedNumbers.includes(500));
const rowY=parseFloat(q('se-line-numbers').style.top)+(500-renderedNumbers[0])*21;
assert.equal(rowY,0);checks++;
textarea.metrics={lineHeight:'23.5px',paddingTop:'17px',fontSize:'15px',letterSpacing:'0.2px'};
textarea.scrollTop=17+700*23.5;controller.refresh();
const nums=q('se-line-numbers').textContent.split('\n').map(Number);
assert.equal(parseFloat(q('se-line-numbers').style.top)+(701-nums[0])*23.5,0);
assert.equal(q('se-line-numbers').style.fontSize,'15px');assert.equal(controller.getState().firstVisibleLine,701);checks++;
assert(controller.goToLine(732));assert.equal(textarea.selectionStart,text.indexOf('line 732'));
assert.equal(controller.getState().line,732);assert(controller.getState().firstVisibleLine<=732);assert(controller.getState().lastVisibleLine>=732);checks++;
assert(!controller.goToLine(1001));assert(q('se-editor-message').textContent.includes('od 1 do 1000'));checks++;
controller.selectSymbol({line:900,end_line:902});assert.equal(controller.getState().line,900);assert.equal(textarea.value.slice(textarea.selectionStart,textarea.selectionEnd),'line 900\nline 901\nline 902\n');checks++;
assert.equal(editorPosition('Ż😀é\nx',4).column,4);assert.equal(editorPosition('Ż😀é\nx',7).line,2);checks++;
const beforeChanges=changes.length;
controller.showSearch(true);q('se-find').value='line 900';q('se-find').fire('input');q('se-replacement').value='changed';
assert(q('se-replace-all').disabled);assert(!controller.replaceAll());assert.equal(changes.length,beforeChanges);assert.equal(controller.getValue(),text);checks++;
controller.setReadOnly(false);assert(!q('se-replace-all').disabled);
assert(controller.replaceAll());assert(controller.getValue().includes('changed\nline 901'));assert.equal(changes.length,beforeChanges+1);checks++;
assert(controller.undo());assert.equal(controller.getValue(),text);assert(controller.redo());assert(controller.getValue().includes('changed'));checks++;
// Search offsets remain actual source offsets after Unicode and literal regex metacharacters.
const host2=new Element('main'), second=mountSourceEditor({host:host2,value:'İ😀 a.b aXb a.b\n    code\nlast',readOnly:false});
const s=id=>host2.find(id);second.showSearch(true);s('se-find').value='a.b';s('se-find').fire('input');
assert.equal(s('se-find-status').textContent,'0 / 2');second.findNext();assert.equal(second.textarea.selectionStart,4);
assert.equal(second.textarea.value.slice(second.textarea.selectionStart,second.textarea.selectionEnd),'a.b');checks++;
s('se-replacement').value='$1\nnew';assert(second.replaceAll());assert.equal(second.getValue(),'İ😀 $1\nnew aXb $1\nnew\n    code\nlast');checks++;
assert(second.undo());assert.equal(second.getValue(),'İ😀 a.b aXb a.b\n    code\nlast');checks++;
second.goToLine(2);const at=second.textarea.selectionStart;
second.textarea.fire('keydown',{key:'Tab',shiftKey:true});assert.equal(second.getValue().slice(at,at+4),'code');checks++;
second.undo();second.goToLine(2);second.textarea.fire('keydown',{key:'Tab'});assert.equal(second.getValue().slice(at,at+5),'\t    ');checks++;
second.undo();second.selectRange(0,second.getValue().indexOf('last'));
second.textarea.fire('keydown',{key:'Tab'});assert(second.getValue().startsWith('\tİ😀'));assert(second.getValue().endsWith('\nlast'));checks++;
second.undo();second.textarea.value='replacement\nline\n';second.textarea.fire('input',{inputType:'insertText'});
assert.equal(second.getState().lineCount,3);second.undo();assert.equal(second.getValue(),'İ😀 a.b aXb a.b\n    code\nlast');checks++;
second.redo();assert.equal(second.getValue(),'replacement\nline\n');checks++;
const host3=new Element('main'),third=mountSourceEditor({host:host3,value:'\nA',readOnly:false});
third.selectRange(0,2);third.textarea.fire('keydown',{key:'Tab'});assert.equal(third.getValue(),'\t\n\tA');checks++;
const oldNavigation=navigation.length;controller.refresh();assert.equal(navigation.length,oldNavigation);checks++;
controller.destroy();assert.equal(host.children.length,0);assert.equal(textarea.listeners.get('input').length,0);checks++;
second.destroy();third.destroy();
console.log(JSON.stringify({status:'PASS',qualification:'STRICT_DOM_SURROGATE_NOT_BROWSER',checks,
 coverage:['explicit initial caret','separate viewport','computed fractional font/padding metrics','virtual gutter alignment','symbol and line navigation','literal Unicode-offset search','read-only replacement guard','draft undo/redo','multiline indentation','listener disposal']}));
