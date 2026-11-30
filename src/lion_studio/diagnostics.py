"""Bounded local flight recorder. Payloads, headers and exception messages are excluded."""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
import json
import re
import sqlite3
import threading
import time
import traceback
from uuid import uuid4

TRACE = ContextVar('studio_debug_trace', default=None)
_LOCK = threading.RLock()
_OWNERS = {}
ID = re.compile(r'^[A-Za-z0-9_.:-]{1,180}$')
CODE = re.compile(r'^[A-Z][A-Z0-9_]{0,159}$')
FIELDS = {'method','route','provider_route','operation','status','http_status','duration_ms','request_id','mission_id',
          'conversation_id','binding_epoch','run_id','project_id','pid','error_code','error_type',
          'source_sha256','profile_digest','panel_visible','login_window_visible','event_id','count',
          'target','state','reason','stage','component','parent_trace_id','stack','version'}

def error_code(error):
    head = str(error).split(':',1)[0].split(' [run=',1)[0]
    return head if CODE.fullmatch(head) else type(error).__name__.upper()

def safe_fields(fields):
    result = {}
    for key, value in fields.items():
        if key not in FIELDS or value is None: continue
        if key == 'provider_route':
            if value in ('LOCAL', 'SAAS', 'WORKER'):
                result[key] = value
        elif key == 'stack' and isinstance(value, list):
            result[key] = [{k:v for k,v in frame.items() if k in {'file','line','function'}} for frame in value[:12]]
        elif type(value) in (int,float,bool):
            if type(value) is float and not (-1e12 < value < 1e12): continue
            result[key] = value
        elif isinstance(value,str):
            if key in {'reason','error_code'}:
                code=value.split(':',1)[0].split(' ',1)[0]
                result[key]=code if CODE.fullmatch(code) and len(code)>1 else 'UNCLASSIFIED_FAILURE'
            elif key == 'route':
                if re.fullmatch(r'/api/[A-Za-z0-9_./-]{1,140}',value): result[key]=value
            elif ID.fullmatch(value): result[key]=value
    return result

class FlightRecorder:
    def __init__(self, workspace):
        self.path = Path(workspace) / 'diagnostics.sqlite3'
        self.lock = threading.RLock(); self.dropped = 0; self.last_error = None
        self.started_at = time.time()
        self.session_id = uuid4().hex
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, created REAL NOT NULL, trace TEXT NOT NULL, component TEXT NOT NULL, level TEXT NOT NULL, event TEXT NOT NULL, document TEXT NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS debug_trace ON events(trace,seq)')
            db.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY,value TEXT NOT NULL)')
            db.execute("INSERT OR IGNORE INTO settings VALUES ('enabled','true')")
    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=.5)
        try:
            db.execute('PRAGMA busy_timeout=500')
            with db:
                yield db
        finally:
            # sqlite3.Connection.__exit__ commits/rolls back but does not close.
            # Every diagnostics call used to leave a handle until cyclic GC,
            # retaining Windows file locks after the Studio/test owner stopped.
            db.close()
    def enabled(self):
        with self.connect() as db: return db.execute("SELECT value FROM settings WHERE key='enabled'").fetchone()[0]=='true'
    def configure(self, enabled):
        if type(enabled) is not bool: raise ValueError('DEBUG_BOOLEAN_REQUIRED')
        with self.connect() as db: db.execute("UPDATE settings SET value=? WHERE key='enabled'",('true' if enabled else 'false',))
        self.record('debug','CAPTURE_ENABLED' if enabled else 'CAPTURE_PAUSED',force=True)
        return self.status()
    def record(self, component, event, *, level='INFO', trace_id=None, force=False, **fields):
        if not ID.fullmatch(component) or not CODE.fullmatch(event) or level not in {'INFO','WARN','ERROR'}: return
        trace_id=trace_id or TRACE.get() or self.session_id
        if not isinstance(trace_id,str) or not ID.fullmatch(trace_id): trace_id=self.session_id
        try:
            document=safe_fields(fields)
            with self.lock, self.connect() as db:
                if not force and db.execute("SELECT value FROM settings WHERE key='enabled'").fetchone()[0]!='true': return
                db.execute('INSERT INTO events(created,trace,component,level,event,document) VALUES(?,?,?,?,?,?)',
                    (time.time(),trace_id,component,level,event,json.dumps(document,ensure_ascii=False,allow_nan=False)))
                db.execute('DELETE FROM events WHERE seq <= (SELECT COALESCE(MAX(seq),0)-10000 FROM events) OR created < ?', (time.time()-7*86400,))
        except (sqlite3.Error,OSError,ValueError):
            self.dropped+=1; self.last_error='DEBUG_STORAGE_UNAVAILABLE'
    def exception(self, component, error, **fields):
        frames=[{'file':Path(f.filename).name,'line':f.lineno,'function':f.name} for f in traceback.extract_tb(error.__traceback__)[-12:]]
        self.record(component,'EXCEPTION',level='ERROR',error_code=error_code(error),error_type=type(error).__name__,stack=frames,**fields)
    def ingest_browser(self, events):
        if not isinstance(events,list): return
        for item in events[-64:]:
            if not isinstance(item,dict) or not ID.fullmatch(str(item.get('event_id',''))) or not CODE.fullmatch(str(item.get('event',''))): continue
            try:
                with self.lock, self.connect() as db:
                    if db.execute("SELECT value FROM settings WHERE key='enabled'").fetchone()[0]!='true': return
                    db.execute('CREATE TABLE IF NOT EXISTS browser_seen (id TEXT PRIMARY KEY, created REAL NOT NULL)')
                    inserted=db.execute('INSERT OR IGNORE INTO browser_seen VALUES (?,?)',(item['event_id'],time.time())).rowcount
                    db.execute('DELETE FROM browser_seen WHERE created<?',(time.time()-7*86400,))
                if inserted:
                    fields={k:v for k,v in item.items() if k in FIELDS and k!='component'}
                    fields['event_id']=item['event_id']
                    self.record('browser',item['event'],trace_id=item.get('trace_id'),
                        level='ERROR' if item.get('error_code') else 'WARN' if item['event']=='PANEL_SHOW_BLOCKED' else 'INFO',**fields)
            except (sqlite3.Error,OSError):
                self.dropped+=1; self.last_error='DEBUG_STORAGE_UNAVAILABLE'

    def events(self, *, after=0, trace_id=None, component=None, level=None, request_id=None, limit=200):
        if type(after) is not int or after<0 or type(limit) is not int or not 1<=limit<=500: raise ValueError('DEBUG_PAGE_INVALID')
        clauses=['seq>?']; args=[after]
        for column,value in [('trace',trace_id),('component',component),('level',level)]:
            if value:
                if not ID.fullmatch(value): raise ValueError('DEBUG_FILTER_INVALID')
                clauses.append(column+'=?'); args.append(value)
        if request_id:
            if not ID.fullmatch(request_id): raise ValueError('DEBUG_FILTER_INVALID')
            clauses.append("json_extract(document,'$.request_id') IN (?,?)"); args.extend([request_id,'request-'+request_id])
        try:
            with self.connect() as db:
                rows=db.execute('SELECT seq,created,trace,component,level,event,document FROM events WHERE '+' AND '.join(clauses)+' ORDER BY seq DESC LIMIT ?',[*args,limit]).fetchall()
        except (sqlite3.Error,OSError):
            return {'items':[],'cursor':after,'bounded':True,'storage_error':'DEBUG_STORAGE_UNAVAILABLE'}
        return {'items':[{'seq':r[0],'at':datetime.fromtimestamp(r[1],timezone.utc).isoformat(),'trace_id':r[2],
                 'component':r[3],'level':r[4],'event':r[5],'details':json.loads(r[6])} for r in rows],
                'cursor':max([r[0] for r in rows],default=after),'bounded':True}
    def status(self):
        try:
            with self.connect() as db:
                total,last,errors=db.execute("SELECT COUNT(*),MAX(seq),SUM(level='ERROR') FROM events").fetchone()
            enabled=self.enabled()
        except (sqlite3.Error,OSError):
            value=UnavailableRecorder().status();value['dropped']=self.dropped;return value
        return {'schema':'lion.diagnostics/v1','enabled':enabled,'session_id':self.session_id,
            'events':total,'last_seq':last or 0,'errors':errors or 0,'dropped':self.dropped,'storage_error':self.last_error,
            'retention':{'max_events':10000,'days':7},'payload_capture':False,'credential_capture':False}


class UnavailableRecorder:
    def record(self,*args,**kwargs): pass
    def exception(self,*args,**kwargs): pass
    def ingest_browser(self,*args,**kwargs): pass
    def status(self): return {'schema':'lion.diagnostics/v1','enabled':False,'events':0,'errors':0,'dropped':0,
        'storage_error':'DEBUG_STORAGE_UNAVAILABLE','payload_capture':False,'credential_capture':False}
    def events(self,**kwargs): return {'items':[],'cursor':0,'bounded':True,'storage_error':'DEBUG_STORAGE_UNAVAILABLE'}
    def configure(self,enabled): raise ValueError('DEBUG_STORAGE_UNAVAILABLE')


def recorder(workspace):
    key=str(Path(workspace).resolve())
    with _LOCK:
        if key not in _OWNERS:
            try: _OWNERS[key]=FlightRecorder(workspace)
            except (OSError,sqlite3.Error): _OWNERS[key]=UnavailableRecorder()
        return _OWNERS[key]

@contextmanager
def span(owner, component, operation, **fields):
    token=TRACE.set(TRACE.get() or uuid4().hex); start=time.monotonic()
    owner.record(component,'BEGIN',operation=operation,**fields)
    try:
        yield TRACE.get()
    except Exception as error:
        owner.exception(component,error,operation=operation,**fields)
        raise
    finally:
        owner.record(component,'END',operation=operation,duration_ms=round((time.monotonic()-start)*1000,2),**fields)
        TRACE.reset(token)

def traced(component):
    def decorate(fn):
        @wraps(fn)
        def wrapped(self,*args,**kwargs):
            workspace=getattr(self,'workspace',None) or self.store.workspace
            with span(recorder(workspace),component,fn.__name__): return fn(self,*args,**kwargs)
        return wrapped
    return decorate

def background(fn):
    context=copy_context()
    return lambda *args,**kwargs: context.run(fn,*args,**kwargs)

def http_trace(fn):
    @wraps(fn)
    def wrapped(self):
        from urllib.parse import urlsplit
        path=urlsplit(self.path).path
        if not path.startswith('/api/') or path.startswith(('/api/debug/', '/api/supervision/')) or path == '/api/supervision':
            return fn(self)
        proposed=self.headers.get('X-Lion-Trace','')
        trace_id=proposed if re.fullmatch(r'[a-f0-9]{32}',proposed) else uuid4().hex
        token=TRACE.set(trace_id); self.debug_trace_id=trace_id; self.debug_http_status=500
        owner=self.server.diagnostics
        try:
            with span(owner,'http',self.command,route=path): return fn(self)
        finally:
            owner.record('http','RESPONSE',route=path,http_status=self.debug_http_status,
                level='ERROR' if self.debug_http_status>=500 and not getattr(self,'startup_admission_refusal',False) else 'WARN' if self.debug_http_status>=400 else 'INFO')
            TRACE.reset(token)
            self.debug_trace_id=None
    return wrapped
