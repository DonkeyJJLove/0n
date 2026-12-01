"""List the committed tree, hash its contents, and describe each tracked path."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys


SCHEMA = "0n.repository-inventory/v1"
PURPOSES = {
    "repository": "Konfiguracja repozytorium i narzędzi Git",
    "packaging": "Budowanie i instalacja dystrybucji Studio",
    "entrypoint": "Polecenie uruchomienia, obsługi lub sprawdzenia Studio",
    "checkpoint": "Stan odniesienia wydania Studio",
    "configuration": "Konfiguracja dystrybucji i usług",
    "container": "Budowanie i uruchamianie kontenera usługi",
    "example": "Przykładowe dane, modele lub żądania do odtworzenia działania",
    "contract": "Kontrakt, schemat lub specyfikacja projektu",
    "source": "Implementacja modułu Studio",
    "engine": "Implementacja modelu geometrycznego, ewolucji lub protokołu",
    "web": "Interfejs przeglądarkowy Studio",
    "runtime-data": "Dane dostarczane z aplikacją",
    "vendor": "Dołączona zależność lub zapis jej pochodzenia",
    "operator": "Narzędzia obsługi instalacji Windows",
    "tool": "Narzędzie rozwoju, integracji lub utrzymania Studio",
    "release-tool": "Wersjonowane narzędzie lub profil towarzyszący wydaniu",
    "test": "Test regresji lub obsługa zestawu testów",
    "fixture": "Dane lub przebieg używany w teście",
    "documentation": "Dokumentacja i opis projektu",
    "handbook": "Podręcznik operatora i zespołu utrzymania",
    "source-index": "Indeks implementacji i deklaracji HTTP lub jego generator",
    "knowledge": "Materiały wiedzy i kontekstu dla agentów",
    "release-doc": "Dokumentacja oznaczonego wydania",
    "release-manifest": "Zachowany manifest, kontrakt lub wymagania wydania",
    "release-installer": "Instalator lub narzędzie odtworzenia wydania",
    "release-packaging": "Budowanie pakietu konkretnego wydania",
    "archive": "Dokumentacja lub zasób archiwalny",
    "local-state": "Lokalny stan roboczy lub produkt uruchomienia śledzony przez Git",
    "unclassified": "Ścieżka wymaga przypisania odpowiedzialności",
}

# More specific prefixes precede their parent directories.
PREFIX_ROLES = (
    (".github", "repository"),
    ("archive/releases/manifests", "release-manifest"),
    ("archive/releases/installers", "release-installer"),
    ("archive", "archive"),
    ("src/lion_studio/_vendor", "vendor"),
    ("src/lion_studio/web", "web"),
    ("src/lion_studio/data", "runtime-data"),
    ("src/lion_studio", "source"),
    ("src/lion_polyhedral", "engine"),
    ("configs", "configuration"),
    ("data", "runtime-data"),
    ("docker", "container"),
    ("examples", "example"),
    ("specs", "contract"),
    ("tests/fixtures", "fixture"),
    ("tests", "test"),
    ("docs/podrecznik", "handbook"),
    ("docs/knowledge", "knowledge"),
    ("docs/model/examples", "example"),
    ("docs/model/schemas", "contract"),
    ("docs", "documentation"),
    ("tools", "tool"),
    ("windows", "operator"),
)
ROOT_ROLES = {
    ".gitignore": "repository", ".gitattributes": "repository", ".gitmodules": "repository",
    ".editorconfig": "repository", ".dockerignore": "packaging",
    "pyproject.toml": "packaging", "MANIFEST.in": "packaging",
    "README.md": "documentation", "SOURCES.md": "documentation",
    "STUDIO_CONTRACT.md": "contract", "TEMPORAL_CONTRACT.md": "contract",
    "CHECKPOINT.json": "checkpoint", "MANIFEST.json": "release-manifest",
    "install_upgrade.py": "release-installer", "START_0N.ps1": "entrypoint",
    "meta_sbom_control.py": "entrypoint", "studio_control.py": "entrypoint",
    "r24_conversations.py": "entrypoint", "run_broker.py": "entrypoint",
    "run_checks.py": "entrypoint", "run_core.py": "entrypoint",
    "run_demo.py": "entrypoint", "run_studio.py": "entrypoint",
    "docs/podrecznik/indeks-zrodel-api.json": "source-index",
    "docs/podrecznik/generuj_indeks.py": "source-index",
}


def classify(path):
    item = PurePosixPath(path)
    if (item.parts[0] in {".venv", "workspace", ".idea", "build", "dist"}
            or "__pycache__" in item.parts or item.suffix in {".pyc", ".pyo"}):
        return "local-state"
    if path in ROOT_ROLES:
        return ROOT_ROLES[path]
    if len(item.parts) == 1:
        if re.fullmatch(r"(?:LICEN[CS]E|COPYING|NOTICE)(?:[.\-].+)?", path):
            return "repository"
        if path in {"CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md", "CODE_OF_CONDUCT.md", "AGENTS.md"}:
            return "documentation"
        if re.fullmatch(r"APPLY_R[0-9][A-Za-z0-9_]*\.(?:ps1|py)", path):
            return "release-installer"
        if re.fullmatch(r"[A-Z][A-Z0-9_]*_R[0-9][A-Z0-9_]*\.json", path):
            return "release-manifest"
    if item.parent == PurePosixPath("docs") and re.search(r"(?:^|_)R\d+", item.name):
        return "release-doc"
    if item.parts[0] == "tools" and len(item.parts) > 1:
        if item.name.startswith("package_r"):
            return "release-packaging"
        if re.fullmatch(r"r\d+(?:_\d+)*_upgrade", item.parts[1]):
            return "release-installer"
        if "tests" in item.parts or item.name.startswith("test_"):
            return "test"
        if re.search(r"(?:^|[_-])r\d+(?:[_\d]*)(?:[._-]|$)", path, re.IGNORECASE):
            return "release-tool"
    for prefix, role in PREFIX_ROLES:
        if path.startswith(prefix + "/"):
            return role
    return "unclassified"


def git(root, *args):
    return ["git", "--no-replace-objects", "-C", str(root), *args]


def contents_digest(reader, oid, size, algorithm):
    """Read exactly one Git object without passing repository-controlled paths to Git."""
    reader.stdin.write(oid.encode("ascii") + b"\n")
    reader.stdin.flush()
    header = reader.stdout.readline().strip().split()
    if header != [oid.encode(), b"blob", str(size).encode()]:
        raise ValueError(f"Niezgodny nagłówek obiektu Git {oid}")
    content = hashlib.sha256()
    object_hash = hashlib.new(algorithm, f"blob {size}\0".encode())
    remaining = size
    while remaining:
        block = reader.stdout.read(min(remaining, 1024 * 1024))
        if not block:
            raise ValueError(f"Niekompletny obiekt Git {oid}")
        content.update(block)
        object_hash.update(block)
        remaining -= len(block)
    if reader.stdout.read(1) != b"\n" or object_hash.hexdigest() != oid:
        raise ValueError(f"Niezgodna treść obiektu Git {oid}")
    return content.hexdigest()


def inventory(root, revision):
    def resolve(spec):
        return subprocess.check_output(git(root, "rev-parse", "--verify", "--end-of-options", spec)).decode().strip()

    commit = resolve(revision + "^{commit}")
    tree = resolve(commit + "^{tree}")
    algorithm = subprocess.check_output(git(root, "rev-parse", "--show-object-format")).decode().strip()
    listing = subprocess.check_output(git(root, "ls-tree", "-r", "-l", "-z", "--full-tree", tree))
    files = []
    hashes = {}
    counts = Counter()
    with subprocess.Popen(git(root, "cat-file", "--batch"), stdin=subprocess.PIPE, stdout=subprocess.PIPE) as reader:
        try:
            for entry in listing.split(b"\0"):
                if not entry:
                    continue
                metadata, name = entry.split(b"\t", 1)
                mode, kind, oid, length = metadata.decode("ascii").split()
                path = name.decode("utf-8", "surrogateescape")
                role = classify(path)
                row = {"path": path, "role": role, "mode": mode, "type": kind, "git_oid": oid}
                # A gitlink identifies a separate repository commit. Its bytes belong to that repository.
                if kind == "blob":
                    size = int(length)
                    if oid not in hashes:
                        hashes[oid] = contents_digest(reader, oid, size, algorithm)
                    row.update(bytes=size, sha256=hashes[oid])
                elif kind != "commit" or mode != "160000":
                    raise ValueError(f"Nieobsługiwany typ obiektu Git {mode} {kind}")
                files.append(row)
                counts[role] += 1
        finally:
            reader.stdin.close()
        if reader.wait() != 0:
            raise RuntimeError("Nie udało się odczytać obiektów Git")
    return {"schema": SCHEMA, "commit": commit, "tree": tree, "git_object_format": algorithm,
            "count": len(files), "blob_bytes": sum(row.get("bytes", 0) for row in files),
            "roles": {role: {"count": counts[role], "purpose": PURPOSES[role]} for role in sorted(counts)},
            "unclassified": [row["path"] for row in files if row["role"] == "unclassified"],
            "local_state": [row["path"] for row in files if row["role"] == "local-state"],
            "loose_release_files": [row["path"] for row in files if "/" not in row["path"] and
                                    (row["path"].startswith("APPLY_R") or row["role"] == "release-manifest")],
            "files": files}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Katalog repozytorium Git")
    parser.add_argument("--ref", default="HEAD", help="Rewizja Git, domyślnie HEAD")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--output", type=Path, help="Zapisz pełny raport JSON")
    action.add_argument("--verify", type=Path, help="Porównaj zapisany raport z podaną rewizją")
    action.add_argument("--summary", action="store_true", help="Wyświetl zbiorczy wynik JSON")
    action.add_argument("--check", action="store_true", help="Sprawdź przypisanie ról i czystość drzewa")
    args = parser.parse_args(argv)
    report = inventory(args.root, args.ref)
    if args.verify:
        if report != json.loads(args.verify.read_bytes()):
            print(f"Raport różni się od drzewa {report['commit']}", file=sys.stderr)
            return 1
        print(f"Potwierdzono {report['count']} ścieżek w {report['commit']}")
    else:
        if args.summary or args.check:
            del report["files"]
        data = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8", "backslashreplace")
        if args.output:
            args.output.write_bytes(data)
        else:
            sys.stdout.buffer.write(data)
    if args.check and (report["unclassified"] or report["local_state"] or report["loose_release_files"]):
        print("Przypisz nieznanym plikom rolę w narzędziu inwentarza. Sprawdź kwalifikację lokalnych "
              "danych oraz położenie plików wydania wymienionych w raporcie.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
