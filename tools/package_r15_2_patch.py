"""Build a cumulative source-only R15.2 patch for exact published R13/R14/R15/R15.1 variants.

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
PREFIX = 'LION_SOURCE_EDITOR_UPGRADE_R15_2/'
RECEIPT = 'SOURCE_EDITOR_UPGRADE_R15_2.json'
RELEASE_HELPERS = {'APPLY_R15_2.py', 'MANIFEST.json', 'PATCH_CATALOG.json', RECEIPT}
MANAGED_ROOTS = {'src', 'tests', 'tools', 'docs', 'specs', 'configs', 'examples', 'data', 'docker'}
ROOT_MANAGED = {'README.md', 'SOURCES.md', 'CHECKPOINT.json', 'SOURCE_COVERAGE.json', 'STUDIO_CONTRACT.md',
    'TEMPORAL_CONTRACT.md', 'pyproject.toml', 'LICENSE', 'LICENSE.txt'}
PROTECTED = {'.git', '.venv', '.idea', 'workspace', 'results', '.lion-upgrade-backups', 'node_modules', '__pycache__'}
R15_1_ARCHIVE = 'deliverables/LION_CONTEXT_PANEL_PATCH_R15_1.zip'
R15_1_SHA256 = '4798a1f09cd088221eac288454b36eb51314d738d3532a7c50a6039bb9d638a9'
R15_1_PREFIX = 'LION_CONTEXT_PANEL_PATCH_R15_1/'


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


def _prior_builder():
    import importlib.util
    spec = importlib.util.spec_from_file_location('r15_2_prior_builder', ROOT / 'tools/package_r15_1_patch.py')
    prior = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(prior)
    return prior


def reviewed_variants(workspace=WORKSPACE):
    """The published R15.1 ZIP, not candidate MANIFEST.json, owns ancestry."""
    archive = Path(workspace) / R15_1_ARCHIVE
    if sha(archive.read_bytes()) != R15_1_SHA256:
        raise ValueError('Published R15.1 archive pin mismatch')
    prior_variants = _prior_builder().reviewed_variants(workspace)
    result = list(prior_variants)
    with zipfile.ZipFile(archive) as z:
        catalog = json.loads(z.read(R15_1_PREFIX + 'PATCH_CATALOG.json'))
        if catalog.get('schema') != 'lion.context-panel-patch/v1' or catalog.get('release') != 'R15.1':
            raise ValueError('Invalid published R15.1 catalog')
        sources = catalog.get('payload_sources', {})
        for name, fingerprint in catalog['payload'].items():
            safe_name(name); source = safe_name(sources.get(name, name))
            if sha(z.read(R15_1_PREFIX + source)) != fingerprint:
                raise ValueError('Published R15.1 payload mismatch: ' + name)
        for item in catalog['variants']:
            before = next((v for v in prior_variants if v[0] == item['id']), None)
            if (before is None or sha(before[1]) != item['before_manifest_sha256']
                    or before[2] != item['before_files']):
                raise ValueError('Published R15.1 prior vector mismatch: ' + item['id'])
            raw = z.read(R15_1_PREFIX + safe_name(item['after_manifest_path']))
            expected = {**item['before_files'], **catalog['payload']}
            manifest = json.loads(raw)
            if (sha(raw) != item['after_manifest_sha256'] or manifest['files'] != expected
                    or manifest.get('version') != '0.15.1rc1'):
                raise ValueError('Published R15.1 after-manifest mismatch: ' + item['id'])
            for name in expected:
                safe_name(name)
            result.append(('R15_1_FROM_' + item['id'], raw, expected))
    unique = {}
    for item in result:
        unique.setdefault((sha(item[1]), tuple(sorted(item[2].items()))), item)
    if not unique:
        raise ValueError('Published R15.1 has no variants')
    return tuple(unique.values())


def materialize_baseline(label, destination, workspace=WORKSPACE):
    """Reconstruct authenticated predecessor bytes for isolated CLI acceptance."""
    workspace, destination = Path(workspace), Path(destination)
    match = next((item for item in reviewed_variants(workspace) if item[0] == label), None)
    if match is None:
        raise ValueError('Unknown reviewed baseline: ' + label)
    _prior_builder().materialize_baseline(label.removeprefix('R15_1_FROM_'), destination, workspace)
    if label.startswith('R15_1_FROM_'):
        with zipfile.ZipFile(workspace / R15_1_ARCHIVE) as z:
            catalog = json.loads(z.read(R15_1_PREFIX + 'PATCH_CATALOG.json'))
            for name in catalog['payload']:
                write(destination / safe_name(name), z.read(R15_1_PREFIX + catalog.get('payload_sources', {}).get(name, name)))
    write(destination / 'MANIFEST.json', match[1])
    for name, fingerprint in match[2].items():
        if sha((destination / name).read_bytes()) != fingerprint:
            raise ValueError('Reconstruction mismatch: ' + label + ': ' + name)
    return destination


def selected(name):
    if name in RELEASE_HELPERS or name.startswith(('docs/legacy-lion/', 'reports/')) and not name.startswith('reports/r15_2/'):
        return False
    if any(p in PROTECTED or p.endswith('.egg-info') or p.startswith('.') for p in name.split('/')):
        return False
    if '.pre-r' in name.casefold() or name in {'uv.lock', 'configs/project-location.json'}:
        return False
    if name.casefold().endswith(('.ps1', '.exe', '.dll', '.pyc', '.pyo', '.zip', '.png', '.pdf', '.sqlite', '.db')):
        return False
    if '/' not in name:
        return name in ROOT_MANAGED or (name.endswith('.py') and not name.startswith('APPLY_'))
    return name.split('/')[0] in MANAGED_ROOTS or name.startswith('reports/r15_2/')


def prepare(source, package, variants, *, test_report=None):
    source, package = Path(source).resolve(), Path(package).absolute()
    if source == package or source.is_relative_to(package) or package.is_relative_to(source):
        raise ValueError('Package staging must be separate from source')
    sources = source_paths(source)
    version = tomllib.loads(required_source(sources, 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']
    if version != '0.15.2rc1':
        raise ValueError('Candidate must explicitly declare R15.2 version')
    if not variants:
        raise ValueError('Missing reviewed baseline variants')
    helpers = {'APPLY_R15_2.py': required_source(sources, 'APPLY_R15_2.py'),
        'r15_2_install_core.py': required_source(sources, 'tools/r15_2_upgrade/r15_2_install_core.py'),
        'r15_2_runtime_guard.py': required_source(sources, 'tools/r15_2_upgrade/r15_2_runtime_guard.py')}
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
        raise ValueError('R15.2 has no implementation delta')
    receipt = {'schema': 'lion.source-editor-upgrade-receipt/v1', 'release': 'R15.2', 'version': version,
        'status': 'IMPLEMENTED_TEST_RELEASE', 'files': dict(payload),
        'supported_baselines': [v[0] for v in variants], 'workspace_migration': 'NONE_BY_INSTALLER',
        'installer_saas_messages_sent': 0}
    raw = encoded(receipt)
    write(package / RECEIPT, raw)
    payload[RECEIPT] = sha(raw)
    catalog_variants, manifests = [], []
    for label, before_raw, before_files in variants:
        if json.loads(before_raw).get('version') not in {'0.13.0rc1', '0.14.0rc1', '0.15.0rc1', '0.15.1rc1'}:
            raise ValueError('Unsupported fixture baseline version')
        document = copy.deepcopy(json.loads(before_raw))
        document.update(version=version, files={**before_files, **payload},
            distribution_profile='CUMULATIVE_R15_2_SOURCE_EDITOR_UPGRADE',
            payload_scope='Integrated source editor workbench, synchronized logical line numbers, source structure navigation and interactive artifact relationships',
            payload_files=sorted([*payload, 'MANIFEST.json']),
            preserved_historical_untracked_files=True)
        document['applied_upgrades'] = [*document.get('applied_upgrades', []), {'release': 'R15.2', 'receipt': RECEIPT}]
        after_raw = encoded(document)
        name = 'manifests/' + label + '.json'
        write(package / name, after_raw)
        manifests.append(name)
        catalog_variants.append({'id': label, 'before_manifest_sha256': sha(before_raw),
            'before_files': before_files, 'after_manifest_path': name, 'after_manifest_sha256': sha(after_raw)})
    catalog = {'schema': 'lion.source-editor-upgrade/v1', 'release': 'R15.2', 'version': version,
        'payload': payload, 'payload_sources': payload_sources, 'variants': catalog_variants}
    write(package / 'PATCH_CATALOG.json', encoded(catalog))
    for name, path in helpers.items():
        write(package / name, path.read_bytes())
    readme = sources.get('docs/R15_2_INSTALL_PL.md')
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


INSTALL_README = '''# R15.2 - edytor zrodel 0!n do dalszych testow

Rozpakuj ZIP w Downloads, poza projektem. Zatrzymaj run_studio.py w PyCharm oraz natywne okno brokera.
Nie trzeba zamykac wszystkich okien przegladarki. Instalator tylko obserwuje procesy tego projektu.

PLAN (bez zapisu):

    & '.\\.venv\\Scripts\\python.exe' -B .\\APPLY_R15_2.py

APPLY:

    & '.\\.venv\\Scripts\\python.exe' -B .\\APPLY_R15_2.py -Apply

Domyslny cel to .. Inny cel: -Target 'pelna sciezka'.
W razie konfliktu instalator nie nadpisuje zmian. Nie uruchamiaj pliku .py przez powershell.exe -File.
Po instalacji uruchom run_studio.py i odswiez UI Ctrl+F5.

Kopia oryginalnych plikow oraz restore.json powstaja w .lion-upgrade-backups; instalator podaje pelna sciezke.
Przywrocenie kopii po zatrzymaniu Studio:

    & '.\\.venv\\Scripts\\python.exe' -B .\\APPLY_R15_2.py -RollbackBackup 'sciezka kopii' -Apply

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
    parser.add_argument('--package', type=Path, default=WORKSPACE / 'development/0n_source_editor_upgrade_r15_2')
    parser.add_argument('--output', type=Path, default=WORKSPACE / 'deliverables/LION_SOURCE_EDITOR_UPGRADE_R15_2.zip')
    parser.add_argument('--test-report', type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(build(args.source, args.package, reviewed_variants(), args.output, test_report=args.test_report), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
