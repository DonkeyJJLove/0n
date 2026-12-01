"""Shared analysis composition over existing artifact/source/description owners.

Only fixed-root bytes and registered records are observed. Static references are
not runtime calls; authored future models and model interpretations stay typed.
Evidence and reports are immutable ArtifactRegistry records, never a second DB.
"""
from copy import deepcopy
from collections import deque
from hashlib import sha256
from pathlib import Path, PurePosixPath
import ast
import json
import os
import posixpath
import re
import stat
import time
from urllib.parse import unquote, urlsplit

from .store import ConflictError, digest, now
from .source_workspace import PROTECTED, EXTENSIONS, _secret, _relative_parts
from .workspace_db import connect_workspace

POLICY = 'ARTIFACT_ANALYSIS_V1'
FACT_KIND = 'artifact_analysis_evidence'
REPORT_KIND = 'artifact_analysis_report'
BLOCKED = 'tests/fixtures/automatic_context_r16_7_5.html'
PERSPECTIVES = {'HUMAN','AGENT','CODE','ARCHITECTURE','TEMPORAL'}
FACETS = {'content','structure','relations','consumers','documentation','history','future'}
BOUNDS = {'max_files':(1,20000),'max_bytes':(1024,134217728),'max_file_bytes':(1024,1048576),
          'max_entries':(1,100000),'max_evidence':(8,512),'max_seconds':(1,120)}


def profiles():
    value=json.loads(Path(__file__).with_name('data').joinpath('analysis_profiles.json').read_bytes())
    return {**value,'digest':digest(value),'qualification':'VERSIONED_ANALYSIS_METHOD;NOT_AN_OBSERVED_ROLE'}


def specification(options=None):
    options={} if options is None else deepcopy(options)
    if type(options) is not dict or set(options)-{'profile','perspectives','facets','limits'}:
        raise ValueError('ANALYSIS_OPTIONS')
    definition=profiles();name=options.get('profile','role')
    profile=next((p for p in definition['profiles'] if p['id']==name),None)
    if profile is None:raise ValueError('ANALYSIS_PROFILE_UNKNOWN')
    value={**deepcopy(definition['base']),**deepcopy(profile),'schema':'lion.artifact-analysis-spec/v1',
           'definition_digest':definition['digest']}
    for field,allowed in [('perspectives',PERSPECTIVES),('facets',FACETS)]:
        if field in options:
            rows=options[field]
            if type(rows) is not list or not rows or len(rows)!=len(set(rows)) or any(x not in allowed for x in rows):
                raise ValueError('ANALYSIS_'+field.upper())
            value[field]=rows
    supplied=options.get('limits',{})
    if type(supplied) is not dict or set(supplied)-set(BOUNDS):raise ValueError('ANALYSIS_LIMIT_FIELDS')
    value['limits'].update(supplied)
    for key,(lo,hi) in BOUNDS.items():
        n=value['limits'][key]
        if type(n) is not int or not lo<=n<=hi:raise ValueError('ANALYSIS_LIMIT:'+key)
    value['digest']=digest(value)
    return value


def _clean_path(path):
    if type(path) is not str or path.replace('\\','/').casefold()==BLOCKED:raise ValueError('ANALYSIS_EXCLUDED_SOURCE')
    _relative_parts(path)
    if any(part.casefold() in PROTECTED or _secret(part) for part in path.split('/')):
        raise ValueError('ANALYSIS_PROTECTED_SOURCE')
    return path


def _local_link(origin,value):
    parsed=urlsplit(value)
    if parsed.scheme or parsed.netloc:return None
    path=unquote(parsed.path)
    if not path:return origin
    if path.startswith('/'):return None
    result=posixpath.normpath(posixpath.join(posixpath.dirname(origin),path))
    if result.startswith('../') or result in {'.','..'}:return None
    try:return _clean_path(result)
    except ValueError:return None


def _literal_path(node,origin,names):
    """Finite AST path evaluator, with no import or program execution."""
    if isinstance(node,ast.Constant) and isinstance(node.value,str):return node.value,'CWD_RELATIVE'
    if isinstance(node,ast.Name):
        if node.id=='__file__':return origin,'PROJECT_RELATIVE'
        return names.get(node.id,(None,'UNRESOLVED'))
    if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Div,ast.Add)):
        left,basis=_literal_path(node.left,origin,names);right,_=_literal_path(node.right,origin,names)
        if left is not None and right is not None:
            return (posixpath.normpath(posixpath.join(left,right)) if isinstance(node.op,ast.Div) else left+right),basis
    if isinstance(node,ast.Attribute) and node.attr=='parent':
        base,basis=_literal_path(node.value,origin,names)
        if base is not None:return posixpath.dirname(base),basis
    if isinstance(node,ast.Subscript) and isinstance(node.value,ast.Attribute) and node.value.attr=='parents':
        base,basis=_literal_path(node.value.value,origin,names)
        if isinstance(node.slice,ast.Constant) and type(node.slice.value) is int and 0<=node.slice.value<16 and base is not None:
            for _ in range(node.slice.value+1):base=posixpath.dirname(base)
            return base,basis
    if isinstance(node,ast.Call):
        fn=node.func
        if isinstance(fn,ast.Name) and fn.id in {'Path','PurePosixPath'} and len(node.args)==1:
            return _literal_path(node.args[0],origin,names)
        if isinstance(fn,ast.Attribute):
            if fn.attr in {'resolve','absolute'} and not node.args:return _literal_path(fn.value,origin,names)
            if fn.attr=='with_name' and len(node.args)==1:
                base,basis=_literal_path(fn.value,origin,names);leaf,_=_literal_path(node.args[0],origin,names)
                if base is not None and leaf is not None:return posixpath.join(posixpath.dirname(base),leaf),basis
            if fn.attr=='joinpath':
                base,basis=_literal_path(fn.value,origin,names)
                pieces=[_literal_path(x,origin,names)[0] for x in node.args]
                if base is not None and all(x is not None for x in pieces):return posixpath.normpath(posixpath.join(base,*pieces)),basis
    return None,'UNRESOLVED'


def _python_relations(text,path,targets):
    try:tree=ast.parse(text,filename=path)
    except (SyntaxError,ValueError,RecursionError):return [],'PARSE_UNAVAILABLE'
    names={};rows=[]
    for node in ast.walk(tree):
        if isinstance(node,(ast.Assign,ast.AnnAssign)):
            value=_literal_path(node.value,path,names)
            for target in (node.targets if isinstance(node,ast.Assign) else [node.target]):
                if isinstance(target,ast.Name) and value[0] is not None:names[target.id]=value
        if not isinstance(node,ast.Call):continue
        fn=node.func;method=fn.attr if isinstance(fn,ast.Attribute) else fn.id if isinstance(fn,ast.Name) else ''
        selected=None;basis='UNRESOLVED';kind=None
        if method in {'read_text','read_bytes','write_text','write_bytes'} and isinstance(fn,ast.Attribute):
            selected,basis=_literal_path(fn.value,path,names);kind='STATIC_READ_SITE' if method.startswith('read') else 'STATIC_WRITE_SITE'
        elif method=='open':
            if isinstance(fn,ast.Attribute):selected,basis=_literal_path(fn.value,path,names)
            elif node.args:selected,basis=_literal_path(node.args[0],path,names)
            mode=next((k.value.value for k in node.keywords if k.arg=='mode' and isinstance(k.value,ast.Constant)),None)
            if mode is None and len(node.args)>1 and isinstance(node.args[1],ast.Constant):mode=node.args[1].value
            kind='STATIC_WRITE_SITE' if isinstance(mode,str) and any(x in mode for x in 'wax+') else 'STATIC_READ_SITE'
        if selected is None or kind is None:continue
        selected=selected.replace('\\','/')
        if selected in targets:
            rows.append({'line':node.lineno,'target':selected,'predicate':kind,'resolution':basis,
                         'qualification':'STATIC_AST_SITE_NOT_RUNTIME_EXECUTION'})
    return rows,'PARSED'


class ArtifactAnalysis:
    def __init__(self, owner):
        self.o=owner;self.source=owner.source;self.registry=owner.registry
        self.root=Path(owner.root).resolve();self.root_binding=digest(str(self.root))

    def _inventory(self,limits):
        queue=deque(['']);paths=[];gaps=[];entries=0;complete=True;started=time.monotonic()
        while queue:
            relative=queue.popleft()
            if time.monotonic()-started>limits['max_seconds']:
                complete=False;gaps.append({'path':relative,'reason':'INVENTORY_TIME_LIMIT'});break
            try:
                folder=self.source._path(relative,allow_root=True)
                with os.scandir(folder) as stream:
                    # Name filtering precedes any stat/type query, including
                    # the deliberately excluded historical fixture.
                    children=[]
                    for entry in stream:
                        rel=(relative+'/' if relative else '')+entry.name
                        if rel.casefold()==BLOCKED or entry.name.casefold() in PROTECTED or _secret(entry.name):continue
                        children.append((rel,entry.name))
                        entries+=1
                        if entries>=limits['max_entries']:complete=False;break
                for rel,_ in sorted(children):
                    try:
                        info=(self.root/rel).lstat()
                        if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&0x400:
                            gaps.append({'path':rel,'reason':'LINK_NOT_FOLLOWED'});continue
                        if stat.S_ISDIR(info.st_mode):queue.append(rel)
                        elif stat.S_ISREG(info.st_mode) and (PurePosixPath(rel).suffix.casefold() in EXTENSIONS or PurePosixPath(rel).name in {'LICENSE','Dockerfile','Makefile'}):
                            if len(paths)>=limits['max_files']:complete=False;continue
                            paths.append((rel,info.st_size))
                    except OSError as exc:gaps.append({'path':rel,'reason':type(exc).__name__})
                if not complete and entries>=limits['max_entries']:break
            except (ValueError,OSError) as exc:gaps.append({'path':relative,'reason':type(exc).__name__});complete=False
        return paths,{'eligible_files':len(paths),'entries_examined':entries,'inventory_complete':complete and not queue and not gaps,
                      'inventory_gaps':gaps[:80],'inventory_gap_count':len(gaps),'pending_directories':len(queue),
                      'scope':'FIXED_ROOT_SUPPORTED_TEXT_FILES;PROTECTED_NAMES_AND_LINKS_EXCLUDED'}

    def capture(self,subject,spec=None,*,mission=None):
        from .problem_selection import selection_digest,materialization_digest
        from .self_model import _redact
        if (subject.get('status')!='READY' or subject.get('selection_digest')!=selection_digest(subject)
                or subject.get('materialization_digest')!=materialization_digest(subject)):
            raise ValueError('ANALYSIS_BOUND_SUBJECT_REQUIRED')
        if subject.get('historical'):raise ValueError('ANALYSIS_HISTORICAL_REQUIRES_RETAINED_EVIDENCE;NO_CURRENT_FILE_FALLBACK')
        spec=specification() if spec is None else deepcopy(spec)
        unsigned={k:v for k,v in spec.items() if k!='digest'}
        if spec.get('digest')!=digest(unsigned):raise ValueError('ANALYSIS_SPEC_PIN')
        facets=set(spec['facets']);limits=spec['limits'];started=time.monotonic();evidence=[];relations=[];pins={};gaps=[];seen=set()
        def add(path,pin,line,predicate,target='',text='',qualification='STATIC_SOURCE_OBSERVATION'):
            key=digest([path,pin,line,predicate,target]);identifier='E'+key[:16]
            if identifier in seen:return identifier
            if len(evidence)>=limits['max_evidence']:return None
            seen.add(identifier);evidence.append({'id':identifier,'path':path,'sha256':pin,'line':line,
                'predicate':predicate,'target':target,'excerpt':_redact(text)[:800],
                'epistemic_class':'OBS','qualification':qualification})
            if target:relations.append({'source':path,'predicate':predicate,'target':target,
                'evidence_ids':[identifier],'basis':qualification,'runtime_observed':False})
            return identifier
        selected=list(dict.fromkeys(row['path'] for row in subject.get('source_pins',[]) if type(row) is dict and row.get('path')))
        expected={row['path']:row.get('sha256') for row in subject.get('source_pins',[]) if row.get('path')}
        if subject['ref'].get('kind')=='SOURCE_FILE':selected=[subject['ref']['id'],*selected]
        selected=list(dict.fromkeys(_clean_path(path) for path in selected if path and path!='.'))
        # Source context may contain dependencies. The primary file is still
        # the addressed file, not every file returned with its neighborhood.
        if subject['ref'].get('kind')=='SOURCE_FILE':selected=[subject['ref']['id']]
        elif subject['artifact'].get('kind') in {'file','source_file','SOURCE_FILE'}:
            direct=[row.get('path') for row in subject['artifact'].get('sources',[]) if row.get('path') in selected]
            if direct:selected=list(dict.fromkeys(direct))
        inventory,coverage=self._inventory(limits)
        selected_set=set(selected);ordered=sorted(inventory,key=lambda item:(item[0] not in selected_set,len(PurePosixPath(item[0]).parts),item[0]))
        for path in reversed(selected):
            if path not in {p for p,_ in ordered}:ordered.insert(0,(path,0))
        texts={};byte_count=0;attempted=0
        for path,size in ordered:
            if time.monotonic()-started>limits['max_seconds'] or byte_count+size>limits['max_bytes']:
                gaps.append({'path':path,'reason':'SCAN_BUDGET'});break
            attempted+=1
            try:
                data=self.source._file(_clean_path(path),limits['max_file_bytes']);pin=sha256(data).hexdigest()
                if path in expected and expected[path] and pin!=expected[path]:raise ConflictError('ANALYSIS_SELECTED_SOURCE_CHANGED:'+path)
                text=data.decode('utf-8-sig');byte_count+=len(data);pins[path]=pin;texts[path]=text
            except ConflictError:raise
            except (ValueError,OSError,UnicodeError) as exc:gaps.append({'path':path,'reason':type(exc).__name__})
        for path in selected:
            if path not in texts:raise ValueError('ANALYSIS_SELECTED_SOURCE_NOT_READ:'+path)
        target_paths=set(selected);structure=[];external=[];outgoing=[]
        if not selected:
            add('artifact:'+subject['artifact']['id'],digest(subject['artifact']),0,'ARTIFACT_RECORD',
                text=json.dumps({k:subject['artifact'].get(k) for k in ('id','kind','name','description')},ensure_ascii=False),
                qualification='BOUND_ARTIFACT_RECORD;NOT_A_FILE_OR_RUNTIME_OBSERVATION')
        for path in selected:
            body=texts[path];lines=body.splitlines();pin=pins[path]
            add(path,pin,1,'SELECTED_CONTENT',text='\n'.join(lines[:12]),qualification='PINNED_SELECTED_SOURCE_TEXT')
            headings=[]
            for number,line in enumerate(lines,1):
                if 'structure' in facets and len(headings)<12 and re.match(r'^#{1,6}\s+\S',line):
                    headings.append({'line':number,'title':line.lstrip('# ').strip()[:240]})
                    add(path,pin,number,'DOCUMENT_SECTION',text='\n'.join(lines[number-1:number+4]))
                for match in (list(re.finditer(r'\[[^\]\n]*\]\(([^\s)]+)(?:\s+"[^"]*")?\)',line)) if {'documentation','relations'}&facets and len(outgoing)+len(external)<32 else []):
                    link=match.group(1).strip('<>');local=_local_link(path,link);parsed=urlsplit(link)
                    if local:
                        outgoing.append(local);eid=add(path,pin,number,'DOCUMENTS_OR_LINKS_TO',local,line)
                        if local not in texts:gaps.append({'path':local,'reason':'LINK_TARGET_NOT_READ_IN_THIS_SCAN'})
                    elif parsed.scheme in {'http','https'}:
                        external.append(link);add(path,pin,number,'EXTERNAL_DOCUMENT_LINK',link,line,'OBSERVED_URL_TEXT;REMOTE_CONTENT_NOT_FETCHED')
            syntax='NOT_APPLICABLE'
            if 'structure' in facets and path.endswith('.py'):
                try:
                    tree=ast.parse(body);structure.extend({'source':path,'name':n.name,'kind':type(n).__name__,'line':n.lineno} for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)))
                    syntax='PARSED'
                except (SyntaxError,ValueError,RecursionError):syntax='PARSE_UNAVAILABLE'
            structure.append({'source':path,'lines':len(lines),'headings':headings[:60],'syntax':syntax})
        for path,body in texts.items():
            if path in selected_set or 'consumers' not in facets:continue
            lines=body.splitlines();pin=pins[path]
            if path.endswith('.py'):
                rows,_=_python_relations(body,path,target_paths)
                for row in rows:
                    add(path,pin,row['line'],row['predicate'],row['target'],lines[row['line']-1],row['qualification']+';'+row['resolution'])
        for path,body in texts.items():
            if path in selected_set or not {'relations','documentation'}&facets:continue
            lines=body.splitlines();pin=pins[path]
            for number,line in enumerate(lines,1):
                # Literal mentions are candidates, never promoted to parsers.
                for target in selected:
                    if target in line:
                        qualification='LITERAL_REFERENCE;TARGET_RESOLUTION_UNVERIFIED'
                        declared=re.search(r'''(?i)^\s*readme\s*[:=]\s*["']([^"']+)["']''',line)
                        if declared and path.endswith(('.toml','.cfg')) and _local_link(path,declared.group(1))==target:
                            predicate='DECLARED_PACKAGING_DOCUMENT';qualification='DECLARED_CONFIGURATION_NOT_RUNTIME_OBSERVATION'
                        else:predicate='REFERENCE_CANDIDATE'
                        add(path,pin,number,predicate,target,line,qualification)
                for link in re.findall(r'\[[^\]\n]*\]\(([^\s)]+)',line):
                    target=_local_link(path,link)
                    if target in target_paths:add(path,pin,number,'LINKS_TO_SELECTED_DOCUMENT',target,line,'STATIC_RESOLVED_DOCUMENT_LINK')
        record=subject['artifact'];registered=deepcopy(subject.get('relations',[]));authored={};history=[];knowledge=[];documentation=[]
        from .functional_catalog import FunctionalCatalog
        catalog=FunctionalCatalog(self.o.workspace,self.root)
        try:
            actual=catalog._artifact(record['id']);authored=catalog._profile(actual,verify_sources=False)
            knowledge=catalog._knowledge(actual)['items'];documentation=catalog._documentation(actual,target_paths)
            history=self.registry.history(record['id'],limit=20)['items'] if 'history' in facets else []
            if 'future' not in facets:authored={k:v for k,v in authored.items() if k not in {'future','generation'}}
        except KeyError:pass
        context_owners={'FUNCTIONAL_MODEL':authored,'KNOWLEDGE_DESCRIPTION':knowledge,
                        'REGISTERED_RELATION':registered,'DOCUMENTATION_LINK':documentation}
        if 'history' in facets:context_owners['REGISTERED_VERSION']=history
        for predicate,values in context_owners.items():
            for value in (values[:4] if isinstance(values,list) else [values] if values else []):
                add('artifact:'+record['id'],digest(value),0,predicate,
                    text=json.dumps(value,ensure_ascii=False),qualification='EXISTING_OWNER_RECORD;AUTHORED_OR_RETAINED;NOT_RUNTIME_OR_SEMANTIC_PROOF')
        selected_complete=all(path in pins for path in selected)
        coverage.update(scanned_files=len(pins),attempted_files=attempted,scanned_bytes=byte_count,
            selected_sources=len(selected),selected_complete=selected_complete,
            scan_complete=coverage['inventory_complete'] and len(pins)==len(inventory) and not gaps,
            evidence_count=len(evidence),evidence_limit=limits['max_evidence'],evidence_may_be_truncated=len(evidence)>=limits['max_evidence'],
            gaps=(coverage['inventory_gaps']+gaps)[:80],gap_count=coverage['inventory_gap_count']+len(gaps),limits=limits,external_content='NOT_FETCHED',runtime_execution='NOT_OBSERVED',
            qualification='MEASURED_STATIC_COVERAGE;NOT_ALL_POSSIBLE_DYNAMIC_OR_EXTERNAL_RELATIONS')
        coefficients={'source_coverage':{'numerator':len(pins),'denominator':len(inventory),'value':len(pins)/len(inventory) if inventory else None,
              'meaning':'Successfully read files divided by eligible inventoried files; inventory completeness is separate.'},
            'observed_reference_count':len(relations),'registered_relation_count':len(registered),
            'external_link_count':len(set(external)),'document_section_count':sum(len(x.get('headings',[])) for x in structure),
            'semantic_truth_score':None,'semantic_truth_score_reason':'No calibrated semantic-quality measurement exists.'}
        facts={'schema':'lion.artifact-analysis-evidence/v1','policy':POLICY,'created_at':now(),
            'source_root_binding':self.root_binding,'subject':deepcopy(subject),'specification':spec,
            'source_pins':pins,'source_vector_digest':digest(pins),'selected_paths':selected,
            'evidence':evidence,'relations':relations,'registered_relations':registered,
            'internal_structure':structure[:200],'external_links':sorted(set(external))[:100],
            'authored_model':authored,'knowledge':knowledge,'documentation_links':documentation,
            'history':history,'prior_analyses':self.history(subject['identity_ref'],limit=5)['items'] if 'history' in facets else [],
            'coverage':coverage,'coefficients':coefficients,
            'mission':deepcopy(mission),'runtime_effect':'NONE','source_effect':'NONE',
            'memory_effect':'PINNED_EVIDENCE_RECORD','qualification':'SOURCE_OBSERVATIONS;DECLARATIONS_AND_MODEL_INTERPRETATIONS_ARE_SEPARATE'}
        facts['facts_digest']=digest(facts);identifier='analysis-evidence:'+facts['facts_digest']
        saved=self.registry.put({'id':identifier,'identity_ref':identifier,'kind':FACT_KIND,
            'name':'Podstawa analizy · '+record.get('name',record['id']),'scope':'AS_IS','modality':'OBSERVED',
            'payload':facts},0)['artifact']
        return {'status':'OBSERVED','record':{k:saved[k] for k in ('id','revision','digest')},
            'facts_digest':facts['facts_digest'],'selection_digest':subject['selection_digest'],
            'coverage':coverage,'coefficients':coefficients,'source_effect':'NONE','memory_effect':'EVIDENCE_RETAINED'}

    def evidence(self,reference):
        record=self.registry.get(reference['id'],reference.get('revision'))['artifact']
        if record['kind']!=FACT_KIND or record['payload'].get('source_root_binding')!=self.root_binding:
            raise ValueError('ANALYSIS_EVIDENCE_SCOPE')
        if reference.get('digest') and record['digest']!=reference['digest']:raise ConflictError('ANALYSIS_EVIDENCE_PIN')
        return record['payload']

    def revalidate(self,facts):
        changed=[]
        for path,pin in facts['source_pins'].items():
            try:current=sha256(self.source._file(_clean_path(path),1048576)).hexdigest()
            except (ValueError,OSError):current=None
            if current!=pin:changed.append(path)
        if changed:raise ConflictError('ANALYSIS_SOURCE_VERSION_CHANGED:'+','.join(changed[:6]))
        return {'status':'MATCHES_CAPTURED_PINS','files_checked':len(facts['source_pins'])}

    @staticmethod
    def synthesis_packet(facts):
        # Actual delivered evidence is bounded explicitly, with a pointer to the
        # complete immutable owner record. No summary is labelled a full read.
        priority={'SELECTED_CONTENT':0,'ARTIFACT_RECORD':0,'STATIC_READ_SITE':1,'STATIC_WRITE_SITE':1,'DECLARED_PACKAGING_DOCUMENT':2,'LINKS_TO_SELECTED_DOCUMENT':3,'DOCUMENTS_OR_LINKS_TO':4,'DOCUMENT_SECTION':5,'FUNCTIONAL_MODEL':5,'KNOWLEDGE_DESCRIPTION':5,'REGISTERED_RELATION':5,'DOCUMENTATION_LINK':5,'REGISTERED_VERSION':6,'EXTERNAL_DOCUMENT_LINK':6}
        evidence=sorted(facts['evidence'],key=lambda row:priority.get(row['predicate'],7));shown=[];used=0
        for row in evidence:
            compact={k:deepcopy(row[k]) for k in ('id','path','line','predicate','target','excerpt','qualification')}
            compact['excerpt']=compact['excerpt'][:240]
            size=len(json.dumps(compact,ensure_ascii=False))
            if used+size>2800:break
            shown.append(compact);used+=size
        authored={}
        for key in ('present','purpose','future','generation','qualification'):
            value=facts.get('authored_model',{}).get(key)
            literal=json.dumps(value,ensure_ascii=False)
            authored[key]=value if len(literal)<=360 else {'delivery':'NOT_DELIVERED_OVERSIZE',
                'characters':len(literal),'sha256':sha256(literal.encode()).hexdigest(),
                'qualification':'RETAINED_IN_COMPLETE_RECORD;DO_NOT_INFER_UNSEEN_CONTENT'}
        return {'subject':{k:facts['subject'][k] for k in ('identity_ref','ref','selection_digest')},
            'name':facts['subject']['artifact'].get('name'),'profile':facts['specification']['id'],
            'perspectives':facts['specification']['perspectives'],'delivered_evidence':shown,
            'delivered_evidence_ids':[row['id'] for row in shown],
            'coverage':{k:facts['coverage'][k] for k in ('inventory_complete','scan_complete','scanned_files','eligible_files','selected_complete','gap_count')},
            'authored_model':authored,'question':facts['specification']['question'],
            'past_analysis_refs':[{'id':x['id'],'selection_digest':x['selection_digest'],
                'currentness':x['currentness']} for x in facts.get('prior_analyses',[])[:3]],
            'complete_record':'analysis-evidence:'+facts['facts_digest'],
            'undelivered_evidence_count':len(evidence)-len(shown),
            'qualification':'BOUNDED_LITERAL_EVIDENCE_DELIVERY;UNDISCLOSED_ROWS_ARE_NOT_MODEL_KNOWLEDGE'}

    def compile_report(self,facts,interpretation,*,allowed_evidence=None):
        if type(interpretation) is str:
            raw=interpretation.strip()
            if raw.startswith('```') and raw.endswith('```'):raw=re.sub(r'^```(?:json)?\s*','',raw)[:-3].strip()
            interpretation=json.loads(raw)
        if type(interpretation) is not dict or set(interpretation)-{'summary','roles','recommendations','limitations'}:
            raise ValueError('ANALYSIS_REPORT_FIELDS')
        summary=interpretation.get('summary');roles=interpretation.get('roles')
        if type(summary) is not str or not 30<=len(summary)<=4000:raise ValueError('ANALYSIS_REPORT_SUMMARY')
        if type(roles) is not list or not 1<=len(roles)<=20:raise ValueError('ANALYSIS_REPORT_ROLES')
        known={row['id'] for row in facts['evidence']};allowed=known if allowed_evidence is None else set(allowed_evidence)&known
        wanted=set(facts['specification']['perspectives']);seen=set()
        for role in roles:
            if type(role) is not dict or set(role)!={'perspective','role','evidence_ids','certainty','horizon'}:raise ValueError('ANALYSIS_ROLE_FIELDS')
            if role['perspective'] not in wanted or role['certainty'] not in {'INFER','UNKNOWN'} or role['horizon'] not in {'AS_IS','PAST','TARGET'}:
                raise ValueError('ANALYSIS_ROLE_QUALIFICATION')
            if type(role['role']) is not str or not 10<=len(role['role'])<=1800:raise ValueError('ANALYSIS_ROLE_TEXT')
            refs=role['evidence_ids']
            if type(refs) is not list or len(refs)>12 or any(ref not in allowed for ref in refs):raise ValueError('ANALYSIS_EVIDENCE_REFERENCE')
            if role['certainty']=='INFER' and not refs:raise ValueError('ANALYSIS_INFERENCE_REQUIRES_DELIVERED_EVIDENCE')
            seen.add(role['perspective'])
        if seen!=wanted:raise ValueError('ANALYSIS_PERSPECTIVE_COVERAGE')
        for field in ('recommendations','limitations'):
            values=interpretation.get(field,[])
            if type(values) is not list or len(values)>12 or any(type(x) is not str or len(x)>2000 for x in values):raise ValueError('ANALYSIS_REPORT_'+field.upper())
        result={'schema':'lion.artifact-analysis-report/v1','policy':POLICY,'subject':deepcopy(facts['subject']),
            'evidence_record':'analysis-evidence:'+facts['facts_digest'],'facts_digest':facts['facts_digest'],
            'source_vector_digest':facts['source_vector_digest'],'profile':deepcopy(facts['specification']),
            'interpretation':deepcopy(interpretation),'coverage':deepcopy(facts['coverage']),
            'coefficients':deepcopy(facts['coefficients']),'relations':deepcopy(facts['relations']),
            'evidence_binding_valid':True,'source_effect':'NONE','runtime_execution':'NOT_OBSERVED',
            'qualification':'CITED_MODEL_INTERPRETATION;NOT_SEMANTIC_TRUTH_OR_EXECUTION_AUTHORITY'}
        result['markdown']=render_report(result,facts)
        result['report_digest']=digest(result)
        return result

    def save_report(self,report,*,mission=None):
        reference={'id':report['evidence_record']};facts=self.evidence(reference)
        unsigned={k:v for k,v in report.items() if k!='report_digest'}
        if report.get('report_digest')!=digest(unsigned) or report['facts_digest']!=facts['facts_digest']:
            raise ValueError('ANALYSIS_REPORT_PIN')
        self.revalidate(facts)
        payload={**deepcopy(report),'mission':deepcopy(mission),'source_root_binding':self.root_binding,'saved_at':now()}
        identifier='analysis-report:'+digest([report['report_digest'],mission])
        try:
            old=self.registry.get(identifier)['artifact']
            return {'record':{k:old[k] for k in ('id','revision','digest')},'status':'ALREADY_RETAINED','source_effect':'NONE'}
        except KeyError:pass
        row=self.registry.put({'id':identifier,'identity_ref':identifier,'kind':REPORT_KIND,
            'name':'Raport · '+report['subject']['artifact'].get('name',report['subject']['ref']['id']),
            'scope':'AS_IS','modality':'HYPOTHESIS','description':report['interpretation']['summary'],
            'metadata':{'analysis':{'identity_ref':report['subject']['identity_ref'],'selection_digest':report['subject']['selection_digest']}},
            'payload':payload},0)['artifact']
        return {'record':{k:row[k] for k in ('id','revision','digest')},'status':'RETAINED','source_effect':'NONE','memory_effect':'ANALYSIS_REPORT_SAVED'}

    def history(self,identity_ref,limit=30):
        if type(identity_ref) is not str or len(identity_ref)>4096:raise ValueError('ANALYSIS_IDENTITY')
        if type(limit) is not int or not 1<=limit<=100:raise ValueError('ANALYSIS_HISTORY_LIMIT')
        with connect_workspace(self.o.workspace) as db:
            rows=db.execute("SELECT id,revision,digest,updated_at,document FROM artifact_registry_artifacts WHERE kind=? "
                "AND json_extract(document,'$.payload.source_root_binding')=? AND json_extract(document,'$.metadata.analysis.identity_ref')=? "
                "ORDER BY updated_at DESC LIMIT ?",(REPORT_KIND,self.root_binding,identity_ref,limit)).fetchall()
        return {'items':[{'id':row['id'],'revision':row['revision'],'digest':row['digest'],'updated_at':row['updated_at'],
            'summary':json.loads(row['document'])['payload']['interpretation']['summary'],
            'selection_digest':json.loads(row['document'])['payload']['subject']['selection_digest'],
            'currentness':'PINNED_HISTORY_NOT_REVALIDATED'} for row in rows],
            'owner':'ArtifactRegistry','qualification':'RETAINED_ANALYSES;NOT_CURRENT_SOURCE_OR_MODEL_TRUTH'}

    def get(self,identifier):
        record=self.registry.get(identifier)['artifact']
        if record['kind'] not in {FACT_KIND,REPORT_KIND} or record['payload'].get('source_root_binding')!=self.root_binding:
            raise ValueError('ANALYSIS_REPORT_SCOPE')
        return {'record':record,'runtime_effect':'NONE'}


def render_report(report,facts):
    def cell(value):return str(value).replace('|','\\|').replace('\n',' ')
    subject=report['subject'];a=subject['artifact'];v=report['interpretation'];c=report['coverage']
    rows=['# Ocena artefaktu: '+a.get('name',a['id']),'',v['summary'],'',
        '## Tożsamość i zakres','',
        '- Artefakt: `'+a['id']+'` · rewizja '+str(a.get('revision','UNKNOWN')),
        '- Podstawa: `'+subject['selection_digest']+'`',
        '- Odczyt: '+str(c['scanned_files'])+' / '+str(c['eligible_files'])+' plików spisu; pełny spis: '+str(c['inventory_complete'])+'.',
        '- Kompletność badania w zadanym zakresie: '+str(c['scan_complete'])+'. Źródła zewnętrzne i wykonanie programu: nieobserwowane.','',
        '## Role i perspektywy','']
    for role in v['roles']:
        rows+=['### '+role['perspective']+' · '+role['horizon']+' · '+role['certainty'],'',role['role'],
               'Podstawa: '+(', '.join('['+ref+']' for ref in role['evidence_ids']) or 'UNKNOWN — brak wystarczających dowodów.'),'']
    rows+=['## Relacje ze źródłami i kodem','','| Źródło | Relacja | Cel | Dowód |','|---|---|---|---|']
    for edge in facts['relations']:
        rows.append('| '+cell(edge['source'])+' | '+cell(edge['predicate'])+' | '+cell(edge['target'])+' | '+', '.join(edge['evidence_ids'])+' |')
    rows+=['','Relacje statyczne i wzmianki nie potwierdzają, że parser lub agent rzeczywiście uruchomił dany odczyt.','',
           '## Struktura oraz model architektury','',
           'Elementy wewnętrzne: '+str(len(facts['internal_structure']))+'. Relacje zapisane przez właściciela artefaktów: '+str(len(facts['registered_relations']))+'.',
           'Model opisany (odrębny od obserwacji): '+json.dumps(facts.get('authored_model',{}),ensure_ascii=False),'',
           '## Zalecenia','',*('- '+x for x in v.get('recommendations',[])),'','## Ograniczenia','',
           *('- '+x for x in v.get('limitations',[])),
           '- Braki odczytu: '+str(c['gap_count'])+'; nieodczytane treści nie stanowią wiedzy modelu.',
           '- Wskaźniki opisują pokrycie i strukturę. Nie przypisano arbitralnego wyniku jakości semantycznej.','',
           '## Rejestr dowodów','']
    for row in facts['evidence']:
        rows+=['- ['+row['id']+'] `'+row['path']+'` L'+str(row['line'])+' · '+row['predicate']+' · sha256 `'+row['sha256']+'` · '+row['qualification']]
    return '\n'.join(rows)+'\n'


def get_api(owner,operation,query):
    first=lambda key,default=None:query.get(key,[default])[0]
    service=ArtifactAnalysis(owner)
    if operation=='analysis/profiles':return profiles()
    if operation=='analysis/report':return service.get(first('id'))
    if operation=='analysis/evidence':return {'evidence':service.evidence({'id':first('id')}),'runtime_effect':'NONE'}
    if operation=='analysis/history':return service.history(first('identity_ref'),int(first('limit','30')))
    raise KeyError('ANALYSIS_OPERATION')


def post_api(owner,operation,body):
    if type(body) is not dict:raise ValueError('ANALYSIS_REQUEST_OBJECT')
    if operation=='analysis/intent':
        if set(body)-{'goal','requested','goal_input'}:raise ValueError('ANALYSIS_INTENT_FIELDS')
        from .problem_delivery import resolve_mode
        from .problem_kernel import operator_goal
        if 'goal_input' in body and body['goal_input'] is None:raise ValueError('PROBLEM_GOAL_INPUT_MISMATCH')
        return resolve_mode(body.get('requested','AUTO'),operator_goal(body.get('goal'),body.get('goal_input')))
    if operation=='analysis/capture':
        if set(body)-{'ref','context','origin','analysis','expected_selection_digest'}:raise ValueError('ANALYSIS_CAPTURE_FIELDS')
        from .problem_selection import resolve
        subject=resolve(owner,{k:body[k] for k in ('ref','context','origin') if k in body})['selection']
        if body.get('expected_selection_digest')!=subject['selection_digest']:raise ConflictError('ANALYSIS_SELECTION_CHANGED')
        return ArtifactAnalysis(owner).capture(subject,specification(body.get('analysis')))
    raise KeyError('ANALYSIS_OPERATION')
