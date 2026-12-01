"""Build a cumulative source-only R15 upgrade for exact published R13 and R14 variants.

Reads frozen baselines and published archives; never edits the candidate source.
"""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from pathlib import Path
import shutil
import tomllib
import zipfile

if __name__ == "__main__" and not __package__:
    from package_studio import required_source, source_paths
else:
    from tools.package_studio import required_source, source_paths

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parents[1]
PREFIX = 'LION_FUNCTIONAL_UPGRADE_R15/'
RECEIPT = 'FUNCTIONAL_UPGRADE_R15.json'
RELEASE_HELPERS = {'APPLY_R15.py', 'MANIFEST.json', 'PATCH_CATALOG.json', RECEIPT}
MANAGED_ROOTS = {'src', 'tests', 'tools', 'docs', 'specs', 'configs', 'examples', 'data', 'docker'}
ROOT_MANAGED = {'README.md', 'SOURCES.md', 'CHECKPOINT.json', 'SOURCE_COVERAGE.json', 'STUDIO_CONTRACT.md',
    'TEMPORAL_CONTRACT.md', 'pyproject.toml', 'LICENSE', 'LICENSE.txt'}
PROTECTED = {'.git', '.venv', '.idea', 'workspace', 'results', '.lion-upgrade-backups', 'node_modules', '__pycache__'}
PUBLISHED = (
    ('R13_RC1', 'development/0n_studio_r13_rc1_baseline', 'deliverables/LION_STUDIO_R13_RC1_UPDATE.zip',
     '9eb595b3229c6b5942ee884674dffe68ef4f0f723f8635d5cb19ecbc322369e5', 'LION_R13_RC1/MANIFEST.json',
     '4225baa5c79e64fffa93a45f3425ca7b295a1b98f425fdb36593c62feb8e937b'),
    ('R13_1', 'development/0n_studio_r13_1_baseline', 'deliverables/LION_COMPACT_ACTIONS_PATCH_R13_1.zip',
     '82772afa7fa999cd05ad2088ff53d37434b7594e8e2135388405860503fa7827', 'LION_COMPACT_ACTIONS_PATCH_R13_1/manifests/R13_RC1.json',
     '88b2e0d8392f1a00885471ed2412b8fb53cb202b7f15c4963c3c14e906641dec'),
)
UI2_ARCHIVE = 'deliverables/LION_UI_IDENTITY_PATCH_R13_2.zip'
UI2_SHA256 = '950d390b83db3281b4996572d508073a4a1178e248888ed3acceb0cff6ca43ca'
UI2_PREFIX = 'LION_UI_IDENTITY_PATCH_R13_2/'
R14_ARCHIVE = 'deliverables/LION_FUNCTIONAL_UPGRADE_R14.zip'
R14_SHA256 = '39bfc477136c0894fb43c349ea0f3c17446650fd9e6df7e2e1caf0314ae8be07'
R14_PREFIX = 'LION_FUNCTIONAL_UPGRADE_R14/'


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
        or re.search(r'[\\:<>"|?*\x00-\x1f]', p) for p in name.split('/')):
        raise ValueError('Unsafe package path: ' + str(name))
    if any(p.casefold() in PROTECTED or p.endswith('.egg-info') for p in name.split('/')):
        raise ValueError('Private or generated package path: ' + name)
    return name


def reviewed_variants(workspace=WORKSPACE):
    workspace = Path(workspace)
    result = []
    for label, directory, archive, archive_sha, member, manifest_sha in PUBLISHED:
        baseline = workspace / directory
        raw = (baseline / 'MANIFEST.json').read_bytes()
        archive_path = workspace / archive
        if sha(raw) != manifest_sha or sha(archive_path.read_bytes()) != archive_sha:
            raise ValueError('Published baseline pin mismatch: ' + label)
        with zipfile.ZipFile(archive_path) as z:
            if z.read(member) != raw:
                raise ValueError('Published manifest differs: ' + label)
        document = json.loads(raw)
        for name, fingerprint in document['files'].items():
            safe_name(name)
            path = baseline / name
            if path.is_symlink() or not path.is_file() or sha(path.read_bytes()) != fingerprint:
                raise ValueError('Frozen baseline mismatch: ' + label + ': ' + name)
        result.append((label, raw, document['files']))
    archive_path = workspace / UI2_ARCHIVE
    if sha(archive_path.read_bytes()) != UI2_SHA256:
        raise ValueError('Published R13.2 archive pin mismatch')
    with zipfile.ZipFile(archive_path) as z:
        catalog = json.loads(z.read(UI2_PREFIX + 'PATCH_CATALOG.json'))
        for name, fingerprint in catalog['payload'].items():
            if sha(z.read(UI2_PREFIX + name)) != fingerprint:
                raise ValueError('Published R13.2 payload mismatch: ' + name)
        for item in catalog['variants']:
            before = next(v for v in result if v[0] == item['id'])
            if sha(before[1]) != item['before_manifest_sha256'] or before[2] != item['before_files']:
                raise ValueError('R13.2 prior vector mismatch')
            raw = z.read(UI2_PREFIX + item['patched_manifest_path'])
            expected = {**before[2], **catalog['payload']}
            if sha(raw) != item['patched_manifest_sha256'] or json.loads(raw)['files'] != expected:
                raise ValueError('R13.2 post-install vector mismatch')
            result.append(('R13_2_FROM_' + item['id'], raw, expected))
    archive_path = workspace / R14_ARCHIVE
    if sha(archive_path.read_bytes()) != R14_SHA256:
        raise ValueError('Published R14 archive pin mismatch')
    with zipfile.ZipFile(archive_path) as z:
        catalog = json.loads(z.read(R14_PREFIX + 'PATCH_CATALOG.json'))
        sources = catalog.get('payload_sources', {})
        for name, fingerprint in catalog['payload'].items():
            safe_name(name)
            if sha(z.read(R14_PREFIX + sources.get(name, name))) != fingerprint:
                raise ValueError('Published R14 payload mismatch: ' + name)
        for item in catalog['variants']:
            before = next(v for v in result if v[0] == item['id'])
            if sha(before[1]) != item['before_manifest_sha256'] or before[2] != item['before_files']:
                raise ValueError('R14 prior vector mismatch: ' + item['id'])
            raw = z.read(R14_PREFIX + item['after_manifest_path'])
            expected = {**before[2], **catalog['payload']}
            if sha(raw) != item['after_manifest_sha256'] or json.loads(raw)['files'] != expected:
                raise ValueError('R14 post-install vector mismatch: ' + item['id'])
            result.append(('R14_FROM_' + item['id'], raw, expected))
    # Equal vectors with distinct manifests remain distinct installations.
    # An exact (manifest, vector) duplicate has no additional compatibility value.
    unique = {}
    for item in result:
        key = (sha(item[1]), tuple(sorted(item[2].items())))
        unique.setdefault(key, item)
    return tuple(unique.values())


def materialize_baseline(label, destination, workspace=WORKSPACE):
    """Reconstruct only authenticated published bytes for archive acceptance."""
    workspace, destination = Path(workspace), Path(destination)
    variants = reviewed_variants(workspace)
    match = next((item for item in variants if item[0] == label), None)
    if match is None:
        raise ValueError('Unknown reviewed baseline: ' + label)
    prior_label = label.removeprefix('R14_FROM_')
    base_label = prior_label.removeprefix('R13_2_FROM_')
    baseline = workspace / next(item[1] for item in PUBLISHED if item[0] == base_label)
    for name in json.loads((baseline / 'MANIFEST.json').read_bytes())['files']:
        write(destination / safe_name(name), (baseline / name).read_bytes())
    if prior_label.startswith('R13_2_FROM_'):
        with zipfile.ZipFile(workspace / UI2_ARCHIVE) as z:
            catalog = json.loads(z.read(UI2_PREFIX + 'PATCH_CATALOG.json'))
            for name in catalog['payload']:
                write(destination / safe_name(name), z.read(UI2_PREFIX + catalog.get('payload_sources', {}).get(name, name)))
    if label.startswith('R14_FROM_'):
        with zipfile.ZipFile(workspace / R14_ARCHIVE) as z:
            catalog = json.loads(z.read(R14_PREFIX + 'PATCH_CATALOG.json'))
            for name in catalog['payload']:
                write(destination / safe_name(name), z.read(R14_PREFIX + catalog.get('payload_sources', {}).get(name, name)))
    write(destination / 'MANIFEST.json', match[1])
    for name, fingerprint in match[2].items():
        if sha((destination / name).read_bytes()) != fingerprint:
            raise ValueError('Reconstruction mismatch: ' + label + ': ' + name)
    return destination


def selected(name):
    if name in RELEASE_HELPERS or name.startswith(('docs/legacy-lion/', 'reports/')) and not name.startswith('reports/r15/'):
        return False
    if any(p in PROTECTED or p.endswith('.egg-info') or p.startswith('.') for p in name.split('/')):
        return False
    if '.pre-r' in name.casefold() or name in {'uv.lock', 'configs/project-location.json'}:
        return False
    if name.casefold().endswith(('.ps1', '.exe', '.dll', '.pyc', '.pyo', '.zip', '.png', '.pdf', '.sqlite', '.db')):
        return False
    if '/' not in name:
        return name in ROOT_MANAGED or (name.endswith('.py') and not name.startswith('APPLY_'))
    return name.split('/')[0] in MANAGED_ROOTS or name.startswith('reports/r15/')


def prepare(source, package, variants, *, test_report=None):
    source, package = Path(source).resolve(), Path(package).absolute()
    if source == package or source.is_relative_to(package) or package.is_relative_to(source):
        raise ValueError('Package staging must be separate from source')
    sources = source_paths(source)
    version = tomllib.loads(required_source(sources, 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    if not version.startswith('0.15.'):
        raise ValueError('Candidate must explicitly declare R15 version')
    if not variants:
        raise ValueError('Missing reviewed baseline variants')
    helpers = {'APPLY_R15.py': required_source(sources, 'APPLY_R15.py'),
        'r15_install_core.py': required_source(sources, 'tools/r15_upgrade/r15_install_core.py'),
        'r15_runtime_guard.py': required_source(sources, 'tools/r15_upgrade/r15_runtime_guard.py')}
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
        raise ValueError('R15 has no implementation delta')
    receipt = {'schema': 'lion.functional-upgrade-receipt/v1', 'release': 'R15', 'version': version,
        'status': 'IMPLEMENTED_TEST_RELEASE', 'files': dict(payload),
        'supported_baselines': [v[0] for v in variants], 'workspace_migration': 'NONE_BY_INSTALLER',
        'installer_saas_messages_sent': 0}
    raw = encoded(receipt)
    write(package / RECEIPT, raw)
    payload[RECEIPT] = sha(raw)
    catalog_variants, manifests = [], []
    for label, before_raw, before_files in variants:
        if json.loads(before_raw).get('version') not in {'0.13.0rc1', '0.14.0rc1'}:
            raise ValueError('Unsupported fixture baseline version')
        document = copy.deepcopy(json.loads(before_raw))
        document.update(version=version, files={**before_files, **payload},
            distribution_profile='CUMULATIVE_R15_SOURCE_UPGRADE',
            payload_scope='Artifact-centric functional analysis and described catalog, compatibility triggers and tasks, future generation modeling, selected artifact communication context, scene relation picking and manipulation',
            payload_files=sorted([*payload, 'MANIFEST.json']),
            preserved_historical_untracked_files=True)
        document['applied_upgrades'] = [*document.get('applied_upgrades', []), {'release': 'R15', 'receipt': RECEIPT}]
        after_raw = encoded(document)
        name = 'manifests/' + label + '.json'
        write(package / name, after_raw)
        manifests.append(name)
        catalog_variants.append({'id': label, 'before_manifest_sha256': sha(before_raw),
            'before_files': before_files, 'after_manifest_path': name, 'after_manifest_sha256': sha(after_raw)})
    catalog = {'schema': 'lion.functional-upgrade/v1', 'release': 'R15', 'version': version,
        'payload': payload, 'payload_sources': payload_sources, 'variants': catalog_variants}
    write(package / 'PATCH_CATALOG.json', encoded(catalog))
    for name, path in helpers.items():
        write(package / name, path.read_bytes())
    readme = sources.get('docs/R15_INSTALL_PL.md')
    if readme is not None:
        write(package / 'README.md', readme.read_bytes())
    else:
        write(package / 'README.md', INSTALL_README.encode('utf-8'))
    extra = ['README.md']
    if test_report:
        report = json.loads(Path(test_report).read_text(encoding='utf-8'))
        write(package / 'WYNIK_TESTOW.json', encoded(report))
        extra.append('WYNIK_TESTOW.json')
    product_members = [payload_sources.get(name, name) for name in payload]
    return sorted(set([*product_members, *manifests, *helpers, 'PATCH_CATALOG.json', *extra]))


INSTALL_README = '''# R15 - upgrade kodu 0!n do dalszych testow

Rozpakuj ZIP w Downloads, poza projektem. Zatrzymaj run_studio.py w PyCharm oraz natywne okno brokera.
Nie trzeba zamykac wszystkich okien przegladarki. Instalator tylko obserwuje procesy tego projektu.

PLAN (bez zapisu):

    & '.\\.venv\\Scripts\\python.exe' -B .\\APPLY_R15.py

APPLY:

    & '.\\.venv\\Scripts\\python.exe' -B .\\APPLY_R15.py -Apply

Domyslny cel to .. Inny cel: -Target 'pelna sciezka'.
W razie konfliktu instalator nie nadpisuje zmian. Nie uruchamiaj pliku .py przez powershell.exe -File.
Po instalacji uruchom run_studio.py i odswiez UI Ctrl+F5.

Kopia oryginalnych plikow oraz restore.json powstaja w .lion-upgrade-backups; instalator podaje pelna sciezke.
Przywrocenie kopii po zatrzymaniu Studio:

    & '.\\.venv\\Scripts\\python.exe' -B .\\APPLY_R15.py -RollbackBackup 'sciezka kopii' -Apply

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
            info = zipfile.ZipInfo(PREFIX + name, date_time=(2026, 10, 19, 0, 0, 0))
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
    parser.add_argument('--package', type=Path, default=WORKSPACE / 'development/0n_functional_upgrade_r15')
    parser.add_argument('--output', type=Path, default=WORKSPACE / 'deliverables/LION_FUNCTIONAL_UPGRADE_R15.zip')
    parser.add_argument('--test-report', type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(build(args.source, args.package, reviewed_variants(), args.output, test_report=args.test_report), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
