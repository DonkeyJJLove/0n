"""Bindings to existing behavioral owners, outside the problem controller.

New verifier implementations enter here as reviewed adapters. Models select
their contracts; they cannot supply executable callbacks or replace an owner.
"""
from copy import deepcopy

from .store import digest
from .communication_contracts import validate


def providers():
    from . import development_behavior as launcher
    from . import development_cad_verification as cad
    from . import problem_ui_verification as ui
    from . import problem_python_verification as python
    from . import problem_docstring_verification as docstring
    def launcher_check(run, config):
        run.update(repair_policy=launcher.REPAIR_POLICY, selected_behavior_contract=deepcopy(launcher.CONTRACT))
        return launcher.verify_behavior(run)
    def cad_check(run, config):
        selected = cad.specification({'provider': cad.POLICY, 'width_ratio': config.get('width_ratio')})
        run['verification_provider_extension'] = {'provider': cad.provider(), 'specification': selected}
        return cad.verify(run)
    return {
        docstring.POLICY: {'description': deepcopy(docstring.CONTRACT),
            'configuration_schema': deepcopy(docstring.SCHEMA),
            'implementation_binding': {'id': docstring.POLICY, 'sha256': docstring.IMPLEMENTATION_SHA256},
            'currentness_check': docstring.check_currentness,
            'supports': docstring.supports, 'verify': docstring.verify},
        launcher.POLICY: {'description': deepcopy(launcher.CONTRACT),
            'configuration_schema': {'type': 'object', 'additionalProperties': False},
            'supports': lambda run: launcher.supports_baseline(run['source_baseline'].get('run_studio.py', '')),
            'verify': launcher_check},
        cad.POLICY: {'description': deepcopy(cad.CONTRACT),
            'automatic_regression_paths': list(cad.PATHS),
            'configuration_schema': {'type': 'object', 'properties': {'width_ratio': {'type': 'number', 'minimum': .25, 'maximum': 8}}, 'additionalProperties': False},
            'supports': lambda run: cad.available(run['source_pins'], run['source_baseline']),
            'verify': cad_check},
        ui.POLICY: {'description': deepcopy(ui.CONTRACT),
            'configuration_schema':ui.configuration_schema(),
            'implementation_binding':ui.provider(),
            'currentness_check':ui.check_currentness,
            'supports_new_files':True,
            'supports':ui.supports,
            'verify':ui.verify},
        python.POLICY: {'description':deepcopy(python.CONTRACT),
            'configuration_schema':python.configuration_schema(),
            'implementation_binding':python.provider(),
            'currentness_check':python.check_currentness,
            'supports_new_files':True,'case_contract':'EVIDENCE_MULTI_SAMPLE_V2',
            'support_diagnostic':python.support_diagnostic,
            'supports':python.supports,'verify':python.verify},
    }


def _availability(entry, run):
    """Bound owner support metadata to these exact inputs, without a test."""
    diagnose=entry.get('support_diagnostic')
    if any(row['expected_sha256'] is None for row in run['candidate_changes']) and not entry.get('supports_new_files'):
        result={'status':'UNAVAILABLE','reason':'CHECKER_DOES_NOT_COVER_NEW_FILE_CREATION','diagnostics':[]}
    elif diagnose is None:
        available=bool(entry['supports'](run))
        result={'status':'AVAILABLE' if available else 'UNAVAILABLE',
            'reason':'CHECKER_DECLARED_SCOPE_AVAILABLE' if available else
                'CHECKER_REQUIRES_ITS_DECLARED_PINNED_SOURCE_SCOPE', 'diagnostics':[]}
    else:
        result=diagnose(run)
        if (type(result) is not dict or result.get('status') not in {'AVAILABLE','UNAVAILABLE'}
                or type(result.get('reason')) is not str or not result['reason']
                or type(result.get('diagnostics')) is not list or len(result['diagnostics'])>8):
            raise ValueError('PROBLEM_VERIFIER_SUPPORT_DIAGNOSTIC_CONTRACT')
        result=deepcopy(result)
        result['reason']=result['reason'][:200]
        for row in result['diagnostics']:
            if (type(row) is not dict or set(row)-{'path','reason','error_type','line','offset'}
                    or type(row.get('path')) is not str or len(row['path'])>1000
                    or type(row.get('reason')) is not str or len(row['reason'])>200
                    or ('error_type' in row and (type(row['error_type']) is not str or len(row['error_type'])>80))
                    or any(key in row and type(row[key]) is not int for key in ('line','offset'))):
                raise ValueError('PROBLEM_VERIFIER_SUPPORT_DIAGNOSTIC_CONTRACT')
    return {**result,'source_pins_digest':digest(run['source_pins']),
        'candidate_changes_digest':digest(run['candidate_changes']),
        'contract_digest':digest(entry['description']),
        'qualification':'OWNER_SUPPORT_METADATA;NOT_BEHAVIOR_PROOF'}


def configuration_generation_schema(identifier, obligation_ids, source_paths=(), baseline_paths=None):
    """Constrain representation to the selected registered owner's API."""
    from . import problem_ui_verification as ui
    from . import problem_python_verification as python
    if identifier==ui.POLICY:return ui.generation_schema(obligation_ids,source_paths,baseline_paths)
    if identifier==python.POLICY:return python.generation_schema(obligation_ids,source_paths,baseline_paths)
    entry=providers().get(identifier)
    if entry is None:raise ValueError('PROBLEM_BEHAVIOR_PROVIDER_UNBOUND')
    return deepcopy(entry['configuration_schema'])


def automatic_candidates(state):
    """Fixed regression owners whose complete dependency scope is selected.

    This is not a natural-language goal classifier. A task-specific verifier
    (such as launcher statistics) must not become a universal regression gate.
    """
    selected = {r['path'] for r in state.get('context', {}).get('source_index', [])
                if type(r) is dict and type(r.get('path')) is str}
    selected.update(state.get('source_pins', {}))
    return [{'id':key,'paths':list(entry['automatic_regression_paths'])}
        for key,entry in providers().items() if entry.get('automatic_regression_paths')
        and set(entry['automatic_regression_paths']) <= selected]


def regression(state, source, changes, identifier):
    """Compare candidate cases with the exact pinned baseline; preserve both.

    Only newly failing cases are regressions. Existing failures and missing
    observations remain explicit; neither is promoted to goal verification.
    """
    baseline = verify(state, source, [], identifier, {})
    candidate = verify(state, source, changes, identifier, {})
    if baseline.get('status') not in {'PASS','FAIL'} or candidate.get('status') not in {'PASS','FAIL'}:
        return {'status':'UNAVAILABLE','provider':identifier,'baseline':baseline,'candidate':candidate,
            'regressions':[], 'qualification':'REGISTERED_REGRESSION_NOT_OBSERVED;NOT_GOAL_PROOF'}
    before = {c['case']:c['status'] for c in baseline.get('cases', [])}
    regressions = [deepcopy(c) for c in candidate.get('cases', [])
        if c.get('status')=='FAIL' and before.get(c.get('case'))=='PASS']
    if baseline['status']=='PASS' and candidate['status']=='FAIL' and not regressions:
        regressions=[{'case':'candidate_owner_check','status':'FAIL',
            'reason':'Previously passing owner contract failed: '+str(candidate.get('findings',[]))[:1200]}]
    return {'status':'FAIL' if regressions else 'PASS','provider':identifier,
        'baseline':baseline,'candidate':candidate,'regressions':regressions,
        'qualification':'OBSERVED_NEW_REGRESSIONS_AGAINST_PINNED_BASELINE;NOT_FULL_GOAL_PROOF'}


def source_run(state, source, changes=()):
    from .problem_ui_verification import _path
    # Validate the complete selection before any owner's metadata/read call.
    # An absent creation pin is part of the exact basis, not a source read.
    selected_pins={_path(p,asset=False):expected for p,expected in state.get('source_pins',{}).items()}
    changes=[{k:row[k] for k in ('path','expected_sha256','content')} for row in changes]
    for row in changes:_path(row['path'],asset=False)
    def require_absent(selected):
        if hasattr(source,'_path'):
            if source._path(selected).exists():raise ValueError('PROBLEM_VERIFIER_CREATION_DESTINATION_CHANGED')
            return
        try:source.read(selected)
        except FileNotFoundError:return
        raise ValueError('PROBLEM_VERIFIER_CREATION_DESTINATION_CHANGED')
    baseline, pins = {}, []
    absent=set()
    for selected, expected in selected_pins.items():
        if expected is None:
            require_absent(selected);absent.add(selected)
            pins.append({'path':selected,'sha256':None});continue
        row = source.read(selected)
        if row['sha256'] != expected: raise ValueError('PROBLEM_VERIFIER_SOURCE_PIN_CHANGED')
        baseline[selected] = row['text']; pins.append({'path': selected, 'sha256': expected})
    for row in changes:
        if row['expected_sha256'] is None and row['path'] not in absent:
            if row['path'] in selected_pins:raise ValueError('PROBLEM_VERIFIER_CREATION_PIN_CONFLICT')
            require_absent(row['path']);absent.add(row['path'])
            pins.append({'path':row['path'],'sha256':None})
    return {'id': state['id'], 'description': state['goal'], 'source_baseline': baseline, 'source_pins': pins,
            'candidate_changes': changes}


def discover(state, source, artifact_id=None, changes=()):
    if artifact_id is not None:
        if changes:raise ValueError('PROBLEM_VERIFIER_AMBIGUOUS_CANDIDATE')
        artifact=state.get('artifacts',{}).get(artifact_id)
        if type(artifact) is not dict or artifact.get('kind')!='SOURCE_CHANGES':
            raise ValueError('PROBLEM_VERIFIER_SOURCE_ARTIFACT_REQUIRED')
        rows=artifact.get('value',{}).get('changes')
        if type(rows) is not list or len(rows)>16:raise ValueError('PROBLEM_VERIFIER_SOURCE_CHANGE_COUNT')
        bases=state.get('candidate_source_bases',{}).get(artifact_id,{})
        changes=[]
        for row in rows:
            if type(row) is not dict or set(row)!={'path','content'}:raise ValueError('PROBLEM_VERIFIER_SOURCE_CHANGE_FIELDS')
            if row['path'] not in bases or bases[row['path']]!=state.get('source_pins',{}).get(row['path']):
                raise ValueError('PROBLEM_VERIFIER_CANDIDATE_SOURCE_BASIS_STALE')
            changes.append({**row,'expected_sha256':bases[row['path']]})
    run = source_run(state, source, changes)
    result=[]
    for key,entry in providers().items():
        availability=_availability(entry,run)
        result.append({'id': key, 'contract': deepcopy(entry['description']),
             'configuration_schema': deepcopy(entry['configuration_schema']),
             'available_for_current_pins': availability['status']=='AVAILABLE',
             'availability':availability,
             **({'candidate_artifact_id':artifact_id,'candidate_changes_digest':digest(run['candidate_changes'])} if artifact_id is not None else {}),
             **({'implementation_binding':deepcopy(entry['implementation_binding'])} if 'implementation_binding' in entry else {}),
             'qualification': 'REGISTERED_CHECKER_SCOPE;NOT_GENERAL_GOAL_VERIFICATION'}
        )
    return result


def verify(state, source, changes, identifier, configuration):
    selected = providers().get(identifier)
    if selected is None: raise ValueError('PROBLEM_BEHAVIOR_PROVIDER_UNBOUND')
    validate(configuration, selected['configuration_schema'], 'checker.configuration')
    case_ids=None
    if selected.get('case_contract') in {'EVIDENCE_CASE_IDS_V1','EVIDENCE_MULTI_SAMPLE_V2'}:
        # Static existence of a checker is not authority to test a foreign
        # subject. Normal pending operations carry the exact admitted subset;
        # direct owner calls must cover the artifact's declared evidence set.
        agenda=state.get('goal_agenda') or {}
        requirements={row['id']:row for row in agenda.get('obligations',[]) if row['kind']=='EVIDENCE'}
        case_ids=[row['id'] for row in configuration.get('cases',[])]
        duplicate=(len(case_ids)!=len(set(case_ids)) if selected['case_contract']=='EVIDENCE_CASE_IDS_V1'
            else len({digest(row) for row in configuration.get('cases',[])})!=len(case_ids))
        if not case_ids or duplicate or any(key not in requirements for key in case_ids):
            from .problem_check_configuration import CheckConfigurationError
            raise CheckConfigurationError('PROBLEM_VERIFIER_EVIDENCE_CASE_IDS',{
                'case_ids':case_ids,'duplicate_samples':duplicate,
                'unknown_ids':sorted(set(case_ids)-set(requirements)),
                'case_contract':selected['case_contract']})
        subjects={requirements[key].get('artifact_id') for key in case_ids}
        if len(subjects)!=1:raise ValueError('PROBLEM_VERIFIER_EVIDENCE_SUBJECT')
        subject=next(iter(subjects));artifact=state.get('artifacts',{}).get(subject,{})
        effective=[{key:row[key] for key in ('path','content')} for row in changes]
        if artifact.get('kind')!='SOURCE_CHANGES' or artifact.get('value',{}).get('changes')!=effective:
            raise ValueError('PROBLEM_VERIFIER_EVIDENCE_CANDIDATE')
        pending=state.get('pending') or {};arguments=pending.get('arguments') or {}
        matching=(pending.get('capability')=='source.check'
            and arguments.get('behavior_provider')==identifier and arguments.get('configuration')==configuration)
        from .problem_generation import enabled as generation_enabled
        if matching and 'obligation_ids' not in arguments and generation_enabled(state):
            # A diagnostic intentionally makes no completion assignment. It
            # may probe a subset of the current candidate's declared questions,
            # including multiple distinct samples for one question. Every
            # case still names a real obligation on this exact artifact.
            # record_behavior rejects this observation as unassigned; later
            # acceptance still needs an explicitly bound check and final review.
            if subject!=arguments.get('artifact_id'):
                raise ValueError('PROBLEM_VERIFIER_EVIDENCE_SUBJECT')
            expected=list(dict.fromkeys(case_ids))
        else:
            expected=arguments.get('obligation_ids') if matching else [
                key for key,row in requirements.items() if row.get('artifact_id')==subject]
        if set(case_ids)!=set(expected or []):
            from .problem_check_configuration import CheckConfigurationError
            raise CheckConfigurationError('PROBLEM_VERIFIER_EVIDENCE_CASE_IDS',{
                'case_ids':case_ids,'expected_ids':expected or [],
                'missing_ids':sorted(set(expected or [])-set(case_ids)),
                'unexpected_ids':sorted(set(case_ids)-set(expected or [])),
                'duplicate_samples':duplicate,'case_contract':selected['case_contract']})
    run = source_run(state, source, changes)
    availability=_availability(selected,run)
    if availability['status']!='AVAILABLE':
        return {'status': 'UNAVAILABLE', 'findings': [availability['reason']], 'availability':availability}
    if selected.get('currentness_check'):selected['currentness_check']()
    binding={'provider': identifier, 'contract': selected['description'], 'configuration': configuration,
             'pins': run['source_pins'], 'changes': run['candidate_changes']}
    if 'implementation_binding' in selected:binding['implementation_binding']=selected['implementation_binding']
    request=digest(binding)
    old = state.get('behavior_receipts', {}).get(request)
    if old is not None: return deepcopy(old)
    result = selected['verify'](run, configuration)
    # All adapters are invoked with this exact owner-captured input. Some
    # legacy observers returned only their candidate digest, so consumers
    # could not recognize an already completed diagnostic and redesigned it
    # repeatedly. Bind the input here without changing the observer verdict.
    pins_digest=digest(run['source_pins'])
    if result.get('source_pins_digest',pins_digest)!=pins_digest:
        raise ValueError('PROBLEM_VERIFIER_SOURCE_RECEIPT_MISMATCH')
    result={**result,'source_pins_digest':pins_digest}
    if case_ids is not None and result.get('status') in {'PASS','FAIL'}:
        observed=result.get('cases',[])
        if (result.get('scenario_digest')!=digest(configuration) or result.get('specification')!=configuration
                or [row.get('case') for row in observed]!=case_ids
                or any(row.get('status') not in {'PASS','FAIL'} for row in observed)
                or result['status']!=('PASS' if all(row['status']=='PASS' for row in observed) else 'FAIL')):
            raise ValueError('PROBLEM_VERIFIER_EVIDENCE_CASE_RECEIPT')
        if selected['case_contract']=='EVIDENCE_MULTI_SAMPLE_V2' and any(
                row.get('sample_index')!=index or row.get('predicate')!=configuration['cases'][index]['predicate']
                for index,row in enumerate(observed)):
            raise ValueError('PROBLEM_VERIFIER_EVIDENCE_SAMPLE_RECEIPT')
    if result.get('status') in {'PASS', 'FAIL'}:
        state.setdefault('behavior_receipts', {})[request] = deepcopy(result)
    return result
