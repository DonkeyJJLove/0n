/* The map displays the pinned parser output. It never invents runtime edges. */
const list = value => Array.isArray(value) ? value : value?.items || [];
const nameOf = item => String(item.qualified_name || item.name || item.title || 'Sekcja');
const lineOf = item => Math.max(1, Number(item.start_line || item.line) || 1);
export function sourceStructureItems(file) {
  const items = [], seen = new Set();
  for (const item of [...list(file.symbols), ...list(file.sections)]) {
    const key = `${nameOf(item)}:${lineOf(item)}`;
    if (!seen.has(key)) { seen.add(key); items.push({...item, key, start: lineOf(item), end: Math.max(lineOf(item), Number(item.end_line) || lineOf(item))}); }
  }
  return items.sort((a, b) => a.start - b.start || b.end - a.end || a.key.localeCompare(b.key));
}
export function mountSourceStructure({host, file, onSelect, onLine, onModel, onDelete, onRelation}) {
  const make = (tag, attrs = {}, ...children) => {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value === undefined || value === null || value === false) continue;
      if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
      else if (key === 'class') node.className = value;
      else if (key.startsWith('aria-') || key.startsWith('data-') || key === 'role') node.setAttribute(key, String(value));
      else if (key in node) node[key] = value;
      else node.setAttribute(key, String(value));
    }
    for (const child of children.flat(Infinity)) if (child !== null && child !== undefined) node.append(typeof child === 'object' ? child : document.createTextNode(String(child)));
    return node;
  };
  const button = (label, fn, attrs = {}) => make('button', {type:'button', onclick:fn, ...attrs}, label);
  const items = sourceStructureItems(file), lineCount = String(file.text ?? '').replace(/\r\n?|\n/g, '\n').split('\n').length;
  let selected = null, query = '', kind = '', page = 0, mode = 'structure', destroyed = false, dirty = false;
  let pinnedButtons=[];
  const pinned=(node,blocked=()=>false)=>{pinnedButtons.push({node,blocked});node.disabled=dirty||blocked();return node;};
  const prune=()=>{pinnedButtons=pinnedButtons.filter(item=>host.contains(item.node));};
  const guard=()=>{prune();for(const item of pinnedButtons){const blocked=dirty||item.blocked();item.node.disabled=blocked;if(item.node.dataset?.seMutation)item.node.dataset.seBlocked=String(blocked);}};
  const pageSize = 40, mapped = items.slice(0, 160);
  const title = make('h3', {}, 'Mapa źródła');
  const tabs = make('div', {class:'se-map-tabs', role:'tablist', 'aria-label':'Nawigacja źródła'});
  const structureTab = button('Struktura', () => setMode('structure'), {id:'se-structure-tab', role:'tab', 'aria-selected':'true', 'aria-controls':'se-structure-pane'});
  const relationsTab = button('Relacje', () => setMode('relations'), {id:'se-relations-tab', role:'tab', 'aria-selected':'false', 'aria-controls':'se-relations-pane'});
  tabs.append(structureTab, relationsTab);
  const count = make('p', {class:'se-map-count'}, `${items.length} symboli / sekcji · ${lineCount} wierszy`);
  const viewport = make('span', {id:'se-map-viewport', class:'se-map-viewport', 'aria-hidden':'true'});
  const marker = make('span', {id:'se-map-caret', class:'se-map-caret', 'aria-hidden':'true'});
  const overview = make('div', {id:'se-structure-map', class:'se-structure-map', 'aria-label':'Zakresy symboli w odczytanym pliku'}, make('div',{class:'se-map-window','aria-hidden':'true'},viewport,marker));
  const mapButtons = new Map(), outlineButtons = new Map();
  for (const item of mapped) {
    const range = make('span', {class:'se-map-range', 'aria-hidden':'true'});
    range.style.left = `${100 * (item.start - 1) / Math.max(1,lineCount)}%`;
    range.style.width = `${Math.max(.5, 100 * (item.end - item.start + 1) / Math.max(1,lineCount))}%`;
    const node = button('', () => select(item, true), {class:'se-map-node', 'data-se-symbol':item.key, 'aria-label':`${nameOf(item)}, wiersze ${item.start} do ${item.end}`, title:`${nameOf(item)} · L${item.start}–${item.end}`});
    node.append(make('span', {class:'se-map-name'}, nameOf(item)), make('span', {class:'se-map-track'}, range));
    overview.append(pinned(node)); mapButtons.set(item.key, node);
  }
  if (!items.length) overview.append(make('p', {class:'se-note'}, 'Ten format nie udostępnia symboli. Nawiguj osią wierszy i wyszukiwaniem w tekście.'));
  const scrubber = make('input', {id:'se-map-line', type:'range', min:'1', max:String(lineCount), step:'1', value:'1', 'aria-label':'Pozycja w pliku', oninput:event=>onLine?.(Number(event.target.value))});
  const filter = make('input', {id:'se-symbol-filter', type:'search', placeholder:'Filtruj symbol lub sekcję…', 'aria-label':'Filtr symboli i sekcji', oninput:event=>{query=event.target.value.toLocaleLowerCase();page=0;renderOutline();}});
  const kindSelect = make('select', {id:'se-symbol-kind', 'aria-label':'Rodzaj symbolu', onchange:event=>{kind=event.target.value;page=0;renderOutline();}}, make('option', {value:''}, 'Wszystkie rodzaje'), ...[...new Set(items.map(item=>item.kind||'symbol'))].sort().map(value=>make('option', {value}, value)));
  const outline = make('div', {id:'se-outline', class:'se-outline', role:'list', 'aria-label':'Indeks symboli i sekcji'});
  const pageInfo = make('span', {id:'se-outline-count'});
  const previous = button('←', ()=>{page=Math.max(0,page-1);renderOutline();}, {'aria-label':'Poprzednie symbole'});
  const next = button('→', ()=>{page++;renderOutline();}, {'aria-label':'Następne symbole'});
  const selection = make('section', {id:'se-symbol-selection', class:'se-symbol-selection', 'aria-label':'Wybrany symbol'});
  const structurePane = make('div', {id:'se-structure-pane', role:'tabpanel', 'aria-labelledby':'se-structure-tab'}, count, overview,
    make('label', {class:'se-map-scrubber'}, 'Oś wierszy', scrubber),
    mapped.length < items.length ? make('p', {class:'se-note'}, `Mapa pokazuje pierwsze ${mapped.length} zakresów; pełny indeks poniżej obejmuje ${items.length}.`) : null,
    make('div', {class:'se-map-filters'}, filter, kindSelect), outline,
    make('div', {class:'se-map-pagination'}, previous, pageInfo, next), selection);
  const relationMap=make('div',{id:'se-relation-map',class:'se-relation-map','aria-label':'Interaktywna mapa statycznych odwołań'});
  const relationList = make('div', {id:'se-source-relations', class:'se-source-relations'});
  const relationFilter = make('input', {id:'se-relation-filter', type:'search', placeholder:'Filtruj import / wywołanie…', 'aria-label':'Filtr relacji statycznych', oninput:event=>renderRelations(event.target.value)});
  const relationsPane = make('div', {id:'se-relations-pane', role:'tabpanel', hidden:true, 'aria-labelledby':'se-relations-tab'},
    make('p', {class:'se-note'}, 'Importy i wywołania są kandydatami statycznymi. Kliknięcie wskazuje ich wiersz, bez uruchamiania kodu.'),relationMap,
    make('details',{class:'se-relations-index',open:true},make('summary',{},'Indeks odwołań i dowody zakresu'),relationFilter,relationList));
  const stale = make('p', {id:'se-map-stale', class:'se-map-stale', hidden:true}, 'Szkic różni się od odczytu. Mapa opisuje przypiętą wersję SHA-256; przejścia do jej wierszy i operacje na symbolach są wstrzymane do zapisania i ponownego odczytu albo cofnięcia zmian.');
  host.replaceChildren(title, tabs, stale, structurePane, relationsPane);
  function setMode(value) {
    mode=value;structurePane.hidden=value!=='structure';relationsPane.hidden=value!=='relations';
    structureTab.setAttribute('aria-selected',String(value==='structure'));relationsTab.setAttribute('aria-selected',String(value==='relations'));
  }
  function select(item, navigate = false) {
    if (destroyed) return;
    const changed = selected?.key !== item?.key; selected=item;
    for (const [key,node] of mapButtons) node.classList.toggle('active',key===item?.key);
    for (const [key,node] of outlineButtons) {node.classList.toggle('active',key===item?.key);node.setAttribute('aria-pressed',String(key===item?.key));}
    if (changed || !selection.children.length) {
      selection.replaceChildren(...(item ? [make('strong',{},nameOf(item)),make('p',{},`${item.kind||'symbol'} · L${item.start}–${item.end}`),
        make('div',{class:'se-actions'},pinned(button('Pokaż w tekście',()=>onSelect?.(item))),
          pinned(button('Wnętrze na scenie',()=>onModel?.(item)),()=>Boolean(file.historical))),
        make('details',{},make('summary',{},'Operacje na definicji'),pinned(button('Zaplanuj usunięcie symbolu…',()=>onDelete?.(item),{class:'danger','data-se-mutation':'true','data-se-blocked':String(Boolean(file.readonly||file.historical||!item.qualified_name))}),()=>Boolean(file.readonly||file.historical||!item.qualified_name)))]
        : [make('p',{class:'se-note'},'Wybierz zakres na mapie albo symbol w indeksie. Kursor w kodzie wskazuje najmniejszy zawierający go symbol.')]));
    }
    if(changed)renderRelationMap();
    if (navigate && item && !dirty) onSelect?.(item);
  }
  function renderOutline() {
    const filtered=items.filter(item=>(!kind||kind===(item.kind||'symbol'))&&nameOf(item).toLocaleLowerCase().includes(query));
    page=Math.min(page,Math.max(0,Math.ceil(filtered.length/pageSize)-1)); const start=page*pageSize; outlineButtons.clear();
    outline.replaceChildren(...filtered.slice(start,start+pageSize).map(item=>{
      const row=button('',()=>select(item,true),{class:'se-outline-node','data-se-symbol':item.key,'aria-pressed':String(selected?.key===item.key)});
      row.append(make('span',{},nameOf(item)),make('small',{},`${item.kind||'symbol'} · ${item.start}–${item.end}`));outlineButtons.set(item.key,row);return pinned(row);
    }));
    if (!filtered.length) outline.append(make('p',{class:'se-note'},'Brak symboli dla tego filtra.'));
    pageInfo.textContent=filtered.length?`${start+1}–${Math.min(start+pageSize,filtered.length)} / ${filtered.length}`:'0';previous.disabled=page===0;next.disabled=start+pageSize>=filtered.length;prune();
  }
  function renderRelations(filterText='') {
    const q=filterText.toLocaleLowerCase();
    const anchors=[...list(file.imports).map(item=>({...item,category:'Import',caption:[item.module,item.name].filter(Boolean).join('.')+(item.alias?' jako '+item.alias:'')})),
      ...list(file.calls).map(item=>({...item,category:'Wywołanie',caption:item.target||item.name||'Wywołanie'}))].filter(item=>item.caption.toLocaleLowerCase().includes(q));
    relationList.replaceChildren(make('div',{class:'se-relation-origin'},file.path),make('p',{class:'se-map-count'},`${anchors.length} odwołań · przypięty odczyt`),
      ...anchors.slice(0,120).map(item=>{
        const node=pinned(button('',()=>{if(Number.isInteger(item.line)&&item.line>0)onLine?.(item.line);},{class:'se-relation-anchor',title:'Kandydat statyczny; kliknij, aby przejść do wiersza'}),()=>!Number.isInteger(item.line)||item.line<1);
        node.append(make('span',{class:'se-relation-connector','aria-hidden':'true'},'↳'),make('span',{},make('strong',{},item.caption),make('small',{},`${item.category} · L${item.line||'?'} · ${item.qualification||'STATIC_CANDIDATE'}`)));return node;
      }),
    );
    if(anchors.length>120)relationList.append(make('p',{class:'se-note'},'Wyświetlono 120 odwołań. Zawęź filtr, aby dotrzeć do pozostałych.'));
    const edges=list(file.functional_space?.relations);
    if(edges.length)relationList.append(make('h4',{},'Relacje zakresu'),...edges.slice(0,80).map(edge=>{
      const endpoint=value=>typeof value==='object'&&value?value.artifact_id||value.id||value.ref||'?':value||'?';
      return button(`${edge.kind||edge.type||'Relacja'} · ${endpoint(edge.source||edge.source_id)} → ${endpoint(edge.target||edge.target_id)}`,()=>onRelation?.(edge),{class:'se-context-edge',title:edge.qualification||edge.metadata?.qualification||'Kwalifikacja nieokreślona'});
    }));
    if(!anchors.length&&!edges.length)relationList.append(make('p',{class:'se-note'},'Nie dołączono odwołań do tego odczytu. Nie jest to dowód braku zależności.'));prune();
  }
  function renderRelationMap() {
    const calls=list(file.calls).filter(item=>!selected||(item.line>=selected.start&&item.line<=selected.end));
    const imports=list(file.imports).filter(item=>!selected||(item.line>=selected.start&&item.line<=selected.end));
    const candidates=[...imports.slice(0,3).map(item=>({...item,caption:[item.module,item.name].filter(Boolean).join('.'),category:'Import'})),
      ...calls.slice(0,3).map(item=>({...item,caption:item.target||item.name||'Wywołanie',category:'Wywołanie'}))];
    const center=make('div',{class:'se-relation-map-center'},make('small',{},selected?'Wybrany symbol':'Plik źródłowy'),make('strong',{},selected?nameOf(selected):file.path),make('small',{},'Przypięta analiza statyczna'));
    const branches=make('div',{class:'se-relation-map-branches'},...candidates.map(item=>pinned(button('',()=>onLine?.(item.line),{class:'se-relation-map-node','aria-label':`${item.category} ${item.caption}, wiersz ${item.line}`,title:`${item.category} · L${item.line||'?'} · STATIC_CANDIDATE`}),()=>!Number.isInteger(item.line)||item.line<1)));
    const nodes=branches.children;
    for(let index=0;index<nodes.length;index++){const item=candidates[index];nodes[index].append(make('strong',{},item.caption),make('small',{},`${item.category} · L${item.line||'?'}`));}
    relationMap.replaceChildren(center,branches,make('p',{class:'se-map-count'},candidates.length?`Pokazano ${candidates.length} z ${imports.length+calls.length} odwołań. Pełny indeks poniżej.`:'Brak rozpoznanych odwołań w tym zakresie.'));prune();
  }
  function update(view={}) {
    if(destroyed||dirty)return;
    const first=Math.max(1,view.firstVisibleLine||1),last=Math.min(lineCount,view.lastVisibleLine||first),line=Math.max(1,view.line||1);
    // Horizontal extent is shared by every source-range row.
    viewport.style.left=`${100*(first-1)/Math.max(1,lineCount)}%`;viewport.style.width=`${100*Math.max(1,last-first+1)/Math.max(1,lineCount)}%`;
    marker.style.left=`${100*(line-1)/Math.max(1,lineCount)}%`;scrubber.value=String(Math.min(lineCount,line));
    const matching=items.filter(item=>item.start<=line&&item.end>=line).sort((a,b)=>(a.end-a.start)-(b.end-b.start));select(matching[0]||null);
  }
  renderOutline();renderRelations();renderRelationMap();select(null);return {update,setDirty(value){dirty=Boolean(value);stale.hidden=!dirty;host.classList.toggle('se-map-is-stale',dirty);scrubber.disabled=dirty;guard();},refreshGuards:guard,setMode,destroy(){destroyed=true;host.replaceChildren();},getState(){return {mode,selected:selected?.key,query,kind,page};}};
}
