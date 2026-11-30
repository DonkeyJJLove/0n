"""Durable observations and bounded empirical waiting references, never authority.

Provider delivery, plan validity and source completion remain distinct events.
Polling reads projections; it cannot add samples or extend execution deadlines.
"""
from datetime import datetime, timezone
from contextlib import closing
from pathlib import Path
import json
import math
import re
import sqlite3
import statistics
import time

from .store import canonical, digest
from .workspace_db import connect_workspace

WINDOW=128
LABELS={'LOCAL_OUTLINE':'Zarys zadania · LOCAL','LOCAL_REVISION':'Korekta LOCAL (1/1)','VERIFY_REVISION':'Kontrola korekty','SAAS_REVISION':'Ocena korekty SaaS','SAAS_CONTEXT_REVISION':'Kontekst oceny korekty','SAAS_REVISION_REVIEW':'Ocena korekty SaaS','SAAS_PLAN':'Plan SaaS','SAAS_CONTEXT_PLAN':'Kontekst planu',
    'SAAS_REVIEW':'Ocena SaaS','SAAS_CONTEXT_REVIEW':'Kontekst oceny','LOCAL_WORKER':'Worker LOCAL',
    'VERIFY_CHANGES':'Kontrola i plan zapisu','APPLY_CHANGES':'Zapis zatwierdzonej zmiany','RECONCILE_CHANGES':'Odczyt i uzgodnienie plików'}
STATES={'LOCAL_OUTLINE_RUNNING':'Model lokalny opracowuje zarys zadania','OUTLINE_READY':'Zarys LOCAL gotowy · uruchom planowanie floty','OUTLINE_BLOCKED':'Zarys LOCAL wymaga poprawy wejścia lub modelu','OUTLINE_OUTCOME_UNKNOWN':'Zarys LOCAL wymaga odczytu · nie ponowiono wywołania','NEEDS_SOURCE':'Plan wymaga źródeł funkcjonalności','PREPARED':'Przygotowano misję','ADMITTED':'Dopuszczono dokładny program','SUBMITTED':'Żądanie przekazane brokerowi',
    'WORKER_QUEUED':'Zadania gotowe do wykonania','WORKER_RUNNING':'Trwa praca LOCAL',
    'REVIEW_PENDING':'Oczekiwanie na ocenę SaaS','CHANGES_APPLIED':'Zapis źródeł potwierdzony odczytem',
    'REJECTED':'Odrzucono wynik','WORKER_FAILED':'Błąd zadania LOCAL','CANCELLED':'Anulowano misję',
    'TIMED_OUT':'Wyczerpano budżet czasu','OUTCOME_UNKNOWN':'Wynik wymaga odczytu','BLOCKED':'Wykonanie zablokowane'}
CLOSED={'DELIVERED','PROPOSED','OBSERVED','FAILED','CANCELLED','TIMED_OUT'}
GOOD={'DELIVERED','PROPOSED','OBSERVED'}

def code(value):
    if isinstance(value,dict):value=value.get('code','')
    head=str(value or '').split(':',1)[0].split(' ',1)[0]
    return head if re.fullmatch(r'[A-Z][A-Z0-9_]{1,120}',head) else None

def stamp(value):
    try:return datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()
    except (AttributeError,ValueError,TypeError):return None

def valid_time(value):return type(value) in (int,float) and math.isfinite(value) and value>=0

class DevelopmentObservations:
    def __init__(self,workspace):
        self.workspace=Path(workspace)
        with connect_workspace(workspace) as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS development_activity (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,event_key TEXT UNIQUE NOT NULL,
                    run_id TEXT NOT NULL,created REAL NOT NULL,stage TEXT NOT NULL,
                    level TEXT NOT NULL,message TEXT NOT NULL,document TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS development_activity_run ON development_activity(run_id,seq);
                CREATE TABLE IF NOT EXISTS development_timings (
                    invocation_id TEXT PRIMARY KEY,run_id TEXT NOT NULL,cohort TEXT NOT NULL,
                    stage TEXT NOT NULL,provider TEXT NOT NULL,binding TEXT NOT NULL,
                    started REAL NOT NULL,completed REAL,duration REAL,status TEXT NOT NULL,
                    eligible INTEGER NOT NULL,limit_seconds REAL NOT NULL,origin TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS development_timing_cohort ON development_timings(cohort,completed);
                CREATE TABLE IF NOT EXISTS development_observation_imports (id TEXT PRIMARY KEY);
            ''')

    @staticmethod
    def cohort(stage,provider,binding):
        return digest({'schema':'lion.waiting-reference/v1','stage':stage,'provider':provider,'binding':binding})

    @staticmethod
    def _event(db,run_id,key,stage,message,at,level='INFO',data=None):
        db.execute('INSERT OR IGNORE INTO development_activity(event_key,run_id,created,stage,level,message,document) VALUES(?,?,?,?,?,?,?)',
            (digest([run_id,key]),run_id,at,stage,level,message,canonical(data or {})))

    def event(self,run_id,key,stage,message,*,level='INFO',data=None,at=None):
        with connect_workspace(self.workspace) as db:
            self._event(db,run_id,key,stage,message,time.time() if at is None else at,level,data)

    def begin(self,run_id,identifier,stage,provider,binding,started,limit_seconds,*,origin='LIVE_OBSERVATION'):
        if stage not in LABELS or provider not in {'SAAS','LOCAL','APP'} or not valid_time(started):raise ValueError('DEVELOPMENT_TIMING_IDENTITY')
        binding=binding if isinstance(binding,str) and re.fullmatch(r'[a-f0-9]{64}',binding) else 'UNOBSERVED'
        cohort=self.cohort(stage,provider,binding)
        with connect_workspace(self.workspace) as db:
            old=db.execute('SELECT * FROM development_timings WHERE invocation_id=?',(identifier,)).fetchone()
            if old:
                if (old['run_id'],old['cohort'])!=(run_id,cohort):raise ValueError('DEVELOPMENT_TIMING_IDENTITY_CHANGED')
                return
            db.execute('INSERT INTO development_timings VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (identifier,run_id,cohort,stage,provider,binding,started,None,None,'RUNNING',0,limit_seconds,origin))
            self._event(db,run_id,['begin',identifier],stage,'Rozpoczęto: '+LABELS[stage],started,
                data={'invocation_id':identifier,'origin':origin})

    def finish(self,identifier,status,*,completed=None,elapsed=None):
        if status not in CLOSED:raise ValueError('DEVELOPMENT_TIMING_STATUS')
        completed=time.time() if completed is None else completed
        with connect_workspace(self.workspace) as db:
            row=db.execute('SELECT * FROM development_timings WHERE invocation_id=?',(identifier,)).fetchone()
            if not row or row['status'] in CLOSED:return
            duration=completed-row['started'] if elapsed is None else elapsed
            measured=valid_time(duration) and valid_time(completed) and completed>=row['started']
            eligible=int(measured and status in GOOD and duration<=row['limit_seconds'] and row['binding']!='UNOBSERVED')
            db.execute('UPDATE development_timings SET completed=?,duration=?,status=?,eligible=? WHERE invocation_id=?',
                (completed,duration if measured else None,status,eligible,identifier))
            label='Odebrano odpowiedź: ' if status=='DELIVERED' else 'Przygotowano propozycję: ' if status=='PROPOSED' else 'Odczytano wynik działania: ' if status=='OBSERVED' else 'Działanie wymaga sprawdzenia: '
            self._event(db,row['run_id'],['end',identifier],row['stage'],label+LABELS[row['stage']],completed,
                'INFO' if status in GOOD else 'WARN',{'invocation_id':identifier,'status':status,
                'duration_seconds':round(duration,3) if measured else None,'reference_eligible':bool(eligible)})

    def snapshot(self,run):
        if run['state'] in {'REJECTED','WORKER_FAILED','TIMED_OUT','CANCELLED'}:
            with connect_workspace(self.workspace) as db:
                pending=db.execute("SELECT invocation_id FROM development_timings WHERE run_id=? AND status='RUNNING'",(run['id'],)).fetchall()
            for item in pending:self.finish(item['invocation_id'],run['state'] if run['state'] in {'TIMED_OUT','CANCELLED'} else 'FAILED',completed=run.get('ended_unix'))
        with connect_workspace(self.workspace) as db:
            state=run['state'];stage=run.get('worker_stage') or state;reason=code(run.get('reason'))
            message=LABELS[stage] if state=='WORKER_RUNNING' and stage in LABELS else STATES.get(state,state)
            if state in {'REJECTED','WORKER_FAILED'} and run.get('terminal_detail'):
                message+=' · '+str(run.get('reason',''))[:450]
            diagnostic=run.get('plan_validation_failure') or run.get('plan_decode_failure')
            if state=='REJECTED' and diagnostic:
                message+=' · '+str(diagnostic.get('field_path',''))[:160]
                if diagnostic.get('unexpected_fields'):message+=' · pola: '+', '.join(diagnostic['unexpected_fields'])[:160]
            self._event(db,run['id'],['state',state,stage,reason],stage,message,time.time(),
                'ERROR' if state in {'REJECTED','WORKER_FAILED'} else 'WARN' if state in {'TIMED_OUT','BLOCKED','OUTCOME_UNKNOWN'} else 'INFO',
                {'state':state,'error_code':reason,**({'diagnostic':diagnostic} if diagnostic else {})})
            for task_id,task in run.get('tasks',{}).items():
                self._event(db,run['id'],['task',run.get('candidate_round',1),task_id,task['state']],'LOCAL_WORKER',
                    'Zadanie '+task_id+': '+task['state'],time.time(),data={'task_id':task_id,'state':task['state']})

    def import_broker_history(self):
        """One bounded import of exact existing receipts; never resume a send."""
        with connect_workspace(self.workspace) as db:
            if db.execute('SELECT 1 FROM development_observation_imports WHERE id=?',('FLEET_R16_7',)).fetchone():return
        file=self.workspace/'holomosaic/broker.sqlite3'
        if file.is_file():
            with closing(sqlite3.connect(file.resolve().as_uri()+'?mode=ro',uri=True)) as db:
                rows=db.execute('SELECT body FROM hm_exchanges ORDER BY rowid DESC LIMIT 512').fetchall()
            for row in rows:
                doc=json.loads(row[0]);comm=doc.get('source',{}).get('communication') or {}
                if not comm.get('fleet_ref') or not comm['fleet_ref'].endswith(':fleet') or doc.get('state')!='DELIVERED':continue
                started=stamp(doc.get('created_at'));ended=stamp(doc.get('completed_at'))
                if started is None or ended is None:continue
                context=False
                for a in doc.get('artifacts',[]):
                    if a.get('id')=='ports-and-contract':
                        try:context=json.loads(a['content']).get('output_schema',{}).get('properties',{}).get('schema',{}).get('enum')==['lion.fleet-context-receipt/v1']
                        except (ValueError,KeyError,TypeError):pass
                kind=comm.get('stage')
                if kind not in {'plan','review'}:continue
                stage=('SAAS_CONTEXT_' if context else 'SAAS_')+kind.upper()
                binding=(doc.get('canonical_plan_runtime_binding') or {}).get('binding_digest')
                self.begin(comm['fleet_ref'][:-6],doc['id'],stage,'SAAS',binding,started,600,origin='ARCHIVED_BROKER_RECEIPT')
                self.finish(doc['id'],'DELIVERED',completed=ended)
        with connect_workspace(self.workspace) as db:
            db.execute('INSERT OR IGNORE INTO development_observation_imports VALUES(?)',('FLEET_R16_7',))

    @staticmethod
    def _stats(db,cohort):
        rows=db.execute('SELECT duration,status,eligible FROM development_timings WHERE cohort=? AND completed IS NOT NULL ORDER BY completed DESC,invocation_id LIMIT ?', (cohort,WINDOW)).fetchall()
        samples=[r['duration'] for r in rows if r['eligible'] and r['duration'] is not None]
        values=sorted(samples);n=len(values)
        return {'sample_count':n,'closed_count':len(rows),'failed_count':sum(r['status'] not in GOOD for r in rows),
            'excluded_count':len(rows)-n,'mean_seconds':round(statistics.mean(values),3) if n else None,
            'median_seconds':round(statistics.median(values),3) if n else None,
            'p90_seconds':round(values[max(0,math.ceil(n*.9)-1)],3) if n else None,
            'qualification':'EMPIRICAL_SAME_BINDING_REFERENCE_NOT_DEADLINE_OR_MODEL_RELEASE_ATTESTATION',
            'confidence':'NO_SAMPLES' if not n else 'PRELIMINARY' if n<5 else 'HISTORICAL',
            'window':WINDOW},samples

    def view(self,run):
        with connect_workspace(self.workspace) as db:
            rows=db.execute('SELECT * FROM development_activity WHERE run_id=? ORDER BY seq DESC LIMIT 40',(run['id'],)).fetchall()
            events=[{'seq':r['seq'],'at':datetime.fromtimestamp(r['created'],timezone.utc).isoformat(),'stage':r['stage'],
                'level':r['level'],'message':r['message'],'data':json.loads(r['document'])} for r in reversed(rows)]
            sequence=run.get('sequence') or {}
            for event in events:
                invocation=event['data'].get('invocation_id') or event['data'].get('request_id')
                kind='plan' if event['stage']=='SAAS_CONTEXT_PLAN' else 'review' if event['stage']=='SAAS_CONTEXT_REVIEW' else 'revision' if event['stage']=='SAAS_CONTEXT_REVISION' else None
                prefix='request-'+run['id']+'-fleet-'+str(kind)+'-'
                suffix=invocation[len(prefix):] if isinstance(invocation,str) and invocation.startswith(prefix) else ''
                if kind and suffix.isdigit():
                    index=int(suffix);calls=sequence.get('calls') or []
                    count=(run.get('sequence_counts') or {}).get(kind)
                    if count is None and kind==sequence.get('kind'):
                        count=sum(c.get('kind')=='context' for c in calls)
                    if type(count) is int and 0<=index<count:
                        event['message']+=' · pakiet '+str(index+1)+'/'+str(count)
                        event['data']={**event['data'],'packet_index':index+1,'packet_count':count}
            total=db.execute('SELECT count(*) FROM development_activity WHERE run_id=?',(run['id'],)).fetchone()[0]
            attempts=db.execute('SELECT * FROM development_timings WHERE run_id=? ORDER BY started,invocation_id',(run['id'],)).fetchall()
            groups={r['cohort']:r for r in attempts}
            if not groups:
                binding=run.get('local_runtime_binding',{}).get('binding_digest','UNOBSERVED')
                for stage in LABELS:
                    provider='LOCAL' if stage=='LOCAL_WORKER' else 'SAAS' if stage.startswith('SAAS_') else 'APP'
                    selected=run.get('source_root_binding','UNOBSERVED') if provider=='APP' else binding
                    groups[self.cohort(stage,provider,selected)]={'stage':stage,'provider':provider,'binding':selected}
            references=[];active=[]
            for key,row in groups.items():
                stats,samples=self._stats(db,key)
                references.append({'stage':row['stage'],'label':LABELS[row['stage']],'provider':row['provider'],**stats})
                for attempt in attempts:
                    if attempt['cohort']!=key or attempt['status']!='RUNNING':continue
                    elapsed=max(0,time.time()-attempt['started'])
                    live=run['state'] not in {'REJECTED','TIMED_OUT','CANCELLED','WORKER_FAILED','CHANGES_APPLIED','OUTCOME_UNKNOWN','NEEDS_SOURCE'}
                    tail=[value-elapsed for value in samples if value>elapsed]
                    remaining=round(statistics.mean(tail),1) if tail and live else None
                    active.append({'invocation_id':attempt['invocation_id'],'stage':row['stage'],'elapsed_seconds':round(elapsed,1),
                        'estimated_remaining_seconds':remaining,'sample_count':stats['sample_count'],
                        'mean_seconds':stats['mean_seconds'],'past_observed_range':bool(samples and not tail and live),
                        'status':'RUNNING' if live else 'CENSORED_BY_MISSION_END'})
            return {'schema':'lion.development-observation/v1','events':events,'event_count':total,
                'references':references,'active':active,'counts':{'invocations':len(attempts),
                    'delivered':sum(r['status']=='DELIVERED' for r in attempts),'proposed':sum(r['status']=='PROPOSED' for r in attempts),
                    'failed':sum(r['status'] in CLOSED-GOOD for r in attempts),
                    'errors':db.execute("SELECT count(*) FROM development_activity WHERE run_id=? AND level='ERROR'",(run['id'],)).fetchone()[0]},'authority_effect':'NONE',
                'prediction_policy':'CONDITIONAL_MEAN_OF_LONGER_COMPLETED_SAMPLES;NO_AUTOMATIC_BUDGET_EXTENSION'}
