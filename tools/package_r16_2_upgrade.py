"""Build a source-only R16.2 background session correction for exact published R16 and R16.1 variants.

Reads frozen baselines and published archives; never edits the candidate source.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import io
import json
from pathlib import Path
import shutil
import tomllib
import tempfile
import zipfile

if __name__ == "__main__" and not __package__:
    from package_studio import required_source, source_paths
else:
    from tools.package_studio import required_source, source_paths

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parents[1]
PREFIX = 'LION_BACKGROUND_SESSION_FIX_R16_2/'
RECEIPT = 'BACKGROUND_SESSION_FIX_R16_2.json'
RELEASE_HELPERS = {'APPLY_R16_2.py', 'MANIFEST.json', 'PATCH_CATALOG.json', RECEIPT}
MANAGED_ROOTS = {'src', 'tests', 'tools', 'docs', 'specs', 'configs', 'examples', 'data', 'docker'}
ROOT_MANAGED = {'README.md', 'SOURCES.md', 'CHECKPOINT.json', 'SOURCE_COVERAGE.json', 'STUDIO_CONTRACT.md',
    'TEMPORAL_CONTRACT.md', 'pyproject.toml', 'LICENSE', 'LICENSE.txt'}
PROTECTED = {'.git', '.venv', '.idea', 'workspace', 'results', '.lion-upgrade-backups', 'node_modules', '__pycache__'}
R16_ARCHIVE = 'deliverables/LION_BACKGROUND_MISSIONS_R16.zip'
R16_SHA256 = 'c6ca19de8503004fa77e4e0cec8c69ae58aa02d74a336dbafbebe7ddd96300c2'
R16_PREFIX = 'LION_BACKGROUND_MISSIONS_R16/'
R16_1_ARCHIVE = 'deliverables/LION_CANONICAL_NODE_FIX_R16_1.zip'
R16_1_SHA256 = '556d60bdf3f2176344bff9cbafcbd55296b694f7afa69e283eb70a0d498ceeb0'
R16_1_PREFIX = 'LION_CANONICAL_NODE_FIX_R16_1/'
_PUBLISHED_BYTES = {}



def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode('utf-8')


def write(path, raw):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)


def safe_name(name):
    import re
    if not isinstance(name, str) or not name or any(p in {'', '.', '..'} or p.endswith(('.', ' '))
        or re.search(r'[\\:<>"|?*\x00-\x1f]', p)
        or re.fullmatch(r'(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', p) for p in name.split('/')):
        raise ValueError('Unsafe package path: ' + str(name))
    if any(p.casefold() in PROTECTED or p.endswith('.egg-info') for p in name.split('/')):
        raise ValueError('Private or generated package path: ' + name)
    return name


def _published_variants(workspace, relative, fingerprint, prefix, schema, release, version, label_prefix):
    """Authenticate one published archive and its complete AFTER file vectors."""
    archive = Path(workspace) / relative
    archive_raw = archive.read_bytes()
    if sha(archive_raw) != fingerprint:
        raise ValueError('Published ' + release + ' archive pin mismatch')
    result, ancestry = [], []
    with zipfile.ZipFile(io.BytesIO(archive_raw)) as z:
        catalog = json.loads(z.read(prefix + 'PATCH_CATALOG.json'))
        if catalog.get('schema') != schema or catalog.get('release') != release:
            raise ValueError('Invalid published ' + release + ' catalog')
        sources = catalog.get('payload_sources', {})
        for name, required in catalog['payload'].items():
            safe_name(name); source = safe_name(sources.get(name, name))
            if sha(z.read(prefix + source)) != required:
                raise ValueError('Published ' + release + ' payload mismatch: ' + name)
        for item in catalog['variants']:
            raw = z.read(prefix + safe_name(item['after_manifest_path']))
            expected = {**item['before_files'], **catalog['payload']}
            manifest = json.loads(raw)
            if (sha(raw) != item['after_manifest_sha256'] or manifest.get('files') != expected
                    or manifest.get('version') != version):
                raise ValueError('Published ' + release + ' after-manifest mismatch: ' + item['id'])
            for name in expected:
                safe_name(name)
            result.append((label_prefix + item['id'], raw, expected))
            ancestry.append((item['before_manifest_sha256'], item['before_files']))
    if (len(result) != 64 or len({label for label, _, _ in result}) != 64
            or len({(sha(raw), tuple(sorted(files.items()))) for _, raw, files in result}) != 64):
        raise ValueError('Published ' + release + ' requires 64 distinct after vectors')
    return tuple(result), tuple(ancestry)


def reviewed_variants(workspace=WORKSPACE):
    """Only 128 exact AFTER states authenticated by both published ZIPs.

    R16.1 before vectors must also match the authenticated R16 AFTER vectors.
    Mutable candidate manifests are never accepted as ancestry evidence.
    """
    r16, _ = _published_variants(workspace, R16_ARCHIVE, R16_SHA256, R16_PREFIX,
        'lion.background-missions-upgrade/v1', 'R16', '0.16.0rc1', 'R16_FROM_')
    r16_1, ancestry = _published_variants(workspace, R16_1_ARCHIVE, R16_1_SHA256, R16_1_PREFIX,
        'lion.canonical-node-fix-upgrade/v1', 'R16.1', '0.16.1rc1', 'R16_1_FROM_')
    expected = {sha(raw): files for _, raw, files in r16}
    if (len({fingerprint for fingerprint, _ in ancestry}) != 64
            or any(expected.get(fingerprint) != files for fingerprint, files in ancestry)):
        raise ValueError('Published R16.1 ancestry is not the exact authenticated R16 after vectors')
    result = (*r16, *r16_1)
    if len({(sha(raw), tuple(sorted(files.items()))) for _, raw, files in result}) != 128:
        raise ValueError('Published targets require 128 distinct after vectors')
    return tuple(result)


def _published_byte_pool(workspace, variants):
    """Cache immutable bytes by an authenticated manifest SHA, not by filename.

    Historical archives are byte sources only. Every accepted byte string must
    match a SHA named by the pinned R16/R16.1 manifests before it enters this pool.
    This avoids repeatedly reconstructing the complete historical upgrade chain.
    """
    workspace = Path(workspace).resolve()
    key = (str(workspace), tuple(sha(raw) for _, raw, _ in variants))
    if key in _PUBLISHED_BYTES:
        return _PUBLISHED_BYTES[key]
    wanted = {fingerprint for _, _, files in variants for fingerprint in files.values()}
    names = {name for _, _, files in variants for name in files}
    pool = {}
    # Frozen source trees are read only; their mutable manifests are not trusted.
    for relative in ('development/0n_studio_r16_1', 'development/0n_studio_r16', 'development/0n_studio_r13_rc1_baseline',
                     'development/0n_studio_r13_1_baseline'):
        base = workspace / relative
        for name in names:
            path = base / safe_name(name)
            if path.is_file() and not path.is_symlink():
                raw = path.read_bytes(); fingerprint = sha(raw)
                if fingerprint in wanted:
                    pool.setdefault(fingerprint, raw)
    archives = (R16_1_ARCHIVE, R16_ARCHIVE, 'deliverables/LION_SOURCE_EDITOR_UPGRADE_R15_2.zip',
        'deliverables/LION_CONTEXT_PANEL_PATCH_R15_1.zip', 'deliverables/LION_FUNCTIONAL_UPGRADE_R15.zip',
        'deliverables/LION_FUNCTIONAL_UPGRADE_R14.zip', 'deliverables/LION_UI_IDENTITY_PATCH_R13_2.zip',
        'deliverables/LION_COMPACT_ACTIONS_PATCH_R13_1.zip', 'deliverables/LION_STUDIO_R13_RC1_UPDATE.zip')
    for relative in archives:
        archive = workspace / relative
        if not archive.is_file():
            continue
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                if item.is_dir():
                    continue
                raw = z.read(item); fingerprint = sha(raw)
                if fingerprint in wanted:
                    pool.setdefault(fingerprint, raw)
        if wanted <= pool.keys():
            break
    missing = wanted - pool.keys()
    if missing:
        raise ValueError('Missing authenticated predecessor bytes: ' + str(len(missing)))
    _PUBLISHED_BYTES[key] = pool
    return pool


def prepare_reconstruction(workspace=WORKSPACE):
    """Authenticate once, then share read-only bytes across isolated test trees."""
    variants = reviewed_variants(workspace)
    return variants, _published_byte_pool(workspace, variants)


def materialize_baseline(label, destination, workspace=WORKSPACE, *, context=None):
    """Reconstruct an exact R16/R16.1 installation and verify every managed hash.

    A context returned by prepare_reconstruction permits parallel tests without
    repeatedly decoding both immutable catalogs. No target tree is shared.
    """
    variants, pool = context if context is not None else prepare_reconstruction(workspace)
    match = next((item for item in variants if item[0] == label), None)
    if match is None:
        raise ValueError('Unknown reviewed R16/R16.1 baseline: ' + label)
    destination = Path(destination)
    for name, fingerprint in match[2].items():
        write(destination / safe_name(name), pool[fingerprint])
    write(destination / 'MANIFEST.json', match[1])
    for name, fingerprint in match[2].items():
        if sha((destination / name).read_bytes()) != fingerprint:
            raise ValueError('Reconstruction mismatch: ' + label + ': ' + name)
    if sha((destination / 'MANIFEST.json').read_bytes()) != sha(match[1]):
        raise ValueError('Reconstruction manifest mismatch: ' + label)
    return destination


def selected(name):
    if name in RELEASE_HELPERS or name.startswith(('docs/legacy-lion/', 'reports/')) and not name.startswith('reports/r16_2/'):
        return False
    if any(p in PROTECTED or p.endswith('.egg-info') or p.startswith('.') for p in name.split('/')):
        return False
    if '.pre-r' in name.casefold() or name in {'uv.lock', 'configs/project-location.json'}:
        return False
    if name.casefold().endswith(('.ps1', '.exe', '.dll', '.pyc', '.pyo', '.zip', '.png', '.pdf', '.sqlite', '.db')):
        return False
    if '/' not in name:
        return name in ROOT_MANAGED or (name.endswith('.py') and not name.startswith('APPLY_'))
    return name.split('/')[0] in MANAGED_ROOTS or name.startswith('reports/r16_2/')


def prepare(source, package, variants, *, test_report=None):
    source, package = Path(source).resolve(), Path(package).absolute()
    if source == package or source.is_relative_to(package) or package.is_relative_to(source):
        raise ValueError('Package staging must be separate from source')
    sources = source_paths(source)
    version = tomllib.loads(required_source(sources, 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    if version != '0.16.2rc1':
        raise ValueError('Candidate must explicitly declare R16.2 version')
    if not variants:
        raise ValueError('Missing reviewed baseline variants')
    helpers = {'APPLY_R16_2.py': required_source(sources, 'APPLY_R16_2.py'),
        'r16_2_install_core.py': required_source(sources, 'tools/r16_2_upgrade/r16_2_install_core.py'),
        'r16_2_runtime_guard.py': required_source(sources, 'tools/r16_2_upgrade/r16_2_runtime_guard.py')}
    source_content = {}
    for name, path in sources.items():
        if selected(name):
            safe_name(name)
            source_content[name] = path.read_bytes()
    before_union = {name for _, _, files in variants for name in files}
    missing = [name for name in before_union if selected(name) and name not in source_content]
    if missing:
        raise ValueError('Missing managed files; deletion upgrades are not supported: ' + ', '.join(sorted(missing)))
    payload = {}
    payload_sources = {}
    for name, raw in source_content.items():
        if any(sha(raw) != files.get(name) for _, _, files in variants):
            try:
                raw.decode('utf-8')
            except UnicodeDecodeError as exc:
                raise ValueError('Non-text delta: ' + name) from exc
            if b'\0' in raw:
                raise ValueError('Binary delta: ' + name)
            # Keep installation instructions at release README.md, while the
            # project's own README remains a separate checked product payload.
            source_name = 'payload/README.md' if name == 'README.md' else name
            write(package / source_name, raw)
            if source_name != name:
                payload_sources[name] = source_name
            payload[name] = sha(raw)
    if not any(name.startswith('src/') for name in payload):
        raise ValueError('R16.2 has no implementation delta')
    receipt = {'schema': 'lion.background-session-fix-receipt/v1', 'release': 'R16.2', 'version': version,
        'status': 'IMPLEMENTED_TEST_RELEASE', 'files': dict(payload),
        'supported_baselines': [v[0] for v in variants], 'workspace_migration': 'NONE_BY_INSTALLER',
        'installer_saas_messages_sent': 0}
    raw = encoded(receipt)
    write(package / RECEIPT, raw)
    payload[RECEIPT] = sha(raw)
    catalog_variants, manifests = [], []
    for label, before_raw, before_files in variants:
        if json.loads(before_raw).get('version') not in {'0.16.0rc1', '0.16.1rc1'}:
            raise ValueError('Unsupported fixture baseline version')
        document = copy.deepcopy(json.loads(before_raw))
        document.update(version=version, files={**before_files, **payload},
            distribution_profile='R16_2_BACKGROUND_SESSION_CORRECTION',
            payload_scope='Prepare the local canonical source catalog, preserve truthful observation, and separate background Node connection from explicit login',
            payload_files=sorted([*payload, 'MANIFEST.json']),
            preserved_historical_untracked_files=True)
        document['applied_upgrades'] = [*document.get('applied_upgrades', []), {'release': 'R16.2', 'receipt': RECEIPT}]
        after_raw = encoded(document)
        name = 'manifests/' + label + '.json'
        write(package / name, after_raw)
        manifests.append(name)
        catalog_variants.append({'id': label, 'before_manifest_sha256': sha(before_raw),
            'before_files': before_files, 'after_manifest_path': name, 'after_manifest_sha256': sha(after_raw)})
    catalog = {'schema': 'lion.background-session-fix-upgrade/v1', 'release': 'R16.2', 'version': version,
        'payload': payload, 'payload_sources': payload_sources, 'variants': catalog_variants}
    write(package / 'PATCH_CATALOG.json', encoded(catalog))
    for name, path in helpers.items():
        write(package / name, path.read_bytes())
    readme = sources.get('docs/R16_2_INSTALL_PL.md')
    if readme is not None:
        write(package / 'README.md', readme.read_bytes().replace(
            b'](R16_2_KOMUNIKACJA_PL.md)', b'](docs/R16_2_KOMUNIKACJA_PL.md)'))
    else:
        write(package / 'README.md', INSTALL_README.encode('utf-8'))
    extra = ['README.md']
    if test_report:
        report = json.loads(Path(test_report).read_text(encoding='utf-8'))
        write(package / 'WYNIK_TESTOW.json', encoded(report))
        extra.append('WYNIK_TESTOW.json')
    product_members = [payload_sources.get(name, name) for name in payload]
    return sorted(set([*product_members, *manifests, *helpers, 'PATCH_CATALOG.json', *extra]))


INSTALL_README = '''# R16.2 - poprawka sesji brokera Node w tle

Rozpakuj ZIP w Downloads, poza projektem. Zatrzymaj run_studio.py w PyCharm oraz natywne okno brokera.
Nie trzeba zamykac wszystkich okien przegladarki. Instalator tylko obserwuje procesy tego projektu.

PLAN (bez zapisu):

    & '.\\.venv\\Scripts\\python.exe' -B .\\APPLY_R16_2.py

APPLY:

    & '.\\.venv\\Scripts\\python.exe' -B .\\APPLY_R16_2.py -Apply

Domyslny cel to .. Inny cel: -Target 'pelna sciezka'.
W razie konfliktu instalator nie nadpisuje zmian. Nie uruchamiaj pliku .py przez powershell.exe -File.
Po instalacji uruchom run_studio.py i odswiez UI Ctrl+F5.

Kopia oryginalnych plikow oraz restore.json powstaja w .lion-upgrade-backups; instalator podaje pelna sciezke.
Przywrocenie kopii po zatrzymaniu Studio:

    & '.\\.venv\\Scripts\\python.exe' -B .\\APPLY_R16_2.py -RollbackBackup 'sciezka kopii' -Apply

Bez -Apply polecenie rollback tylko pokazuje plan. Pozniejsze zmiany plikow zatrzymuja rollback.
Instalator nie kasuje workspace, .git, .venv, results ani nie wysyla wiadomosci do SaaS.
'''


def build(source, package, variants, output, *, test_report=None):
    source, package, output = Path(source).resolve(), Path(package).absolute(), Path(output).absolute()
    if output.is_relative_to(source) or output.is_relative_to(package):
        raise ValueError('Output archive must be outside source and staging')
    members = prepare(source, package, variants, test_report=test_report)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in members:
            raw = (package / name).read_bytes()
            raw.decode('utf-8')
            if b'\0' in raw:
                raise ValueError('Binary release entry: ' + name)
            info = zipfile.ZipInfo(PREFIX + name, date_time=(2026, 10, 20, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            z.writestr(info, raw)
    return {'status': 'PACKAGED', 'path': str(output), 'sha256': sha(output.read_bytes()),
        'bytes': output.stat().st_size, 'entries': len(members),
        'product_files': [n for n in members if n.startswith('src/')],
        'test_files': [n for n in members if n.startswith('tests/')],
        'supported_variants': [v[0] for v in variants]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=ROOT)
    parser.add_argument('--package', type=Path, help='Optional staging directory outside source; system temporary storage is used by default')
    parser.add_argument('--output', type=Path, default=WORKSPACE / 'deliverables/LION_BACKGROUND_SESSION_FIX_R16_2.zip')
    parser.add_argument('--test-report', type=Path)
    args = parser.parse_args(argv)
    if args.package is None:
        with tempfile.TemporaryDirectory(prefix='lion-r16-2-package-') as temp:
            result = build(args.source, Path(temp), reviewed_variants(), args.output, test_report=args.test_report)
    else:
        result = build(args.source, args.package, reviewed_variants(), args.output, test_report=args.test_report)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
