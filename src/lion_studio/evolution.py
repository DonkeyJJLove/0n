"""Deterministic, bounded design simulation of explicitly declared generations.

The engine produces candidate *descriptions*. It never imports project code,
runs tests, invokes a model, performs I/O, or promotes a simulated observation
to evidence. Dependencies form a DAG inside a generation; feedback crosses
the generation boundary and is always an explicit, typed binding.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import heapq
import json
import math

from .model import _json_issues, _same_value

PROCESS_SCHEMA = "lion.evolution-process/v1"
RESULT_SCHEMA = "lion.evolution-simulation/v1"
MAX_GENERATIONS, MAX_STAGES, MAX_STEPS = 50, 200, 2000
GENERATION_KEYS = frozenset(str(number) for number in range(1, MAX_GENERATIONS + 1))
MAX_BINDINGS, MAX_GATE_DEPTH, MAX_GATE_NODES = 2000, 16, 256
MAX_INPUT_BYTES, MAX_VALUE_BYTES = 256 * 1024, 8192
MAX_TRACE_BYTES, TRACE_VALUE_BYTES = 8 * 1024 * 1024, 1024
STATES = frozenset({"COMPLETED", "FAILED", "FALSIFIED", "REJECTED", "BLOCKED", "UNKNOWN"})
BUILTIN_TYPES = frozenset({"boolean", "string", "number", "integer", "object", "array", "any"})
POLICY = [
    "SIMULATION_ONLY: powstają opisy kandydatów; kod, AI, narzędzia i testy nie są wykonywane.",
    "Wynik weryfikacji jest wejściem scenariusza, a nie dowodem wykonania testu.",
    "Kolejność wewnątrz generacji wynika z DAG; pętla istnieje wyłącznie przez jawny feedback następnej generacji.",
    "Wybór mutacji: najwyższy jawny priorytet, następnie identyfikator; UNKNOWN może uniemożliwić wybór.",
    "Czasy to deklaracje w sekundach; brak czasu pozostaje UNKNOWN. Nie modelujemy zasobów ani zegara rzeczywistego.",
]


def _issue(code, path, message, severity="error"):
    return {"severity": severity, "code": code, "path": path, "message": message}


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


def _number(value):
    return type(value) in (int, float) and (type(value) is int or math.isfinite(value))


def _matches(value, kind):
    if value is None:
        return True
    return {"boolean": type(value) is bool, "string": isinstance(value, str),
            "number": _number(value), "integer": type(value) is int,
            "object": isinstance(value, dict), "array": isinstance(value, list),
            "any": True}.get(kind, isinstance(value, dict))


def _compatible(source, target):
    return source == target or target == "any" or source == "any" or (source == "integer" and target == "number")


def _hash(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _size(value):
    return len(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8"))


def _trace_typed(item):
    """Bound display payloads without changing internal values or their state."""
    size = _size(item.get("value"))
    if size <= TRACE_VALUE_BYTES:
        return deepcopy(item)
    return {**{key: deepcopy(value) for key, value in item.items() if key != "value"},
            "value": None, "value_omitted": True, "value_bytes": size,
            "value_sha256": _hash(item["value"])}


def _typed(kind, value=None, ref=None, reason=None):
    answer = {"type": kind, "state": "UNKNOWN" if value is None else "KNOWN", "value": deepcopy(value), "ref": ref}
    if reason:
        answer["reason"] = reason
    return answer


def _gate_issues(gate, path):
    pending, count, issues = [(gate, path, 0)], 0, []
    while pending:
        node, current, depth = pending.pop()
        count += 1
        if count > MAX_GATE_NODES or depth > MAX_GATE_DEPTH:
            return [_issue("EVOLUTION_GATE_LIMIT", path, "Przekroczono limit rozmiaru lub głębokości bramki.")]
        if not isinstance(node, dict):
            issues.append(_issue("EVOLUTION_GATE", current, "Bramka musi być obiektem."))
            continue
        op = node.get("op")
        if not isinstance(op, str):
            issues.append(_issue("EVOLUTION_GATE_OPERATOR", current, "Operator bramki musi być tekstem."))
            continue
        if op == "literal":
            if node.get("value") is not None and type(node.get("value")) is not bool:
                issues.append(_issue("EVOLUTION_GATE_VALUE", current, "Literał bramki wymaga boolean lub null."))
        elif op in {"assumption", "input"}:
            if not _text(node.get("name")):
                issues.append(_issue("EVOLUTION_GATE_REF", current, "Wymagana nazwa wartości."))
        elif op == "status":
            if not _text(node.get("stage_id")) or not isinstance(node.get("equals"), str) or node.get("equals") not in STATES:
                issues.append(_issue("EVOLUTION_GATE_STATUS", current, "Wymagany etap i poprawny status."))
        elif op == "not":
            pending.append((node.get("arg"), current + "/arg", depth + 1))
        elif op in {"and", "or"}:
            args = node.get("args")
            if not isinstance(args, list) or not 1 <= len(args) <= 32:
                issues.append(_issue("EVOLUTION_GATE_ARGS", current, "Bramka wymaga od 1 do 32 argumentów."))
            else:
                pending.extend((arg, current + f"/args/{i}", depth + 1) for i, arg in enumerate(args))
        elif op in {"eq", "ne", "lt", "lte", "gt", "gte"}:
            for side in ("left", "right"):
                arg = node.get(side)
                if not isinstance(arg, dict) or len(set(arg) & {"assumption", "input", "value"}) != 1:
                    issues.append(_issue("EVOLUTION_GATE_OPERAND", current + "/" + side, "Wymagane jedno: assumption, input, value."))
                elif any(key in arg and not _text(arg[key]) for key in ("assumption", "input")):
                    issues.append(_issue("EVOLUTION_GATE_OPERAND_REF", current + "/" + side, "Nazwa założenia lub wejścia musi być niepustym tekstem."))
        else:
            issues.append(_issue("EVOLUTION_GATE_OPERATOR", current, "Nieznany operator bramki."))
    return issues


def _gate_stage_refs(gate):
    if not isinstance(gate, dict):
        return set()
    found, pending = set(), [gate]
    while pending:
        node = pending.pop()
        if node.get("op") == "status" and _text(node.get("stage_id")):
            found.add(node["stage_id"])
        pending.extend(x for x in node.get("args", []) if isinstance(x, dict))
        if isinstance(node.get("arg"), dict):
            pending.append(node["arg"])
    return found


def _order(stages, mutations):
    dependencies = {s["id"]: set(s.get("depends_on", [])) for s in stages}
    for stage in stages:
        identity = stage["id"]
        for pin in stage.get("inputs", []) + stage.get("outputs", []):
            source = pin.get("source", {})
            if source.get("kind") in {"stage", "observation"}:
                dependencies[identity].add(source.get("stage_id"))
        dependencies[identity].update(_gate_stage_refs(stage.get("gate")))
        if stage.get("kind") == "evaluate":
            for mutation in mutations:
                dependencies[identity].update(_gate_stage_refs(mutation.get("when")))
    successors = {identity: set() for identity in dependencies}
    for identity, parents in dependencies.items():
        for parent in parents:
            if parent in successors:
                successors[parent].add(identity)
    degrees = {identity: len(parents) for identity, parents in dependencies.items()}
    ready = [identity for identity, n in degrees.items() if n == 0]
    heapq.heapify(ready)
    ordered = []
    while ready:
        identity = heapq.heappop(ready)
        ordered.append(identity)
        for successor in sorted(successors[identity]):
            degrees[successor] -= 1
            if degrees[successor] == 0:
                heapq.heappush(ready, successor)
    return ordered, dependencies


def validate_process(spec):
    """Return diagnostics, retaining missing observations as valid UNKNOWN inputs."""
    safety = _json_issues(spec)
    if safety:
        return safety
    try:
        if _size(spec) > MAX_INPUT_BYTES:
            return [_issue("EVOLUTION_INPUT_LIMIT", "", "Proces przekracza limit 256 KiB kodowania JSON UTF-8.")]
    except (ValueError, OverflowError, UnicodeError):
        return [_issue("EVOLUTION_JSON_ENCODING", "", "Proces wymaga skończonych wartości JSON i poprawnego UTF-8.")]
    if not isinstance(spec, dict):
        return [_issue("EVOLUTION_PROCESS", "", "Proces musi być obiektem.")]
    issues = []
    if spec.get("schema") != PROCESS_SCHEMA:
        issues.append(_issue("EVOLUTION_SCHEMA", "/schema", "Wymagany lion.evolution-process/v1."))
    if not _text(spec.get("id")):
        issues.append(_issue("EVOLUTION_ID", "/id", "Wymagany stabilny identyfikator procesu."))
    stages = spec.get("stages")
    if not isinstance(stages, list) or not 1 <= len(stages) <= MAX_STAGES:
        return issues + [_issue("EVOLUTION_STAGES", "/stages", f"Wymagane od 1 do {MAX_STAGES} etapów.")]
    assumptions, feedback, mutations = spec.get("assumptions", {}), spec.get("feedback", []), spec.get("mutations", [])
    if not isinstance(assumptions, dict):
        issues.append(_issue("EVOLUTION_ASSUMPTIONS", "/assumptions", "Wymagany obiekt założeń."))
        assumptions = {}
    for name, declaration in assumptions.items():
        path = "/assumptions/" + name
        if not isinstance(declaration, dict) or not _text(declaration.get("type")):
            issues.append(_issue("EVOLUTION_TYPED_VALUE", path, "Założenie wymaga type i value."))
            continue
        values = declaration.get("by_generation", {})
        if not isinstance(values, dict) or not GENERATION_KEYS.issuperset(values):
            issues.append(_issue("EVOLUTION_GENERATION_VALUES", path + "/by_generation",
                                 f"Użyj numeru generacji od 1 do {MAX_GENERATIONS}, zapisanego cyframi ASCII bez zera na początku."))
            values = {}
        if any(not _matches(value, declaration["type"]) for value in [declaration.get("value"), *values.values()]):
            issues.append(_issue("EVOLUTION_VALUE_TYPE", path, "Wartość nie odpowiada zadeklarowanemu typowi."))
        if any(_size(value) > MAX_VALUE_BYTES for value in [declaration.get("value"), *values.values()]):
            issues.append(_issue("EVOLUTION_VALUE_LIMIT", path, "Pojedyncza wartość przekracza limit 8192 bajtów JSON UTF-8."))
    if not isinstance(feedback, list) or len(feedback) > MAX_BINDINGS:
        issues.append(_issue("EVOLUTION_FEEDBACK", "/feedback", "Wymagana ograniczona tablica feedback."))
        feedback = []
    if not isinstance(mutations, list) or len(mutations) > MAX_STAGES:
        issues.append(_issue("EVOLUTION_MUTATIONS", "/mutations", "Wymagana ograniczona tablica mutacji."))
        mutations = []
    identities, outputs, stage_records, binding_count = set(), {}, {}, 0
    for index, stage in enumerate(stages):
        path = f"/stages/{index}"
        if not isinstance(stage, dict) or not _text(stage.get("id")):
            issues.append(_issue("EVOLUTION_STAGE", path, "Etap wymaga id."))
            continue
        identity = stage["id"]
        if identity in identities:
            issues.append(_issue("EVOLUTION_DUPLICATE_STAGE", path, "Powtórzony identyfikator etapu."))
        identities.add(identity)
        stage_records[identity] = stage
        if not _text(stage.get("kind")):
            issues.append(_issue("EVOLUTION_STAGE_KIND", path, "Wymagana deklarowana rola etapu."))
        duration = stage.get("duration")
        if duration is not None and (not _number(duration) or duration < 0 or duration > 1e100):
            issues.append(_issue("EVOLUTION_DURATION", path + "/duration", "Czas w sekundach musi być null lub liczbą od 0 do 1e100."))
        parents = stage.get("depends_on", [])
        if not isinstance(parents, list) or any(not _text(x) for x in parents):
            issues.append(_issue("EVOLUTION_DEPENDENCIES", path, "depends_on wymaga tablicy identyfikatorów."))
        for side in ("inputs", "outputs"):
            pins, names = stage.get(side, []), set()
            if not isinstance(pins, list) or len(pins) > MAX_BINDINGS:
                issues.append(_issue("EVOLUTION_PORTS", path + "/" + side, "Wymagana ograniczona tablica portów."))
                continue
            binding_count += len(pins)
            for pin_index, pin in enumerate(pins):
                current = path + f"/{side}/{pin_index}"
                if not isinstance(pin, dict) or not _text(pin.get("name")) or not _text(pin.get("type")):
                    issues.append(_issue("EVOLUTION_PORT", current, "Port wymaga nazwy i typu kontraktu."))
                    continue
                if pin["name"] in names:
                    issues.append(_issue("EVOLUTION_DUPLICATE_PORT", current, "Powtórzona nazwa portu."))
                names.add(pin["name"])
                if "required" in pin and type(pin["required"]) is not bool:
                    issues.append(_issue("EVOLUTION_REQUIRED", current, "required musi być boolean."))
                if side == "outputs":
                    outputs[(identity, pin["name"])] = pin["type"]
                source = pin.get("source")
                if source is None and side == "outputs" and "source" not in pin:
                    continue
                if not isinstance(source, dict) or not isinstance(source.get("kind"), str) or source.get("kind") not in {"assumption", "stage", "observation", "feedback", "literal", "input"}:
                    issues.append(_issue("EVOLUTION_SOURCE", current, "Wymagane jawne, obsługiwane źródło portu."))
                elif source.get("kind") == "input" and side != "outputs":
                    issues.append(_issue("EVOLUTION_SOURCE", current, "Źródło input jest dozwolone tylko dla wyjścia."))
                elif source["kind"] in {"assumption", "feedback", "input"} and not _text(source.get("name")):
                    issues.append(_issue("EVOLUTION_SOURCE_REF", current, "Wymagana nazwa źródła."))
                elif source["kind"] in {"stage", "observation"} and not _text(source.get("stage_id")):
                    issues.append(_issue("EVOLUTION_SOURCE_REF", current, "Wymagany identyfikator etapu źródłowego."))
                elif source["kind"] == "stage" and not _text(source.get("output")):
                    issues.append(_issue("EVOLUTION_SOURCE_REF", current, "Wymagana nazwa wyjścia źródłowego."))
                elif source["kind"] == "literal" and _size(source.get("value")) > MAX_VALUE_BYTES:
                    issues.append(_issue("EVOLUTION_VALUE_LIMIT", current, "Literał przekracza limit 8192 bajtów."))
        if "gate" in stage:
            issues.extend(_gate_issues(stage["gate"], path + "/gate"))
    feedback_names = set()
    for index, binding in enumerate(feedback):
        path = f"/feedback/{index}"
        if not isinstance(binding, dict) or not all(_text(binding.get(key)) for key in ("name", "from_stage", "output", "type")):
            issues.append(_issue("EVOLUTION_FEEDBACK_BINDING", path, "Feedback wymaga name/from_stage/output/type."))
            continue
        if binding["name"] in feedback_names:
            issues.append(_issue("EVOLUTION_DUPLICATE_FEEDBACK", path, "Powtórzona nazwa feedback."))
        feedback_names.add(binding["name"])
        source_type = outputs.get((binding["from_stage"], binding["output"]))
        if source_type is None or not _compatible(source_type, binding["type"]):
            issues.append(_issue("EVOLUTION_FEEDBACK_CONTRACT", path, "Brak wyjścia lub niezgodny typ feedback."))
        if not _matches(binding.get("initial"), binding["type"]):
            issues.append(_issue("EVOLUTION_FEEDBACK_INITIAL", path, "Niezgodny typ stanu początkowego."))
        if _size(binding.get("initial")) > MAX_VALUE_BYTES:
            issues.append(_issue("EVOLUTION_VALUE_LIMIT", path, "Stan początkowy przekracza limit 8192 bajtów."))
    mutation_ids = set()
    for index, mutation in enumerate(mutations):
        path = f"/mutations/{index}"
        if not isinstance(mutation, dict) or not _text(mutation.get("id")) or not _number(mutation.get("priority")):
            issues.append(_issue("EVOLUTION_MUTATION", path, "Mutacja wymaga id oraz skończonego priorytetu."))
            continue
        if mutation["id"] in mutation_ids:
            issues.append(_issue("EVOLUTION_DUPLICATE_MUTATION", path, "Powtórzony identyfikator mutacji."))
        mutation_ids.add(mutation["id"])
        issues.extend(_gate_issues(mutation.get("when"), path + "/when"))
    if binding_count + len(feedback) > MAX_BINDINGS:
        issues.append(_issue("EVOLUTION_BINDING_LIMIT", "/stages", "Proces przekracza łączny limit 2000 portów i powiązań feedback."))
    if issues:
        return issues
    for identity, stage in stage_records.items():
        for pin in stage.get("inputs", []) + stage.get("outputs", []):
            source = pin.get("source", {})
            kind = source.get("kind")
            source_type = None
            if kind == "stage":
                source_type = outputs.get((source.get("stage_id"), source.get("output")))
                if source_type is None:
                    issues.append(_issue("EVOLUTION_STAGE_OUTPUT", "/stages/" + identity, "Źródłowe wyjście nie istnieje."))
            elif kind == "observation":
                source_type = "lion.simulated-observation/v1"
            elif kind == "assumption":
                declaration = assumptions.get(source.get("name"))
                source_type = declaration.get("type") if isinstance(declaration, dict) else None
                # An undeclared observation is UNKNOWN, never fabricated.
            elif kind == "feedback":
                binding = next((x for x in feedback if x["name"] == source.get("name")), None)
                source_type = binding.get("type") if binding else None
                if binding is None:
                    issues.append(_issue("EVOLUTION_FEEDBACK_REF", "/stages/" + identity, "Feedback nie istnieje."))
            elif kind == "input":
                declared = next((x for x in stage.get("inputs", []) if x["name"] == source.get("name")), None)
                source_type = declared.get("type") if declared else None
                if declared is None:
                    issues.append(_issue("EVOLUTION_INPUT_REF", "/stages/" + identity, "Wejście nie istnieje."))
            elif kind == "literal" and not _matches(source.get("value"), pin["type"]):
                issues.append(_issue("EVOLUTION_LITERAL_TYPE", "/stages/" + identity, "Literał nie odpowiada kontraktowi portu."))
            if source_type and not _compatible(source_type, pin["type"]):
                issues.append(_issue("EVOLUTION_CONTRACT_TYPE", "/stages/" + identity, "Typ źródła nie odpowiada kontraktowi portu."))
    ordered, dependencies = _order(stages, mutations)
    for identity, parents in dependencies.items():
        if not parents <= identities:
            issues.append(_issue("EVOLUTION_STAGE_REF", "/stages/" + identity, "Zależność od nieistniejącego etapu."))
    if not issues and len(ordered) != len(stages):
        issues.append(_issue("EVOLUTION_CYCLE", "/stages", "Cykl wewnątrz generacji; użyj feedback między generacjami."))
    return issues


def _scenario(spec, overrides):
    declarations = deepcopy(spec.get("assumptions", {}))
    issues = _json_issues(overrides)
    if issues:
        return {}, issues
    try:
        if _size(spec) + _size(overrides) > MAX_INPUT_BYTES:
            return {}, [_issue("EVOLUTION_INPUT_LIMIT", "/assumptions", "Proces i scenariusz łącznie przekraczają 256 KiB JSON UTF-8.")]
    except (ValueError, OverflowError, UnicodeError):
        return {}, [_issue("EVOLUTION_JSON_ENCODING", "/assumptions", "Scenariusz wymaga skończonego JSON i poprawnego UTF-8.")]
    if not isinstance(overrides, dict):
        return {}, [_issue("EVOLUTION_SCENARIO", "/assumptions", "Scenariusz musi być obiektem.")]
    for name, value in overrides.items():
        original = declarations.get(name)
        if isinstance(value, dict) and "type" in value:
            declaration = deepcopy(value)
        elif original:
            declaration = {"type": original["type"], "value": deepcopy(value)}
        else:
            issues.append(_issue("EVOLUTION_SCENARIO_REF", "/assumptions/" + name, "Nowe założenie wymaga jawnego typu."))
            continue
        declarations[name] = declaration
    check = deepcopy(spec)
    check["assumptions"] = declarations
    issues.extend(validate_process(check))
    return declarations, issues


def _assumption_values(declarations, generation):
    return {name: _typed(declaration["type"], declaration.get("by_generation", {}).get(str(generation), declaration.get("value")),
                         f"assumption:{name}@generation:{generation}") for name, declaration in declarations.items()}


def _gate(gate, assumptions, inputs, events):
    if gate is None:
        return True
    op = gate["op"]
    if op == "literal":
        return gate.get("value")
    if op in {"assumption", "input"}:
        item = (assumptions if op == "assumption" else inputs).get(gate["name"], {})
        return item.get("value") if item.get("state") == "KNOWN" and type(item.get("value")) is bool else None
    if op == "status":
        event = events.get(gate["stage_id"])
        return event["status"] == gate["equals"] if event else None
    if op == "not":
        value = _gate(gate["arg"], assumptions, inputs, events)
        return None if value is None else not value
    if op in {"and", "or"}:
        values = [_gate(arg, assumptions, inputs, events) for arg in gate["args"]]
        if op == "and":
            return False if False in values else None if None in values else True
        return True if True in values else None if None in values else False
    def operand(value):
        if "value" in value:
            return value["value"]
        return (assumptions if "assumption" in value else inputs).get(value.get("assumption", value.get("input")), {}).get("value")
    left, right = operand(gate["left"]), operand(gate["right"])
    if left is None or right is None:
        return None
    # Python's True == 1 is not a typed semantic equality.
    comparable = type(left) is type(right) or (_number(left) and _number(right))
    if not comparable:
        return None
    if op in {"eq", "ne"}:
        equal = _same_value(left, right)
        return equal if op == "eq" else not equal
    if not (_number(left) and _number(right)):
        return None
    return {"lt": lambda: left < right, "lte": lambda: left <= right,
            "gt": lambda: left > right, "gte": lambda: left >= right}[op]()


def _source(source, kind, assumptions, inputs, events, feedback):
    source_kind = source.get("kind")
    if source_kind == "literal":
        item = _typed(kind, source.get("value"), "literal:" + _hash(source.get("value")))
    elif source_kind in {"assumption", "input", "feedback"}:
        collection = {"assumption": assumptions, "input": inputs, "feedback": feedback}[source_kind]
        item = deepcopy(collection.get(source.get("name"), _typed(kind, reason="MISSING_INPUT")))
    elif source_kind == "observation":
        event = events.get(source.get("stage_id"))
        item = _typed("lion.simulated-observation/v1", {"stage_id": event["stage_id"], "status": event["status"],
                      "event_ref": event["id"], "gate": event["gate"], "reasons": event["reasons"],
                      "evidence_status": "SIMULATED"} if event else None, event["id"] if event else None)
    else:
        event = events.get(source.get("stage_id"))
        item = deepcopy(event.get("outputs", {}).get(source.get("output"), _typed(kind, reason="MISSING_STAGE_OUTPUT"))) if event else _typed(kind, reason="MISSING_STAGE")
        if event and event["status"] != "COMPLETED":
            item = _typed(kind, ref=item.get("ref"), reason="UPSTREAM_" + event["status"])
    if not _compatible(item["type"], kind) or not _matches(item["value"], kind):
        return _typed(kind, ref=item.get("ref"), reason="CONTRACT_TYPE_MISMATCH")
    return item


def _select(mutations, assumptions, inputs, events):
    evaluated = [{"id": mutation["id"], "name": mutation.get("name", mutation["id"]),
                  "priority": mutation["priority"],
                  "gate": _gate(mutation["when"], assumptions, inputs, events)} for mutation in mutations]
    evaluated.sort(key=lambda item: (-item["priority"], item["id"]))
    admissible = next((item for item in evaluated if item["gate"] is True), None)
    unknown = next((item for item in evaluated if item["gate"] is None), None)
    if unknown and (admissible is None or evaluated.index(unknown) < evaluated.index(admissible)):
        return {"status": "UNKNOWN", "selected_mutation": None, "candidates": evaluated,
                "reason": "UNRESOLVED_HIGHER_PRIORITY_MUTATION"}
    return {"status": "SELECTED" if admissible else "REJECTED", "selected_mutation": admissible["id"] if admissible else None,
            "candidates": evaluated, "reason": "DECLARED_PRIORITY" if admissible else "NO_ADMISSIBLE_MUTATION"}


def simulate_process(spec, generations=3, assumptions=None):
    """Simulate a pinned JSON process; equal inputs yield byte-equivalent JSON."""
    result = {"schema": RESULT_SCHEMA, "status": "INVALID", "effect": "SIMULATION_ONLY", "unit": "s",
              "process_id": spec.get("id") if isinstance(spec, dict) else None,
              "generations": [], "events": [], "artifacts": [], "diagnostics": [], "assumptions": [], "metrics": {}}
    issues = validate_process(spec)
    if type(generations) is not int or not 1 <= generations <= MAX_GENERATIONS:
        issues.append(_issue("EVOLUTION_GENERATIONS", "/generations", "Liczba generacji musi być liczbą całkowitą od 1 do 50."))
    if not issues and len(spec["stages"]) * generations > MAX_STEPS:
        issues.append(_issue("EVOLUTION_STEP_LIMIT", "/generations", "Przekroczono limit 2000 zdarzeń symulacji."))
    if issues:
        result["diagnostics"] = issues
        return result
    declarations, issues = _scenario(spec, {} if assumptions is None else assumptions)
    if issues:
        result["diagnostics"] = issues
        return result
    spec = deepcopy(spec)
    ordered, dependencies = _order(spec["stages"], spec.get("mutations", []))
    stages = {stage["id"]: stage for stage in spec["stages"]}
    process_hash = _hash(spec)
    scenario_hash = _hash(declarations)
    result.update(process_sha256=process_hash, scenario_sha256=scenario_hash,
                  assumptions={"policy": POLICY.copy(), "values": declarations}, status="COMPLETE")
    result["limits"] = {"input_bytes": MAX_INPUT_BYTES, "value_bytes": MAX_VALUE_BYTES,
                        "trace_bytes": MAX_TRACE_BYTES, "display_value_bytes": TRACE_VALUE_BYTES}
    # Account for the fixed result, generation headers, metric/diagnostic reserve,
    # event records, candidates, and repeated event references in generation rows.
    trace_bytes, stopped = _size(result) + 8192 + generations * 512, False
    feedback = {binding["name"]: _typed(binding["type"], binding.get("initial"), "feedback:" + binding["name"] + "@initial")
                for binding in spec.get("feedback", [])}
    generation_start = 0
    for generation in range(1, generations + 1):
        values, events = _assumption_values(declarations, generation), {}
        generation_record = {"generation": generation, "status": "COMPLETE", "start": generation_start,
                             "finish": None, "selected_mutation": None, "event_ids": []}
        for identity in ordered:
            stage = stages[identity]
            inputs = {pin["name"]: _source(pin["source"], pin["type"], values, {}, events, feedback)
                      for pin in stage.get("inputs", [])}
            required_unknown = [pin["name"] for pin in stage.get("inputs", []) if pin.get("required", True) and inputs[pin["name"]]["state"] == "UNKNOWN"]
            gate = _gate(stage.get("gate"), values, inputs, events)
            reasons, decision, status = [], None, "COMPLETED"
            if required_unknown:
                blocked = any(inputs[name].get("reason") in {"UPSTREAM_FAILED", "UPSTREAM_FALSIFIED", "UPSTREAM_BLOCKED", "UPSTREAM_REJECTED"} for name in required_unknown)
                status = "BLOCKED" if blocked else "UNKNOWN"
                reasons = ["UNKNOWN_REQUIRED_INPUT:" + name for name in required_unknown]
            elif gate is False:
                status = {"hypothesis": "FALSIFIED", "verify": "FAILED", "evaluate": "REJECTED"}.get(stage["kind"], "BLOCKED")
                reasons.append("GATE_FALSE")
            elif gate is None:
                status, reasons = "UNKNOWN", ["GATE_UNKNOWN"]
            if stage["kind"] == "evaluate" and status == "COMPLETED":
                decision = _select(spec.get("mutations", []), values, inputs, events)
                if decision["status"] != "SELECTED":
                    status = "UNKNOWN" if decision["status"] == "UNKNOWN" else "REJECTED"
                    reasons.append(decision["reason"])
                generation_record["selected_mutation"] = decision["selected_mutation"]
            elif stage["kind"] == "next_generation" and status == "COMPLETED":
                # Carry the declared selection into explicit cross-generation state.
                decisions = [item["value"].get("decision") for item in inputs.values()
                             if item["state"] == "KNOWN" and isinstance(item["value"], dict) and isinstance(item["value"].get("decision"), dict)]
                if decisions:
                    decision = deepcopy(decisions[0])
            parents = [events[parent] for parent in sorted(dependencies[identity])]
            start = max([generation_start] + [parent["finish"] for parent in parents]) if generation_start is not None and all(parent["finish"] is not None for parent in parents) else None
            duration = stage.get("duration")
            finish = start + duration if start is not None and duration is not None else None
            if finish is not None and not math.isfinite(finish):
                finish = None
                result["diagnostics"].append(_issue("EVOLUTION_TIME_OVERFLOW", f"/generations/{generation}/stages/{identity}",
                                                   "Suma czasów przekracza zakres obliczeń; czas zakończenia pozostaje UNKNOWN.", "warning"))
            event_id = f"generation:{generation}/stage:{identity}"
            event = {"id": event_id, "generation": generation, "stage_id": identity, "name": stage.get("name", identity),
                     "kind": stage["kind"], "status": status, "gate": "UNKNOWN" if gate is None else "TRUE" if gate else "FALSE",
                     "inputs": inputs, "outputs": {}, "predecessors": [parent["id"] for parent in parents],
                     "start": start, "finish": finish, "duration": duration, "timing_status": "KNOWN" if finish is not None else "UNKNOWN",
                     "reasons": reasons, "decision": decision, "architecture_refs": deepcopy(stage.get("architecture_refs", []))}
            descriptor = {"schema": "lion.simulated-candidate/v1", "process_id": spec["id"], "process_sha256": process_hash,
                          "scenario_sha256": scenario_hash, "generation": generation, "stage_id": identity, "kind": stage["kind"],
                          "status": status, "input_refs": {name: item.get("ref") for name, item in inputs.items()},
                          "input_hashes": {name: _hash(item) for name, item in inputs.items()},
                          "architecture_refs": event["architecture_refs"], "decision": decision,
                          "evidence_status": "SIMULATED", "effect": "SIMULATION_ONLY"}
            digest = _hash(descriptor)
            artifact_id = "simulated:sha256:" + digest
            candidate_record = {"id": artifact_id, "sha256": digest, "descriptor": descriptor}
            event["candidate_ref"] = artifact_id
            event["candidate_sha256"] = digest
            for pin in stage.get("outputs", []):
                if status != "COMPLETED":
                    output = _typed(pin["type"], ref=event_id + "/output:" + pin["name"], reason=status)
                elif "source" in pin:
                    output = _source(pin["source"], pin["type"], values, inputs, events, feedback)
                    output["ref"] = event_id + "/output:" + pin["name"]
                elif pin["type"] not in BUILTIN_TYPES or pin["type"] in {"object", "any"}:
                    output = _typed(pin["type"], {"candidate_ref": artifact_id, "sha256": digest, "generation": generation,
                                                "stage_id": identity, "status": status, "decision": decision,
                                                "evidence_status": "SIMULATED"}, event_id + "/output:" + pin["name"])
                else:
                    output = _typed(pin["type"], ref=event_id + "/output:" + pin["name"], reason="UNDECLARED_OUTPUT_VALUE")
                event["outputs"][pin["name"]] = output
                if output["state"] == "UNKNOWN" and status == "COMPLETED":
                    event["reasons"].append("UNKNOWN_OUTPUT:" + pin["name"])
            if status != "COMPLETED" or finish is None or any(output["state"] == "UNKNOWN" for output in event["outputs"].values()):
                generation_record["status"] = result["status"] = "PARTIAL"
            trace_event = {**event, "inputs": {name: _trace_typed(item) for name, item in event["inputs"].items()},
                           "outputs": {name: _trace_typed(item) for name, item in event["outputs"].items()}}
            entry_bytes = _size(trace_event) + _size(candidate_record) + _size(event_id) + 16
            if trace_bytes + entry_bytes > MAX_TRACE_BYTES:
                result["status"] = generation_record["status"] = "PARTIAL"
                result["diagnostics"].append(_issue("EVOLUTION_TRACE_LIMIT", f"/generations/{generation}/stages/{identity}",
                                                   "Osiągnięto limit 8 MiB śladu; pozostałych etapów i generacji nie symulowano.", "warning"))
                stopped = True
                break
            trace_bytes += entry_bytes
            events[identity] = event
            result["events"].append(trace_event)
            result["artifacts"].append(candidate_record)
            generation_record["event_ids"].append(event_id)
        finishes = [event["finish"] for event in events.values()]
        generation_record["finish"] = max(finishes) if finishes and not stopped and all(value is not None for value in finishes) else None
        result["generations"].append(generation_record)
        generation_start = generation_record["finish"]
        if stopped:
            break
        feedback = {binding["name"]: deepcopy(events[binding["from_stage"]]["outputs"][binding["output"]])
                    for binding in spec.get("feedback", [])}
    counts = {state: sum(event["status"] == state for event in result["events"]) for state in sorted(STATES)}
    result["metrics"] = {"generations": len(result["generations"]), "requested_generations": generations,
                         "completed_generations": sum(item["finish"] is not None for item in result["generations"]),
                         "trace_truncated": stopped, "steps": len(result["events"]), "candidate_descriptions": len(result["artifacts"]),
                         "status_counts": counts, "makespan": generation_start, "actual_executions": 0,
                         "actual_test_runs": 0, "materialized_files": 0}
    return result


def default_process(catalog=None):
    """Editable source-mapped design draft; source matches do not imply execution."""
    kinds = ["intention", "research", "hypothesis", "contract", "plan", "materialize_candidate", "verify", "evaluate", "next_generation"]
    names = ["Intencja", "Badanie", "Hipoteza", "Kontrakt", "Plan", "Opis kandydata materializacji", "Weryfikacja scenariusza", "Ocena i wybór mutacji", "Następna generacja"]
    type_names = ["intention", "evidence", "hypothesis", "contract", "plan", "candidate", "verification", "decision", "generation"]
    role_hints = {"intention": ("mission", "intention", "intent"), "research": ("research", "evidence"),
                  "hypothesis": ("hypothes", "falsif"), "contract": ("contract", "schema"), "plan": ("plan", "mission"),
                  "materialize_candidate": ("factory", "materializ", "bean"), "verify": ("test", "validat", "check"),
                  "evaluate": ("evaluat", "homeostas", "evolution"), "next_generation": ("evolution", "generation", "mutation")}
    nodes = catalog.get("nodes", []) if isinstance(catalog, dict) else []
    if not isinstance(nodes, list):
        nodes = []
    valid_nodes = [node for node in nodes if isinstance(node, dict) and _text(node.get("id"))]
    def mapped(kind):
        matches = []
        for node in valid_nodes:
            source, semantic = node.get("source", {}), node.get("semantic", {})
            source = source if isinstance(source, dict) else {}
            semantic = semantic if isinstance(semantic, dict) else {}
            text = " ".join(str(x) for x in (node.get("name", ""), source.get("path", ""), semantic.get("role", ""))).lower()
            if any(hint in text for hint in role_hints[kind]):
                matches.append(node)
        matches.sort(key=lambda node: (node.get("repository_id") != "ai_platform", node["id"]))
        return [node["id"] for node in matches[:12]]
    stages = []
    for index, kind in enumerate(kinds):
        stage = {"id": kind, "name": names[index], "kind": kind, "duration": 1,
                 "depends_on": [] if index == 0 else [kinds[index - 1]],
                 "inputs": [], "outputs": [{"name": "result", "type": "lion." + type_names[index] + "/v1"}],
                 "architecture_refs": mapped(kind), "gate": {"op": "literal", "value": True}}
        if index == 0:
            stage["inputs"] = [{"name": "goal", "type": "string", "required": True, "source": {"kind": "assumption", "name": "intention"}},
                               {"name": "previous_generation", "type": "lion.generation/v1", "required": False, "source": {"kind": "feedback", "name": "generation_state"}}]
        elif kind == "evaluate":
            stage["inputs"] = [{"name": "verification", "type": "lion.simulated-observation/v1", "required": True,
                                "source": {"kind": "observation", "stage_id": "verify"}},
                               {"name": "hypothesis", "type": "lion.simulated-observation/v1", "required": True,
                                "source": {"kind": "observation", "stage_id": "hypothesis"}}]
        else:
            stage["inputs"] = [{"name": "previous", "type": "lion." + type_names[index - 1] + "/v1", "required": True,
                                "source": {"kind": "stage", "stage_id": kinds[index - 1], "output": "result"}}]
        if kind in {"research", "hypothesis", "verify"}:
            stage["gate"] = {"op": "assumption", "name": {"research": "research_available", "hypothesis": "hypothesis_viable", "verify": "verification_passes"}[kind]}
        stages.append(stage)
    return {"schema": PROCESS_SCHEMA, "id": "process:ai_platform:evolution", "name": "ai_platform — projektowanie kolejnych generacji",
            "description": "Edytowalny scenariusz dziewięciu ról, jawnych kontraktów i feedback. Mapowania źródłowe są kandydatami do przeglądu.",
            "qualification": "SOURCE_MAPPED_DESIGN_DRAFT" if valid_nodes else "DESIGN_DRAFT",
            "architecture_catalog_id": catalog.get("catalog_id", catalog.get("id")) if isinstance(catalog, dict) else None,
            "assumptions": {"intention": {"type": "string", "value": "Rozwijać ai_platform na podstawie kontraktów i falsyfikacji."},
                            "research_available": {"type": "boolean", "value": True},
                            "hypothesis_viable": {"type": "boolean", "value": True},
                            "verification_passes": {"type": "boolean", "value": True}},
            "stages": stages,
            "feedback": [{"name": "generation_state", "from_stage": "next_generation", "output": "result",
                          "type": "lion.generation/v1", "initial": {"generation": 0, "status": "INITIAL_DESIGN"}}],
            "mutations": [{"id": "repair", "name": "Napraw kontrakt po falsyfikacji lub niepowodzeniu", "priority": 30,
                           "when": {"op": "or", "args": [{"op": "status", "stage_id": "hypothesis", "equals": "FALSIFIED"},
                                                           {"op": "status", "stage_id": "verify", "equals": "FAILED"}]}},
                          {"id": "refine", "name": "Rozwiń przyjętego kandydata", "priority": 20,
                           "when": {"op": "status", "stage_id": "verify", "equals": "COMPLETED"}},
                          {"id": "investigate", "name": "Uzupełnij brakujące przesłanki", "priority": 10,
                           "when": {"op": "literal", "value": True}}],
            "invariants": POLICY.copy()}
