"""The capabilities of this Studio adapter, not a federated authority registry.

Only implementations actually called by this adapter are advertised. An absent
executor is not a request to retrieve another source file. No generated test or
shell command is executable through this catalogue.
"""
from pathlib import PurePosixPath
import shutil

from .store import digest

POLICY = 'STUDIO_SOURCE_CAPABILITIES_V1'
TEXT_SUFFIXES = {'.py', '.json', '.js', '.mjs', '.cjs', '.css', '.html', '.md', '.markdown', '.txt'}


def capability_registry(source_pins, description='', baseline=None):
    node_available = shutil.which('node') is not None
    files = []
    for pin in source_pins:
        path = pin['path']; suffix = PurePosixPath(path).suffix.lower()
        # The current patch adapter requires a nonempty old_text anchor; an
        # empty existing file needs a different registered operation.
        empty = isinstance(baseline, dict) and path in baseline and baseline[path] == ''
        supported = suffix in TEXT_SUFFIXES and not pin.get('readonly', False) and not empty
        checker = ('PYTHON_AST_PARSE' if suffix == '.py' else 'JSON_PARSE' if suffix == '.json'
                   else 'NODE_SYNTAX_CHECK' if suffix in {'.js', '.mjs', '.cjs'} and node_available
                   else 'UNAVAILABLE' if suffix in {'.js', '.mjs', '.cjs'} else 'TEXT_FORMAT_ONLY')
        files.append({'path': path, 'sha256': pin['sha256'], 'replace_existing': supported and checker != 'UNAVAILABLE',
                      'static_checker': checker, 'behavioral_runner': 'UNAVAILABLE',
                      **({'limitation': 'EMPTY_FILE_HAS_NO_PATCH_ANCHOR'} if empty else {})})
    from .development_behavior import applicable, supports_baseline, POLICY as launcher_policy
    baseline = baseline or {}
    launcher = ('run_studio.py' in {p['path'] for p in source_pins}
                and supports_baseline(baseline.get('run_studio.py', '')))
    # Availability follows pinned code. Selecting a checker is a separate
    # model plan decision, never a keyword guess about the operator's goal.
    if launcher:
        for row in files:
            if row['path'] == 'run_studio.py': row['behavioral_runner'] = launcher_policy
    from .development_cad_verification import available as cad_available, POLICY as cad_policy, PATHS as cad_paths
    cad = cad_available(source_pins, baseline)
    if cad:
        for row in files:
            if row['path'] in cad_paths: row['behavioral_runner'] = cad_policy
    result = {'schema': 'lion.studio-source-capabilities/v1', 'policy': POLICY,
              'owner': 'Studio adapter over existing SourceWorkspace and canonical mission driver',
              'files': files, 'read_pinned_file': True, 'read_qualified_range': True,
              'replace_existing': True, 'create_file': False, 'delete_file': False,
              'run_generated_tests': False, 'run_arbitrary_commands': False,
              'generic_behavioral_runner': 'UNAVAILABLE',
              'registered_behavioral_runners': ([launcher_policy] if launcher else []) + ([cad_policy] if cad else []),
              'capability_semantics': 'REQUIRES_ALL: pin currentness, bounded anchors, format/static check, owner admission, write receipt, readback',
              'authority_effect': 'NONE',
              'qualification': 'LOCAL_ADAPTER_CAPABILITIES;NOT_FEDERATED_BINDING_OR_EXECUTION_PROOF'}
    result['digest'] = digest(result)
    return result


def resolve_named_input(run,plan,need):
    """Prove availability of an exact existing operation, never its admission.

    Model prose, arbitrary names and a top-level boolean alone are insufficient.
    All affected paths must be selected by the task and match the owner catalog.
    Recompute the catalog from the original pins/baseline before using it.
    """
    if need.get('kind')!='CAPABILITY' or need.get('capability') not in {
            'replace_existing','read_pinned_file','read_qualified_range'}:
        return None
    if {'symbol','start_line','end_line','destination'} & set(need):return None
    catalog=run.get('execution_capabilities')
    if type(catalog) is not dict or catalog!=capability_registry(
            run['source_pins'],run['description'],run.get('source_baseline',{})):
        return None
    capability=need['capability']
    if catalog.get(capability) is not True:return None
    scope={path for task in plan.get('worker_tasks',[]) for path in task['order']['source_refs']}
    wanted={need['path']} if need.get('path') else scope
    pins={pin['path']:pin for pin in run['source_pins']}
    rows={row['path']:row for row in catalog['files']}
    if not wanted or not wanted<=scope or not wanted<=set(pins):return None
    for path in wanted:
        row=rows.get(path)
        if row is None or row.get('sha256')!=pins[path]['sha256']:return None
        if need.get('sha256') and need['sha256']!=pins[path]['sha256']:return None
        if capability=='replace_existing' and row.get('replace_existing') is not True:return None
    return {'status':'AVAILABLE_NOT_ADMITTED','capability':capability,
        'catalog_digest':catalog['digest'],
        'source_pins':[{'path':path,'sha256':pins[path]['sha256']} for path in sorted(wanted)],
        'authority_effect':'NONE','source_write_count':0}


def static_check_evidence(changes):
    """Name the checks enforced by verify_edits; text is not syntax-checked."""
    rows = []
    for change in changes:
        suffix = PurePosixPath(change['path']).suffix.lower()
        checker = ('PYTHON_AST_PARSE' if suffix == '.py' else 'JSON_PARSE' if suffix == '.json'
                   else 'NODE_SYNTAX_CHECK' if suffix in {'.js', '.mjs', '.cjs'} else 'TEXT_FORMAT_ONLY')
        rows.append({'path': change['path'], 'checker': checker,
                     'syntax': 'NOT_EVALUATED' if checker == 'TEXT_FORMAT_ONLY' else 'PASS',
                     'qualification': 'STATIC_ONLY;NOT_BEHAVIORAL_VERIFICATION'})
    return {'files': rows, 'syntax': 'PASS' if rows and all(r['syntax'] == 'PASS' for r in rows) else 'NOT_EVALUATED',
            'source_format_and_anchors': 'PASS', 'behavioral_tests': 'NOT_RUN'}


def completion_evidence(run):
    """A narrow observation summary, never a new completion/admission gate.

    A behavioral runner's PASS is about its stated cases. It does not prove an
    unrestricted natural-language goal; that remains explicitly unevaluated.
    """
    applied = run.get('state') == 'CHANGES_APPLIED'
    bundle = run.get('change_bundle') or {}
    behavior = run.get('behavior_verification') or {}
    return {'schema': 'lion.studio-development-completion/v1',
            'source_change': 'APPLIED_AND_READBACK_RECONCILED' if applied else 'NOT_RECONCILED',
            'source_effect': run.get('source_effect', 'NONE'),
            'bundle_id': bundle.get('id'), 'bundle_digest': bundle.get('artifact_digest'),
            'candidate_digest': digest(run.get('candidate_changes', [])),
            'behavioral_tests': behavior.get('status', 'NOT_RUN'),
            'behavioral_scope': behavior.get('qualification', 'NO_GENERAL_BEHAVIORAL_RUNNER'),
            'goal_verified': False,
            'goal_verification': 'NOT_EVALUATED: no general goal postcondition evaluator is registered',
            'qualification': 'SOURCE_EFFECT_AND_BEHAVIOR_CASES_ARE_SEPARATE;MODEL_APPROVAL_IS_NOT_GOAL_PROOF'}
