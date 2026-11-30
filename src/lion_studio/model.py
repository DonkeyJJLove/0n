"""Offline design document, bounded typed gates and synchronous propagation.

No source imports, execution, admission or live observations are performed. Axes
and source records are declarations; a successful validation says nothing about
their truth. Unknown extension keys survive normalization and migration.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
import math
from uuid import uuid4, uuid5, NAMESPACE_URL

SCHEMA = "lion.polyhedral.studio/v2"
FACES = ("identity", "contract", "boundary", "provenance", "lifecycle", "observability",
         "input", "output", "context", "knowledge", "cognition", "composition", "routing", "evolution")
PARAMETER_TYPES = frozenset({"number", "integer", "boolean", "string", "object", "array", "any"})
DIRECTIONS = frozenset({"in", "out", "inout"})
AXES = {"evidence": "DECLARED", "materialization": "DESIGN", "currentness": "UNVERIFIED",
        "plane": "SEM", "detail": "L1", "temporal": "PRESENT", "domain": ""}
MAX_ARTIFACTS, MAX_RELATIONS = 500, 2000
MAX_GATE_DEPTH, MAX_GATE_NODES = 16, 256


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


def _number(value):
    return type(value) in (int, float) and (type(value) is int or math.isfinite(value))


def _typed(value, kind):
    if value is None:
        return True
    return {"number": _number(value), "integer": type(value) is int,
            "boolean": type(value) is bool, "string": isinstance(value, str),
            "object": isinstance(value, dict), "array": isinstance(value, list), "any": True}.get(kind, False)


def _compatible(source, target):
    return source == target or source == "any" or target == "any" or (source == "integer" and target == "number")


def _issue(code, path, message, severity="error"):
    return dict(severity=severity, code=code, path=path, message=message)


def _json_issues(data):
    """Iterative safety check also handles malformed direct Python callers."""
    stack, seen, issues, count = [(data, "", 0, frozenset())], set(), [], 0
    while stack:
        value, path, depth, ancestors = stack.pop()
        count += 1
        if count > 250000 or depth > 64:
            return [_issue("DOCUMENT_LIMIT", path, "Dokument przekracza limit rozmiaru lub zagnieżdżenia.")]
        if isinstance(value, (dict, list)):
            ident = id(value)
            if ident in ancestors:
                return [_issue("CYCLIC_JSON", path, "Dokument JSON nie może zawierać cyklicznych obiektów.")]
            if ident in seen:
                continue
            seen.add(ident)
            ancestors = ancestors | {ident}
            pairs = value.items() if isinstance(value, dict) else enumerate(value)
            for key, child in pairs:
                if isinstance(value, dict) and not isinstance(key, str):
                    issues.append(_issue("JSON_KEY", path, "Klucze obiektów muszą być tekstem."))
                stack.append((child, path + "/" + str(key), depth + 1, ancestors))
        elif type(value) is float and not math.isfinite(value):
            issues.append(_issue("NONFINITE", path, "NaN i nieskończoność nie są dozwolone."))
        elif value is not None and type(value) not in (str, int, float, bool):
            issues.append(_issue("JSON_TYPE", path, "Wartość musi być zgodna z JSON."))
    return issues


def normalize_workspace(data):
    """Add presentation/default fields only. Invalid supplied fields are retained."""
    if not isinstance(data, dict):
        raise ValueError("Workspace must be an object")
    result = deepcopy(data)
    defaults = {"schema": SCHEMA, "name": "Projekt", "revision": 0,
                "frame": {"id": "lion.frame.design", "version": "2.0", "description": "", "assumptions": [], "metadata": {}},
                "artifacts": [], "relations": [], "groups": [], "metadata": {},
                "relation_types": [{"id": x, "label": x, "description": ""} for x in ("dataflow", "exposes", "related_to")]}
    for key, value in defaults.items():
        result.setdefault(key, deepcopy(value))
    if isinstance(result["frame"], dict):
        for key, value in defaults["frame"].items():
            result["frame"].setdefault(key, deepcopy(value))
    if isinstance(result["artifacts"], list):
        for node in result["artifacts"]:
            if not isinstance(node, dict):
                continue
            for key, value in {"name": "Artefakt", "kind": "component", "parent_id": None, "revision": 1,
                               "description": "", "owner_ref": "", "position": [0, 0, 0], "size": 1,
                               "axes": AXES, "metadata": {}, "sources": [], "parameters": {}, "tiles": []}.items():
                node.setdefault(key, deepcopy(value))
            if isinstance(node["axes"], dict):
                for key, value in AXES.items():
                    node["axes"].setdefault(key, value)
            if isinstance(node["tiles"], list):
                for tile in node["tiles"]:
                    if not isinstance(tile, dict):
                        continue
                    for key, value in {"role": "", "label": "Płytka", "description": "", "ports": []}.items():
                        tile.setdefault(key, deepcopy(value))
                    if isinstance(tile["ports"], list):
                        for port in tile["ports"]:
                            if isinstance(port, dict):
                                for key, value in {"name": "Port", "unit": "", "parameter": "", "capacity": 0, "schema_ref": ""}.items():
                                    port.setdefault(key, value)
    if isinstance(result["relations"], list):
        for edge in result["relations"]:
            if not isinstance(edge, dict):
                continue
            for key, value in {"name": "Relacja", "kind": "related_to", "contract_ref": "", "description": "",
                               "group_id": None, "polarity": "positive", "modality": "declared", "critical": False,
                               "axes": {k: AXES[k] for k in ("evidence", "materialization", "currentness")},
                               "bindings": [], "gate": {"op": "all", "args": []}, "sources": [], "metadata": {}}.items():
                edge.setdefault(key, deepcopy(value))
            if isinstance(edge["bindings"], list):
                for binding in edge["bindings"]:
                    if isinstance(binding, dict):
                        for key, value in {"transform": "identity", "factor": 1, "offset": 0}.items():
                            binding.setdefault(key, value)
    if isinstance(result["groups"], list):
        for group in result["groups"]:
            if isinstance(group, dict):
                for key, value in {"name": "Grupa", "description": "", "artifact_ids": [], "relation_ids": []}.items():
                    group.setdefault(key, deepcopy(value))
    return result


def _gate_issues(gate, path="/gate", nodes=None):
    issues, stack, count = [], [(gate, path, 1)], 0
    while stack:
        item, at, depth = stack.pop()
        count += 1
        if count > MAX_GATE_NODES or depth > MAX_GATE_DEPTH:
            issues.append(_issue("GATE_LIMIT", at, "Bramka przekracza 16 poziomów lub 256 węzłów."))
            break
        if not isinstance(item, dict) or not isinstance(item.get("op"), str):
            issues.append(_issue("GATE_SHAPE", at, "Bramka wymaga obiektu z op.")); continue
        op = item["op"]
        if op in ("all", "any"):
            args = item.get("args")
            if not isinstance(args, list):
                issues.append(_issue("GATE_ARGS", at, "all/any wymagają tablicy args."))
            else:
                stack.extend((x, at + f"/args/{i}", depth + 1) for i, x in enumerate(args))
        elif op == "not":
            if "arg" not in item:
                issues.append(_issue("GATE_ARG", at, "not wymaga arg."))
            else:
                stack.append((item["arg"], at + "/arg", depth + 1))
        elif op == "literal":
            if "value" not in item or (item["value"] is not None and type(item["value"]) is not bool):
                issues.append(_issue("GATE_LITERAL", at, "Literal bramki to true, false lub null."))
        elif op in ("eq", "ne", "lt", "lte", "gt", "gte", "in"):
            for side in ("left", "right"):
                operand = item.get(side)
                p = at + "/" + side
                if not isinstance(operand, dict):
                    issues.append(_issue("GATE_OPERAND", p, "Operand musi być obiektem.")); continue
                is_ref = "artifact_id" in operand or "parameter" in operand
                if is_ref:
                    if not _text(operand.get("artifact_id")) or not _text(operand.get("parameter")) or "value" in operand:
                        issues.append(_issue("GATE_REFERENCE", p, "Referencja wymaga artifact_id i parameter, bez value."))
                    elif nodes is not None and (operand["artifact_id"] not in nodes or operand["parameter"] not in nodes[operand["artifact_id"]].get("parameters", {})):
                        issues.append(_issue("GATE_UNKNOWN_REFERENCE", p, "Brak parametru: wynik bramki UNKNOWN.", "warning"))
                else:
                    if not all(k in operand for k in ("value", "type", "unit")):
                        issues.append(_issue("GATE_UNKNOWN_OPERAND", p, "Brak value/type/unit: wynik UNKNOWN.", "warning"))
                    elif not isinstance(operand["type"], str) or operand["type"] not in PARAMETER_TYPES or not _typed(operand["value"], operand["type"]) or not isinstance(operand["unit"], str):
                        issues.append(_issue("GATE_OPERAND_TYPE", p, "Wartość operandu nie odpowiada typowi/jednostce."))
        else:
            issues.append(_issue("GATE_OPERATION", at, "Nieznany operator bramki."))
        if "gate_kind" in item and item["gate_kind"] not in ("semantic", "compatibility", "admission_reference"):
            issues.append(_issue("GATE_KIND", at, "Nieznany gate_kind."))
    return issues


def validate_workspace(data):
    """Return issues, including nonfatal stale/boundary warnings; never run code."""
    safe = _json_issues(data)
    if safe:
        return safe
    if not isinstance(data, dict):
        return [_issue("WORKSPACE_TYPE", "", "Projekt musi być obiektem JSON.")]
    d = normalize_workspace(data)
    issues = []
    def add(code, path, message, severity="error"):
        issues.append(_issue(code, path, message, severity))
    if d.get("schema") != SCHEMA:
        add("SCHEMA", "/schema", "Nieobsługiwany schemat projektu; wymagane v2.")
    if not _text(d.get("project_id")):
        add("PROJECT_ID", "/project_id", "Brak stabilnego project_id.")
    if not _text(d.get("name")):
        add("PROJECT_NAME", "/name", "Nazwa projektu musi być tekstem.")
    if type(d.get("revision")) is not int or d["revision"] < 0:
        add("REVISION", "/revision", "Rewizja projektu musi być nieujemną liczbą całkowitą.")
    for key in ("frame", "metadata"):
        if not isinstance(d.get(key), dict):
            add("OBJECT_REQUIRED", "/" + key, "Wymagany obiekt.")
    if isinstance(d.get("frame"), dict):
        for key in ("id", "version"):
            if not _text(d["frame"].get(key)):
                add("FRAME_IDENTITY", "/frame/" + key, "Rama wymaga identyfikatora i wersji.")
        if not isinstance(d["frame"].get("assumptions"), list):
            add("FRAME_ASSUMPTIONS", "/frame/assumptions", "Założenia muszą być tablicą.")
    for key in ("artifacts", "relations", "groups", "relation_types"):
        if not isinstance(d.get(key), list):
            add("ARRAY_REQUIRED", "/" + key, "Wymagana tablica.")
    if any(x["code"] == "ARRAY_REQUIRED" for x in issues):
        return issues
    if len(d["artifacts"]) > MAX_ARTIFACTS or len(d["relations"]) > MAX_RELATIONS:
        add("WORKSPACE_LIMIT", "", "Limit: 500 artefaktów i 2000 relacji.")
        return issues
    def index(items, name):
        out = {}
        for i, item in enumerate(items):
            p = f"/{name}/{i}"
            if not isinstance(item, dict):
                add("OBJECT_REQUIRED", p, "Wymagany obiekt."); continue
            identity = item.get("id")
            if not _text(identity):
                add("ID_REQUIRED", p + "/id", "Wymagany niepusty identyfikator.")
            elif identity in out:
                add("DUPLICATE_ID", p + "/id", "Identyfikator jest już używany w tej kolekcji.")
            else:
                out[identity] = item
        return out
    nodes = index(d["artifacts"], "artifacts")
    relations = index(d["relations"], "relations")
    groups = index(d["groups"], "groups")
    types = index(d["relation_types"], "relation_types")
    ports = {}
    def source_checks(obj, path):
        if not isinstance(obj.get("sources"), list):
            add("SOURCES_TYPE", path + "/sources", "sources musi być tablicą."); return
        for j, source in enumerate(obj["sources"]):
            sp = path + f"/sources/{j}"
            if not isinstance(source, dict):
                add("SOURCE_TYPE", sp, "Źródło musi być obiektem."); continue
            for k in ("path", "repo", "ref", "sha256", "status", "pointer"):
                if k in source and not isinstance(source[k], str):
                    add("SOURCE_FIELD", sp + "/" + k, "Pole źródła musi być tekstem.")
            h = source.get("sha256", "")
            if isinstance(h, str) and h and (len(h) != 64 or any(c not in "0123456789abcdef" for c in h)):
                add("SOURCE_DIGEST", sp + "/sha256", "SHA-256 wymaga 64 małych cyfr hex.")
    for i, node in enumerate(d["artifacts"]):
        if not isinstance(node, dict):
            continue
        p, nid = f"/artifacts/{i}", node.get("id")
        for key in ("name", "kind"):
            if not _text(node.get(key)):
                add("ARTIFACT_TEXT", p + "/" + key, "Wymagany niepusty tekst.")
        if type(node["revision"]) is not int or node["revision"] < 1:
            add("REVISION", p + "/revision", "Rewizja artefaktu musi być dodatnią liczbą całkowitą.")
        parent = node["parent_id"]
        if parent is not None and (not _text(parent) or parent not in nodes):
            add("PARENT_REFERENCE", p + "/parent_id", "Nieznany rodzic geometryczny.")
        position = node["position"]
        if not isinstance(position, list) or len(position) != 3 or not all(_number(x) for x in position):
            add("POSITION", p + "/position", "Pozycja wymaga trzech skończonych liczb.")
        if not _number(node["size"]) or node["size"] <= 0:
            add("SIZE", p + "/size", "Rozmiar musi być dodatnią skończoną liczbą.")
        for key in ("axes", "metadata", "parameters"):
            if not isinstance(node[key], dict):
                add("OBJECT_REQUIRED", p + "/" + key, "Wymagany obiekt.")
        source_checks(node, p)
        params = node["parameters"] if isinstance(node["parameters"], dict) else {}
        for key, param in params.items():
            pp = p + "/parameters/" + key
            if not _text(key) or not isinstance(param, dict):
                add("PARAMETER_SHAPE", pp, "Parametr wymaga nazwy i obiektu."); continue
            typ = param.get("type")
            if not isinstance(typ, str) or typ not in PARAMETER_TYPES:
                add("PARAMETER_TYPE", pp + "/type", "Nieznany typ parametru.")
            elif not _typed(param.get("value"), typ):
                add("PARAMETER_VALUE", pp + "/value", "Wartość nie odpowiada deklarowanemu typowi.")
            if "unit" not in param:
                add("UNIT_UNKNOWN", pp, "Brak jednostki: porównania i propagacja mogą mieć wynik UNKNOWN.", "warning")
            elif not isinstance(param["unit"], str):
                add("PARAMETER_UNIT", pp + "/unit", "Jednostka musi być tekstem.")
        if not isinstance(node["tiles"], list):
            add("TILES_TYPE", p + "/tiles", "Płytki muszą być tablicą."); continue
        seen_tiles = set()
        for j, tile in enumerate(node["tiles"]):
            tp = p + f"/tiles/{j}"
            if not isinstance(tile, dict):
                add("TILE_TYPE", tp, "Płytka musi być obiektem."); continue
            tid = tile.get("id")
            if not _text(tid):
                add("TILE_ID", tp, "Płytka wymaga id.")
            elif tid in seen_tiles:
                add("DUPLICATE_ID", tp, "Powtórzone id płytki w artefakcie.")
            else:
                seen_tiles.add(tid)
            if tile.get("face") not in FACES:
                add("FACE", tp + "/face", "Nieznana ściana profilu 14 ścian.")
            if not isinstance(tile.get("ports"), list):
                add("PORTS_TYPE", tp + "/ports", "Porty muszą być tablicą."); continue
            seen_ports = set()
            for k, port in enumerate(tile["ports"]):
                pp = tp + f"/ports/{k}"
                if not isinstance(port, dict):
                    add("PORT_TYPE", pp, "Port musi być obiektem."); continue
                pid = port.get("id")
                if not _text(pid):
                    add("PORT_ID", pp, "Port wymaga id.")
                elif pid in seen_ports:
                    add("DUPLICATE_ID", pp, "Powtórzone id portu w płytce.")
                else:
                    seen_ports.add(pid)
                if all(_text(x) for x in (nid, tid, pid)):
                    ports[(nid, tid, pid)] = port
                direction, typ = port.get("direction"), port.get("type")
                if not isinstance(direction, str) or direction not in DIRECTIONS:
                    add("PORT_DIRECTION", pp, "Kierunek portu: in, out lub inout.")
                if not isinstance(typ, str) or typ not in PARAMETER_TYPES:
                    add("PORT_DATA_TYPE", pp, "Nieznany typ danych portu.")
                if type(port.get("capacity")) is not int or port["capacity"] < 0:
                    add("CAPACITY", pp, "Capacity to nieujemna liczba całkowita; 0 oznacza brak limitu.")
                if not isinstance(port.get("unit"), str):
                    add("PORT_UNIT", pp, "Jednostka portu musi być tekstem.")
                param_key = port.get("parameter", "")
                if not isinstance(param_key, str):
                    add("PORT_PARAMETER", pp, "Nazwa parametru musi być tekstem.")
                elif param_key:
                    param = params.get(param_key)
                    if not isinstance(param, dict):
                        add("PORT_PARAMETER", pp, "Nieznany parametr portu.")
                    elif isinstance(typ, str):
                        if param.get("type") not in (typ, "any") and typ != "any":
                            add("PORT_PARAMETER_TYPE", pp, "Typ portu i parametru musi być zgodny.")
                        if "unit" in param and param["unit"] != port.get("unit"):
                            add("PORT_PARAMETER_UNIT", pp, "Jednostka portu i parametru musi być taka sama.")
    # Single geometric parent is separate from freely cyclic semantic relations.
    done = set()
    for nid in nodes:
        chain, current = set(), nid
        while isinstance(current, str) and current in nodes and current not in done:
            if current in chain:
                add("CONTAINMENT_CYCLE", "/artifacts", "Cykl zagnieżdżenia geometrycznego."); break
            chain.add(current)
            current = nodes[current].get("parent_id")
        done.update(chain)
    # Disjoint sets unify exposed aliases for a shared capacity budget.
    alias_parent = {key: key for key in ports}
    def find(key):
        while alias_parent[key] != key:
            alias_parent[key] = alias_parent[alias_parent[key]]
            key = alias_parent[key]
        return key
    dataflow_pairs = []
    for i, edge in enumerate(d["relations"]):
        if not isinstance(edge, dict):
            continue
        p = f"/relations/{i}"
        kind = edge.get("kind")
        if not _text(kind):
            add("RELATION_KIND", p, "Relacja wymaga typu.")
        elif kind not in types and kind not in ("dataflow", "exposes"):
            add("UNREGISTERED_RELATION_TYPE", p + "/kind", "Typ semantyczny bez opisu w relation_types.", "warning")
        group_id = edge.get("group_id")
        if group_id is not None and (not isinstance(group_id, str) or group_id not in groups):
            add("GROUP_REFERENCE", p + "/group_id", "Nieznana grupa.")
        for key in ("axes", "metadata"):
            if not isinstance(edge.get(key), dict):
                add("OBJECT_REQUIRED", p + "/" + key, "Wymagany obiekt.")
        if type(edge.get("critical")) is not bool:
            add("CRITICAL_TYPE", p + "/critical", "critical musi być boolean.")
        source_checks(edge, p)
        # Gate references only inspect well-shaped parameter maps.
        gate_nodes = {key: {"parameters": val.get("parameters") if isinstance(val.get("parameters"), dict) else {}} for key, val in nodes.items()}
        issues.extend(_gate_issues(edge.get("gate"), p + "/gate", gate_nodes))
        resolved = []
        for side in ("source", "target"):
            endpoint = edge.get(side)
            ep = p + "/" + side
            if not isinstance(endpoint, dict) or not _text(endpoint.get("artifact_id")) or endpoint["artifact_id"] not in nodes:
                add("ENDPOINT_ARTIFACT", ep, "Endpoint wymaga istniejącego artifact_id."); resolved.append(None); continue
            node = nodes[endpoint["artifact_id"]]
            tid, pid = endpoint.get("tile_id"), endpoint.get("port_id")
            if tid is not None and (not _text(tid) or not isinstance(node.get("tiles"), list) or not any(isinstance(t, dict) and t.get("id") == tid for t in node["tiles"])):
                add("ENDPOINT_TILE", ep, "Nieznana płytka endpointu.")
            key = (endpoint["artifact_id"], tid, pid) if all(isinstance(x, str) for x in (tid, pid)) else None
            port = ports.get(key) if key else None
            if (pid is not None or kind in ("dataflow", "exposes")) and port is None:
                add("ENDPOINT_PORT", ep, "Relacja wymaga istniejącego portu.")
            bound = edge.get(side + "_revision")
            if bound != node.get("revision") or type(bound) is not int:
                add("STALE_REVISION", p + "/" + side + "_revision", "Rewizja endpointu nie jest związana z aktualnym artefaktem; symulacja zablokowana.", "warning")
            resolved.append((node, key, port))
        bindings = edge.get("bindings")
        if not isinstance(bindings, list):
            add("BINDINGS_TYPE", p + "/bindings", "bindings musi być tablicą."); bindings = []
        if kind in ("dataflow", "exposes") and not bindings:
            add("NO_BINDINGS", p + "/bindings", "Brak wiązania parametrów: relacja nie propaguje wartości.", "warning")
        if not all(resolved):
            continue
        sn, skey, sp = resolved[0]; tn, tkey, tp = resolved[1]
        if kind in ("dataflow", "exposes") and sp is not None and tp is not None:
            if kind == "dataflow":
                if sp.get("direction") not in ("out", "inout") or tp.get("direction") not in ("in", "inout"):
                    add("DATAFLOW_DIRECTION", p, "Przepływ wymaga out/inout → in/inout.")
                if sn.get("parent_id") != tn.get("parent_id"):
                    add("BOUNDARY_CROSSING", p, "Przepływ przekracza zakres rodzica; dodaj publiczne exposes.", "warning")
                dataflow_pairs.append((skey, tkey, p))
            else:
                is_direct = sn.get("parent_id") == tn.get("id") or tn.get("parent_id") == sn.get("id")
                if not is_direct:
                    add("EXPOSES_BOUNDARY", p, "exposes wymaga bezpośredniej relacji rodzic–dziecko.")
                if sp.get("direction") != tp.get("direction"):
                    add("EXPOSES_DIRECTION", p, "Porty exposes muszą mieć ten sam kierunek.")
                direction = sp.get("direction")
                if (direction == "in" and tn.get("parent_id") != sn.get("id")) or (direction == "out" and sn.get("parent_id") != tn.get("id")):
                    add("EXPOSES_FLOW", p, "Dla in: rodzic→dziecko; dla out: dziecko→rodzic.")
                alias_parent[find(skey)] = find(tkey)
            if not _compatible(sp.get("type"), tp.get("type")):
                add("PORT_TYPE_MISMATCH", p, "Niezgodne typy portów.")
            if sp.get("schema_ref") and tp.get("schema_ref") and sp["schema_ref"] != tp["schema_ref"]:
                add("PORT_SCHEMA_MISMATCH", p, "Różne schema_ref portów wymagają osobnego adaptera.")
            if sp.get("unit") != tp.get("unit"):
                conversion_ok = bool(bindings) and all(isinstance(b, dict) and b.get("transform") == "scale" and isinstance(b.get("unit_conversion"), dict) and b["unit_conversion"].get("from") == sp.get("unit") and b["unit_conversion"].get("to") == tp.get("unit") for b in bindings)
                if kind == "exposes" or not conversion_ok:
                    add("UNIT_MISMATCH", p, "Jednostki wymagają jawnego scale + unit_conversion; exposes zachowuje jednostkę.")
        seen_targets = set()
        for j, binding in enumerate(bindings):
            bp = p + f"/bindings/{j}"
            if not isinstance(binding, dict):
                add("BINDING_TYPE", bp, "Wiązanie musi być obiektem."); continue
            source_param, target_param = binding.get("source_parameter"), binding.get("target_parameter")
            sparams = sn.get("parameters") if isinstance(sn.get("parameters"), dict) else {}
            tparams = tn.get("parameters") if isinstance(tn.get("parameters"), dict) else {}
            if not _text(source_param) or source_param not in sparams or not _text(target_param) or target_param not in tparams:
                add("BINDING_REFERENCE", bp, "Wiązanie wymaga istniejących parametrów obu artefaktów."); continue
            if target_param in seen_targets:
                add("DUPLICATE_BINDING_TARGET", bp, "Jedna relacja zapisuje ten sam parametr kilka razy.")
            seen_targets.add(target_param)
            a, b = sparams[source_param], tparams[target_param]
            if not isinstance(a, dict) or not isinstance(b, dict):
                continue
            if not _compatible(a.get("type"), b.get("type")):
                add("BINDING_TYPE_MISMATCH", bp, "Niezgodne typy parametrów.")
            for port, parameter in ((sp, source_param), (tp, target_param)):
                if isinstance(port, dict) and port.get("parameter") and port["parameter"] != parameter:
                    add("BINDING_PORT_PARAMETER", bp, "Wiązanie omija parametr deklarowany przez port.")
            for port, parameter in ((sp, a), (tp, b)):
                if isinstance(port, dict) and "unit" in parameter and parameter["unit"] != port.get("unit"):
                    add("BINDING_PORT_UNIT", bp, "Jednostka wiązanego parametru musi odpowiadać portowi.")
                if isinstance(port, dict) and not _compatible(parameter.get("type"), port.get("type")):
                    add("BINDING_PORT_TYPE", bp, "Typ wiązanego parametru musi odpowiadać portowi.")
            transform = binding.get("transform")
            if transform not in ("identity", "scale"):
                add("TRANSFORM", bp, "Dozwolone transformacje: identity, scale.")
            if transform == "scale":
                if kind == "exposes":
                    add("EXPOSES_TRANSFORM", bp, "Delegacja exposes zachowuje wartość; użyj identity.")
                if a.get("type") not in ("number", "integer") or b.get("type") not in ("number", "integer"):
                    add("SCALE_TYPE", bp, "scale wymaga typów liczbowych.")
                if not _number(binding.get("factor")) or not _number(binding.get("offset")):
                    add("SCALE_VALUE", bp, "factor i offset muszą być skończonymi liczbami.")
            elif binding.get("factor", 1) != 1 or binding.get("offset", 0) != 0:
                add("IDENTITY_PARAMETERS", bp, "identity nie stosuje factor/offset; użyj scale.")
    used = Counter()
    for first, second, _ in dataflow_pairs:
        used[find(first)] += 1; used[find(second)] += 1
    for key, port in ports.items():
        cap = port.get("capacity")
        if type(cap) is int and cap > 0 and used[find(key)] > cap:
            add("CAPACITY_EXCEEDED", "/artifacts/" + key[0], "Przekroczono wspólną pojemność portu i jego aliases.")
    for i, group in enumerate(d["groups"]):
        if not isinstance(group, dict):
            continue
        for key, known in (("artifact_ids", nodes), ("relation_ids", relations)):
            refs = group.get(key)
            path = f"/groups/{i}/{key}"
            if not isinstance(refs, list):
                add("GROUP_MEMBERS", path, "Członkowie grupy muszą być tablicą.")
            elif any(not isinstance(x, str) or x not in known for x in refs):
                add("GROUP_REFERENCE", path, "Nieznany członek grupy.")
            elif len(refs) != len(set(refs)):
                add("DUPLICATE_GROUP_MEMBER", path, "Powtórzony członek grupy.")
    try:
        from .topology import validate_topology
    except ModuleNotFoundError as exc:
        if exc.name != "lion_studio.topology":
            raise
    else:
        issues.extend(validate_topology(d))
    from .importers import validate_file_interfaces
    issues.extend(validate_file_interfaces(d))
    from .temporal import validate_timing
    issues.extend(validate_timing(d))
    return issues


def _same_value(a, b):
    if _number(a) and _number(b):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(_same_value(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(_same_value(x, y) for x, y in zip(a, b))
    return a == b


def evaluate_gate(gate, values):
    """Kleene three-valued evaluation; malformed/incompatible operands are UNKNOWN."""
    if _json_issues(gate) or any(x["severity"] == "error" for x in _gate_issues(gate)):
        return dict(state="UNKNOWN", reason="INVALID_GATE")
    if not isinstance(values, dict) or _json_issues(values):
        return dict(state="UNKNOWN", reason="INVALID_VALUES")
    return _evaluate_valid_gate(gate, values)


def _evaluate_valid_gate(gate, values):
    """Internal evaluator after syntax and JSON checks, shared by each simulation step."""
    def operand(raw):
        if "artifact_id" in raw:
            node = values.get(raw["artifact_id"])
            record = node.get(raw["parameter"]) if isinstance(node, dict) else None
        else:
            record = raw
        if not isinstance(record, dict) or not all(k in record for k in ("value", "type", "unit")):
            return None
        if record["value"] is None or not isinstance(record["type"], str) or record["type"] not in PARAMETER_TYPES or record["type"] == "any" or not isinstance(record["unit"], str) or not _typed(record["value"], record["type"]):
            return None
        return record
    def run(item):
        op = item["op"]
        if op == "literal":
            return item["value"], "LITERAL" if item["value"] is not None else "UNKNOWN_LITERAL"
        if op == "not":
            value, reason = run(item["arg"])
            return (None if value is None else not value), reason
        if op in ("all", "any"):
            children = [run(x) for x in item["args"]]
            states = [x[0] for x in children]
            if op == "all" and False in states:
                return False, "ALL_FALSE"
            if op == "any" and True in states:
                return True, "ANY_TRUE"
            if None in states:
                return None, next(reason for value, reason in children if value is None)
            return op == "all", "ALL_TRUE" if op == "all" else "ANY_FALSE"
        left, right = operand(item["left"]), operand(item["right"])
        if left is None or right is None:
            return None, "MISSING_OR_UNKNOWN_OPERAND"
        if left["unit"] != right["unit"]:
            return None, "UNIT_MISMATCH"
        a, b = left["value"], right["value"]
        at, bt = left["type"], right["type"]
        if op == "in":
            if bt == "array":
                return any(_same_value(a, x) for x in b), "TYPED_MEMBERSHIP"
            if at == bt == "string":
                return a in b, "STRING_MEMBERSHIP"
            return None, "TYPE_MISMATCH"
        if not (at == bt or at in ("number", "integer") and bt in ("number", "integer")):
            return None, "TYPE_MISMATCH"
        if op in ("eq", "ne"):
            equal = _same_value(a, b)
            return (equal if op == "eq" else not equal), "TYPED_COMPARISON"
        if at not in ("number", "integer", "string") or bt not in ("number", "integer", "string"):
            return None, "ORDER_TYPE_MISMATCH"
        return {"lt": lambda: a < b, "lte": lambda: a <= b, "gt": lambda: a > b, "gte": lambda: a >= b}[op](), "TYPED_COMPARISON"
    state, reason = run(gate)
    return dict(state="UNKNOWN" if state is None else "TRUE" if state else "FALSE", reason=reason)


def simulate_workspace(data, request=None):
    """Bounded synchronous design propagation; never updates the input document."""
    diagnostics = validate_workspace(data)
    result = dict(status="INVALID", values={}, trace=[], blocked=[], diagnostics=diagnostics, steps=0)
    if any(x["severity"] == "error" for x in diagnostics):
        return result
    if request is None:
        request = {}
    if not isinstance(request, dict) or type(request.get("max_steps", 20)) is not int or not 1 <= request.get("max_steps", 20) <= 100:
        diagnostics.append(_issue("SIMULATION_LIMIT", "/max_steps", "max_steps musi być liczbą całkowitą 1..100."))
        return result
    d = normalize_workspace(data)
    nodes = {n["id"]: n for n in d["artifacts"]}
    values = {n["id"]: deepcopy(n["parameters"]) for n in d["artifacts"]}
    result["values"] = values
    flows = sorted((r for r in d["relations"] if r["kind"] in ("dataflow", "exposes")), key=lambda r: r["id"])
    if not flows:
        result["status"] = "NO_EXECUTABLE_RELATIONS"
        return result
    trace_limit = 20000
    def trace(record):
        if len(result["trace"]) < trace_limit:
            result["trace"].append(record)
        elif not any(x["code"] == "TRACE_LIMIT" for x in diagnostics):
            diagnostics.append(_issue("TRACE_LIMIT", "/trace", "Dalszy ślad pominięto po 20000 wpisów.", "warning"))
    for step in range(1, request.get("max_steps", 20) + 1):
        writes, blocked = defaultdict(list), []
        for edge in flows:
            sid, tid = edge["source"]["artifact_id"], edge["target"]["artifact_id"]
            def block(reason, **extra):
                item = dict(relation_id=edge["id"], step=step, reason=reason, **extra)
                blocked.append(item); trace(dict(status="BLOCKED", **item))
            if type(edge.get("source_revision")) is not int or type(edge.get("target_revision")) is not int or edge.get("source_revision") != nodes[sid]["revision"] or edge.get("target_revision") != nodes[tid]["revision"]:
                block("STALE_REVISION"); continue
            if edge["kind"] == "dataflow" and nodes[sid]["parent_id"] != nodes[tid]["parent_id"]:
                block("BOUNDARY_CROSSING"); continue
            gate = _evaluate_valid_gate(edge["gate"], values)
            if gate["state"] != "TRUE":
                block("GATE_" + gate["state"], gate_reason=gate["reason"]); continue
            if not edge["bindings"]:
                block("NO_BINDINGS"); continue
            pending, failed = [], False
            for binding in edge["bindings"]:
                sp, tp = binding["source_parameter"], binding["target_parameter"]
                source, target = values[sid][sp], values[tid][tp]
                if source.get("value") is None or "unit" not in source or "unit" not in target:
                    block("UNKNOWN_VALUE", source_parameter=sp, target_parameter=tp); failed = True; break
                value = deepcopy(source["value"])
                if binding["transform"] == "scale":
                    try:
                        value = value * binding["factor"] + binding["offset"]
                    except (ArithmeticError, TypeError, ValueError):
                        block("TRANSFORM_ERROR"); failed = True; break
                    if not _number(value):
                        block("NONFINITE_RESULT"); failed = True; break
                if not _typed(value, target["type"]):
                    block("RESULT_TYPE_MISMATCH", target_parameter=tp); failed = True; break
                pending.append(((tid, tp), dict(relation_id=edge["id"], source_artifact=sid, source_parameter=sp,
                                                target_artifact=tid, target_parameter=tp, value=value)))
            if not failed:
                for key, write in pending:
                    writes[key].append(write)
        result["steps"], result["blocked"] = step, blocked
        conflicts = [(key, items) for key, items in writes.items() if len(items) > 1]
        if conflicts:
            for (artifact, parameter), items in conflicts:
                trace(dict(step=step, status="CONFLICT", artifact_id=artifact, parameter=parameter, writes=items))
                diagnostics.append(_issue("COMPETING_WRITES", f"/values/{artifact}/{parameter}", "Konkurencyjne zapisy: krok nie został zastosowany."))
            result["status"] = "CONFLICT"
            return result
        changed = False
        for (artifact, parameter), items in sorted(writes.items()):
            write = items[0]
            different = not _same_value(values[artifact][parameter].get("value"), write["value"])
            trace(dict(step=step, status="APPLIED" if different else "UNCHANGED", **write))
            if different:
                values[artifact][parameter]["value"] = deepcopy(write["value"])
                changed = True
        if not changed:
            result["status"] = "CONVERGED_WITH_BLOCKS" if blocked else "CONVERGED"
            return result
    result["status"] = "STEP_LIMIT"
    diagnostics.append(_issue("STEP_LIMIT", "/steps", "Osiągnięto limit kroków; nie potwierdzono zbieżności.", "warning"))
    return result


def migrate_workspace(data):
    """Migrate an R1 portable mosaic into DESIGN, retaining exact original records."""
    if _json_issues(data) or not isinstance(data, dict):
        raise ValueError("Invalid JSON document")
    if data.get("schema") == SCHEMA:
        return normalize_workspace(data)
    if data.get("schema") != "lion.polyhedral.mosaic.candidate.v1":
        raise ValueError("Unsupported import schema")
    # Reuse the already shipped, non-effectful R1 validator; not attachment code.
    from lion_polyhedral.model import Mosaic
    try:
        Mosaic.from_dict(data)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
        raise ValueError("Invalid R1 mosaic: " + str(exc)) from exc
    counts = Counter(a["semantic"]["artifact_id"] for a in data["artifacts"])
    ids, used = {}, set()
    for raw in data["artifacts"]:
        s = raw["semantic"]; key = (s["artifact_id"], s["revision"])
        name = key[0] if counts[key[0]] == 1 else "r1-" + str(uuid5(NAMESPACE_URL, repr(key)))
        if name in used:
            name = "r1-" + str(uuid5(NAMESPACE_URL, repr(key)))
        ids[key] = name; used.add(name)
    parents = defaultdict(list)
    for raw in data["artifacts"]:
        s = raw["semantic"]
        for child in s["children"]:
            parents[(child["artifact_id"], child["revision"])].append(ids[(s["artifact_id"], s["revision"])])
    project = {"schema": SCHEMA, "project_id": str(uuid4()), "name": "Import mozaiki R1", "artifacts": [], "relations": [],
               "metadata": {"migration": {"from_schema": data["schema"], "original_root": deepcopy(data["root"]),
                    "original_document": deepcopy(data), "effect": "DESIGN_ONLY", "warnings": []}}}
    def endpoint(old):
        return dict(artifact_id=ids[(old["artifact_id"], old["revision"])], tile_id="r1-face-" + old["face"], port_id=old["port"])
    for index, raw in enumerate(data["artifacts"]):
        s, display = raw["semantic"], raw["display"]
        key = (s["artifact_id"], s["revision"]); parent_list = parents[key]
        if len(parent_list) > 1:
            project["metadata"]["migration"]["warnings"].append("Multiple R1 semantic parents retained in metadata for " + ids[key])
        node = dict(id=ids[key], name=s["artifact_id"], kind=s["kind"], parent_id=parent_list[0] if parent_list else None,
                    revision=1, position=deepcopy(display.get("position", [(index % 4) * 5, 0, (index // 4) * 5])), size=display.get("display_scale", 1),
                    axes=deepcopy(AXES), parameters={}, tiles=[], metadata={"r1_record": deepcopy(raw), "r1_parent_ids": parent_list,
                    "contract_ref": s["contract_ref"], "original_revision": s["revision"], "semantic_digest": raw["semantic_digest"]})
        for face in FACES:
            old_face = s["faces"][face]
            if not old_face["active"] and not old_face["ports"]:
                continue
            tile = dict(id="r1-face-" + face, face=face, role="r1-interface", label=face, ports=[])
            for old_port in old_face["ports"]:
                param = face + "." + old_port["id"]
                node["parameters"][param] = dict(type="any", value=None, unit="", description="R1 port; concrete value unknown", origin="IMPORTED_R1")
                tile["ports"].append(dict(id=old_port["id"], name=old_port["id"], direction="inout" if old_port["direction"] == "duplex" else old_port["direction"],
                                          type="any", unit="", parameter=param, capacity=old_port["capacity"], schema_ref=old_port["schema"], metadata={"r1_port": deepcopy(old_port)}))
            node["tiles"].append(tile)
        project["artifacts"].append(node)
        for j, mapping in enumerate(s["exposed_ports"]):
            outer = dict(artifact_id=s["artifact_id"], revision=s["revision"], face=mapping["face"], port=mapping["port"])
            inner = mapping["child_endpoint"]
            old_port = next(p for p in s["faces"][mapping["face"]]["ports"] if p["id"] == mapping["port"])
            source, target = (inner, outer) if old_port["direction"] == "out" else (outer, inner)
            project["relations"].append(dict(id="r1-exposes-" + str(uuid5(NAMESPACE_URL, repr((key, j)))), name="Delegacja R1", kind="exposes",
                source=endpoint(source), target=endpoint(target), source_revision=1, target_revision=1,
                bindings=[dict(source_parameter=source["face"] + "." + source["port"], target_parameter=target["face"] + "." + target["port"], transform="identity")],
                metadata={"r1_boundary_mapping": deepcopy(mapping)}))
    for raw in data["links"]:
        s, t = raw["source"], raw["target"]
        project["relations"].append(dict(id=raw["link_id"], name=raw["link_id"], kind=raw["relation_type"], source=endpoint(s), target=endpoint(t),
            source_revision=1, target_revision=1, contract_ref=raw["contract_ref"],
            bindings=[dict(source_parameter=s["face"] + "." + s["port"], target_parameter=t["face"] + "." + t["port"], transform="identity")],
            metadata={"r1_link": deepcopy(raw), "acceptance_semantics": "STRUCTURAL_DECLARATION_NOT_AUTHENTICATION"}))
    return normalize_workspace(project)
