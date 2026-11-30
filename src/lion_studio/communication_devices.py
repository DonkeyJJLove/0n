"""Versioned communication devices owned by 0!n, composed with the R10 transport.

Configuration, frozen operating spaces, sessions and typed results are distinct.
The service exposes local HTTP operations; it does not own a mission scheduler.
"""
from __future__ import annotations
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
import hashlib
import json
import re
import sqlite3
import threading
from .holomosaic import canonical, sha, now, identifier, PROJECT
from .communication_contracts import schema_check, validate, pointer, mapping, render, parse_output
from .hmk_process_semantics import ProcessSemanticsSpec
from .store import ConflictError, IntegrityError

KINDS=('DEVICE','CONTRACT','BINDING','FUNCTION','VARIABLE')
BRIDGES=('PLAN_PAUSE','CORE_PERIPH','SILENCE_EXHALE','VILLAGE_CITY','EDGE_PATIENCE','LOCUS_MEDIUM_MANDATE','HUMAN_AI','THRESHOLD_TRANSITION','SEMANTICS_ENERGY')
TEXT_INPUT={'type':'object','properties':{'message':{'type':'string','minLength':1,'maxLength':16000}},'required':['message'],'additionalProperties':False}
ANY_OBJECT={'type':'object','properties':{},'additionalProperties':True}


def uid(prefix): return prefix+'-'+uuid4().hex

def ref(doc): return {'id':doc['id'],'revision':doc['revision'],'digest':doc['digest']}

def bounded(doc,limit=150000):
    if len(canonical(doc).encode('utf8'))>limit: raise ValueError('COMMUNICATION_SIZE_LIMIT: zmniejsz jawnie zakres; dane nie są obcinane')
    return doc


FUNCTIONAL_PROJECTION_POLICY = 'lion.functional-communication-manifest/v1'
COMMUNICATION_FIELDS = frozenset({'ports','parameters','contract','contracts','input_schema','output_schema','bindings'})


def _functional_communication_node(member):
    """Loss-qualified transport lens; immutable source manifest stays canonical."""
    artifact=member['artifact']
    fields=('identity_ref','name','kind','revision','parent_id','description')
    node={key:deepcopy(artifact[key]) for key in fields if key in artifact}
    node.update(id=member['artifact_id'],identity_ref=member['identity_ref'],revision=member['revision'],digest=member['digest'])
    omitted={'artifact_id':member['artifact_id'],'fields':['/'+key for key in sorted(set(artifact)-set(fields)-{'id','digest','sources'}-COMMUNICATION_FIELDS)]}
    if len(node.get('description',''))>1024:
        omitted.update(description_original_characters=len(node['description']),description_preview_characters=1024)
        omitted['fields'].append('/description[1024:]')
        node['description']=node['description'][:1024]
    source_fields={'path','sha256','ref','status','kind','media_type','repository','commit','blob','source_root','namespace'}
    node['sources']=[{key:deepcopy(value) for key,value in source.items() if key in source_fields} for source in member.get('sources',[]) if isinstance(source,dict)]
    if any(set(source)-source_fields for source in member.get('sources',[]) if isinstance(source,dict)):
        omitted['fields'].append('/sources/*/non_pin_fields')
    contract={key:deepcopy(artifact[key]) for key in COMMUNICATION_FIELDS if key in artifact}
    payload=artifact.get('payload')
    if isinstance(payload,dict):
        direct={key:deepcopy(payload[key]) for key in COMMUNICATION_FIELDS if key in payload}
        if direct:contract['payload']=direct
        studio=payload.get('studio_artifact')
        if isinstance(studio,dict):
            selected={key:deepcopy(studio[key]) for key in COMMUNICATION_FIELDS|{'tiles'} if key in studio}
            if selected:contract['studio_artifact']=selected
        if artifact.get('kind')=='communication_variable' and isinstance(payload.get('data'),dict):
            contract['variable']={key:deepcopy(payload['data'][key]) for key in ('value_schema','value','provenance') if key in payload['data']}
        definition=payload.get('definition')
        if isinstance(definition,dict):
            selected={key:deepcopy(definition[key]) for key in COMMUNICATION_FIELDS if key in definition}
            if selected:contract['definition']=selected
    if contract:
        node['communication_contract_data']=contract
        if '/payload' in omitted['fields'] and any(key in contract for key in ('payload','definition','studio_artifact','variable')):
            omitted['fields'].remove('/payload');omitted['fields'].append('/payload/non_contract_fields')
    node['metadata']={'functional_snapshot_member':{key:deepcopy(member[key]) for key in ('identity_ref','revision','digest','role','reasons','source') if key in member}}
    omitted['fields']=sorted(set(omitted['fields']))
    return node,omitted


def _functional_communication_edge(edge):
    fields={'id','revision','digest','kind','source','target','reason','external_reference_only'}
    result={key:deepcopy(value) for key,value in edge.items() if key in fields}
    omitted={'relation_id':edge.get('id'),'fields':['/'+key for key in sorted(set(edge)-fields)]}
    return result,omitted


class CommunicationDevices:
    def __init__(self,workspace,broker,store,catalogs,registry,invoke,publish_registry=None,functional_spaces=None):
        self.folder=Path(workspace)/'communication';self.folder.mkdir(exist_ok=True)
        self.path=self.folder/'devices.sqlite3';self.broker=broker;self.store=store
        self.catalogs=catalogs;self.registry=registry;self.publish_registry=publish_registry or registry;self.invoke=invoke;self.lock=threading.RLock();self._transactions=threading.local()
        self.functional_spaces=functional_spaces
        self.protocol_path=Path(__file__).with_name('data')/'hmk9d_protocol.yaml'
        with self.db() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS objects(kind TEXT,id TEXT,revision INTEGER,body TEXT,PRIMARY KEY(kind,id,revision));
            CREATE TABLE IF NOT EXISTS heads(kind TEXT,id TEXT,revision INTEGER,PRIMARY KEY(kind,id));
            CREATE TABLE IF NOT EXISTS spaces(id TEXT PRIMARY KEY,body TEXT);
            CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY,body TEXT);
            CREATE TABLE IF NOT EXISTS invocations(id TEXT PRIMARY KEY,session_id TEXT,body TEXT);
            CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY,subject TEXT,body TEXT);
            CREATE TABLE IF NOT EXISTS mirror(id TEXT PRIMARY KEY,body TEXT,done INTEGER DEFAULT 0,error TEXT);''')
        self._seed()

    @contextmanager
    def db(self):
        with self.lock:
            active=getattr(self._transactions,'db',None)
            if active is not None:
                yield active
                return
            db=sqlite3.connect(self.path,timeout=15);db.row_factory=sqlite3.Row
            db.execute('PRAGMA journal_mode=WAL');db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
            self._transactions.db=db
            try: yield db;db.commit()
            except BaseException:db.rollback();raise
            finally:self._transactions.db=None;db.close()

    def _record(self,db,kind,key,revision=None):
        identifier(key)
        row=db.execute('SELECT o.body FROM objects o JOIN heads h ON o.kind=h.kind AND o.id=h.id AND o.revision=h.revision WHERE o.kind=? AND o.id=?',(kind,key)).fetchone() if revision is None else db.execute('SELECT body FROM objects WHERE kind=? AND id=? AND revision=?',(kind,key,revision)).fetchone()
        if row is None:raise KeyError('COMMUNICATION_RECORD_MISSING: '+key)
        doc=json.loads(row[0])
        if doc['digest']!=sha(canonical({k:v for k,v in doc.items() if k!='digest'})):raise ValueError('COMMUNICATION_RECORD_DIGEST_MISMATCH: '+key)
        return doc

    def get(self,kind,key,revision=None):
        with self.db() as db:return self._record(db,kind,key,revision)

    def _resolve(self,db,kind,reference,active=True):
        if type(reference) is not dict or set(reference)!={'id','revision','digest'} or type(reference['revision']) is not int:raise ValueError('EXACT_REFERENCE_REQUIRED')
        doc=self._record(db,kind,reference['id'],reference['revision'])
        if doc['digest']!=reference['digest']:raise ValueError('REFERENCE_DIGEST_MISMATCH')
        if active and self._record(db,kind,reference['id'])['status']!='ACTIVE':raise ValueError('REFERENCE_ARCHIVED: '+reference['id'])
        return doc

    def _event(self,db,subject,operation,data):
        db.execute('INSERT INTO events(subject,body) VALUES(?,?)',(subject,canonical({'at':now(),'operation':operation,'data':data,'authority_effect':'NONE'})))

    def _mirror(self,db,key,name,kind,payload,parent=None,relations=()):
        doc={'id':key,'identity_ref':key,'name':name,'kind':kind,'scope':'AS_IS','modality':'OBSERVED','stability':'STABLE','payload':payload,'parent_id':parent,'metadata':{'owner':'0n.communication','runtime_authority':'NONE','projection_only':True}}
        db.execute('INSERT INTO mirror(id,body,done) VALUES(?,?,0) ON CONFLICT(id) DO UPDATE SET body=excluded.body,done=0,error=NULL',(key,canonical({'artifact':doc,'relations':list(relations)})))

    def sync_registry(self):
        # Outbox makes publication retryable; its failure cannot repeat a send.
        with self.db() as db:rows=[(r[0],json.loads(r[1])) for r in db.execute('SELECT id,body FROM mirror WHERE done=0 ORDER BY rowid LIMIT 100')]
        if not rows:return {'pending':0,'synced':0,'errors':[]}
        try:registry=self.publish_registry()
        except Exception as error:return {'pending':len(rows),'synced':0,'errors':[{'error':str(error)[:200]}]}
        synced=0;errors=[]
        for key,payload in rows:
            try:
                try:old=registry.get(key)['artifact']
                except KeyError:old=None
                # A manual editor may have changed a projection. Preserve it.
                if old and old.get('metadata',{}).get('owner')!='0n.communication':raise ValueError('REGISTRY_PROJECTION_OWNER_CHANGED')
                registry.put(payload['artifact'],old['revision'] if old else 0)
                for relation in payload['relations']:
                    rid='comm-rel:'+sha(canonical(relation))[:32]
                    try:rev=registry.get_relation(rid)['relation']['revision']
                    except KeyError:rev=0
                    registry.link({'id':rid,**relation,'scope':'AS_IS','modality':'OBSERVED'},rev)
                with self.db() as db:db.execute('UPDATE mirror SET done=1,error=NULL WHERE id=? AND body=?',(key,canonical(payload)))
                synced+=1
            except Exception as error:
                errors.append({'id':key,'error':str(error)[:200]})
                with self.db() as db:db.execute('UPDATE mirror SET error=? WHERE id=?',(str(error)[:200],key))
        with self.db() as db:pending=db.execute('SELECT COUNT(*) FROM mirror WHERE done=0').fetchone()[0]
        return {'synced':synced,'pending':pending,'errors':errors}

    def _validate(self,db,kind,data):
        d=deepcopy(data)
        if type(d) is not dict:raise ValueError('RECORD_DATA_OBJECT')
        allowed={
          'DEVICE':{'driver','worker_ref','capability','description'},
          'CONTRACT':{'input_schema','output_schema','description'},
          'VARIABLE':{'value_schema','value','description','provenance'},
          'BINDING':{'device','contract','scope','prompt_template','rag','variables','participants','transform','bridges','description'},
          'FUNCTION':{'binding','defaults','deck','description'},
        }[kind]
        if set(d)-allowed:raise ValueError('RECORD_UNKNOWN_FIELD: '+','.join(sorted(set(d)-allowed)))
        if kind=='DEVICE':
            if d.get('driver') not in ('SAAS','LOCAL','WORKER','JSON_MAP'):raise ValueError('DEVICE_DRIVER_UNSUPPORTED')
            if d['driver']=='WORKER':identifier(d.get('worker_ref'));identifier(d.get('capability'))
        if kind=='CONTRACT':schema_check(d.get('input_schema'));schema_check(d.get('output_schema'))
        if kind=='VARIABLE':schema_check(d.get('value_schema'));validate(d.get('value'),d['value_schema'],'variable');bounded(d,64000)
        if kind=='FUNCTION':
            b=self._resolve(db,'BINDING',d.get('binding'));c=self._resolve(db,'CONTRACT',b['data']['contract'])
            if type(d.get('defaults',{})) is not dict or type(d.get('deck',True)) is not bool:raise ValueError('FUNCTION_DEFAULTS')
            # Required fields can be supplied at invocation; provided defaults must type-check.
            s=deepcopy(c['data']['input_schema']);s['required']=[]
            validate(d.get('defaults',{}),s)
        if kind=='BINDING':
            device=self._resolve(db,'DEVICE',d.get('device'));contract=self._resolve(db,'CONTRACT',d.get('contract'))
            if contract['data']['input_schema']['type']!='object':raise ValueError('BINDING_INPUT_OBJECT_REQUIRED')
            scope=d.setdefault('scope',{'kind':'PROJECT','source':'NONE'})
            if type(scope) is not dict or set(scope)-{'kind','source','id','revision','root_id','mission_id','digest','snapshot_id','expected_digest','projection'} or scope.get('kind') not in ('PROJECT','MISSION') or scope.get('source') not in ('NONE','STUDIO','CATALOG','REGISTRY','FUNCTIONAL_SNAPSHOT'):raise ValueError('SCOPE_CONTRACT')
            if 'projection' in scope and (scope['source']!='CATALOG' or scope['projection']!='BRANCH_OVERVIEW_V1'):raise ValueError('SCOPE_PROJECTION_UNSUPPORTED')
            if scope['kind']=='MISSION':identifier(scope.get('mission_id'))
            else:scope.pop('mission_id',None)
            if scope['source']=='FUNCTIONAL_SNAPSHOT':
                if set(scope)-{'kind','source','mission_id','snapshot_id','expected_digest'}:raise ValueError('FUNCTIONAL_SCOPE_FIELDS')
                frozen=self.scope_preview(scope)
                scope['expected_digest']=frozen['source_digest']
            elif scope['source']!='NONE' and (not scope.get('id') or type(scope.get('revision')) is not int or scope['revision']<1):raise ValueError('SCOPE_SOURCE_REVISION_REQUIRED')
            if scope['source']=='REGISTRY':scope['digest']=self.scope_preview(scope)['source_digest']
            if scope.get('projection')=='BRANCH_OVERVIEW_V1':scope['expected_digest']=self.scope_preview(scope)['full_scope_ref']['subtree_digest']
            if not isinstance(d.setdefault('prompt_template','{{input.message}}'),str) or len(d['prompt_template'])>12000:raise ValueError('PROMPT_LIMIT')
            if type(d.setdefault('rag',[])) is not list or len(d['rag'])>8:raise ValueError('RAG_LIMIT')
            for item in d['rag']:
                if type(item) is not dict or set(item)!={'name','content'} or not isinstance(item['name'],str) or len(item['name'])>180 or not isinstance(item['content'],str) or len(item['content'].encode())>32000:raise ValueError('RAG_TEXT_REQUIRED')
            if type(d.setdefault('variables',{})) is not dict or len(d['variables'])>32:raise ValueError('VARIABLE_MAPPING_LIMIT')
            for name,reference in d['variables'].items():
                if not isinstance(name,str) or not re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,63}',name):raise ValueError('VARIABLE_NAME')
                self._resolve(db,'VARIABLE',reference)
            if type(d.setdefault('participants',[])) is not list or len(d['participants'])>64:raise ValueError('PARTICIPANT_LIMIT')
            ids=set()
            for p in d['participants']:
                if type(p) is not dict or set(p)-{'id','name','role','worker_function'}:raise ValueError('PARTICIPANT_CONTRACT')
                identifier(p.get('id'))
                if not p['id'].startswith('drone:') or p['id'] in ids or not isinstance(p.get('role'),str) or len(p['role'])>1000:raise ValueError('LOGICAL_DRONE_IDENTITY_REQUIRED')
                if 'name' in p and (not isinstance(p['name'],str) or len(p['name'])>180):raise ValueError('PARTICIPANT_NAME')
                ids.add(p['id'])
                if p.get('worker_function'):
                    f=self._resolve(db,'FUNCTION',p['worker_function']);wb=self._resolve(db,'BINDING',f['data']['binding']);wd=self._resolve(db,'DEVICE',wb['data']['device'])
                    if wd['data']['driver']!='WORKER':raise ValueError('DRONE_WORKER_LINK_REQUIRES_WORKER')
            bridges=d.setdefault('bridges',['PLAN_PAUSE','CORE_PERIPH','HUMAN_AI','THRESHOLD_TRANSITION','SEMANTICS_ENERGY'])
            if type(bridges) is not list or not bridges or len(bridges)>32 or any(x not in BRIDGES for x in bridges):raise ValueError('HMK_BRIDGE_UNKNOWN')
            if device['data']['driver']=='JSON_MAP':
                if type(d.get('transform')) is not dict or not d['transform'] or len(d['transform'])>64:raise ValueError('JSON_MAP_REQUIRED')
                for key,path in d['transform'].items():
                    if not isinstance(key,str) or not isinstance(path,str) or not any(path==root or path.startswith(root+'/') for root in ('/input','/variables')) or re.search(r'~(?![01])',path):raise ValueError('JSON_MAP_POINTER_REQUIRED')
        return bounded(d)

    def save(self,kind,key,name,data,expected_revision=0,status='ACTIVE'):
        if kind not in KINDS or type(expected_revision) is not int or expected_revision<0 or status not in ('ACTIVE','ARCHIVED'):raise ValueError('RECORD_CONTRACT')
        identifier(key)
        if not isinstance(name,str) or not name.strip() or len(name)>180:raise ValueError('RECORD_NAME')
        with self.db() as db:
            row=db.execute('SELECT revision FROM heads WHERE kind=? AND id=?',(kind,key)).fetchone();revision=row[0] if row else 0
            if revision!=expected_revision:raise ConflictError('COMMUNICATION_STALE_REVISION: '+key)
            d=self._validate(db,kind,data)
            old=self._record(db,kind,key) if revision else None
            if old and old['data']==d and old['name']==name and old['status']==status:return old
            doc={'schema':'0n.communication.record/v1','kind':kind,'id':key,'name':name,'revision':revision+1,'status':status,'data':d,'previous_digest':old['digest'] if old else None,'at':now(),'authority_effect':'NONE'}
            doc['digest']=sha(canonical(doc));db.execute('INSERT INTO objects VALUES(?,?,?,?)',(kind,key,revision+1,canonical(doc)));db.execute('INSERT OR REPLACE INTO heads VALUES(?,?,?)',(kind,key,revision+1))
            self._event(db,key,'REVISION',ref(doc))
            self._mirror(db,self.artifact_ref(doc),name+' · r'+str(doc['revision']),'communication_'+kind.lower(),doc)
            if kind in ('BINDING','FUNCTION'):
                rels=[]
                for field in ('device','contract','binding'):
                    if field in d:
                        target=self._resolve(db,field.upper(),d[field],active=False);rels.append({'source':self.artifact_ref(doc),'target':self.artifact_ref(target),'kind':'uses_'+field})
                self._mirror(db,self.artifact_ref(doc),name+' · r'+str(doc['revision']),'communication_'+kind.lower(),doc,relations=rels)
        return doc

    @staticmethod
    def artifact_ref(doc):return 'comm:'+doc['kind'].lower()+':'+doc['id']+':r'+str(doc['revision'])

    def _seed(self):
        def seed(kind,key,name,data):
            try:return self.get(kind,key)
            except KeyError:return self.save(kind,key,name,data)
        saas=seed('DEVICE','device-saas','ChatGPT SaaS',{'driver':'SAAS','description':'Natywny wątek projektu LION; odczyt po ponownym otwarciu.'})
        local=seed('DEVICE','device-local','Model LOCAL',{'driver':'LOCAL'})
        seed('DEVICE','device-json-map','Mapper JSON',{'driver':'JSON_MAP'})
        contract=seed('CONTRACT','contract-chat','Pytanie → odpowiedź',{'input_schema':TEXT_INPUT,'output_schema':{'type':'string','minLength':1}})
        seed('CONTRACT','contract-json','Obiekt → obiekt JSON',{'input_schema':ANY_OBJECT,'output_schema':ANY_OBJECT})
        binding=seed('BINDING','bind-project-saas','Projekt LION · SaaS',{'device':ref(saas),'contract':ref(contract),'scope':{'kind':'PROJECT','source':'NONE'},'prompt_template':'{{input.message}}','description':'Rozmowa ogólna z projektem LION, bez powiązania z misją.'})
        seed('FUNCTION','function-project-chat','Rozmowa z projektem LION',{'binding':ref(binding),'defaults':{},'deck':True})
        local_binding=seed('BINDING','bind-project-local','Projekt LION · LOCAL',{'device':ref(local),'contract':ref(contract),'scope':{'kind':'PROJECT','source':'NONE'},'prompt_template':'{{input.message}}','description':'Jawna rozmowa LOCAL; istniejące sesje SaaS zachowują przypięty transport.'})
        seed('FUNCTION','function-project-local-chat','Rozmowa LOCAL',{'binding':ref(local_binding),'defaults':{},'deck':True})

    def catalog(self):
        with self.db() as db:
            objects=[json.loads(r[0]) for r in db.execute('SELECT o.body FROM objects o JOIN heads h ON o.kind=h.kind AND o.id=h.id AND o.revision=h.revision ORDER BY o.kind,o.id')]
            sessions=[json.loads(r[0]) for r in db.execute('SELECT body FROM sessions ORDER BY rowid DESC LIMIT 200')]
            pending=db.execute('SELECT COUNT(*) FROM mirror WHERE done=0').fetchone()[0]
        return {'schema':'0n.communication.catalog/v1','records':objects,'sessions':sessions,'bridges':BRIDGES,'runtime':self.broker.snapshot()['runtime'],'registry_pending':pending,'project_url':PROJECT}

    def history(self,kind,key):
        with self.db() as db:return {'versions':[json.loads(r[0]) for r in db.execute('SELECT body FROM objects WHERE kind=? AND id=? ORDER BY revision DESC',(kind,key))]}

    def scope_preview(self,scope):
        if type(scope) is not dict:raise ValueError('SCOPE_CONTRACT')
        if 'projection' in scope and (scope.get('source')!='CATALOG' or scope['projection']!='BRANCH_OVERVIEW_V1'):raise ValueError('SCOPE_PROJECTION_UNSUPPORTED')
        if scope.get('source','NONE')=='NONE':return {'schema':'0n.operating-space/v1','source':scope,'nodes':[],'relations':[],'boundary_relations':[],'complete_subtree':True,'source_digest':None}
        source=scope['source']
        if source=='FUNCTIONAL_SNAPSHOT':
            if set(scope)-{'kind','source','snapshot_id','expected_digest','mission_id'}:raise ValueError('FUNCTIONAL_SCOPE_FIELDS')
            if self.functional_spaces is None:raise ValueError('FUNCTIONAL_SPACES_UNAVAILABLE')
            if not isinstance(scope.get('snapshot_id'),str) or not scope['snapshot_id']:raise ValueError('FUNCTIONAL_SNAPSHOT_ID_REQUIRED')
            expected=scope.get('expected_digest')
            if expected is not None and (not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{64}',expected)):raise ValueError('FUNCTIONAL_SNAPSHOT_DIGEST_REQUIRED')
            try:snapshot=self.functional_spaces().snapshot(scope['snapshot_id'])['snapshot']
            except IntegrityError as exc:raise ValueError('FUNCTIONAL_SNAPSHOT_INTEGRITY_INVALID') from exc
            if expected is not None and expected!=snapshot['digest']:raise ConflictError('FUNCTIONAL_SNAPSHOT_DIGEST_CHANGED')
            nodes=[];omitted=[]
            for member in snapshot['members']:
                node,qualifier=_functional_communication_node(member)
                nodes.append(node);omitted.append(qualifier)
            internal=[];boundary=[]
            for edge in snapshot['relations']:
                projected,qualifier=_functional_communication_edge(edge);internal.append(projected);omitted.append(qualifier)
            for edge in snapshot.get('boundary_edges',[]):
                projected,qualifier=_functional_communication_edge(edge);boundary.append(projected);omitted.append(qualifier)
            selected={node['id'] for node in nodes}
            for node in nodes:
                if node.get('parent_id') not in selected:node['parent_id']=None
            for edge in internal:
                if edge.get('source',edge.get('source_id')) not in selected or edge.get('target',edge.get('target_id')) not in selected:raise ValueError('FUNCTIONAL_SNAPSHOT_RELATION_OUTSIDE_MEMBERS')
            result={'schema':'0n.operating-space/v1','source':{**deepcopy(scope),'expected_digest':snapshot['digest']},
                    'source_digest':snapshot['digest'],'nodes':nodes,'relations':internal,
                    'boundary_relations':boundary,
                    'complete_subtree':False,'coverage':deepcopy(snapshot['coverage']),
                    'functional_snapshot':{key:deepcopy(snapshot[key]) for key in ('id','digest','scope_id','scope_revision','functionality_id','source_version_vector','intent','lifecycle','snapshot_role') if key in snapshot},'selection_basis':'TYPED_RELATION_SCOPE_NOT_SUBTREE'}
            grouped={}
            for qualifier in omitted:
                subject='artifact_id' if 'artifact_id' in qualifier else 'relation_id'
                key=(subject,tuple(qualifier['fields']),qualifier.get('description_original_characters'),qualifier.get('description_preview_characters'))
                if key not in grouped:
                    grouped[key]={name:deepcopy(value) for name,value in qualifier.items() if name!=subject}
                    grouped[key]['artifact_ids' if subject=='artifact_id' else 'relation_ids']=[]
                grouped[key]['artifact_ids' if subject=='artifact_id' else 'relation_ids'].append(qualifier[subject])
            projection={'policy':FUNCTIONAL_PROJECTION_POLICY,'snapshot_id':snapshot['id'],'source_digest':snapshot['digest'],
                        'member_ids':[node['id'] for node in nodes],'node_count':len(nodes),'relation_count':len(internal),
                        'complete_membership':True,'full_artifact_payloads':False,'description_preview_limit':1024,
                        'retained_contract_fields':sorted(COMMUNICATION_FIELDS),'relation_projection':'EXACT_IDENTITY_VERSION_DIGEST_ENDPOINTS_KIND_AND_BOUNDARY_REASON','omitted_fields':list(grouped.values()),
                        'retained_nested_data':{'studio_artifact':sorted(COMMUNICATION_FIELDS|{'tiles'}),'typed_variable':['value_schema','value','provenance']},
                        'full_manifest_endpoint':'/api/functional-spaces/snapshot?snapshot_id='+snapshot['id'],
                        'source_contents':'EXPLICIT_RAG_OR_SNAPSHOT_SOURCE_ENDPOINT'}
            result['communication_projection']={**projection,'digest':sha(canonical({'policy':projection,'nodes':nodes,'relations':internal,'boundary_relations':result['boundary_relations']}))}
            return bounded(result,95000)
        revision=scope['revision']
        if source not in ('STUDIO','CATALOG','REGISTRY'):raise ValueError('SCOPE_SOURCE_UNKNOWN')
        doc=self.store.get(scope['id']) if source=='STUDIO' else self.registry().snapshot_subtree(scope.get('root_id') or scope['id'],revision) if source=='REGISTRY' else self.catalogs().get(scope['id'])
        if doc['revision']!=revision:raise ConflictError('SCOPE_REVISION_CHANGED: zapisz nową rewizję bindu')
        if source=='REGISTRY' and scope.get('digest') and scope['digest']!=sha(canonical(doc)):raise ConflictError('SCOPE_SUBTREE_CHANGED: zmienił się element lub relacja poddrzewa; wybierz kontekst ponownie')
        if source=='STUDIO' and any(doc.get('metadata',{}).get(k) for k in ('catalog_view','artifact_registry')):raise ValueError('SCOPE_PAGED_VIEW: wybierz pełne źródło, nie ograniczony widok sceny 3D')
        nodes=doc.get('artifacts',[]) if source=='STUDIO' else doc.get('nodes',[])
        relations=doc.get('relations',[]);index={n['id']:n for n in nodes}
        root=scope.get('root_id') or None
        if root and root not in index:raise ValueError('SCOPE_ROOT_MISSING')
        children={}
        for n in nodes:children.setdefault(n.get('parent_id'),[]).append(n['id'])
        selected=set();todo=[root] if root else list(index)
        while todo:
            key=todo.pop()
            if key in selected:continue
            selected.add(key);todo.extend(children.get(key,[]))
            # Only the explicitly bounded catalog overview binds large
            # membership; its transport projection contains at most four nodes.
            if len(selected)>2000 and scope.get('projection')!='BRANCH_OVERVIEW_V1':
                raise ValueError('SCOPE_TOO_LARGE: wybierz mniejsze kompletne poddrzewo (max 2000)')
        internal=[];boundary=[]
        for r in relations:
            a=r.get('source',r.get('source_id'));b=r.get('target',r.get('target_id'))
            if isinstance(a,dict):a=a.get('artifact_id') or a.get('node_id')
            if isinstance(b,dict):b=b.get('artifact_id') or b.get('node_id')
            if a in selected and b in selected:internal.append(r)
            elif a in selected or b in selected:boundary.append({'id':r.get('id'),'source':a,'target':b,'kind':r.get('kind',r.get('type')),'boundary':'EXTERNAL_REFERENCE_ONLY'})
        result={'schema':'0n.operating-space/v1','source':deepcopy(scope),'source_digest':sha(canonical(doc)),'nodes':[index[k] for k in sorted(selected)],'relations':internal,'boundary_relations':boundary,'complete_subtree':True}
        if scope.get('projection')=='BRANCH_OVERVIEW_V1':
            from .catalog_scope_projection import project_catalog_scope
            return project_catalog_scope(result, doc.get('coverage'))
        return bounded(result,95000)

    def create_session(self,body):
        key=identifier(body.get('session_id'));reference=body.get('function');predecessor=body.get('predecessor')
        with self.db() as db:
            old=db.execute('SELECT body FROM sessions WHERE id=?',(key,)).fetchone()
            if old:
                doc=json.loads(old[0])
                if doc['function']!=reference or doc.get('predecessor')!=predecessor:raise ValueError('SESSION_ID_CONFLICT')
                return doc
            f=self._resolve(db,'FUNCTION',reference);b=self._resolve(db,'BINDING',f['data']['binding']);d=b['data']
            self._resolve(db,'DEVICE',d['device']);self._resolve(db,'CONTRACT',d['contract'])
            previous=None
            if predecessor:
                row=db.execute('SELECT body FROM sessions WHERE id=?',(predecessor,)).fetchone()
                if not row:raise KeyError('PREDECESSOR_MISSING')
                previous=json.loads(row[0])
                if previous['status']!='ACTIVE':raise ValueError('PREDECESSOR_ALREADY_FROZEN')
                previous.update(status='FROZEN',successor=key);db.execute('UPDATE sessions SET body=? WHERE id=?',(canonical(previous),predecessor))
            scope=self.scope_preview(d['scope']);scope['participants']=d['participants']
            space_digest=sha(canonical(scope));space_id='space-'+space_digest
            db.execute('INSERT OR IGNORE INTO spaces VALUES(?,?)',(space_id,canonical(scope)))
            epoch=previous['binding_epoch']+1 if previous else 1
            cv=self.broker.conversation(body.get('name') or f['name'],binding={'mission_id':d['scope'].get('mission_id'),'binding_id':b['id'],'binding_revision':b['revision'],'binding_epoch':epoch,'space_id':space_id,'context_digest':space_digest})
            doc={'id':key,'name':str(body.get('name') or f['name'])[:180],'function':ref(f),'binding':ref(b),'binding_epoch':epoch,'space_id':space_id,'context_digest':space_digest,'conversation_id':cv['id'],'mission_id':d['scope'].get('mission_id'),'participants':d['participants'],'predecessor':predecessor,'status':'ACTIVE','created_at':now()}
            db.execute('INSERT INTO sessions VALUES(?,?)',(key,canonical(doc)));self._event(db,key,'SESSION_CREATED',{'binding':ref(b),'space_id':space_id,'predecessor':predecessor})
            sid='comm:space:'+space_id;session_key='comm:session:'+key
            self._mirror(db,sid,'Przestrzeń operacyjna · '+doc['name'],'operating_space',scope)
            # Materialize the frozen internal tree, not only its JSON payload.
            # Queue parents before children; source IDs stay explicit in payload.
            nodes={n['id']:n for n in scope['nodes']}
            ids={k:sid+':node:'+sha(k)[:24] for k in nodes}
            remaining=dict(nodes);written=set()
            while remaining:
                ready=[k for k,n in remaining.items() if n.get('parent_id') not in remaining]
                if not ready:raise ValueError('SCOPE_PARENT_CYCLE')
                for k in sorted(ready):
                    node=remaining.pop(k);written.add(k)
                    self._mirror(db,ids[k],node.get('name') or k,'operating_space_node',{'source_node_id':k,'snapshot':node,'space_id':space_id},parent=ids.get(node.get('parent_id'),sid))
            edges=[]
            for edge in scope['relations']:
                a=edge.get('source',edge.get('source_id'));z=edge.get('target',edge.get('target_id'))
                if isinstance(a,dict):a=a.get('artifact_id') or a.get('node_id')
                if isinstance(z,dict):z=z.get('artifact_id') or z.get('node_id')
                edges.append({'source':ids[a],'target':ids[z],'kind':'snapshot_relation','name':str(edge.get('kind',edge.get('type','relation'))),'metadata':{'source_relation':edge}})
            if edges:self._mirror(db,sid+':edges','Relacje wewnętrzne','operating_space_relations',scope['relations'],parent=sid,relations=edges)
            for p in d['participants']:self._mirror(db,sid+':'+p['id'],p.get('name') or p['id'],'logical_drone',p,parent=sid)
            self._mirror(db,session_key,doc['name'],'communication_session',doc,relations=[{'source':session_key,'target':self.artifact_ref(b),'kind':'bound_by'},{'source':session_key,'target':sid,'kind':'operates_on'}])
            if previous:self._mirror(db,'comm:session:'+predecessor,previous['name'],'communication_session',previous,relations=[{'source':session_key,'target':'comm:session:'+predecessor,'kind':'succeeds'}])
            return doc

    def session(self,key):
        with self.db() as db:
            r=db.execute('SELECT body FROM sessions WHERE id=?',(identifier(key),)).fetchone()
            if r is None:raise KeyError('SESSION_MISSING')
            return json.loads(r[0])

    def space(self,key):
        with self.db() as db:
            r=db.execute('SELECT body FROM spaces WHERE id=?',(identifier(key),)).fetchone()
            if r is None:raise KeyError('SPACE_MISSING')
            snapshot=json.loads(r[0]);digest=sha(canonical(snapshot))
            if key!='space-'+digest:raise ValueError('OPERATING_SPACE_DIGEST_MISMATCH')
            return {'id':key,'digest':digest,'snapshot':snapshot}

    def _session_dependencies(self,db,session):
        if session['status']!='ACTIVE':raise ValueError('SESSION_FROZEN')
        b=self._resolve(db,'BINDING',session['binding']);f=self._resolve(db,'FUNCTION',session['function']);device=self._resolve(db,'DEVICE',b['data']['device']);c=self._resolve(db,'CONTRACT',b['data']['contract'])
        return b,f,device,c

    def plan(self,body):
        key=identifier(body.get('request_id'));session_id=identifier(body.get('session_id'))
        request={k:body.get(k) for k in ('session_id','input','participant_id','from_invocation','input_mapping')};identity=sha(canonical(request))
        with self.db() as db:
            old=db.execute('SELECT body FROM invocations WHERE id=?',(key,)).fetchone()
            if old:
                old=json.loads(old[0])
                if old['request_digest']!=identity:raise ValueError('INVOCATION_ID_CONFLICT')
                return self._view_invocation(old)
            session=self.session(session_id)
            binding,function,device,contract=self._session_dependencies(db,session);b=binding['data'];driver=device['data']['driver'];target={'id':'project','role':'Rozmowa ogólna'}
            if session['mission_id']:target={'id':'mission:'+session['mission_id'],'role':'Koordynator misji'}
            if body.get('participant_id'):
                candidates=[p for p in b['participants'] if p['id']==body['participant_id']]
                if not candidates:raise ValueError('PARTICIPANT_OUTSIDE_BINDING')
                target=candidates[0]
            value=deepcopy(function['data'].get('defaults',{}))
            if body.get('from_invocation'):
                row=db.execute('SELECT body FROM invocations WHERE id=?',(body['from_invocation'],)).fetchone()
                if not row:raise ValueError('UPSTREAM_MISSING')
                previous=self._view_invocation(json.loads(row[0]))
                if previous['state']!='COMPLETED':raise ValueError('UPSTREAM_NOT_VALIDATED')
                value.update(mapping(body.get('input_mapping',{}),{'output':previous['output']}))
            if type(body.get('input',{})) is not dict:raise ValueError('INPUT_OBJECT_REQUIRED')
            value.update(body.get('input',{}));validate(value,contract['data']['input_schema'])
            variables={name:self._resolve(db,'VARIABLE',reference)['data']['value'] for name,reference in b['variables'].items()}
            context={'input':value,'variables':variables,'target':target};space=self.space(session['space_id'])
            if space['digest']!=session['context_digest']:raise ValueError('SESSION_CONTEXT_DIGEST_MISMATCH')
            semantics=ProcessSemanticsSpec.build(spec_id='process:'+key,source_ref='DonkeyJJLove/chunk-chunk:hmk9d_protocol.yaml',source_digest=sha(self.protocol_path.read_bytes()),protocol_version='0.1.0',bridge_ids=sorted(set(b['bridges'])),consumer_refs=['0n:communication-devices']).to_dict()
            prompt=render(b['prompt_template'],context)
            if len(prompt)>16000:raise ValueError('RENDERED_PROMPT_LIMIT')
            source={'communication':{'session_id':session['id'],'binding':session['binding'],'function':session['function'],'binding_epoch':session['binding_epoch'],'mission_id':session['mission_id'],'participant_id':target['id'],'space_id':session['space_id'],'space_digest':session['context_digest'],'variables':b['variables'],'upstream':body.get('from_invocation'),'process_semantics_digest':semantics['spec_digest']}}
            attachments=[{'id':'ports-and-contract','media_type':'application/json','content':canonical({'input':value,'variables':variables,'output_schema':contract['data']['output_schema'],'target':target,'participants':b['participants'],'instruction':'Address the selected participant. Return only a value satisfying output_schema. Logical participants are roles, not material workers.'})}]
            if space['snapshot']['nodes'] or session['mission_id'] or b['participants']:
                raw=canonical(space['snapshot'])
                # Explicit contiguous UTF-8 text parts; no omitted nodes or implicit truncation.
                parts=[];part='';size=0
                for ch in raw:
                    n=len(ch.encode('utf8'))
                    if size+n>60000:parts.append(part);part='';size=0
                    part+=ch;size+=n
                if part:parts.append(part)
                for i,part in enumerate(parts):attachments.append({'id':f'operating-space-part-{i+1}-of-{len(parts)}','media_type':'text/plain','content':part})
            for i,item in enumerate(b['rag']):attachments.append({'id':'rag-'+str(i+1),'media_type':'text/markdown','content':item['name']+'\n'+item['content']})
            hm=None
            if driver!='JSON_MAP':
                hbody={'request_id':key,'conversation_id':session['conversation_id'],'message':prompt,'route':driver,'role':'LOGICAL_DRONE' if target['id'].startswith('drone:') else 'MODEL','source':source,'artifacts':attachments}
                if driver=='WORKER':hbody['worker']={'worker_ref':device['data']['worker_ref'],'capability':device['data']['capability'],'arguments':value}
                hm=self.broker.plan(hbody)
            record={'id':key,'session_id':session['id'],'request_digest':identity,'input':value,'variables':variables,'participant':target,'function':ref(function),'binding':ref(binding),'device':ref(device),'contract':ref(contract),'source':source,'semantics':semantics,'driver':driver,'prompt':prompt,'attachments':attachments,'hm_identity':hm['identity_digest'] if hm else None,'transform':b.get('transform'), 'output_schema':contract['data']['output_schema'],'state':'PLANNED','created_at':now(),'output':None,'from_invocation':body.get('from_invocation')}
            record['plan_digest']=sha(canonical(record));bounded(record,220000)
            db.execute('INSERT INTO invocations VALUES(?,?,?)',(key,session['id'],canonical(record)));self._event(db,key,'PLAN_PREPARED',{'plan_digest':record['plan_digest'],'binding':record['binding']})
            self._mirror(db,'comm:invocation:'+key,'Wywołanie '+key,'communication_invocation',record,parent='comm:session:'+session['id'],relations=[{'source':'comm:invocation:'+key,'target':self.artifact_ref(binding),'kind':'uses_binding'}]+([{'source':'comm:invocation:'+key,'target':'comm:invocation:'+record['from_invocation'],'kind':'consumes_result'}] if record['from_invocation'] else []))
            return self._view_invocation(record)

    def _view_invocation(self,record):
        out=deepcopy(record)
        if out['driver']=='JSON_MAP':return out
        exchange=self.broker.get(out['id']);out['transport_state']=exchange['state'];out['native_url']=exchange.get('native_url');out['raw_response']=exchange.get('response');out['transport_proof']=exchange.get('proof');out['send_count']=exchange.get('send_count',0)
        out.update({key:deepcopy(value) for key,value in exchange.items() if key=='response_transport' or key.startswith('canonical_')})
        if exchange['state']=='DELIVERED':
            try:out['output']=parse_output(exchange['response'],out['output_schema']);out['state']='COMPLETED';out['output_digest']=sha(canonical(out['output']))
            except ValueError as error:out.update(state='OUTPUT_INVALID',validation_error=str(error),output=None)
        elif out['state']!='CANCELLED':out['state']=exchange['state']
        return out

    def invocation(self,key):
        with self.db() as db:
            row=db.execute('SELECT body FROM invocations WHERE id=?',(identifier(key),)).fetchone()
            if row is None:raise KeyError('INVOCATION_MISSING')
            record=json.loads(row[0]);out=self._view_invocation(record)
            if out['state'] in ('COMPLETED','OUTPUT_INVALID') and record.get('result_recorded')!=out.get('state'):
                record['result_recorded']=out['state'];db.execute('UPDATE invocations SET body=? WHERE id=?',(canonical(record),key))
                self._event(db,key,'RESULT_VALIDATED',{'state':out['state'],'output_digest':out.get('output_digest')})
                self._mirror(db,'comm:result:'+key,'Wynik '+key,'communication_result',out,parent='comm:invocation:'+key,relations=[{'source':'comm:result:'+key,'target':'comm:invocation:'+key,'kind':'responds_to'}])
            return out

    def execute(self,key,plan_digest):
        with self.db() as db:
            row=db.execute('SELECT body FROM invocations WHERE id=?',(identifier(key),)).fetchone()
            if row is None:raise KeyError('INVOCATION_MISSING')
            r=json.loads(row[0])
            if r['plan_digest']!=plan_digest:raise ValueError('PLAN_DIGEST_MISMATCH')
            if r['state'] not in ('PLANNED','EXECUTING'):return self._view_invocation(r)
            s=self.session(r['session_id']);self._session_dependencies(db,s)
            if r['driver']=='JSON_MAP':
                output=mapping(r['transform'],{'input':r['input'],'variables':r['variables']});validate(output,r['output_schema'],'output')
                r.update(state='COMPLETED',output=output,output_digest=sha(canonical(output)),completed_at=now())
            else:
                # The existing transport owns its durable, once-only admission.
                self.broker.execute(key,r['hm_identity'],self.invoke);r['state']='EXECUTING'
            db.execute('UPDATE invocations SET body=? WHERE id=?',(canonical(r),key));self._event(db,key,'EXECUTE',{'plan_digest':plan_digest})
        return self.invocation(key)

    def timeline(self,key,offset=0,limit=50):
        if not 0<=offset or not 1<=limit<=100:raise ValueError('TIMELINE_PAGE')
        with self.db() as db:
            total=db.execute('SELECT COUNT(*) FROM invocations WHERE session_id=?',(key,)).fetchone()[0]
            ids=[r[0] for r in db.execute('SELECT id FROM invocations WHERE session_id=? ORDER BY rowid DESC LIMIT ? OFFSET ?',(key,limit,offset))]
        return {'session':self.session(key),'items':[self.invocation(x) for x in ids],'total':total,'offset':offset,'limit':limit}

    def capture_output(self,body):
        run=self.invocation(body['request_id'])
        if run['state']!='COMPLETED':raise ValueError('OUTPUT_NOT_VALIDATED')
        value=pointer(run['output'],body.get('pointer',''))
        return self.save('VARIABLE',body['id'],body['name'],{'value_schema':body['value_schema'],'value':value,'provenance':{'invocation_id':run['id'],'output_digest':run['output_digest'],'pointer':body.get('pointer','')}},body.get('expected_revision',0))

    def get_api(self,operation,query):
        q=lambda name,default='':query.get(name,[default])[0]
        if operation=='catalog':return self.catalog()
        if operation=='record':return self.get(q('kind'),q('id'),int(q('revision')) if q('revision') else None)
        if operation=='history':return self.history(q('kind'),q('id'))
        if operation=='session':return self.session(q('id'))
        if operation=='space':return self.space(q('id'))
        if operation=='timeline':return self.timeline(q('session_id'),int(q('offset','0')),int(q('limit','50')))
        if operation=='invocation':return self.invocation(q('id'))
        if operation=='schema':return {'schema':'0n.communication.api/v1','base':'/api/devices/','get':['catalog','record','history','session','space','timeline','invocation','schema'],'post':['save','scope/preview','session/create','plan','execute','output/capture','registry/sync'],'record_kinds':KINDS,'request_auth':'X-Lion-Token','worker_auth':'separate R10 token','semantics':'Plans are inert; execute uses immutable plan_digest. Repeating a request_id cannot send twice. All configuration references include id/revision/digest.'}
        raise KeyError(operation)

    def post_api(self,operation,body):
        if operation=='save':result=self.save(body['kind'],body['id'],body['name'],body['data'],body.get('expected_revision',0),body.get('status','ACTIVE'))
        elif operation=='scope/preview':return self.scope_preview(body['scope'])
        elif operation=='session/create':result=self.create_session(body)
        elif operation=='plan':result=self.plan(body)
        elif operation=='execute':result=self.execute(body['request_id'],body['plan_digest'])
        elif operation=='output/capture':result=self.capture_output(body)
        elif operation=='registry/sync':return self.sync_registry()
        else:raise KeyError(operation)
        # Immediate read-model publication is best-effort, with a durable outbox.
        self.sync_registry()
        return result
