"""Statyczny indeks dystrybucji Studio. Użycie: python generuj_indeks.py KORZEŃ [WYNIK.json]."""
from __future__ import annotations

import ast
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def strings(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return [v for element in node.elts for v in strings(element)]
    return []


def routes(trees):
    rows = {}

    def add(method, path, source, symbol, n):
        if not path.startswith("/api/") or path.endswith("/"):
            return
        rows.setdefault((path, method), set()).add((source, symbol, n))

    for source, tree in trees.items():
        module = Path(source).stem
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef):
                continue
            name = fn.name
            if module == "server":
                method = {"do_GET": "GET", "do_POST": "POST"}.get(name)
                if name.endswith(("_get", "_post")):
                    method = name.rsplit("_", 1)[1].upper()
                if name == "self_model_operation":
                    method = "BOTH"
                prefix = "/api/" + {
                    "registry_get": "registry", "registry_post": "registry",
                    "do_POST": "holomosaic", "self_model_operation": "self-model"
                }.get(name, "") + "/"
            elif module == "control_plane" and name in {"get", "post"}:
                method, prefix = name.upper(), "/api/runtime/conversations/"
            elif module in {"communication_devices", "help_service", "branch_development",
                            "artifact_analysis", "development_history"} and name in {"get_api", "post_api"}:
                method = name.split("_")[0].upper()
                prefix = "/api/" + {"communication_devices": "devices", "help_service": "help"}.get(module, "development") + "/"
            elif module == "problem_solving" and name == "api":
                method, prefix = "POST", "/api/development/problem/"
            else:
                continue
            if not method:
                continue

            for node in ast.walk(fn):
                if isinstance(node, ast.If):
                    for cond in ast.walk(node.test):
                        if not isinstance(cond, ast.Compare) or len(cond.ops) != 1:
                            continue
                        test = cond.ops[0]
                        field = ast.unparse(cond.left)
                        if field in {"path", "url.path"} and isinstance(test, (ast.Eq, ast.In)):
                            for path in strings(cond.comparators[0]):
                                add(method, path, source, name, cond.lineno)
                        if field != "operation" or isinstance(test, (ast.Is, ast.IsNot)):
                            continue
                        # Only these guards admit their listed operations by falling through.
                        guard = isinstance(test, ast.NotIn) and (name.startswith("registry_") or module == "control_plane")
                        if not (isinstance(test, (ast.Eq, ast.In)) or guard):
                            continue
                        if module == "server" and name not in {"registry_get", "registry_post", "do_POST", "self_model_operation"}:
                            continue
                        if module == "control_plane" and not guard:
                            continue
                        for suffix in strings(cond.comparators[0]):
                            methods = ["POST"] if method == "BOTH" and suffix == "instances" else ["GET", "POST"] if method == "BOTH" else [method]
                            for verb in methods:
                                add(verb, prefix + suffix, source, name, cond.lineno)
                if module == "control_plane" and isinstance(node, ast.Dict):
                    for key in node.keys:
                        for path in strings(key):
                            add(method, path, source, name, key.lineno)
                if module == "server" and isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "allowed" for t in node.targets):
                    value = node.value
                    if name.startswith("functional_spaces_"):
                        for suffix in strings(value):
                            add(method, "/api/functional-spaces/" + suffix, source, name, node.lineno)
                    if name.startswith("modelling_") and isinstance(value, ast.Dict):
                        for family, names in zip(value.keys, value.values):
                            for suffix in strings(names):
                                add(method, "/api/" + family.value + "/" + suffix, source, name, node.lineno)
        if module == "functional_operations":
            for assignment in tree.body:
                if not isinstance(assignment, ast.Assign) or not any(isinstance(t, ast.Name) and t.id == "R15_OPERATIONS" for t in assignment.targets):
                    continue
                for key, spec in zip(assignment.value.keys, assignment.value.values):
                    options = [x.value for x in spec.keywords if x.arg == "get"] or spec.args[4:5]
                    get = ast.literal_eval(options[0]) if options else True
                    for method in (["GET", "POST"] if get else ["POST"]):
                        add(method, "/api/functional-spaces/" + key.value, source, "R15_OPERATIONS", key.lineno)
    return [{"method": method, "path": path, "declarations": [
        {"file": f, "symbol": s, "line": l} for f, s, l in sorted(declarations)
    ]} for (path, method), declarations in sorted(rows.items())]


def inventory(root):
    roots = ("src/lion_studio", "src/lion_polyhedral", "tools")
    entry_points = {"r24_conversations.py", "meta_sbom_control.py", "studio_control.py",
                    "START_0N.ps1", "pyproject.toml"}
    if (root / ".git").exists():  # Normal clone and linked worktrees both carry this marker.
        tracked = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z", "--cached"])
        paths = {Path(os.fsdecode(name)) for name in tracked.split(b"\0") if name}
        selected = sorted(root / p for p in paths
                          if (p.as_posix().startswith(tuple(d + "/" for d in roots)) or
                              (p.parent == Path(".") and (p.name.startswith("run_") or p.name in entry_points)))
                          and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo"))
    else:
        # A Git archive has no index; callers supply a clean distribution tree.
        selected = sorted({f for d in roots for f in (root / d).rglob("*")
                           if f.is_file() and "__pycache__" not in f.parts and f.suffix not in (".pyc", ".pyo")})
        selected += sorted(p for p in root.iterdir() if p.is_file() and
                           (p.name.startswith("run_") or p.name in entry_points))
    files, trees = [], {}
    for path in selected:
        src = path.relative_to(root).as_posix()
        data = path.read_bytes()
        row = {"path": src, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        if path.suffix == ".py":
            try:
                tree = ast.parse(data)
            except (SyntaxError, ValueError) as e:
                row["parse_error"] = type(e).__name__ + " line " + str(getattr(e, "lineno", None))
            else:
                row["classes"] = [n.name for n in tree.body if isinstance(n, ast.ClassDef) and not n.name.startswith("_")]
                row["module_functions"] = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith("_")]
                if path.parent == root / "src/lion_studio":
                    trees[src] = tree
        files.append(row)
    api = routes(trees)
    return {"schema": "0n.documentation.source-index/v1", "scope": list(roots),
            "count": len(files), "python": sum(x["path"].endswith(".py") for x in files),
            "parse_errors": sum("parse_error" in x for x in files), "routes": len(api),
            "verbs": dict(Counter(r["method"] for r in api)),
            "files": sorted(files, key=lambda r:r["path"]), "http_declarations": api}


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    if not (root / "src/lion_studio/server.py").is_file():
        raise SystemExit("Brakuje src/lion_studio/server.py")
    data = json.dumps(inventory(root), ensure_ascii=False, indent=2) + "\n"
    if len(sys.argv) == 3:
        Path(sys.argv[2]).write_bytes(data.encode("utf-8"))
    else:
        print(data, end="")
