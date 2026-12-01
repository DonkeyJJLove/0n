"""Artifact Git lineage. No checkout, user-index writes, hooks or remote effects.

Git stores immutable source versions; ArtifactRegistry owns review/evidence links;
SourceWorkspace remains the only owner of physical source changes. A local
review is explicitly not a GitHub PR or a merge of the user's checked-out branch.
"""
from __future__ import annotations

from copy import deepcopy
import difflib
from hashlib import sha256
from pathlib import Path, PurePosixPath
import tempfile
import json
import os
import re
import shutil
import subprocess
import time

from .repositories import _git, GitError
from .store import digest
from .artifact_registry import ConflictError

KIND = 'STUDIO_GIT_REVIEW'
POLICY = 'GIT_REVIEW_V1'
LINEAR = 'LOCAL_FAST_FORWARD_V1'
LEGACY_MERGE = 'LOCAL_BRANCH_MERGE_V2'
INTEGRATED_STATES = {'MERGED', 'FAST_FORWARDED'}
EXCLUDED = 'tests/fixtures/automatic_context_r16_7_5.html'


def finalization_view(run):
    """Presentation of recorded owner stages, never an execution request."""
    if run.get('version_control')!=POLICY:return {'enabled':False}
    review=run.get('git_review')or{};state=review.get('state');publication=run.get('publication_candidate')or{}
    changes=(publication.get('checks')or{}).get('changes')
    no_change=changes==[]and run.get('state')=='RESULT_READY'
    graph=review.get('integration_graph')or{}
    policy=review.get('integration_policy',run.get('git_history_policy',LEGACY_MERGE))
    linear=policy==LINEAR
    source_done=run.get('source_effect')=='APPLIED_AND_READBACK_RECONCILED'
    integrated=state==('FAST_FORWARDED' if linear else 'MERGED') and graph.get('policy')==policy
    rows=[('CHECKS','Sprawdzenia kandydata',bool(publication)),
        ('COMMIT','Gałąź i commit',bool(review.get('branch')and review.get('head'))),
        ('REVIEW','Niezależny przegląd',state in INTEGRATED_STATES or state in {'APPROVED','INTEGRATING'}),
        ('READBACK','Zapis i odczyt źródeł',source_done),
        ('FAST_FORWARD' if linear else 'MERGE','Zapis liniowy historii' if linear else 'Merge lokalny',integrated)]
    return {'enabled':True,'policy':policy,'state':
        'NO_CHANGES_REQUIRED'if no_change else'COMPLETE'if integrated and source_done else
        'BRANCH_RETAINED'if run.get('source_effect')=='BRANCH_RETAINED'else'PENDING',
        'stages':[{'id':key,'label':label,'status':'NOT_REQUIRED'if no_change else'DONE'if done else
            'HISTORICAL_RECORD'if key=='MERGE'and state=='MERGED'else'WAITING'}for key,label,done in rows],
        'branch':review.get('branch'),'commit':review.get('head'),'target_ref':review.get('integration_ref'),
        'merge_commit':None if linear else review.get('integration_commit'),'graph_readback':deepcopy(graph)or None,
        'store_kind':review.get('store_kind'),'remote_publication':'EXPLICIT_SEPARATE_ACTION',
        'automatic_push':False,'automatic_deploy':False,
        'qualification':'RECORDED_LOCAL_STAGE_EVIDENCE;NOT_REMOTE_CI_OR_DEPLOYMENT_PROOF'}


def path_name(value):
    if type(value) is not str or not value or '\\' in value or '\0' in value or '\n' in value:
        raise ValueError('DEVELOPMENT_GIT_PATH')
    parts = PurePosixPath(value).parts
    if (PurePosixPath(value).is_absolute() or any(p.casefold() in {'.', '..', '.git'} for p in parts)
            or value != PurePosixPath(value).as_posix() or value.casefold() == EXCLUDED or value.startswith('-') or ':' in value):
        raise ValueError('DEVELOPMENT_GIT_PROTECTED_PATH')
    return value


class DevelopmentGit:
    def __init__(self, owner):
        self.o = owner
        self.binding = digest(str(owner.root))
        # A non-Git artifact gets a private bare object store, never an invented
        # repository-wide initial commit in the selected directory.
        self.repo = Path(owner.root) if (Path(owner.root) / '.git').exists() else Path(owner.workspace) / 'artifact-git' / self.binding
        self.private = self.repo != Path(owner.root)
        self.prefix = 'refs/heads/lion/studio/' + self.binding[:16] + '/'
        self.current_ref = self.prefix + 'current'

    def git(self, *args, data=None, env=None):
        return _git(self.repo, list(args), input_bytes=data, owner_env=env)

    def initialize(self):
        if self.private and not self.repo.exists():
            self.repo.mkdir(parents=True, exist_ok=True)
            _git(None, ['init', '--bare', str(self.repo)])
        if not self.private:
            top = self.git('rev-parse', '--show-toplevel').decode().strip()
            if Path(top).resolve() != Path(self.o.root).resolve():
                raise ValueError('DEVELOPMENT_GIT_ROOT_MISMATCH')

    def ref(self, name):
        rows = self.git('for-each-ref', '--format=%(refname) %(objectname)', name).decode().splitlines()
        return next((row.split(' ',1)[1] for row in rows if row.split(' ',1)[0] == name), None)

    def head(self):
        try:
            return self.git('rev-parse', '--verify', 'HEAD^{commit}').decode().strip()
        except GitError as exc:
            if 'Needed a single revision' in str(exc) or 'unknown revision' in str(exc):
                return None
            raise

    def _update(self, ref, new, old):
        if not ref.startswith(self.prefix): raise ValueError('DEVELOPMENT_GIT_REF_SCOPE')
        zero = '0' * len(new)
        self.git('update-ref', ref, new, old or zero)
        if self.ref(ref) != new: raise ConflictError('DEVELOPMENT_GIT_REF_READBACK')

    def commit(self, parent, files, message, extra_parent=None, *, tree_from=None, reuse_parent=False):
        """Overlay explicit allowed files in a fresh index; never reads user index."""
        with tempfile.TemporaryDirectory(prefix='lion-git-') as folder:
            env = {'GIT_INDEX_FILE': str(Path(folder) / 'index'),
                'GIT_AUTHOR_NAME': 'LION Studio', 'GIT_AUTHOR_EMAIL': 'studio@lion.invalid',
                'GIT_COMMITTER_NAME': 'LION Studio', 'GIT_COMMITTER_EMAIL': 'studio@lion.invalid'}
            self.git('read-tree', tree_from or parent or '--empty', env=env)
            for selected, content in sorted(files.items()):
                path_name(selected)
                if content is None:
                    self.git('update-index', '--force-remove', '--', selected, env=env)
                    continue
                mode = '100644'
                if parent:
                    entry = self.git('ls-tree', parent, '--', selected).decode().strip()
                    if entry:
                        mode = entry.split()[0]
                        if mode not in {'100644', '100755'}: raise ValueError('DEVELOPMENT_GIT_NONREGULAR_SOURCE')
                blob = self.git('hash-object', '-w', '--stdin', data=content).decode().strip()
                self.git('update-index', '--add', '--cacheinfo', mode, blob, selected, env=env)
            tree = self.git('write-tree', env=env).decode().strip()
            if reuse_parent and parent and not extra_parent and tree == self.git('rev-parse', parent + '^{tree}').decode().strip():
                return parent
            args = ['commit-tree', tree]
            for item in [parent, extra_parent]:
                if item: args += ['-p', item]
            return self.git(*args, data=(message + '\n').encode(), env=env).decode().strip()

    def load(self, identifier):
        record = self.o.registry.get(identifier)['artifact']
        if record['kind'] != KIND or record['payload']['source_root_binding'] != self.binding:
            raise ValueError('DEVELOPMENT_GIT_REVIEW_SCOPE')
        return record

    def save(self, value, revision=0):
        return self.o.registry.put({'id': value['id'], 'identity_ref': value['id'], 'kind': KIND,
            'name': value['goal'][:200], 'payload': deepcopy(value),
            'description': 'Local artifact review; Git source lineage and separately qualified observations'}, revision)['artifact']

    def _read(self, selected, expected):
        selected = path_name(selected)  # lexical exclusion precedes any file access
        row = self.o.source.read(selected)
        if row['sha256'] != expected: raise ConflictError('DEVELOPMENT_GIT_SOURCE_CHANGED: ' + selected)
        # SourceWorkspace supplies the same bounded bytes as its source reads.
        raw = self.o.source._file(selected, 1024 * 1024)
        if sha256(raw).hexdigest() != expected: raise ConflictError('DEVELOPMENT_GIT_SOURCE_CHANGED: ' + selected)
        return raw

    def stage(self, run, checked):
        self.initialize()
        candidate = run['publication_candidate']
        identifier = 'git-review:' + digest([run['id'], candidate['artifact_digest']])
        try:
            prior = self.load(identifier)
            if prior['payload']['candidate_digest'] != candidate['artifact_digest']:
                raise ConflictError('DEVELOPMENT_GIT_CANDIDATE_CHANGED')
            return prior['payload']
        except KeyError:
            pass
        pins = run.get('source_pins', {})
        if len(pins) > 128: raise ValueError('DEVELOPMENT_GIT_SCOPE_LIMIT')
        baseline = {p: self._read(p, pin) for p, pin in pins.items()}
        for change in checked['changes']:
            path_name(change['path'])
            if change['expected_sha256'] is not None:
                baseline[change['path']] = self._read(change['path'], change['expected_sha256'])
            else:
                if self.o.source._path(change['path']).exists():
                    raise ConflictError('DEVELOPMENT_GIT_CREATE_EXISTS')
        if sum(map(len, baseline.values())) > 4 * 1024 * 1024:
            raise ValueError('DEVELOPMENT_GIT_BYTE_LIMIT')
        previous = self.ref(self.current_ref)
        repository_head = self.head()
        linear = run.get('git_history_policy') == LINEAR
        if linear and not any(c['expected_sha256'] != c['after_sha256'] for c in checked['changes']):
            raise ValueError('DEVELOPMENT_GIT_NO_SOURCE_DIFFERENCE')
        base = self.commit(previous or repository_head, baseline, 'LION source checkpoint for ' + run['id'],
                           reuse_parent=linear)
        # Always checkpoint actual source, including independent operator edits.
        self._update(self.current_ref, base, previous)
        after = {c['path']: c['content'].encode('utf-8') for c in checked['changes']}
        proposal = self.commit(base, after, 'LION proposal: ' + run['goal'][:300])
        branch = self.prefix + 'mission/' + digest([run['id'], candidate['artifact_digest']])[:24]
        self._update(branch, proposal, None)
        authored = (run.get('context') or {}).get('architecture_model')
        architecture = [deepcopy(authored['pin'])] if authored else []
        value = {'id': identifier, 'mission_id': run['id'], 'goal': run['goal'],
            'source_root_binding': self.binding, 'reference': deepcopy(run.get('reference')),
            'state': 'PROPOSED', 'created_unix': time.time(), 'base': base, 'head': proposal,
            'branch': branch, 'integration_ref': self.current_ref, 'repository_head': repository_head,
            'integration_policy': run.get('git_history_policy', LEGACY_MERGE),
            'store_kind':'PRIVATE_ARTIFACT_STORE'if self.private else'REPOSITORY',
            'source_scope': 'PINNED_ARTIFACT_FILES;NOT_WHOLE_REPOSITORY_BASELINE',
            'remote_pr': {'status': 'NOT_CREATED', 'reason': 'LOCAL_REVIEW;REMOTE_PUBLICATION_REQUIRES_CONFIGURED_REPOSITORY_AND_EXPLICIT_ACTION'},
            'candidate_digest': candidate['artifact_digest'], 'checks_digest': digest(checked),
            'architecture_pins': architecture, 'baseline_pins': deepcopy(pins),
            'changes': [{k: c[k] for k in ('path', 'expected_sha256', 'after_sha256')} for c in checked['changes']],
            'evidence': [{'id': o['id'], 'digest': digest(o['result']), 'capability': o['operation']['capability']}
                for o in run.get('observations', []) if o['operation']['capability'] in {'source.check', 'evidence.check', 'source.regression'}],
            'qualification': 'SOURCE_SNAPSHOT_AND_MODEL_PROPOSAL;NO_INTEGRATION_OR_RUNTIME_PROOF'}
        self.save(value)
        return value

    def approve(self, run, checked):
        review = self.stage(run, checked)
        record = self.load(review['id']); value = deepcopy(record['payload'])
        if self.ref(value['branch']) != value['head'] or self.ref(self.current_ref) != value['base']:
            raise ConflictError('DEVELOPMENT_GIT_REF_CHANGED')
        if (value['checks_digest'] != digest(checked) or run.get('last_review', {}).get('candidate_digest') != value['candidate_digest']
                or run.get('last_review', {}).get('value', {}).get('verdict') != 'APPROVE'):
            raise ConflictError('DEVELOPMENT_GIT_REVIEW_NOT_APPROVED')
        for pin in value['architecture_pins']:
            current = self.o.registry.get(pin['id'])['artifact']
            if current['revision'] != pin['revision'] or current['digest'] != pin['digest']:
                raise ConflictError('DEVELOPMENT_GIT_ARCHITECTURE_CHANGED')
        value.update(state='APPROVED', model_review=deepcopy(run['last_review']))
        self.save(value, record['revision'])
        return value

    def integrate(self, review, source_result):
        record = self.load(review['id']); value = deepcopy(record['payload'])
        if value['state'] in INTEGRATED_STATES: return value
        linear = value.get('integration_policy') == LINEAR
        if linear and value['state'] == 'INTEGRATING':
            return self.reconcile(value['id'])
        if value['state'] != 'APPROVED': raise ConflictError('DEVELOPMENT_GIT_NOT_APPROVED')
        if self.ref(value['branch']) != value['head'] or self.ref(self.current_ref) != value['base']:
            raise ConflictError('DEVELOPMENT_GIT_REF_CHANGED')
        for change in value['changes']:
            self._read(change['path'], change['after_sha256'])
        commit = value['head'] if linear else self.commit(value['base'], {},
            'LION artifact integration: ' + value['mission_id'], extra_parent=value['head'], tree_from=value['head'])
        graph=self.graph_readback(value,commit)
        # Durable intent permits exact readback after a process interruption.
        value.update(state='INTEGRATING', integration_commit=commit, source_result=deepcopy(source_result),
            integration_graph=graph)
        saved = self.save(value, record['revision'])
        self._update(self.current_ref, commit, value['base'])
        self.graph_readback(value,commit,require_target=True)
        value.update(state='FAST_FORWARDED' if linear else 'MERGED',
            qualification='LOCAL_ARTIFACT_REF_INTEGRATED;EXACT_SOURCE_READBACK;CHECKOUT_AND_USER_INDEX_UNCHANGED')
        self.save(value, saved['revision'])
        return value

    def graph_readback(self,value,commit,*,require_target=False):
        parents=self.git('show','-s','--format=%P',commit).decode().strip().split()
        tree=self.git('rev-parse',commit+'^{tree}').decode().strip()
        proposal_tree=self.git('rev-parse',value['head']+'^{tree}').decode().strip()
        policy=value.get('integration_policy',LEGACY_MERGE)
        if policy not in (LINEAR,LEGACY_MERGE):
            raise ConflictError('DEVELOPMENT_GIT_INTEGRATION_POLICY')
        expected_parents=[value['base']] if policy==LINEAR else [value['base'],value['head']]
        if (parents!=expected_parents or tree!=proposal_tree
                or (policy==LINEAR and commit!=value['head'])):
            raise ConflictError('DEVELOPMENT_GIT_INTEGRATION_GRAPH_MISMATCH')
        if require_target and self.ref(value['integration_ref'])!=commit:
            raise ConflictError('DEVELOPMENT_GIT_INTEGRATION_TARGET_CHANGED')
        return {'policy':policy,'commit':commit,'parents':parents,'tree':tree,
            'proposal_tree':proposal_tree,'target_ref':value['integration_ref'],
            'qualification':'ACTUAL_LOCAL_GIT_OBJECTS;SOURCE_READBACK_IS_SEPARATE;NO_PUSH_OR_DEPLOY'}

    def reconcile(self, identifier):
        record = self.load(identifier); value = deepcopy(record['payload'])
        linear = value.get('integration_policy') == LINEAR
        if linear and value['state'] == 'INTEGRATING':
            target = self.ref(value['integration_ref'])
            if target not in (value['base'], value['head']) or self.ref(value['branch']) != value['head']:
                raise ConflictError('DEVELOPMENT_GIT_REF_CHANGED: expected ' + value['base'] + ', found ' + str(target))
            if target == value['base']:
                self.graph_readback(value, value['integration_commit'])
                for change in value['changes']: self._read(change['path'], change['after_sha256'])
                self._update(value['integration_ref'], value['integration_commit'], value['base'])
        if value['state'] == 'INTEGRATING' and self.ref(self.current_ref) == value['integration_commit']:
            if value.get('integration_graph'):self.graph_readback(value,value['integration_commit'],require_target=True)
            for change in value['changes']: self._read(change['path'], change['after_sha256'])
            value.update(state='FAST_FORWARDED' if linear else 'MERGED', qualification='EXACT_GIT_REF_AND_SOURCE_READBACK;NO_REPLAY')
            self.save(value, record['revision'])
        return value

    def compare(self, identifier):
        value = self.load(identifier)['payload']
        items = []
        for change in value['changes']:
            selected = path_name(change['path'])
            before = self.git('show', value['base'] + ':' + selected).decode('utf-8') if change['expected_sha256'] else ''
            after = self.git('show', value['head'] + ':' + selected).decode('utf-8')
            items.append({'path': selected, 'diff': '\n'.join(difflib.unified_diff(before.splitlines(), after.splitlines(),
                fromfile=selected + '@base', tofile=selected + '@proposal', lineterm=''))})
        return {'id': identifier, 'base': value['base'], 'head': value['head'], 'items': items,
                'qualification': 'GIT_OBJECT_DIFF;NOT_CURRENT_SOURCE_OR_BEHAVIOR_PROOF'}

    def rollback(self, identifier, expected_revision):
        """Latest local integration only, exact receipts; adds a revert commit."""
        record = self.load(identifier); value = deepcopy(record['payload'])
        if record['revision'] != expected_revision: raise ConflictError('DEVELOPMENT_GIT_REVIEW_CHANGED')
        if value['state'] not in INTEGRATED_STATES or self.ref(self.current_ref) != value['integration_commit']:
            raise ConflictError('DEVELOPMENT_GIT_ROLLBACK_NOT_CURRENT')
        for change in value['changes']: self._read(change['path'], change['after_sha256'])
        receipts = value['source_result'].get('receipts', [])
        for receipt in receipts:
            rb = self.o.source.execution_readback(receipt['plan_id'], receipt['plan_digest'])
            if not rb['current_matches_after']: raise ConflictError('DEVELOPMENT_GIT_ROLLBACK_SOURCE_CHANGED')
        contents = {c['path']: self.git('show', value['base'] + ':' + c['path']) if c['expected_sha256'] else None for c in value['changes']}
        reverted = self.commit(value['integration_commit'], contents, 'LION revert: ' + value['mission_id'])
        value.update(state='ROLLING_BACK', rollback_commit=reverted, rollback_receipts=[])
        saved = self.save(value, record['revision'])
        # Restore is guarded by original receipts, never overwrites independent edits.
        for receipt in reversed(receipts):
            value['rollback_receipts'].append(self.o.source.restore(receipt['receipt_id'], receipt['receipt_digest']))
            saved = self.save(value, saved['revision'])
        self._update(self.current_ref, reverted, value['integration_commit'])
        value.update(state='REVERTED', qualification='NEW_REVERT_COMMIT;EXACT_SOURCE_OWNER_RESTORE;USER_INDEX_UNCHANGED')
        return self.save(value, saved['revision'])


    def _github(self, endpoint, body=None):
        executable=shutil.which('gh')
        if not executable: raise ValueError('DEVELOPMENT_GITHUB_CLI_UNAVAILABLE')
        command=[executable,'api','--hostname','github.com',endpoint]
        if body is not None: command+=['--method','POST','--input','-']
        environment={k:v for k,v in os.environ.items() if not k.startswith('GIT_') and k not in {'GH_HOST','GH_DEBUG','GH_REPO'}}
        environment.update(GH_PROMPT_DISABLED='1',GH_PAGER='cat',GH_BROWSER='false')
        with tempfile.TemporaryFile() as output,tempfile.TemporaryFile() as errors:
            completed=subprocess.run(command,input=None if body is None else json.dumps(body).encode(),
                stdout=output,stderr=errors,env=environment,shell=False,timeout=35,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if completed.returncode: raise ValueError('DEVELOPMENT_GITHUB_REQUEST_FAILED: exit '+str(completed.returncode))
            if output.tell()>1024*1024: raise ValueError('DEVELOPMENT_GITHUB_OUTPUT_LIMIT')
            output.seek(0);return json.load(output)

    def create_remote_pr(self, identifier, expected_revision):
        """Explicit UI action only. No force push, config edit, checkout or merge.

        GitHub's current base must match the tested repository base exactly.
        Unborn/artifact-only histories cannot be represented as repository PRs.
        A retry first observes the exact remote branch and existing PR.
        """
        record=self.load(identifier);value=deepcopy(record['payload'])
        if record['revision']!=expected_revision:raise ConflictError('DEVELOPMENT_GIT_REVIEW_CHANGED')
        if value['state'] != 'APPROVED' and value['state'] not in INTEGRATED_STATES:raise ConflictError('DEVELOPMENT_GIT_NOT_APPROVED')
        if self.private or not value['repository_head']:raise ValueError('DEVELOPMENT_GITHUB_REPOSITORY_BASE_REQUIRED')
        if self.head()!=value['repository_head'] or self.ref(value['branch'])!=value['head']:
            raise ConflictError('DEVELOPMENT_GIT_REF_CHANGED')
        if self.git('rev-parse',value['base']+'^{tree}')!=self.git('rev-parse',value['repository_head']+'^{tree}'):
            raise ConflictError('DEVELOPMENT_GITHUB_BASE_CONTAINS_UNREVIEWED_LOCAL_CHANGES')
        remote=self.git('config','--get','remote.origin.url').decode().strip()
        match=re.fullmatch(r'(?:https://github[.]com/|git@github[.]com:)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:[.]git)?/?',remote)
        if not match:raise ValueError('DEVELOPMENT_GITHUB_CANONICAL_ORIGIN_REQUIRED')
        repository=match.group(1);metadata=self._github('repos/'+repository)
        base=metadata['default_branch'];self.git('check-ref-format','--branch',base)
        current=self._github('repos/'+repository+'/branches/'+base)
        if current['commit']['sha']!=value['repository_head']:raise ConflictError('DEVELOPMENT_GITHUB_BASE_CHANGED')
        branch=value['branch'].removeprefix('refs/heads/')
        # URL is derived only from a credential-free, validated origin. The
        # fixed gh credential helper uses the user's existing GitHub session.
        self.git('-c','credential.helper=!gh auth git-credential','push','--porcelain',
            'https://github.com/'+repository+'.git',value['head']+':refs/heads/'+branch)
        from urllib.parse import quote
        remote_head=self._github('repos/'+repository+'/git/ref/heads/'+quote(branch,safe=''))
        if remote_head['object']['sha']!=value['head']:raise ConflictError('DEVELOPMENT_GITHUB_HEAD_CHANGED')
        owner=repository.split('/')[0]
        found=self._github('repos/'+repository+'/pulls?state=open&head='+quote(owner+':'+branch,safe='')+'&per_page=2')
        if len(found)>1:raise ConflictError('DEVELOPMENT_GITHUB_AMBIGUOUS_PR')
        pr=found[0] if found else self._github('repos/'+repository+'/pulls',{
            'title':'LION: '+value['goal'][:180], 'head':branch,'base':base,'draft':True,
            'body':'Artifact development proposal.\n\nMission: '+value['mission_id']+'\nCandidate digest: '+value['candidate_digest']+
                '\nLocal checks: '+value['checks_digest']+'\n\nLocal review and native observations are bound to the candidate; GitHub CI and remote merge are separate.'})
        if pr['head']['sha']!=value['head'] or pr['base']['sha']!=value['repository_head']:
            raise ConflictError('DEVELOPMENT_GITHUB_PR_PINS_CHANGED')
        value['remote_pr']={'status':'DRAFT_CREATED' if pr.get('draft') else 'OPEN','url':pr['html_url'],
            'number':pr['number'],'repository':repository,'base':base,'base_sha':value['repository_head'],'head_sha':value['head'],
            'qualification':'OBSERVED_GITHUB_PR;CI_AND_REMOTE_MERGE_NOT_ASSUMED'}
        return self.save(value,record['revision'])
