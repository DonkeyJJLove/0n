"""Read-only composition of existing execution, Git and functional-profile owners."""
from copy import deepcopy
from datetime import datetime
import json

from .store import digest
from .workspace_db import connect_workspace
from .development_git import DevelopmentGit, KIND

KINDS = ('PROBLEM_SOLVING_REQUEST', 'BRANCH_DEVELOPMENT_REQUEST', KIND)


def identity(ref):
    if type(ref) is not dict: return ref
    return tuple(ref.get(k) for k in ('kind', 'id', 'project_id', 'snapshot_id'))


class DevelopmentHistory:
    def __init__(self, owner):
        self.o = owner
        self.binding = digest(str(owner.root))

    def list(self, reference=None, offset=0, limit=50, q=""):
        if type(offset) is not int or not 0 <= offset <= 100000 or type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError('DEVELOPMENT_HISTORY_PAGE')
        # Filter at the persisted owner, before pagination. No calls/readbacks
        # are started and no historical request is reactivated by this view.
        fields = ('reference','subject_ref','goal','description','state','source_effect','step',
            'declared_outcome_verified','goal_verified','base','head','branch','integration_commit',
            'rollback_commit','mission_id')
        # Select compact fields inside SQLite. Historical prompts, source
        # contents and observation bodies are loaded only on explicit detail.
        projection = "json_object(" + ",".join("'"+key+"',json_extract(document,'$.payload."+key+"')" for key in fields) + ")"
        with connect_workspace(self.o.workspace) as db:
            rows = db.execute("SELECT id,kind,revision,updated_at,"+projection+" AS compact FROM artifact_registry_artifacts "
                "WHERE kind IN (?,?,?) AND json_extract(document,'$.payload.source_root_binding')=? "
                "ORDER BY updated_at DESC,id DESC LIMIT 5001", (*KINDS, self.binding)).fetchall()
        items = []
        for row in rows[:5000]:
            run = json.loads(row['compact'])
            ref = run.get('reference') or run.get('subject_ref')
            if reference is not None and identity(ref) != identity(reference): continue
            if q and q.casefold() not in (str(run.get('goal') or run.get('description') or '')+' '+row['id']).casefold():continue
            items.append({'id': row['id'], 'kind': row['kind'], 'revision': row['revision'],
                'goal': run.get('goal') or run.get('description') or '', 'state': run.get('state') or 'UNKNOWN',
                'updated_at': row['updated_at'], 'source_effect': run.get('source_effect', 'NONE'),
                'step': run.get('step'), 'declared_outcome_verified': run.get('declared_outcome_verified', False),
                'goal_verified': run.get('goal_verified', False),
                **{k: deepcopy(run[k]) for k in ('base', 'head', 'branch', 'integration_commit', 'rollback_commit', 'mission_id') if run.get(k) is not None}})
        return {'items': items[offset:offset + limit], 'total': len(items), 'offset': offset,
            'has_more': offset + limit < len(items), 'coverage': {'truncated': len(rows) > 5000, 'limit': 5000},
            'qualification': 'PERSISTED_HISTORY_ONLY;NO_EXECUTION_OR_NEW_OBSERVATION'}

    def detail(self, identifier):
        record = self.o.registry.get(identifier)['artifact']; run = record['payload']
        if record['kind'] not in KINDS or run.get('source_root_binding') != self.binding:
            raise ValueError('DEVELOPMENT_HISTORY_SCOPE')
        if record['kind'] == KIND:
            return {'kind': KIND, 'revision': record['revision'], 'review': deepcopy(run),
                'comparison': DevelopmentGit(self.o).compare(identifier)}
        from .problem_retention import hydrate
        run=hydrate(self.o.registry,run)
        return {'kind': record['kind'], 'revision': record['revision'], 'run': {k: deepcopy(run[k]) for k in
            ('id', 'goal', 'description', 'state', 'created_at', 'budget', 'step', 'journal', 'events',
             'result', 'publication', 'source_effect', 'goal_verified', 'declared_outcome_verified',
             'goal_agenda', 'reason', 'defer', 'git_review', 'git_finalization', 'source_pins', 'bound_subject', 'selection_policy') if k in run},
            'calls': [{k: deepcopy(c[k]) for k in ('id', 'purpose', 'provider', 'role', 'status', 'duration_seconds') if k in c}
                      for c in run.get('calls', [])],
            'qualification': 'RETAINED_EXECUTION;NO_AUTOMATIC_CONTINUATION'}

    def timeline(self, identifier, before_revision=None):
        head=self.o.registry.get(identifier)['artifact']
        if head['kind'] not in KINDS or head['payload'].get('source_root_binding')!=self.binding:
            raise ValueError('DEVELOPMENT_HISTORY_SCOPE')
        if head['kind']==KIND:return {'items':[],'qualification':'GIT_REVIEW_HAS_COMMIT_LINEAGE'}
        before=head['revision']+1 if before_revision is None else before_revision
        if type(before) is not int or before<1:raise ValueError('DEVELOPMENT_HISTORY_CURSOR')
        before=min(before,head['revision']+1)
        with connect_workspace(self.o.workspace) as db:
            rows=db.execute("SELECT revision,digest,created_at,"
                "json_extract(document,'$.payload.step') AS step,"
                "json_extract(document,'$.payload.state') AS state,"
                "json_extract(document,'$.payload.events[#-1].seq') AS seq,"
                "json_extract(document,'$.payload.events[#-1].kind') AS event_kind,"
                "json_extract(document,'$.payload.events[#-1].message') AS message,"
                "json_extract(document,'$.payload.active_call') AS active_call,"
                "(SELECT json_extract(value,'$.status') FROM json_each(document,'$.payload.calls') "
                "WHERE json_extract(value,'$.id')=json_extract(document,'$.payload.active_call') LIMIT 1) AS call_status "
                "FROM artifact_registry_versions WHERE artifact_id=? AND revision<? "
                "AND json_extract(document,'$.payload.source_root_binding')=? "
                "ORDER BY revision DESC LIMIT 2001",(head['id'],before,self.binding)).fetchall()
        # Every returned cursor names a real immutable owner revision. A
        # dispatch and its readback often share the previous event/mission
        # state, so de-duplicating by (event seq, state) erased the waiting
        # interval and sometimes even the latest saved state. Pagination is
        # over revisions, not a heuristic subset of journal event kinds.
        items=[{k:row[k] for k in ('revision','digest','created_at','step','state','event_kind','message',
                                  'active_call','call_status')} for row in rows[:2000]]
        items.reverse()
        return {'problem_id':head['id'],'head_revision':head['revision'],'items':items,
            'has_more':len(rows)>2000,'next_before_revision':rows[1999]['revision'] if len(rows)>2000 else None,
            'coverage':{'page_limit':2000,'oldest_revision':items[0]['revision'] if items else None,
                        'newest_revision':items[-1]['revision'] if items else None},
            'qualification':'EXACT_PERSISTED_REVISIONS;READ_ONLY;NO_MISSION_REPLAY'}

    def snapshot(self, identifier, revision):
        if type(revision) is not int or revision<1:raise ValueError('DEVELOPMENT_HISTORY_REVISION')
        record=self.o.registry.get(identifier,revision)['artifact'];run=record['payload']
        if record['kind'] not in KINDS or run.get('source_root_binding')!=self.binding:
            raise ValueError('DEVELOPMENT_HISTORY_SCOPE')
        from .problem_retention import hydrate
        run=hydrate(self.o.registry,run)
        fields=('id','mission_id','goal','description','state','step','model_calls','budget','created_at','updated_at',
            'active_call','reason','defer','next_action','acceptance_policy','coordination_policy',
            'context_digest','source_effect','source_pins','artifacts','nodes','relations','pending','goal_agenda',
            'candidate_source_bases','result','publication','goal_verified','declared_outcome_verified',
            'bound_subject','selection_policy')
        view={k:deepcopy(run[k]) for k in fields if k in run}
        view.update(revision=record['revision'],digest=record['digest'])
        # Use only the immutable version and its pinned history chunks. The
        # agenda owner is pure: statuses are derived from this version's
        # candidates, observations and catalog, never from the current scene,
        # source files, provider, mission driver or current registry objects.
        from .problem_agenda import view as agenda_view
        view['goal_agenda_view']=agenda_view(run)
        view['goal_agenda_view']['projection_basis']='EXACT_HISTORICAL_OWNER_DATA_ONLY'
        from .problem_selection import result_binding
        selected_result=result_binding(run)
        if selected_result:view['result_binding']=selected_result
        view['calls']=[{k:deepcopy(c[k]) for k in ('id','role','provider','purpose','status','proposal_status',
            'input_refs','started_unix','completed_unix','duration_seconds','dispatch_started','archive_ref') if k in c}
            for c in run.get('calls',[])]
        view['observations']=[deepcopy(o) for o in run.get('observations',[]) if o['operation']['capability']=='source.read']
        with connect_workspace(self.o.workspace) as db:
            stamp=db.execute("SELECT created_at FROM artifact_registry_versions WHERE artifact_id=? AND revision=?",
                (record['id'],record['revision'])).fetchone()['created_at']
        active=next((call for call in view['calls'] if call['id']==run.get('active_call')),None)
        terminal=run.get('state') in {'RESULT_READY','DEFERRED','CANCELLED','TIMED_OUT'}
        recorded_wait=bool(not terminal and active and active.get('dispatch_started') is True
            and active.get('status') in {'IN_PROGRESS','ADMISSION_PENDING','OUTCOME_UNKNOWN','NOT_FOUND'})
        view['execution_status']={'historical':True,'active':False,'waiting_for_model':False,
            'state':run.get('state'),'recorded_active_call':run.get('active_call'),
            'recorded_waiting_for_model':recorded_wait,
            'qualification':'RECORDED_EXECUTION_ONLY;NO_CURRENT_HEARTBEAT_OR_CONTINUATION'}
        if recorded_wait:
            elapsed=None
            if type(active.get('started_unix')) in (int,float):
                elapsed=max(0,round(datetime.fromisoformat(stamp.replace('Z','+00:00')).timestamp()-active['started_unix'],3))
            view['execution_status'].update(presentation_state='RECORDED_WAITING_RESPONSE',wait={
                'call_id':active['id'],'provider':active.get('provider'),'purpose':active.get('purpose'),
                'started_unix':active.get('started_unix'),'elapsed_seconds':elapsed,'recorded_at':stamp,
                'qualification':'WAIT_RECORDED_AT_THIS_REVISION;NOT_CURRENT_WAIT'})
        return {'run':view,'revision':record['revision'],'digest':record['digest'],
            'basis':{'historical':True,'problem_id':run.get('id'),'mission_id':run.get('mission_id'),
                     'revision':record['revision'],'digest':record['digest'],'recorded_at':stamp,
                     'qualification':'PINNED_SAVED_SCENE_AND_ARTIFACTS;NOT_CURRENT_APPLICATION_OR_REEXECUTION'}}

    def architecture(self, artifact_id):
        from .functional_catalog import FunctionalCatalog
        catalog = FunctionalCatalog(self.o.workspace, self.o.root)
        artifact = catalog._artifact(artifact_id)
        profile = catalog._profile(artifact)
        try: history = self.o.registry.history(profile['id'], limit=100)
        except KeyError: history = {'items': []}
        return {'artifact_id': artifact['id'], 'artifact_revision': artifact['revision'],
            'model': profile, 'history': history,
            'qualification': 'AUTHORED_CURRENT_AND_TARGET_MODEL;SOURCE_PINS_SEPARATE_FROM_BEHAVIOR_PROOF'}

    def get_api(self, operation, query):
        first = lambda key, default=None: query.get(key, [default])[0]
        if operation == 'history':
            return self.list(json.loads(first('ref')) if first('ref') else None,
                             int(first('offset', '0')), int(first('limit', '50')), first('q',''))
        if operation == 'history/detail': return self.detail(first('id'))
        if operation == 'history/timeline':return self.timeline(first('id'),int(first('before_revision')) if first('before_revision') else None)
        if operation == 'history/snapshot':return self.snapshot(first('id'),int(first('revision')))
        if operation == 'history/architecture': return self.architecture(first('artifact_id'))
        raise KeyError('DEVELOPMENT_HISTORY_OPERATION')

    def post_api(self, operation, body):
        if operation == 'history/remote-pr':
            if type(body) is not dict or set(body) != {'id','expected_revision'}:
                raise ValueError('DEVELOPMENT_HISTORY_PR_FIELDS')
            with self.o.lock:
                return {'review': DevelopmentGit(self.o).create_remote_pr(body['id'],body['expected_revision'])}
        if operation == 'history/rollback':
            if type(body) is not dict or set(body) != {'id', 'expected_revision'}:
                raise ValueError('DEVELOPMENT_HISTORY_ROLLBACK_FIELDS')
            with self.o.lock:
                return {'review': DevelopmentGit(self.o).rollback(body['id'], body['expected_revision'])}
        raise KeyError('DEVELOPMENT_HISTORY_OPERATION')
