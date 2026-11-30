"""Curated, source-bound design seeds. No source code is imported or executed."""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
from uuid import uuid4

from .importers import describe_file_interface

SCHEMA = "lion.polyhedral.studio/v2"
DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "federation_sources.json"
if not DATA_PATH.is_file():
    DATA_PATH = Path(__file__).with_name("data") / "federation_sources.json"
SNAPSHOT_REF = "0e24fd481697bf85fd5c4a4fdb93c39a757ff463"

RELATION_TYPES = [
    ("dataflow", "Przepływ wartości", "Typowane porty i jawne przekształcenie parametrów."),
    ("exposes", "Delegacja portu", "Publiczny port rodzica wskazuje port bezpośredniego dziecka."),
    ("DEPENDS_ON", "Zależność źródłowa", "Zależność zadeklarowana w źródłowym grafie federacji."),
    ("GLOBAL_ARCHITECTURE_OWNER", "Właściciel architektury", "Wskazanie właściciela znaczenia; nie runtime authority."),
    ("fulfills_role", "Pełni rolę", "Wersjonowane przypisanie roli w tej ramie projektowej."),
    ("requires", "Wymaga kontraktu", "Semantyczna zależność projektu; nie potwierdzone wywołanie."),
    ("supports", "Wspiera", "Powiązanie odpowiedzialności, z zachowaniem źródła i zakresu."),
    ("refines", "Uszczegóławia", "Rozwinięcie widoku, odrębne od fizycznego zawierania."),
    ("evidence_for", "Dowód o zakresie", "Materiał wspierający konkretną tezę, bez promocji do live truth."),
    ("defines", "Definiuje", "Wyższa rama definiuje odpowiedzialność niższego poziomu abstrakcji."),
    ("realized_by", "Opis realizacji", "Powiązanie roli z lokalnym plikiem; nie potwierdzenie wykonania."),
    ("precedes", "Poprzedza w planie", "Jawne ograniczenie czasu między zadaniami; bez uruchamiania zadań."),
]

REPO_LABELS = {
    "ai_platform": ("ai_platform", "Architektura, kontrakty i integracja", "composition"),
    "swarm": ("Swarm", "Wykonanie, workload i telemetria", "routing"),
    "chunk-chunk": ("HMK · chunk-chunk", "Semantyka przejść i profil 9D", "context"),
    "glitchlab": ("GlitchLab", "Delta, inwarianty i ewolucja", "evolution"),
    "HA2D": ("HA2D", "Kontekst, pamięć i replay", "knowledge"),
    "hipotezy_nadawcze_LLM": ("Hipotezy LLM", "Hipotezy, eksperymenty i falsyfikacja", "cognition"),
    "mosaic_lab_pro.py": ("Mosaic Lab", "Graf, geometria i poziomy abstrakcji", "composition"),
    "sbom": ("SBOM · AID", "Tożsamość bajtów i pochodzenie", "provenance"),
    "SymulacjaKaskadySieciowej": ("Symulacja", "Scenariusze i analiza wrażliwości", "cognition"),
    "writeups": ("Writeups", "Korpus badań i dowodów", "knowledge"),
}

# These are view groups, not newly claimed production services.
ROLE_GROUPS = [
    ("architecture", "Architektura i metarama", "composition", "architecture", "SEM", ["architecture-knowledge", "architecture-projection", "formalization-kernel", "code-perception"]),
    ("semantic", "Semantyka i kontekst", "context", "SemanticScaffold", "SEM", ["mission-intent", "query-plan", "rag-context-envelope", "semantic-scaffold", "semantic-relevance"]),
    ("communication", "Rozmowa i poznanie", "routing", "CommunicationEnvelope", "SEM", ["communication-envelope", "cognitive-invocation", "model-call-v2", "model-release"]),
    ("factory", "Fabryka i kompozycja", "composition", "BeanFactory", "SEM", ["bean-factory"]),
    ("process", "Proces i misje", "lifecycle", "process_language", "SEM", ["process-contract-language", "fleet-mission-ir"]),
    ("authority", "Dopuszczenie i efekty", "boundary", "authority", "MAND", ["authority-effect", "trusted-runtime"]),
    ("evidence", "Dowody i rekonsyliacja", "observability", "reconciliation", "INF", ["evidence-bound-learning", "observability-reconciliation"]),
    ("evolution", "Ewolucja i zmiana", "evolution", "autonomy", "SEM", ["evolutionary-epoch", "governed-self-implementation"]),
]


def _base(name: str, template: str) -> dict:
    return {
        "schema": SCHEMA, "project_id": str(uuid4()), "name": name, "revision": 0,
        "frame": {"id": "lion.frame.design", "version": "2.0", "description":
            "Wersjonowana rama ról, typowanych portów, relacji i dowodów.",
            "assumptions": ["Położenie jest projekcją, nie źródłem znaczenia.",
                "Zawieranie, własność semantyczna i zależność to różne relacje.",
                "Specyfikacja, kandydat, instancja i obserwacja pozostają odrębne."],
            "metadata": {"geometry_profile": "truncated-octahedron-14",
                "geometry_mapping": "lion.studio.face-role-view/v1",
                "native_sh_ports_equivalent": False}},
        "artifacts": [], "relations": [], "groups": [],
        "relation_types": [{"id": i, "label": label, "description": desc} for i, label, desc in RELATION_TYPES],
        "metadata": {"template": template, "authority_effect": "NONE", "runtime_effect": "NONE",
            "runtime_observed": False, "initial_scope": None},
    }


def _artifact(aid: str, name: str, kind: str, parent: str | None = None,
              position=(0, 0, 0), description="", sources=None, **metadata) -> dict:
    return {
        "id": aid, "name": name, "kind": kind, "parent_id": parent, "revision": 1,
        "description": description, "owner_ref": "", "position": list(position), "size": 1,
        "axes": {"evidence": "DECLARED", "materialization": "DESIGN", "currentness": "UNVERIFIED",
                 "plane": "SEM", "detail": "L1", "temporal": "PRESENT", "domain": ""},
        "metadata": metadata, "sources": deepcopy(sources or []), "parameters": {}, "tiles": [],
    }


def _parameter(value, type_="number", unit="", description="") -> dict:
    return {"type": type_, "value": value, "unit": unit, "description": description, "origin": "CONFIGURED"}


def _tile(aid: str, face: str, label: str, *, role="interface", description="", ports=None) -> dict:
    return {"id": aid + ":" + face, "face": face, "role": role, "label": label,
            "description": description, "ports": deepcopy(ports or [])}


def _port(pid: str, direction: str, type_="object", parameter="", unit="", name="", schema_ref="") -> dict:
    return {"id": pid, "name": name or pid, "direction": direction, "type": type_,
            "unit": unit, "parameter": parameter, "capacity": 0, "schema_ref": schema_ref}


def _relation(rid: str, source: str, target: str, kind: str, name: str, *, sources=None, **metadata) -> dict:
    return {"id": rid, "name": name, "kind": kind,
            "source": {"artifact_id": source}, "target": {"artifact_id": target},
            "source_revision": 1, "target_revision": 1, "contract_ref": "", "description": "",
            "group_id": None, "polarity": "positive", "modality": "declared", "critical": False,
            "axes": {"evidence": "DECLARED", "materialization": "DESIGN", "currentness": "UNVERIFIED"},
            "bindings": [], "gate": {"op": "all", "args": []},
            "sources": deepcopy(sources or []), "metadata": metadata}


def _source(record: dict, pointer="$", *, ref=None, repo="DonkeyJJLove/ai_platform") -> dict:
    return {"path": "pkg03/" + record["attachment_path"], "repo": repo,
            "ref": record.get("ref", ref or "attachment-sha256:" + record["attachment_sha256"]),
            "sha256": record["attachment_sha256"],
            "status": "SOURCE_SNAPSHOT", "pointer": pointer,
            "runtime_verified_here": False, "reference_kind": "ATTACHMENT_BYTES"}


def _ring(index: int, count: int, radius=6.0) -> list[float]:
    angle = 2 * math.pi * index / max(count, 1)
    return [round(radius * math.cos(angle), 4), round(radius * math.sin(angle), 4), 0]


def _federation() -> dict:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    project = _base("LION · federacja i metarama", "federation")
    project["metadata"].update(initial_scope="federation", initial_selection="repo:ai_platform",
        source_selection="data/federation_sources.json", source_claim_policy=data["policy"],
        known_boundaries=data["known_boundaries"], layout_kind="SEMANTIC_VIEW_NOT_DEPLOYMENT",
        observation_vector_ai_platform_ref=SNAPSHOT_REF)
    project["frame"]["assumptions"].extend([
        "Role repozytoriów pochodzą z historycznej macierzy; ich realizacja runtime nie została tu odczytana.",
        "Macierz ról i wektor obserwacji mają różne HEAD. Każde twierdzenie zachowuje własny przedmiot.",
        "Nowy układ kafli jest kandydatem widoku, bez tworzenia nowych ownerów.",
    ])
    role_source = data["repository_roles"]["source"]
    owner_source = data["semantic_owners"]["source"]
    root = _artifact("federation", "LION · cała federacja", "application", description=
        "Wspólna rama kontraktów, zdolności i dowodów. Wejdź do środka, aby zobaczyć repozytoria; "
        "wejdź do ai_platform, aby zobaczyć role i ich natywne kontrakty.", sources=[_source(role_source)],
        containment_semantics="DESIGN_NAVIGATION", not_a_global_scheduler=True)
    root["tiles"] = [_tile(root["id"], "composition", "Kompozycja federacji", role="frame"),
                     _tile(root["id"], "provenance", "Źródła i epoki", role="evidence")]
    project["artifacts"].append(root)
    observed = {x["repository"]: x for x in data["observation_vector"]["record"]["repositories"]}
    repo_ids = {}
    peer_index = 0
    for index, rec in enumerate(data["repository_roles"]["records"]):
        short = rec["repository"].split("/", 1)[1]
        aid = "repo:" + short
        repo_ids[rec["repository"]] = aid
        label, role, face = REPO_LABELS[short]
        pos = [0, 0, 0] if short == "ai_platform" else _ring(peer_index, 9, 8.5)
        if short != "ai_platform":
            peer_index += 1
        source = _source(role_source, f"$/repositories/{index}")
        artifact = _artifact(aid, label, "repository", "federation", pos, role,
            [source], native_tile_id=rec["tile_id"], repository=rec["repository"],
            declared_roles=rec["roles"], semantic_exports=rec["semantic_exports"],
            semantic_imports=rec["semantic_imports"], capabilities=rec["capabilities"],
            repository_role_snapshot={k: rec[k] for k in ("branch", "head", "tree")},
            separate_observation_snapshot=observed.get(rec["repository"], {}),
            maximum_authority_is_not_grant=rec["maximum_authority"],
            view_mapping="PROPOSED_GEOMETRIC_GROUPING")
        artifact["owner_ref"] = rec["global_owner"] + ":LION/architecture/v1_5/README.md"
        artifact["size"] = 1.0
        artifact["axes"].update(evidence="IMPORTED_SOURCE_CLAIM", materialization="SOURCE_DESCRIPTOR",
                                currentness="SNAPSHOT_ONLY", plane=rec["layers"][0], temporal="HISTORICAL")
        artifact["tiles"] = [
            _tile(aid, face, role, role="repository_role", description=" / ".join(rec["roles"])),
            _tile(aid, "input", "Importowane znaczenia", description=", ".join(rec["semantic_imports"]),
                  ports=[_port("semantic-in", "in", schema_ref="lion.semantic-descriptor/design")]),
            _tile(aid, "output", "Eksportowane znaczenia", description=", ".join(rec["semantic_exports"]),
                  ports=[_port("semantic-out", "out", schema_ref="lion.semantic-descriptor/design")]),
        ]
        # Provenance may already be the role face; IDs must stay unique within the artifact.
        if face != "provenance":
            artifact["tiles"].append(_tile(aid, "provenance", "Pochodzenie deklaracji", role="evidence"))
        project["artifacts"].append(artifact)
        if short != "ai_platform":
            child = deepcopy(artifact)
            child.update(id="role:" + short, name=role, kind="role", parent_id=aid, position=[0, 0, 0])
            child["metadata"]["view_mapping"] = "DESIGN_ROLE_PROJECTION"
            child["axes"].update(detail="L2")
            for tile in child["tiles"]:
                tile["id"] = child["id"] + ":" + tile["face"]
            project["artifacts"].append(child)
    dep_source = data["repository_dependency_graph"]["source"]
    for index, rec in enumerate(data["repository_dependency_graph"]["edges"]):
        edge = _relation("federation-edge:" + str(index), repo_ids[rec["source"]], repo_ids[rec["target"]],
            rec["relation"], "Właściciel architektury" if rec["relation"] == "GLOBAL_ARCHITECTURE_OWNER" else "Zależność znaczenia",
            sources=[_source(dep_source, f"$/edges/{index}")], native_evidence_ref=rec["evidence_ref"],
            is_runtime_call=False)
        edge["axes"].update(evidence="IMPORTED_SOURCE_CLAIM", materialization="SOURCE_DESCRIPTOR", currentness="SNAPSHOT_ONLY")
        project["relations"].append(edge)
    owners = {x["concept"]: x for x in data["semantic_owners"]["records"]}
    elements = {x["element_id"]: x for x in data["architecture_projection"]["elements"]}
    proj_source = data["architecture_projection"]["source"]
    for index, (key, label, face, concept, plane, member_ids) in enumerate(ROLE_GROUPS):
        aid = "ai-role:" + key
        owner = owners[concept]
        role = _artifact(aid, label, "role", "repo:ai_platform", _ring(index, 8, 5),
            "Widok odpowiedzialności istniejących źródeł. Wejdź do środka, aby rozwinąć kontrakty.",
            [_source(owner_source, owner["source_pointer"])], grouping_status="DESIGN_VIEW", native_owner_concept=concept)
        role["owner_ref"] = "DonkeyJJLove/ai_platform:" + owner["primary"]
        role["axes"].update(evidence="SOURCE_DERIVED_VIEW", materialization="DESIGN", currentness="SNAPSHOT_ONLY", plane=plane, detail="L1")
        role["tiles"] = [_tile(aid, face, label, role=concept), _tile(aid, "contract", "Kontrakty i właściciel", role="contract")]
        project["artifacts"].append(role)
        for n, element_id in enumerate(member_ids):
            rec = elements[element_id]
            status = rec["status"]["status"]
            target = status == "TARGET_ONLY"
            native_path = rec["source_path"] or rec["target_ref"]
            contract = _artifact("native:" + element_id, rec["symbol"] or rec["label"],
                "candidate" if target else "contract" if status == "CONTRACT_ONLY" else "component",
                aid, _ring(n, len(member_ids), 3.5) if len(member_ids) > 1 else [0, 0, 0],
                rec["label"] + ". Klasyfikacja przytoczona ze źródłowej projekcji; brak nowego odbioru runtime.",
                [_source(proj_source, rec["source_pointer"])],
                native_element_id=element_id, native_symbol=rec["symbol"], native_path=native_path,
                source_status_claim=rec["status"], projection_input_tree=data["architecture_projection"]["projection_input_tree"],
                runtime_evidence="NONE")
            contract["owner_ref"] = "DonkeyJJLove/ai_platform:" + native_path
            contract["axes"].update(evidence="TARGET" if target else "IMPORTED_SOURCE_CLAIM",
                materialization="TARGET" if target else "SOURCE_DESCRIPTOR", currentness="SNAPSHOT_ONLY",
                plane=plane, detail="L2", temporal="FUTURE" if target else "HISTORICAL", domain=rec["layer"])
            contract["tiles"] = [_tile(contract["id"], "contract", rec["symbol"] or "Projekt fabryki", role="native_contract"),
                _tile(contract["id"], "provenance", "Źródło deklaracji", role="evidence")]
            project["artifacts"].append(contract)
    extras = {x["id"]: x for x in data["additional_sources"]}
    for index, (source_id, symbol, description) in enumerate([
        ("bean-spec", "BeanSpec / BeanInstance", "Specyfikacja zdolności i odrębna instancja."),
        ("composition-spec", "CompositionContract", "Wersje spec/impl, porty, zależności i warunki kompozycji."),
        ("mosaic-cell", "MosaicCell", "Czasowy cykl FORM–ATTEST–OPERATE–OBSERVE–RECONCILE–DISSOLVE."),
    ]):
        rec = extras[source_id]
        node = _artifact("native:" + source_id, symbol, "contract", "ai-role:factory",
            [-4 + index * 4, -5, 0], description, [_source(rec, "symbol:" + symbol.split(" / ")[0])],
            specification_not_instance=True, source_class="ARCHIVED_CONTRACT_SOURCE")
        node["axes"].update(evidence="SOURCE_SNAPSHOT", materialization="SOURCE_DESCRIPTOR", currentness="SNAPSHOT_ONLY", detail="L2", temporal="HISTORICAL")
        node["owner_ref"] = "DonkeyJJLove/ai_platform:" + rec["attachment_path"].split("/ai_platform/", 1)[1]
        node["tiles"] = [_tile(node["id"], "contract", symbol, role="contract")]
        project["artifacts"].append(node)
    atlas = extras["atlas-r3"]
    evidence = _artifact("evidence:atlas-r3", "Atlas R3 · granice rozpoznania", "evidence", "ai-role:evidence", [0, -4, 0],
        "AS-IS PARTIAL. Historyczne 18 prób trzech kontraktów; T10/T16 odtwarzają granice walidacji. "
        "Nie są odbiorem całej aplikacji.", [_source(atlas, "R3-A02;R3-A03;R3-A12;R3-A13", repo="")],
        result_scope="HISTORICAL_SCOPED_CONTRACT_PROBES", previous_result_reexecuted=False,
        unresolved=["Rozwiązanie payload_ref", "Domknięcie lokalnych i zewnętrznych końców relacji", "Nowa obserwacja runtime"])
    evidence["axes"].update(evidence="HISTORICAL_REPORT", materialization="DOCUMENT", currentness="SNAPSHOT_ONLY", temporal="HISTORICAL", detail="L6")
    evidence["tiles"] = [_tile(evidence["id"], "observability", "Zakres wyniku", role="evidence")]
    project["artifacts"].append(evidence)
    # These links are an explicit analytical view, never imported live call traces.
    pairs = [("semantic", "communication"), ("semantic", "factory"), ("factory", "process"),
             ("process", "authority"), ("authority", "evidence"), ("evidence", "evolution"),
             ("evolution", "architecture"), ("architecture", "semantic")]
    for index, (left, right) in enumerate(pairs):
        edge = _relation("view-flow:" + str(index), "ai-role:" + left, "ai-role:" + right, "supports",
            "Powiązanie odpowiedzialności", sources=[_source(atlas, "R3-I040;R3-D102", repo="")],
            view_status="ANALYTICAL_DESIGN", not_a_runtime_trace=True)
        edge["description"] = "Analityczny widok obiegu; rzeczywisty consumer i odbiór mają osobne dowody."
        project["relations"].append(edge)
    chain = ["mission-intent", "query-plan", "rag-context-envelope", "semantic-scaffold", "semantic-relevance"]
    for index, (left, right) in enumerate(zip(chain, chain[1:])):
        project["relations"].append(_relation("semantic-chain:" + str(index), "native:" + left, "native:" + right,
            "supports", "Łańcuch reprezentacji", sources=[_source(extras["semantic-cloud-target"], "Canonical chain")],
            validation_scope="CONTRACT_RELATION_NOT_E2E_EXECUTION"))
    project["relations"].append(_relation("evidence:scope", "evidence:atlas-r3", "native:evidence-bound-learning", "evidence_for",
        "Zakres i granice dowodów", sources=[_source(atlas, "R3-I036;R3-A02;R3-A03", repo="")]))
    project["groups"] = [
        {"id": "group:repos", "name": "Repozytoria federacji", "description": "Źródłowe role, bez twierdzenia o deployment.",
         "artifact_ids": list(repo_ids.values()), "relation_ids": [r["id"] for r in project["relations"] if r["id"].startswith("federation-edge:")]},
        {"id": "group:core", "name": "Role ai_platform", "description": "Kandydat widoku kompozycji istniejących ownerów.",
         "artifact_ids": ["ai-role:" + row[0] for row in ROLE_GROUPS],
         "relation_ids": [r["id"] for r in project["relations"] if r["id"].startswith("view-flow:")]},
    ]
    return project


def _demo() -> dict:
    project = _base("Laboratorium · zależność czasu i bramki", "demo")
    project["metadata"].update(initial_scope="demo", initial_selection="demo:producer",
        expected_result={"demo:plan.duration": 8, "demo:accepted.duration": 8,
                         "demo:false.duration": None, "demo:unknown.duration": None},
        exercise="Zmień completed albo duration producenta i ponownie uruchom symulację. Wynik jest modelem, nie pomiarem.")
    root = _artifact("demo", "Wspólna rama czasu", "application", description=
        "Etap A podaje czas. Etap B skaluje plan ×2. Odbiorca czeka na zakończenie i próg 6 s. "
        "Dwie gałęzie kontrolne pokazują FALSE oraz UNKNOWN.")
    project["artifacts"].append(root)
    for aid, name, pos, value in [
        ("demo:producer", "Etap A · producent", [-6, 0, 0], 4),
        ("demo:plan", "Etap B · plan ×2", [-1, 0, 0], None),
        ("demo:accepted", "Odbiorca · warunek spełniony", [4, 0, 0], None),
        ("demo:false", "Gałąź FALSE", [4, 4, 0], None),
        ("demo:unknown", "Gałąź UNKNOWN", [4, -4, 0], None),
    ]:
        node = _artifact(aid, name, "component", "demo", pos, "Syntetyczny przykład do edycji i symulacji.", simulation_only=True)
        node["parameters"] = {"duration": _parameter(value, unit="s", description="Zadany czas modelowy; null oznacza UNKNOWN.")}
        node["tiles"] = [
            _tile(aid, "input", "Czas wejściowy", ports=[_port("in", "in", "number", "duration", "s", "Czas")]),
            _tile(aid, "output", "Czas wynikowy", ports=[_port("out", "out", "number", "duration", "s", "Czas")]),
        ]
        if aid == "demo:producer":
            node["parameters"].update(completed=_parameter(True, "boolean", description="Deklaracja ukończenia etapu A."),
                                      observed=_parameter(None, "boolean", description="Brak obserwacji; bramka pozostaje UNKNOWN."))
            node["tiles"].append(_tile(aid, "observability", "Zakończenie i obserwacja", role="state"))
        project["artifacts"].append(node)

    def comparison(op, aid, parameter, value, type_, unit=""):
        return {"op": op, "left": {"artifact_id": aid, "parameter": parameter},
                "right": {"value": value, "type": type_, "unit": unit}}

    for rid, source, target, factor, gate in [
        ("demo:scale", "demo:producer", "demo:plan", 2, {"op": "literal", "value": True}),
        ("demo:ready", "demo:plan", "demo:accepted", 1, {"op": "all", "args": [
            comparison("gte", "demo:plan", "duration", 6, "number", "s"),
            comparison("eq", "demo:producer", "completed", True, "boolean")]}),
        ("demo:blocked", "demo:plan", "demo:false", 1,
            comparison("eq", "demo:producer", "completed", False, "boolean")),
        ("demo:missing", "demo:plan", "demo:unknown", 1,
            comparison("eq", "demo:producer", "observed", True, "boolean")),
    ]:
        edge = _relation(rid, source, target, "dataflow", "Czas ×2" if factor == 2 else "Przekaż po spełnieniu warunku", simulation_only=True)
        edge["source"].update(tile_id=source + ":output", port_id="out")
        edge["target"].update(tile_id=target + ":input", port_id="in")
        edge["bindings"] = [{"source_parameter": "duration", "target_parameter": "duration",
                             "transform": "scale" if factor == 2 else "identity", "factor": factor, "offset": 0}]
        edge["gate"] = gate
        edge["critical"] = rid == "demo:ready"
        project["relations"].append(edge)
    return project


def _local_file(relative_path: str) -> tuple[dict, dict | None]:
    """Bind source and file interface to one byte read; never execute file content."""
    module_dir = Path(__file__).resolve().parent
    package_root = module_dir.parents[1]
    candidate = package_root / relative_path
    if not (package_root / "src" / "lion_studio" / "seeds.py").is_file():
        # Installed package: only resolve files actually shipped beside this module.
        package_root = module_dir
        prefix = "src/lion_studio/"
        candidate = module_dir / (relative_path[len(prefix):] if relative_path.startswith(prefix) else relative_path)
    source = {"path": relative_path, "repo": "local:LION_POLYHEDRAL_ARTIFACT_R1",
              "ref": "", "sha256": "", "pointer": "$",
              "status": "SOURCE_UNAVAILABLE", "reference_kind": "LOCAL_FILE_BYTES",
              "runtime_verified_here": False}
    try:
        resolved = candidate.resolve(strict=True)
        if not resolved.is_relative_to(package_root) or not resolved.is_file():
            return source, None
        if resolved.stat().st_size > 2 * 1024 * 1024:
            source["status"] = "SOURCE_OVER_SIZE_LIMIT"
            return source, None
        data = resolved.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
    except OSError:
        return source, None
    source.update(sha256=digest, ref="sha256:" + digest, status="LOCAL_BYTES_SNAPSHOT", bytes=len(data))
    return source, describe_file_interface(relative_path, data)


def _local_source(relative_path: str) -> dict:
    return _local_file(relative_path)[0]


def _level(identifier: str, rank: int) -> dict:
    return {"level": {"id": identifier, "rank": rank, "frame_ref": "lion.frame.design"},
            "meaning": "ABSTRACTION_ORDER", "documentation_detail_axis": "INDEPENDENT"}


def _temporal() -> dict:
    """Editable fork/join design, independent of geometry and live execution."""
    project = _base("Laboratorium · czas i oczekiwanie", "temporal")
    project["metadata"].update(initial_scope="temporal", initial_selection="temporal:research",
        source_policy="Czasy są deklaracjami syntetycznego scenariusza; nie pochodzą z obserwacji runtime.",
        expected_schedule={"unit": "s", "baseline_makespan": 9,
            "slow_test_design": {"duration": 7, "makespan": 11},
            "fast_prototype": {"duration": 3, "makespan": 7}},
        exercise="Uruchom analizę czasu. W scenariuszu zmień czas projektu testów z 3 na 7 s albo prototypu z 5 na 3 s.",
        simulation_only=True)
    project["frame"]["assumptions"].extend([
        "Czas scenariusza jest liczony od wspólnego zera; zadania nie są uruchamiane.",
        "Relacje czasu są jawne. Rodzic, pozycja 3D i poziom abstrakcji nie narzucają kolejności.",
        "Walidacja czeka na oba wyniki: prototyp i projekt testów.",
    ])
    source = _local_source("docs/TEMPORAL_RELATIONS.md")
    source["pointer"] = "#przyklad-dwoch-rownoleglych-galezi"
    source_ref = "docs/TEMPORAL_RELATIONS.md#przyklad-dwoch-rownoleglych-galezi"
    root = _artifact("temporal", "Proces badania i materializacji", "application", description=
        "Badanie otwiera dwie równoległe gałęzie. Walidacja zaczyna się po ukończeniu obu. "
        "Wartości są edytowalnym planem, nie pomiarem wykonania.", sources=[source],
        topology=_level("application", 1), simulation_only=True)
    root["tiles"] = [_tile(root["id"], "composition", "Dwie gałęzie i wspólny wynik", role="process")]
    project["artifacts"].append(root)
    frame = _artifact("temporal:frame", "Metarama procesu", "specification", "temporal", [-6, 5, -4],
        "Definiuje role czterech zadań. Jest rodzeństwem zadań w widoku zawierania, lecz ma wyższy poziom abstrakcji.",
        [source], topology=_level("metaframe", 2), simulation_only=True)
    frame["tiles"] = [_tile(frame["id"], "contract", "Kontrakt zależności czasu", role="metaframe")]
    project["artifacts"].append(frame)
    tasks = [
        ("research", "Badanie", [-6, 0, 0], 2,
         "Ustalenie hipotezy i kryteriów. Obie gałęzie czekają na wynik badania."),
        ("prototype", "Prototyp", [0, 1.8, 0], 5,
         "Przygotowanie kandydata realizacji. Może przebiegać równolegle z projektem testów."),
        ("test-design", "Projekt testów", [0, -2.5, 0], 3,
         "Przygotowanie przypadków falsyfikacji. Walidacja potrzebuje wyniku tej gałęzi."),
        ("validation", "Walidacja", [6, 0, 0], 2,
         "Wspólny następca: czeka na prototyp i projekt testów. Zadany termin scenariusza wynosi 9 s."),
    ]
    for key, label, position, duration, description in tasks:
        aid = "temporal:" + key
        node = _artifact(aid, label, "component", "temporal", position, description, [source],
            topology=_level("activity", 0), simulation_only=True,
            timing_source="DECLARED_DESIGN_NOT_RUNTIME",
            timing={"duration": duration, "unit": "s", "release": 0,
                    "deadline": 9 if key == "validation" else None,
                    "source_ref": source_ref, "description": "Syntetyczny czas zadania do analizy scenariusza."})
        node["tiles"] = [_tile(aid, "lifecycle", "Czas i warunki rozpoczęcia", role="activity"),
                         _tile(aid, "contract", "Zadeklarowana odpowiedzialność", role=key)]
        project["artifacts"].append(node)
        project["relations"].append(_relation("temporal:defines:" + key, frame["id"], aid,
            "defines", "Metarama definiuje zadanie", sources=[source],
            topology={"level_relation": "defines"}, simulation_only=True))
    for left, right in [("research", "prototype"), ("research", "test-design"),
                        ("prototype", "validation"), ("test-design", "validation")]:
        edge = _relation("temporal:fs:" + left + ":" + right, "temporal:" + left,
            "temporal:" + right, "precedes", "Ukończenie poprzednika pozwala rozpocząć następcę",
            sources=[source], topology={"level_relation": "peer"}, simulation_only=True,
            timing_source="DECLARED_DESIGN_NOT_RUNTIME",
            timing={"kind": "FS", "lag": 0, "unit": "s",
                    "description": "Wymagana zależność finish → start, bez dodatkowego opóźnienia."})
        edge["description"] = "Następca czeka na spełnienie wszystkich swoich jawnych ograniczeń czasu."
        project["relations"].append(edge)
    project["groups"] = [{"id": "temporal:parallel", "name": "Równoległe gałęzie",
        "description": "Grupa nawigacyjna. Równoległość wynika z grafu zależności czasu, nie z członkostwa w grupie.",
        "artifact_ids": ["temporal:prototype", "temporal:test-design"],
        "relation_ids": ["temporal:fs:prototype:validation", "temporal:fs:test-design:validation"]}]
    return project


def _studio() -> dict:
    """The editor describes its own composition without claiming introspected runtime."""
    project = _base("Studio · aplikacja jako artefakt", "studio")
    project["metadata"].update(initial_scope="studio", initial_selection="studio:frame",
        source_policy="Deskryptory bajtów lokalnych plików w chwili tworzenia projektu. Brak obserwacji wykonania.",
        abstraction_order=["implementation", "application", "metaframe"],
        documentation_levels_are_separate=True)
    project["frame"]["assumptions"].extend([
        "Studio podlega tej samej powłoce opisu co edytowane artefakty.",
        "Poziom abstrakcji topology.level jest odrębny od ziarnistości dokumentacji L0–L6.",
        "Deskryptor pliku identyfikuje bajty realizacji, nie tożsamość procesu runtime.",
        "main jest lokalnym punktem kompozycji i startu aplikacji.",
    ])
    root = _artifact("studio", "0!n · LION 2.0", "application",
        description="Edytor jest artefaktem. Jego wnętrze wiąże ramę projektu, reguły modelu, pamięć, interfejs i import źródeł.",
        topology=_level("application", 1), containment_semantics="DESIGN_NAVIGATION", runtime_observed=False)
    root["tiles"] = [_tile("studio", "composition", "Wnętrze aplikacji", role="application"),
        _tile("studio", "contract", "Dokument projektu v2", role="contract"),
        _tile("studio", "provenance", "Kod i historia projektu", role="provenance")]
    project["artifacts"].append(root)
    frame = _artifact("studio:frame", "Metarama · kontrakt Studio", "specification", "studio", [0, 0, 0],
        "Definiuje tożsamość, role, typy, relacje i zmianę. Wyższy poziom semantyczny; nadal obiekt tej samej powłoki.",
        [_local_source("STUDIO_CONTRACT.md")], topology=_level("metaframe", 2),
        defines_components=True, no_circular_bootstrap="Parser i walidator uruchamiane lokalnie przed odczytem kandydata.")
    frame["tiles"] = [_tile(frame["id"], "contract", "Założenia i niezmienniki", role="metaframe"),
        _tile(frame["id"], "evolution", "Rewizja ramy", role="revision")]
    project["artifacts"].append(frame)
    components = [
        ("artifact_core", "Rdzeń odczytu i artefaktyzacji", "identity", "Tworzy niezmienne odczyty, dopasowuje jawne metaparametry i projekcje artefaktów. Tożsamość obiektu pozostaje odrębna od digestu odczytu.",
         ["src/lion_studio/artifact_core/__init__.py", "src/lion_studio/artifact_core/readers.py", "src/lion_studio/artifact_core/profiles.py", "src/lion_studio/artifact_core/projection.py"]),
        ("self_reading", "Stały odczyt własnej konstrukcji", "provenance", "Odczytuje strukturę projektu, przypięte źródła Python i kandydatów relacji AST. Ten sam rdzeń artefaktyzuje własny modeler; bez importowania badanego kodu.",
         ["src/lion_studio/self_reading.py", "configs/self-model.json"]),
        ("artifact_evolution", "Skończona pętla odczytu i ewolucji", "evolution", "Porównuje odczyty, przygotowuje kandydatów zmiany, zachowuje kryteria i kontrprzykłady. Następna generacja wymaga ponownego odczytu źródeł.",
         ["src/lion_studio/artifact_evolution.py"]),
        ("model", "Model i reguły", "contract", "Walidacja struktur, typów, rewizji, topologii oraz ograniczona symulacja bramek.",
         ["src/lion_studio/model.py", "src/lion_studio/topology.py"]),
        ("temporal", "Czas i zależności", "lifecycle", "Analiza najwcześniejszych terminów i scenariuszy czasu bez uruchamiania zadań.",
         ["src/lion_studio/temporal.py"]),
        ("architecture", "Katalog architektury i nakładki", "composition", "Pełne wielopoziomowe modele, źródłowe relacje i ograniczone widoki 3D z ręczną nakładką projektu.",
         ["src/lion_studio/architecture.py", "src/lion_studio/catalog_store.py", "src/lion_studio/view_edits.py", "src/lion_studio/navigation.py"]),
        ("repositories", "Repozytoria i przypięte drzewa Git", "provenance", "Odkrywanie checkoutów, gałęzie, rekurencyjny odczyt commitów i jawne pobieranie repozytoriów bez checkoutu.",
         ["src/lion_studio/repositories.py"]),
        ("evolution", "Proces i generacje", "evolution", "Deterministyczna symulacja generacji, wejść i wyjść, falsyfikacji oraz wyboru mutacji; wyłącznie SIMULATION_ONLY.",
         ["src/lion_studio/evolution.py"]),
        ("workbench", "Warsztat architektury", "input", "Przeglądanie katalogów, źródeł, relacji, warstw, repozytoriów i procesów oraz ich ręczne modelowanie.",
         ["src/lion_studio/web/workbench.js", "src/lion_studio/web/workbench.css"]),
        ("store", "Pamięć projektu", "knowledge", "Rewizje projektu i dziennik zmian w SQLite; jawny konflikt zapisu.",
         ["src/lion_studio/store.py"]),
        ("knowledge", "Opisy i algorytmy", "knowledge", "Wersjonowane kontrakty opisowe, hipotezy i dowody oraz ograniczone, konfigurowalne transformacje parametrów.",
         ["src/lion_studio/knowledge.py"]),
        ("experiments", "Warianty i kandydaci niezmienników", "evolution", "Porównuje modele według tych samych przypiętych kryteriów. Zachowuje kontrprzykłady i UNKNOWN; wynik nie ustanawia samodzielnie nowej reguły.",
         ["src/lion_studio/variants.py"]),
        ("core_api", "CoreAPI · wewnętrzne CLI", "contract", "Kompiluje katalog poleceń z artefaktów, ról ścian, kafli, portów, relacji i procesów; wiąże jawne providery.",
         ["src/lion_studio/core_api.py", "run_core.py"]),
        ("routing_broker", "Niezależny broker przetwarzania", "routing", "Łączy funkcje deterministyczne, analizatory i providery modelowe; działa samodzielnie lub przez adapter lokalny.",
         ["src/lion_studio/routing_broker.py", "run_broker.py"]),
        ("runtime_bridge", "Runtime · adapter LION", "routing", "Odczytuje istniejące Mission Control i gateway, kompiluje żądania LPCL i przesyła jawne propozycje modelowe przez niezależnego brokera.",
         ["src/lion_studio/runtime_bridge.py"]),
        ("fleet", "Flota · drony logiczne i workery", "composition", "Wpisuje odczytane misje, drony, workery i modele w tę samą powłokę 14 ścian. Projektowane szablony są odrębne od obserwacji wykonania.",
         ["src/lion_studio/fleet.py"]),
        ("code_provider", "Provider zmiany kodu", "boundary", "Wykonuje dokładne plany zapisu w swoim worktree, sprawdza SHA i generację, zachowuje receipt, readback i kompensację.",
         ["src/lion_studio/studio_broker.py"]),
        ("lpcl", "LPCL · źródło i kompilator", "lifecycle", "Panel zachowuje dokładne źródło LPCL 1.2 i kompiluje je przypiętym kompilatorem ai_platform. Runtime pozostaje osobnym bindingiem.",
         ["src/lion_studio/lpcl.py", "src/lion_studio/data/lpcl_compiler_provenance.json"]),
        ("control", "Pokład · Mission Control", "input", "Łączy scenę 3D z opisami, algorytmami, LPCL, planami zmiany i interfejsem niezależnego brokera.",
         ["src/lion_studio/control_plane.py", "src/lion_studio/web/control-deck.js", "src/lion_studio/web/control-deck.css"]),
        ("server", "Lokalny interfejs HTTP", "routing", "Łączy edytor, model, zapis, import i eksport przez lokalne API.",
         ["src/lion_studio/server.py"]),
        ("renderer", "Geometria i wybór", "composition", "Rysuje bryły i relacje. Geometria jest projekcją opisu, bez nadawania uprawnień.",
         ["src/lion_studio/web/renderer.js"]),
        ("editor", "Interakcja i formularze", "input", "Użytkownik tworzy, opisuje, łączy i przegląda obiekty oraz ich wnętrza.",
         ["src/lion_studio/web/app.js", "src/lion_studio/web/index.html", "src/lion_studio/web/style.css"]),
        ("importers", "Źródła i kandydaci", "provenance", "Odczytowy indeks plików i eksport kandydatów z zachowaniem pochodzenia.",
         ["src/lion_studio/importers.py"]),
        ("bootstrap", "main · lokalny start", "lifecycle", "Ustala lokalną kompozycję i uruchamia serwer; punkt startu konkretnej aplikacji.",
         ["run_studio.py"]),
        ("seeds", "Fabryka opisów", "evolution", "Buduje edytowalne projekty federation, studio, demo, temporal i blank z jawnych źródeł.",
         ["src/lion_studio/seeds.py", "data/federation_sources.json"]),
    ]
    for index, (key, label, face, description, files) in enumerate(components):
        aid = "studio:" + key
        local_files = [_local_file(path) for path in files]
        bindings = [source for source, interface in local_files]
        node = _artifact(aid, label, "component", "studio", _ring(index, len(components), max(7, len(components) / 2)), description,
            bindings, topology=_level("implementation", 0), runtime_observed=False,
            responsibility="DESIGN_DECLARATION", source_identity="LOCAL_PACKAGE_BYTES")
        node["owner_ref"] = "local:LION_POLYHEDRAL_ARTIFACT_R1:" + files[0]
        node["axes"].update(evidence="LOCAL_SOURCE_DESCRIPTOR", materialization="SOURCE_DESCRIPTOR",
                            currentness="BYTES_AT_PROJECT_CREATION", detail="L5")
        node["tiles"] = [_tile(aid, face, label, role=key)]
        provider_bindings = {
            "model": ("model.simulate", "lion.studio.model/simulate-v2"),
            "temporal": ("temporal.analyze", "lion.studio.temporal/v1"),
            "evolution": ("evolution.simulate", "lion.evolution-process/v1"),
            "knowledge": ("algorithm.simulate", "lion.algorithm-simulation/v1"),
            "experiments": ("architecture.compare", "lion.variant-comparison/v1"),
        }
        if key in provider_bindings:
            provider_ref, contract_ref = provider_bindings[key]
            port = _port("invoke", "in", "object", name="Wywołaj przez CoreAPI", schema_ref=contract_ref)
            port["metadata"] = {"core_api": {"provider_ref": provider_ref, "contract_ref": contract_ref,
                                            "input_argument": "request", "arguments": {}}}
            node["tiles"][0]["ports"] = [port]
        project["artifacts"].append(node)
        project["relations"].append(_relation("studio:defines:" + key, "studio:frame", aid,
            "defines", "Rama definiuje odpowiedzialność", sources=frame["sources"],
            semantic_relation=True, abstraction_from=2, abstraction_to=0))
        for file_index, (source, file_interface) in enumerate(local_files):
            fid = "studio:file:" + key + ":" + str(file_index)
            descriptor = _artifact(fid, Path(source["path"]).name, "code", aid,
                _ring(file_index, len(bindings), 4) if len(bindings) > 1 else [0, 0, 0],
                "Deskryptor pliku. SHA-256 identyfikuje odczytane bajty; pole nie deklaruje uruchomienia.",
                [source], topology=_level("implementation", 0), source_file=source["path"],
                executable=False, descriptor_only=True)
            if file_interface is not None:
                descriptor["metadata"]["file_interface"] = file_interface
            descriptor["axes"].update(evidence=source["status"], materialization="SOURCE_DESCRIPTOR",
                                      currentness="BYTES_AT_PROJECT_CREATION", detail="L5")
            descriptor["tiles"] = [_tile(fid, "provenance", "Tożsamość pliku", role="source_file")]
            project["artifacts"].append(descriptor)
            project["relations"].append(_relation("studio:file-binding:" + key + ":" + str(file_index),
                aid, fid, "realized_by", "Rola ma wskazaną realizację źródłową", sources=[source],
                runtime_trace=False))
    for index, (left, right, description) in enumerate([
        ("bootstrap", "server", "Start lokalnego serwera"),
        ("server", "model", "Walidacja struktury dokumentu"),
        ("server", "store", "Zapis i odczyt rewizji"),
        ("server", "importers", "Opis źródeł i eksport kandydata"),
        ("server", "seeds", "Tworzenie projektu z szablonu"),
        ("editor", "server", "Żądania lokalnego API"),
        ("editor", "renderer", "Dokument i wybór w scenie"),
        ("renderer", "editor", "Wybrany obiekt lub ściana"),
        ("server", "routing_broker", "Analizy modelu i czasu przez brokera przetwarzania"),
        ("temporal", "model", "Walidacja dokumentu i ocena bramek dla zależności czasu"),
        ("server", "architecture", "Rewizje katalogów, zapytania i projekcje do modelu 3D"),
        ("server", "repositories", "Jawny indeks źródłowy przypiętego commita"),
        ("routing_broker", "evolution", "Wywołanie analizy generacji i zapis śladu routingu"),
        ("workbench", "server", "Lokalne operacje warsztatu architektury"),
        ("architecture", "model", "Zgodna projekcja do dotychczasowego dokumentu v2"),
        ("control", "routing_broker", "Wywołania CoreAPI, planów i procesów"),
        ("control", "knowledge", "Zapis opisów, reguł i rewizji"),
        ("control", "lpcl", "Źródłowo przypięta kompilacja programu"),
        ("routing_broker", "core_api", "Rozwiązanie polecenia z definicji obiektu i połączeń"),
        ("routing_broker", "model", "Deterministyczny provider symulacji przepływu"),
        ("routing_broker", "temporal", "Deterministyczny provider analizy czasu"),
        ("routing_broker", "knowledge", "Provider konfigurowalnych algorytmów"),
        ("routing_broker", "experiments", "Porównanie wariantów i falsyfikacja kandydatów niezmienników"),
        ("routing_broker", "code_provider", "Dokładny plan, efekt oraz readback"),
        ("routing_broker", "runtime_bridge", "Wywołania adaptera istniejących usług Mission Control i modeli"),
        ("fleet", "runtime_bridge", "Projekcja typowanych obserwacji i źródeł, odrębna od uruchamiania misji"),
        ("routing_broker", "fleet", "Projekcja obserwacji runtime i projektowanie artefaktów bez uruchamiania workerów"),
        ("self_reading", "repositories", "Źródłowo przypięty odczyt drzewa Git lub jawnej migawki lokalnych plików"),
        ("self_reading", "artifact_core", "Artefaktyzacja modelera przez wspólny rdzeń odczytu"),
        ("artifact_evolution", "artifact_core", "Niezmienne generacje odczytu oraz kandydaci delt"),
        ("routing_broker", "self_reading", "Jawne żądanie ponownego odczytu własnych źródeł"),
        ("routing_broker", "artifact_evolution", "Skończony proces ewolucji przez niezależnego brokera"),
    ]):
        project["relations"].append(_relation("studio:composition:" + str(index), "studio:" + left,
            "studio:" + right, "supports", description, declaration="DESIGN_COMPONENT_RELATION", runtime_trace=False))
    from .evolution import default_process
    project["metadata"]["evolution_processes"] = [default_process()]
    project["metadata"]["studio_version"] = "4.0"
    return project


def new_project(template="federation") -> dict:
    """Return an independent document; source/native IDs stay stable across projects."""
    if template == "federation":
        return _federation()
    if template == "demo":
        return _demo()
    if template == "temporal":
        return _temporal()
    if template == "studio":
        return _studio()
    if template == "blank":
        project = _base("Nowa aplikacja", "blank")
        root = _artifact("application", "Moja aplikacja", "application", description="Dodaj artefakty, role na ścianach i typowane relacje.")
        root["tiles"] = [_tile(root["id"], "composition", "Kompozycja", role="frame")]
        project["artifacts"].append(root)
        project["metadata"].update(initial_scope="application", initial_selection="application")
        return project
    raise ValueError("Nieznany szablon. Dostępne: federation, studio, demo, temporal, blank.")
