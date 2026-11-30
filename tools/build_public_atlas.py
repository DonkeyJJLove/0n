"""Build the bundled public architecture example from the offline geometry package."""
import ast
import gzip
import hashlib
import json
from pathlib import Path
import sys

PACKAGE = Path("src/lion_polyhedral")
MODULES = ("__init__", "demo", "evidence", "evolution", "model", "protocol")
RESOURCE = Path("src/lion_studio/data/ai_platform_architecture.public.json.gz")
REPO = "studio"
CATALOG = "0n-public-geometry-v1"


def public_catalog(root):
    nodes = []
    relations = []
    files = {name: (PACKAGE / (name + ".py")).as_posix() for name in MODULES}

    def node(kind, name, path, parent, *, symbol="", span=None, role="", metadata=None):
        identity = "repo:studio" if kind == "repository" else kind + ":" + path + ("#" + symbol if symbol else "")
        source = {"repo_id": REPO, "path": path, "status": "PUBLIC_SAMPLE"}
        if span:
            source.update(line_start=span.lineno, line_end=span.end_lineno)
        nodes.append({"id": identity, "kind": kind, "name": name, "path": path, "parent_id": parent,
                      "repository_id": REPO, "layer_ids": ["implementation"], "source": source,
                      "semantic": {"role": role, "qualification": "STATIC_SOURCE"},
                      "metadata": metadata or {}})
        return identity

    def declaration(item, path, parent, enclosing=""):
        name = item.name
        qual = (enclosing + "." if enclosing else "") + name
        if isinstance(item, ast.ClassDef):
            identity = node("class", name, path, parent, symbol=qual, span=item)
            for child in item.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    declaration(child, path, identity, qual)
        else:
            args = item.args
            params = [*args.posonlyargs, *args.args, *args.kwonlyargs]
            if args.vararg:
                params.append(args.vararg)
            if args.kwarg:
                params.append(args.kwarg)
            def annotation(expr):
                return expr.id if isinstance(expr, ast.Name) else None
            metadata = {"signature_contract": {"kind": "callable", "default_values": "OMITTED",
                        "parameters": [{"name": p.arg, "annotation": annotation(p.annotation)} for p in params],
                        "returns": annotation(item.returns)}}
            node("method" if enclosing else "function", name, path, parent, symbol=qual, span=item, metadata=metadata)

    repo_id = node("repository", "0!n", "", None, role="Wybrany pakiet modelowania geometrycznego.")
    src_id = node("directory", "src", "src", repo_id)
    pkg_id = node("directory", "lion_polyhedral", PACKAGE.as_posix(), src_id)
    for name, path in files.items():
        data = (root / path).read_bytes()
        file_id = node("file", name + ".py", path, pkg_id)
        nodes[-1]["source"]["sha256"] = hashlib.sha256(data).hexdigest()
        tree = ast.parse(data, filename=path)
        for item in tree.body:
            if isinstance(item, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                declaration(item, path, file_id)
            if isinstance(item, ast.ImportFrom) and item.level == 1 and item.module in files:
                target = files[item.module]
                relations.append({"id": f"import:{name}:{item.module}:{item.lineno}", "kind": "IMPORTS",
                                  "source": file_id, "target": "file:" + target,
                                  "evidence": {"path": path, "line": item.lineno}, "qualification": "STATIC_IMPORT",
                                  "metadata": {"runtime_observed": False}})
    return {"schema": "lion.architecture/v1", "catalog_id": CATALOG, "name": "0!n · Geometria i protokół",
            "revision": 0, "repositories": [{"id": REPO, "name": "0!n", "status": "PUBLIC_SAMPLE"}],
            "layers": [{"id": "implementation", "name": "Model i protokół", "dimension": "source_role"}],
            "nodes": nodes, "relations": relations, "processes": [],
            "sources": [{"id": "geometry-package", "kind": "PUBLIC_SOURCE", "path": PACKAGE.as_posix()}],
            "coverage": {"status": "SELECTED_PUBLIC_PACKAGE", "distribution_scope": "PUBLIC_GEOMETRY_SAMPLE",
                         "files": len(files), "files_by_repository": {REPO: len(files)}, "live_observation": False,
                         "complete_dynamic_dependency_closure": False, "missing_relation_endpoints": []}}


def archive(root):
    raw = (json.dumps(public_catalog(root), ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
    return gzip.compress(raw, compresslevel=9, mtime=0)


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    path = Path(sys.argv[2]) if len(sys.argv) > 2 else root / RESOURCE
    path.write_bytes(archive(root))
