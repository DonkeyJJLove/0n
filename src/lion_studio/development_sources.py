"""Read-only functional source discovery and explicit, pinned context windows.

Discovery is a ranked suggestion, never proof of complete dependency closure or
write authority. All bytes are obtained through the existing fixed-root owner.
"""
import ast
from hashlib import sha256
from pathlib import PurePosixPath
import re
from .store import canonical,digest

POLICY='PINNED_SOURCE_WINDOWS_V1'
# Reading context is broader than executable edit capabilities. SourceWorkspace
# still excludes credentials, protected roots, links and non-UTF8 bytes.
from .source_workspace import EXTENSIONS
SUFFIXES=set(EXTENSIONS)

def terms(text,*,legacy_statistics=False):
    found={x.casefold() for x in re.findall(r'[\w]{3,}',text) if not x.isdigit()}
    # Execution/program vocabulary describes almost every code task. It does
    # not establish a request for statistics, dashboards or progress tracking.
    statistics=('statyst','podsum','metryk')+(('wykon','programu') if legacy_statistics else ())
    groups=[(statistics,('statistic','summary','count','duration','timing','observation','execution','run','task','event','development','activity','progress','render','view','web')),
        (('komunik','broker','wątk','saas'),('communication','broker','conversation','dispatch','transport')),
        (('edyt','źród','plik'),('source','editor','file'))]
    for starts,extra in groups:
        if any(any(t.startswith(p) for p in starts) for t in found):found.update(extra)
    return sorted(found-{'oraz','które','który','takie','ogólne','stwórz','dodaj','jest','this','that','from','with','return','brakuje','source_package'})[:64]

def _source_lines(text):
    # Python/JS line numbers follow CR/LF, not Unicode NEL/LS/PS inside strings.
    return re.findall(r'[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$',text) or ['']


def window(text,query,limit=3200):
    if len(text)<=limit:return {'content':text,'start_offset':0,'end_offset':len(text),'start_line':1,'end_line':len(_source_lines(text)),'complete':True,'sha256':sha256(text.encode()).hexdigest()}
    # Historical source-worker orders recompute this V1 window at verification.
    # Keep their ranking stable; new discovery uses the corrected terms above.
    lines=_source_lines(text);tokens=terms(query,legacy_statistics=True)
    scores=[sum((5 if re.match(r'\s*(?:async\s+)?(?:def|class|function)\b',line) else 1) for t in tokens if t in line.casefold()) for line in lines]
    at=max(range(len(lines)),key=lambda i:(scores[i],-i));start=max(0,at-4);end=start;used=0
    while end<len(lines) and used+len(lines[end])<=limit:used+=len(lines[end]);end+=1
    if end==start:
        offset=sum(map(len,lines[:start]));fragment=text[offset:offset+limit]
    else:
        offset=sum(map(len,lines[:start]));fragment=''.join(lines[start:end])
    return {'content':fragment,'start_offset':offset,'end_offset':offset+len(fragment),'start_line':start+1,'end_line':start+max(1,len(_source_lines(fragment))),
        'complete':False,'sha256':sha256(fragment.encode()).hexdigest()}

def symbols(path,text):
    """Use the source owner's qualified declarations, not a second AST grammar."""
    from .source_workspace import _syntax
    result=_syntax(text,path).get('symbols',[])
    return [{k:n[k] for k in ('name','qualified_name','line','start_line','end_line','kind') if k in n} for n in result]


def _query_requirements(path,text,query):
    """Resolve exact mentioned declarations; lexical scoring is only fallback.

    An unqualified method shared by several classes is deliberately unresolved.
    Full declarations are selected from the current pinned AST rather than old
    approximate line numbers embedded in prose.
    """
    declarations=symbols(path,text);found=[]
    by_name={}
    for node in declarations:by_name.setdefault(node['name'],[]).append(node)
    for node in declarations:
        qualified=node.get('qualified_name',node['name'])
        exact=re.search(r'(?<![\w.])'+re.escape(qualified)+r'(?![\w.])',query)
        bare=len(by_name[node['name']])==1 and re.search(r'(?<![\w.])'+re.escape(node['name'])+r'(?![\w.])',query)
        if exact or bare:
            found.append({'kind':'READ_RANGE','path':path,'symbol':qualified,'reason':'EXACT_DECLARATION_MENTION'})
    return found


def source_windows(path,text,query,limit=1200,requirements=(),source_sha256=None,*,infer_requirements=True):
    """Select complete required spans; never turn their union into one range.

    ``limit`` is a projection hint. Required bodies remain intact even when
    they exceed it, with fits_budget=false for the consumer to decompose/defer.
    Coverage means supplied bytes, not model comprehension or write authority.
    """
    if type(limit)is not int or limit<0:raise ValueError('DEVELOPMENT_SOURCE_WINDOW_LIMIT')
    actual_sha256=sha256(text.encode('utf-8')).hexdigest()
    if source_sha256 is not None and source_sha256!=actual_sha256:raise ValueError('DEVELOPMENT_SOURCE_CONTENT_SHA_MISMATCH')
    source_sha256=actual_sha256
    lines=_source_lines(text);offsets=[0]
    for line in lines:offsets.append(offsets[-1]+len(line))
    declarations=symbols(path,text);requested=[];unresolved=[]
    if type(requirements) not in (list,tuple) or len(requirements)>32:raise ValueError('DEVELOPMENT_SOURCE_REQUIREMENTS')
    public_fields={'kind','reason','path','sha256','start_line','end_line','symbol','capability','predicate'}
    explicit=[{k:v for k,v in r.items() if k in public_fields} for r in requirements if type(r)is dict and r.get('path')==path and r.get('kind') in {'READ_RANGE','INPUT_FILE'}]
    requests=explicit or (_query_requirements(path,text,query) if infer_requirements else [])
    for req in requests:
        if req.get('sha256') and source_sha256 and req['sha256']!=source_sha256:
            unresolved.append({**req,'kind':'READ_RANGE','reason':'SOURCE_CHANGED: requested SHA differs from current pin'});continue
        if req.get('kind')=='INPUT_FILE':continue
        bounds=None
        if req.get('symbol'):
            symbol=req['symbol'];matches=[n for n in declarations if n.get('qualified_name',n['name'])==symbol]
            if not matches:matches=[n for n in declarations if n['name']==symbol]
            if len(matches)!=1:
                unresolved.append({**req,'kind':'READ_RANGE','reason':'SYMBOL_NOT_FOUND' if not matches else 'QUALIFIED_SYMBOL_REQUIRED'});continue
            node=matches[0];bounds=(node.get('start_line',node['line']),node['end_line'])
        if req.get('start_line') is not None or req.get('end_line') is not None:
            start,end=req.get('start_line'),req.get('end_line')
            if type(start)is not int or type(end)is not int or not 1<=start<=end<=len(lines):
                unresolved.append({**req,'kind':'READ_RANGE','reason':'INVALID_SOURCE_RANGE'});continue
            # Both a symbol and explicit bounds are obligations, not alternatives.
            requested.append((start,end))
        if bounds:requested.append(bounds)
        elif req.get('start_line') is None:
            unresolved.append({**req,'kind':'READ_RANGE','reason':'RANGE_OR_QUALIFIED_SYMBOL_REQUIRED'})
    merged=[]
    for start,end in sorted(requested):
        if merged and start<=merged[-1][1]+1:merged[-1]=(merged[-1][0],max(end,merged[-1][1]))
        else:merged.append((start,end))
    if not merged:
        part=window(text,query,max(1,limit)) if limit else None
        # Explicit unresolved needs must not silently become a guessed range.
        if requests and unresolved:parts=[]
        elif part:
            # A lexical hint may end inside one long physical line. Do not
            # claim that entire line as supplied coverage; keep only complete
            # physical lines, or ask for an explicit range on the next step.
            ends=[offset for offset in offsets if part['start_offset']<offset<=part['end_offset']]
            if ends:
                end=ends[-1];part['content']=text[part['start_offset']:end]
                part.update(end_offset=end,end_line=offsets.index(end),complete=part['start_offset']==0 and end==len(text),
                    sha256=sha256(part['content'].encode()).hexdigest())
                parts=[part]
            else:parts=[]
        else:parts=[]
    else:
        parts=[]
        for start,end in merged:
            lo,hi=offsets[start-1],offsets[end]
            fragment=text[lo:hi]
            parts.append({'content':fragment,'start_offset':lo,'end_offset':hi,'start_line':start,'end_line':end,
                'complete':lo==0 and hi==len(text),'sha256':sha256(fragment.encode()).hexdigest()})
    meta=[{k:v for k,v in part.items() if k not in {'content','complete'}} for part in parts]
    complete=len(parts)==1 and parts[0]['start_offset']==0 and parts[0]['end_offset']==len(text)
    content='\n[... omitted source range ...]\n'.join(part['content'] for part in parts)
    context=({k:v for k,v in parts[0].items() if k!='content'} if len(parts)==1 else {'ranges':meta,'complete':False})
    return {'content':content,'context_window':context,'context_windows':meta,'complete':complete,
        'required':bool(merged),'fits_budget':sum(len(p['content']) for p in parts)<=limit,
        'unresolved_requirements':unresolved,'source_characters':sum(len(p['content']) for p in parts)}


def projected_file(path,row,query,limit=1200,requirements=()):
    part=source_windows(path,row['text'],query,limit,requirements,row['sha256'],infer_requirements=False)
    declarations=symbols(path,row['text'])
    requested={r.get('symbol') for r in requirements if type(r)is dict and r.get('path')==path}
    exact={r['symbol'] for r in _query_requirements(path,row['text'],query)}
    ordered=sorted(enumerate(declarations),key=lambda item:(
        item[1].get('qualified_name',item[1]['name']) not in requested,
        item[1].get('qualified_name',item[1]['name']) not in exact,
        '.' in item[1].get('qualified_name',item[1]['name']),item[0]))
    mandatory=sum(n.get('qualified_name',n['name']) in requested for n in declarations)
    selected=[n for _,n in ordered[:max(32,mandatory)]]
    index=[{'qualified_name':n.get('qualified_name',n['name']),'line':n['line'],'end_line':n['end_line']} for n in selected]
    return {'path':path,'sha256':row['sha256'],'bytes':row.get('bytes',len(row['text'].encode())),'content':part['content'],
        'context_window':part['context_window'],'context_windows':part['context_windows'],
        'unresolved_requirements':part['unresolved_requirements'],'fits_projection_budget':part['fits_budget'],
        'symbols':index,'symbols_total':len(declarations),'symbols_omitted':max(0,len(declarations)-len(index)),
        'symbol_index_policy':'REQUIRED_QUERY_TOPLEVEL_FIRST_OPTIONAL32_NOT_COMPLETE_COVERAGE',
        'qualification':'FULL_FILE' if part['complete'] else 'EXPLICIT_RANGES_NOT_COMPLETE_FILE'}


def discover(source,description,seeds=(),missing=()):
    from .development_source_resolution import EXCLUDED_NAMES
    if not isinstance(description,str) or len(description)>6000:raise ValueError('DEVELOPMENT_SOURCE_QUERY')
    query=description+' '+' '.join(str(x)[:500] for x in missing[:12]);words=terms(query)
    folders=[''];paths=[];seen=0;omissions=[]
    while folders and seen<2048:
        folder=folders.pop(0)
        try:page=source.list(folder,limit=500)
        except (ValueError,OSError) as e:omissions.append({'path':folder,'reason':str(e)[:100]});continue
        if page['total']>500:omissions.append({'path':folder,'reason':'DIRECTORY_PAGE_LIMIT'})
        for item in page['items']:
            seen+=1
            if item['name'] in EXCLUDED_NAMES:continue
            if item.get('readonly'):continue
            if item['kind']=='directory':
                if item['name'] not in {'reports','deliverables','dist','build','data','_vendor'} and len(folders)<128:folders.append(item['path'])
            elif PurePosixPath(item['path']).suffix.lower() in SUFFIXES and item.get('bytes',0)<=1024*1024:
                if item['path'].endswith('.json') and '/' not in item['path'] and item['path'] not in seeds:continue
                paths.append(item)
    seed_modules=set()
    for path in seeds:
        if PurePosixPath(path).name in EXCLUDED_NAMES:continue
        try:
            tree=ast.parse(source.read(path)['text'].lstrip('\ufeff'))
            for node in ast.walk(tree):
                if isinstance(node,ast.ImportFrom) and node.module:seed_modules.add(node.module.replace('.','/')+'.py')
                if isinstance(node,ast.Import):seed_modules.update(a.name.replace('.','/')+'.py' for a in node.names)
        except (ValueError,OSError,SyntaxError):pass
    def imported(path):
        p=path.casefold()
        return any(p==x.casefold() or p.endswith('/'+x.casefold()) for x in seed_modules)
    def path_score(row):
        p=row['path'].casefold();return sum(8 for t in words if t in p)+(20 if imported(p) else 0)-(12 if p.startswith('tests/') else 0)
    paths.sort(key=lambda row:(-path_score(row),row['path']));candidates=[];read_bytes=0
    for item in paths[:96]:
        try:row=source.read(item['path'])
        except (ValueError,OSError):continue
        read_bytes+=len(row['text'].encode())
        if read_bytes>4*1024*1024:omissions.append({'reason':'DISCOVERY_READ_BUDGET'});break
        p=item['path'];part=window(row['text'],query,500);matches=[t for t in words if t in row['text'].casefold()]
        score=path_score(item)+len(matches)+(10 if any(t in {'summary','statistic','count','timing','observation'} and t in p.casefold() for t in words) else 0)
        if p not in seeds and score<3:continue
        candidates.append({'path':p,'sha256':row['sha256'],'bytes':row['bytes'],'selected':p in seeds,'score':score,
            'reason':'SELECTED_SOURCE' if p in seeds else 'IMPORTED_MODULE' if imported(p) else 'QUERY_AND_SOURCE_MATCH',
            'matches':matches[:10],'symbols':symbols(p,row['text'])[:12],'excerpt':part,'writable':True})
    candidates.sort(key=lambda row:(not row['selected'],-row['score'],row['path']));candidates=candidates[:24]
    return {'schema':'lion.functional-source-discovery/v1','description':description,'candidates':candidates,
        'retained':[r['path'] for r in candidates if r['selected']],
        'recommended_new':[r['path'] for r in candidates if not r['selected'] and not r['path'].startswith('tests/')][:6],
        'recommended':list(dict.fromkeys([*seeds,*[r['path'] for r in candidates if not r['selected'] and not r['path'].startswith('tests/')][:6]]))[:16],
        'coverage':{'paths_seen':seen,'code_candidates':len(paths),'files_read':min(96,len(paths)),'omissions':omissions,
            'truncated':bool(folders) or len(paths)>96,'qualification':'BOUNDED_HEURISTIC_SUGGESTIONS_NOT_DEPENDENCY_CLOSURE'},
        'proposal_digest':digest(candidates),'external_send_count':0,'source_write_count':0,'authority_effect':'NONE'}

def selected_sources(source,selection):
    if not isinstance(selection,list) or not 1<=len(selection)<=16:raise ValueError('DEVELOPMENT_SOURCE_SELECTION_COUNT')
    result=[];seen=set()
    for item in selection:
        if type(item)is not dict or set(item)!={'path','sha256'} or not isinstance(item['path'],str) or item['path'] in seen:raise ValueError('DEVELOPMENT_SOURCE_SELECTION_FIELDS')
        path=item['path'];row=source.read(path)
        if PurePosixPath(path).suffix.lower() not in SUFFIXES or row.get('readonly'):raise ValueError('DEVELOPMENT_SOURCE_SELECTION_READONLY')
        if row['sha256']!=item['sha256']:raise ValueError('DEVELOPMENT_SOURCE_SELECTION_CHANGED: '+path)
        seen.add(path);result.append({'path':path,'sha256':row['sha256'],'bytes':row['bytes'],'readonly':False,'role':'implementation','status':'SOURCE_SNAPSHOT'})
    return result


def model_task_sources(source,description,seeds,*,primary_path=None):
    """Retain structural selection before the model interprets the task.

    The existing SaaS planner receives the original description and expresses
    any missing context through typed needs/source references. This stage does
    not classify that description or grant write scope to matching files.
    Explicit selections are handled by the caller before this default path;
    predecessor requirements are retained by the caller afterwards.
    """
    if not isinstance(description,str) or not description.strip() or len(description)>6000:
        raise ValueError('DEVELOPMENT_SOURCE_QUERY')
    if type(seeds) not in (list,tuple) or not 1<=len(seeds)<=16:
        raise ValueError('DEVELOPMENT_SOURCE_SELECTION_COUNT')
    selection=[]
    for row in seeds:
        if type(row)is not dict or not isinstance(row.get('path'),str) or not isinstance(row.get('sha256'),str):
            raise ValueError('DEVELOPMENT_SOURCE_SELECTION_FIELDS')
        selection.append({'path':row['path'],'sha256':row['sha256']})
    if len({row['path'] for row in selection})!=len(selection):raise ValueError('DEVELOPMENT_SOURCE_SELECTION_FIELDS')
    excluded=[]
    if primary_path is not None:
        if not isinstance(primary_path,str):raise ValueError('DEVELOPMENT_PRIMARY_SOURCE_NOT_PINNED')
        chosen=[row for row in selection if row['path']==primary_path]
        if not chosen:raise ValueError('DEVELOPMENT_PRIMARY_SOURCE_NOT_PINNED')
        excluded=[{'path':row['path'],'reason':'OUTSIDE_SELECTED_PRIMARY_SOURCE_CONTEXT'}
            for row in selection if row['path']!=primary_path]
        selection=chosen
    current=selected_sources(source,selection)
    size=sum(row['bytes'] for row in current)
    if size>512*1024:raise ValueError('FLEET_SOURCE_BASELINE_BUDGET: wybrany zakres przekracza 512 KiB kodu')

    # These are exact static references from already selected bytes, not
    # resolved imported paths. No directory scan or imported-file read occurs.
    # The source package separately supplies selected bodies and symbol ranges.
    from .source_workspace import _syntax
    catalog={'files':[],'truncated':False,'omitted_files':0,'omitted_items':0,
        'qualification':'SELECTED_STATIC_REFS_NOT_DEPENDENCY_CLOSURE_OR_WRITE_AUTHORITY'}
    # Leave space for the final omission counters within the 2000-char cap.
    catalog_budget=1984
    for row in current:
        captured=source.read(row['path'])
        if captured['sha256']!=row['sha256']:raise ValueError('DEVELOPMENT_SOURCE_SELECTION_CHANGED: '+row['path'])
        syntax=_syntax(captured['text'],row['path'])
        entry={'path':row['path'],'sha256':row['sha256'],'imports':[],'symbols':[]}
        imports=[{key:item[key] for key in ('module','name','alias','level','line') if key in item}
            for item in syntax.get('imports',[])]
        declarations=[{key:item[key] for key in ('qualified_name','kind','start_line','end_line') if key in item}
            for item in syntax.get('symbols',[])]
        if len(canonical({**catalog,'files':[*catalog['files'],entry]}))>catalog_budget:
            catalog['omitted_files']+=1;catalog['omitted_items']+=len(imports)+len(declarations);continue
        catalog['files'].append(entry)
        for kind,items in (('imports',imports),('symbols',declarations)):
            for index,item in enumerate(items):
                entry[kind].append(item)
                if index>=4 or len(canonical(catalog))>catalog_budget:
                    entry[kind].pop();catalog['omitted_items']+=len(items)-index;break
        if any(item.get('kind')=='STATIC_ITEMS_TRUNCATED' for item in syntax.get('diagnostics',[])):
            catalog['truncated']=True
    catalog['truncated']=catalog['truncated'] or bool(catalog['omitted_files'] or catalog['omitted_items'])
    return current,{'basis':'MODEL_INTERPRETATION_SOURCE_CONTEXT_V1','description':description,
        'paths':[row['path'] for row in current],'bytes':size,'pin_count':len(current),
        'evidence':[],'excluded':excluded,'structural_catalog':catalog,
        'qualification':'SELECTED_CONTEXT_ONLY;SAAS_INTERPRETS_TASK_AND_RETURNS_TYPED_NEEDS',
        'external_send_count':0,'source_write_count':0,'authority_effect':'NONE'}


def _literal_launcher_output(description):
    """Recognize one literal output insertion, never execute supplied Python.

    The selected launcher/main guard is checked separately. A function/system
    request with an example print must still take the functional discovery path.
    Literal payload words do not define the task's domain.
    """
    if not re.match(r'^\s*(?:dodaj|wstaw|dopisz|add|insert|append)\b',description,re.I):return False
    calls=list(re.finditer(r'\bprint\b',description,re.I))
    if len(calls)!=1:return False
    call=calls[0];instruction=None
    if re.match(r'\s*\(',description[call.end():]):
        for end in re.finditer(r'\)',description[call.end():]):
            stop=call.end()+end.end()
            try:expression=ast.parse(description[call.start():stop],mode='eval').body
            except SyntaxError:continue
            if (isinstance(expression,ast.Call) and isinstance(expression.func,ast.Name)
                    and expression.func.id.casefold()=='print' and len(expression.args)==1
                    and isinstance(expression.args[0],ast.Constant) and isinstance(expression.args[0].value,str)
                    and not expression.keywords):
                instruction=description[:call.start()]+' print '+description[stop:]
            break
    else:
        literal=re.search(r'\b(?:z\s+(?:napisem|tekstem|komunikatem)|o\s+treści|with\s+(?:text|message)|saying)\s*[:=]?\s*(.+)\Z',description,re.I|re.S)
        if literal and literal.start()>call.start() and literal[1].strip():instruction=description[:literal.start()]
    if instruction is None:return False
    ending=r'\b(?:koniec|końcu|koncu|zakończ\w*|zamknię\w*|zatrzym\w*|end|exit|finish\w*|shutdown)\b|\bpo\s+wykonaniu\b'
    if not re.search(ending,instruction,re.I):return False
    functional=r'\b(?:statyst\w*|statistic\w*|metryk\w*|metric\w*|duration|timing|czas|system\w*|modu[łl]\w*|funkcjonal\w*|api|backend|interfejs\w*|panel\w*|rozbud\w*|rozwi[nń]\w*|implement\w*)\b'
    if re.search(functional,instruction,re.I):return False
    if re.search(r'\b(?:oraz|and|i)\s+(?:dodaj|wstaw|utwórz|zbuduj|zaimplementuj|add|create|build)\b',instruction,re.I):return False
    return True


def automatic_sources(source,description,seeds,*,primary_path=None):
    """Build a fresh, bounded functional scope before the first provider call.

    Branch pins remain mandatory except for a literal output insertion or a
    precise process-statistics print on the explicitly selected launcher. Its
    implicit import closure is reported as excluded; manual source selections
    are handled before this function.
    Ranking cannot remove the selected artifact or bypass source-owner limits.
    The report is stored with the prepared program and shown before dispatch.
    """
    selection=[{'path':r['path'],'sha256':r['sha256']} for r in seeds]
    current=selected_sources(source,selection)
    size=sum(r['bytes'] for r in current)
    # A precise comment insertion is local to the selected files. Broad feature
    # requests, including those made on launchers, receive functional context.
    local=bool(re.match(r'^\s*(?:dodaj|wstaw|add|insert)\s+(?:komentarz|comment)\b',description,re.I))
    launcher_stats=False;launcher_output=False
    launcher_selected=(len(current)==1 and current[0]['path']=='run_studio.py') or primary_path=='run_studio.py'
    if not local and launcher_selected and (_literal_launcher_output(description) or
            (re.search(r'print|wypisz|wyświetl|wyswietl',description,re.I) and re.search(r'zastop|zakończ|koniec|wykonani|czas',description,re.I))):
        from .development_behavior import applicable,_guard
        try:
            guarded=bool(_guard(ast.parse(source.read('run_studio.py')['text'])))
            launcher_output=_literal_launcher_output(description) and guarded
            structural_request=re.search(r'\b(?:system\w*|modu[łl]\w*|funkcjonal\w*|api|backend|interfejs\w*|panel\w*|rozbud\w*|rozwi[nń]\w*|implement\w*)\b',description,re.I)
            launcher_stats=not launcher_output and not structural_request and applicable(description,['run_studio.py']) and guarded
        except (SyntaxError,ValueError):pass
    report={'basis':'SELECTED_LAUNCHER_PROCESS_STATS_V1' if launcher_stats else 'SELECTED_LAUNCHER_LITERAL_OUTPUT_V1' if launcher_output else 'SELECTED_SOURCE_LOCAL_EDIT_V1' if local else 'AUTOMATIC_FUNCTIONAL_CONTEXT_V1',
        'paths':[r['path'] for r in current],'evidence':[],'excluded':[],
        'qualification':'BOUNDED_HEURISTIC_CONTEXT_NOT_DEPENDENCY_CLOSURE',
        'external_send_count':0,'source_write_count':0,'authority_effect':'NONE'}
    if launcher_stats or launcher_output:
        excluded_reason='OUTSIDE_SELECTED_LAUNCHER_PROCESS_STATS_SCOPE' if launcher_stats else 'OUTSIDE_SELECTED_LAUNCHER_LITERAL_OUTPUT_SCOPE'
        report['excluded']=[{'path':r['path'],'reason':excluded_reason} for r in current if r['path']!='run_studio.py']
        current=[r for r in current if r['path']=='run_studio.py']
        if not current:raise ValueError('DEVELOPMENT_PRIMARY_SOURCE_NOT_PINNED')
        size=sum(r['bytes'] for r in current);report['paths']=[r['path'] for r in current]
    if size>512*1024:raise ValueError('FLEET_SOURCE_BASELINE_BUDGET: wybrany zakres przekracza 512 KiB kodu')
    if not local and not launcher_stats and not launcher_output:
        found=discover(source,description,report['paths'])
        report['discovery']=found['coverage'];report['proposal_digest']=found['proposal_digest']
        # Existing branch pins may already contain several imported modules.
        # They must not consume the recommendation slots for new context.
        recommended={r['path'] for r in [r for r in found['candidates'] if not r['selected'] and not r['path'].startswith('tests/')][:6]}
        # Include one matching test when available, for the planner to identify
        # real verification entry points rather than inventing their names.
        test=next((r for r in found['candidates'] if r['path'].startswith('tests/') and r['score']>=8),None)
        if test:recommended.add(test['path'])
        for row in found['candidates']:
            if row['path'] not in recommended or row['path'] in report['paths']:continue
            if len(current)>=16 or size+row['bytes']>512*1024:
                report['excluded'].append({'path':row['path'],'reason':'SOURCE_SCOPE_BUDGET'});continue
            pinned=selected_sources(source,[{'path':row['path'],'sha256':row['sha256']}])[0]
            current.append(pinned);size+=pinned['bytes'];report['paths'].append(pinned['path'])
            report['evidence'].append({k:row[k] for k in ('path','reason','score','matches')})
    report['bytes']=size;report['pin_count']=len(current)
    return current,report
