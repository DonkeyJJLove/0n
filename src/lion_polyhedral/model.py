"""Structural semantics. Shape is a view; a handshake is not authentication."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from typing import Any, Iterable

PROFILE = "truncated-octahedron-14"
CORE_FACES = ("identity", "contract", "boundary", "provenance", "lifecycle", "observability")
FUNCTION_FACES = ("input", "output", "context", "knowledge", "cognition", "composition", "routing", "evolution")
FACES = CORE_FACES + FUNCTION_FACES
SHAPES = {name: "square" if name in CORE_FACES else "hexagon" for name in FACES}


class Invalid(ValueError):
    """A declared structural invariant was violated."""


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value: Any) -> str:
    return sha256(canonical(value).encode("utf-8")).hexdigest()


def _exact(value: dict, required: set[str], optional: set[str] = frozenset()) -> None:
    if not isinstance(value, dict) or not required <= value.keys() or set(value) - required - optional:
        raise Invalid(f"unexpected or missing fields; required={sorted(required)}")


def _text(value: Any, label: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise Invalid(f"{label} must be a nonempty string")


def _sha(value: Any) -> None:
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise Invalid("expected lowercase sha256")


def port(port_id: str, direction: str, schema: str, contract: str, capacity: int = 1, role: str = "data") -> dict:
    """Capacity counts concurrently declared links in one Registry, not throughput."""
    result = dict(id=port_id, direction=direction, schema=schema, contract_ref=contract, capacity=capacity, role=role)
    _validate_port(result)
    return result


def _validate_port(value: dict) -> None:
    _exact(value, {"id", "direction", "schema", "contract_ref", "capacity", "role"})
    for key in ("id", "schema", "contract_ref", "role"):
        _text(value[key], key)
    if value["direction"] not in {"in", "out", "duplex"}:
        raise Invalid("port direction")
    if type(value["capacity"]) is not int or value["capacity"] < 1:
        raise Invalid("port capacity must be a positive integer")


@dataclass(frozen=True)
class Artifact:
    """Canonical strings prevent callers mutating nested semantic state in place.

    artifact_id is logical identity; revision identifies an immutable specification;
    semantic_digest binds that specification. payload bytes and runtime instances
    have separate identities. Display geometry never participates in this digest.
    """
    _semantic_json: str
    _display_json: str = "{}"

    def __post_init__(self) -> None:
        data = json.loads(self._semantic_json)
        _exact(data, {"schema", "artifact_id", "revision", "kind", "profile", "contract_ref", "faces", "children", "exposed_ports", "payload"})
        if data["schema"] != "lion.polyhedral.artifact.candidate.v1" or data["profile"] != PROFILE:
            raise Invalid("unknown artifact schema/profile")
        for key in ("artifact_id", "revision", "kind", "contract_ref"):
            _text(data[key], key)
        if not isinstance(data["faces"], dict) or set(data["faces"]) != set(FACES):
            raise Invalid("the 14 stable face IDs are required")
        for face_id, face in data["faces"].items():
            _exact(face, {"shape", "active", "ports"})
            if face["shape"] != SHAPES[face_id] or type(face["active"]) is not bool or not isinstance(face["ports"], list):
                raise Invalid("face shape/state")
            if not face["active"] and face["ports"]:
                raise Invalid("inactive facet cannot expose ports")
            names = set()
            for item in face["ports"]:
                _validate_port(item)
                if item["id"] in names:
                    raise Invalid("duplicate port ID within face")
                names.add(item["id"])
        if not isinstance(data["children"], list) or not isinstance(data["exposed_ports"], list):
            raise Invalid("children/exposed_ports must be lists")
        child_keys = set()
        for ref in data["children"]:
            _exact(ref, {"artifact_id", "revision", "semantic_digest"})
            _text(ref["artifact_id"], "child id")
            _text(ref["revision"], "child revision")
            _sha(ref["semantic_digest"])
            key = (ref["artifact_id"], ref["revision"])
            if key in child_keys:
                raise Invalid("duplicate contained child")
            child_keys.add(key)
        for mapping in data["exposed_ports"]:
            _exact(mapping, {"face", "port", "child_endpoint"})
            self.get_port(mapping["face"], mapping["port"])
            Endpoint.from_dict(mapping["child_endpoint"])
        if data["payload"] is not None:
            _exact(data["payload"], {"ref", "bytes_sha256"})
            _text(data["payload"]["ref"], "payload ref")
            _sha(data["payload"]["bytes_sha256"])
        display = json.loads(self._display_json)
        _exact(display, set(), {"position", "rotation", "display_scale"})
        for key in ("position", "rotation"):
            if key in display and (not isinstance(display[key], list) or len(display[key]) != 3 or any(type(n) not in (int, float) for n in display[key])):
                raise Invalid("display coordinates require three numbers")
        if "display_scale" in display and (type(display["display_scale"]) not in (int, float) or display["display_scale"] <= 0):
            raise Invalid("display scale must be positive")
        # canonical also rejects NaN/Infinity, including those in the display.
        object.__setattr__(self, "_semantic_json", canonical(data))
        object.__setattr__(self, "_display_json", canonical(display))

    @classmethod
    def create(cls, artifact_id: str, revision: str, kind: str, *, contract_ref: str = "contract:base:v1", face_ports: dict | None = None,
               children: Iterable[dict] = (), exposed_ports: Iterable[dict] = (), payload: dict | None = None, display: dict | None = None) -> Artifact:
        face_ports = face_ports or {}
        if set(face_ports) - set(FACES):
            raise Invalid("unknown face")
        faces = {name: {"shape": SHAPES[name], "active": name in CORE_FACES or bool(face_ports.get(name)), "ports": face_ports.get(name, [])} for name in FACES}
        data = dict(schema="lion.polyhedral.artifact.candidate.v1", artifact_id=artifact_id, revision=revision, kind=kind,
                    profile=PROFILE, contract_ref=contract_ref, faces=faces, children=list(children), exposed_ports=list(exposed_ports), payload=payload)
        return cls(canonical(data), canonical(display or {}))

    @classmethod
    def from_dict(cls, value: dict) -> Artifact:
        _exact(value, {"semantic", "semantic_digest", "display"})
        obj = cls(canonical(value["semantic"]), canonical(value["display"]))
        if value["semantic_digest"] != obj.semantic_digest:
            raise Invalid("artifact digest mismatch")
        return obj

    @property
    def semantic(self) -> dict:
        return json.loads(self._semantic_json)

    @property
    def semantic_digest(self) -> str:
        return sha256(self._semantic_json.encode("utf-8")).hexdigest()

    @property
    def artifact_id(self) -> str:
        return self.semantic["artifact_id"]

    @property
    def revision(self) -> str:
        return self.semantic["revision"]

    @property
    def ref(self) -> dict:
        return dict(artifact_id=self.artifact_id, revision=self.revision, semantic_digest=self.semantic_digest)

    def to_dict(self) -> dict:
        return dict(semantic=self.semantic, semantic_digest=self.semantic_digest, display=json.loads(self._display_json))

    def with_display(self, **display: Any) -> Artifact:
        return Artifact(self._semantic_json, canonical(display))

    def get_port(self, face: str, port_id: str) -> dict:
        faces = self.semantic["faces"]
        if face not in faces or not faces[face]["active"]:
            raise Invalid("unknown or inactive face")
        for item in faces[face]["ports"]:
            if item["id"] == port_id:
                return item
        raise Invalid("unknown port")


@dataclass(frozen=True)
class Endpoint:
    artifact_id: str
    revision: str
    face: str
    port: str

    def __post_init__(self) -> None:
        for value in (self.artifact_id, self.revision, self.port):
            _text(value, "endpoint field")
        if self.face not in FACES:
            raise Invalid("unknown endpoint face")

    def to_dict(self) -> dict:
        return dict(artifact_id=self.artifact_id, revision=self.revision, face=self.face, port=self.port)

    @classmethod
    def from_dict(cls, value: dict) -> Endpoint:
        _exact(value, {"artifact_id", "revision", "face", "port"})
        return cls(**value)


@dataclass(frozen=True)
class Link:
    link_id: str
    source: Endpoint
    target: Endpoint
    accepted_by: tuple[Endpoint, ...]
    relation_type: str = "dataflow"
    contract_ref: str = "contract:flow:v1"

    def to_dict(self) -> dict:
        return dict(link_id=self.link_id, source=self.source.to_dict(), target=self.target.to_dict(), accepted_by=[e.to_dict() for e in self.accepted_by], relation_type=self.relation_type, contract_ref=self.contract_ref)

    @classmethod
    def from_dict(cls, data: dict) -> Link:
        _exact(data, {"link_id", "source", "target", "accepted_by", "relation_type", "contract_ref"})
        return cls(data["link_id"], Endpoint.from_dict(data["source"]), Endpoint.from_dict(data["target"]), tuple(Endpoint.from_dict(e) for e in data["accepted_by"]), data["relation_type"], data["contract_ref"])


class Registry:
    """One offline snapshot. Acceptance declarations are not signatures or ACLs."""
    def __init__(self, artifacts: Iterable[Artifact] = ()) -> None:
        self.artifacts: dict[tuple[str, str], Artifact] = {}
        self.links: dict[str, Link] = {}
        for artifact in artifacts:
            self.add(artifact)

    def add(self, artifact: Artifact) -> None:
        key = (artifact.artifact_id, artifact.revision)
        if key in self.artifacts and self.artifacts[key].semantic_digest != artifact.semantic_digest:
            raise Invalid("immutable revision collision")
        previous = self.artifacts.get(key)
        self.artifacts[key] = artifact
        if self.links:
            try:
                self.validate()
            except Invalid:
                if previous is None:
                    del self.artifacts[key]
                else:
                    self.artifacts[key] = previous
                raise

    def resolve(self, artifact_id: str, revision: str) -> Artifact:
        try:
            return self.artifacts[(artifact_id, revision)]
        except KeyError as exc:
            raise Invalid("unresolved artifact reference") from exc

    def resolve_ref(self, ref: dict) -> Artifact:
        obj = self.resolve(ref["artifact_id"], ref["revision"])
        if obj.semantic_digest != ref["semantic_digest"]:
            raise Invalid("child reference digest mismatch")
        return obj

    def endpoint_port(self, endpoint: Endpoint) -> dict:
        return self.resolve(endpoint.artifact_id, endpoint.revision).get_port(endpoint.face, endpoint.port)

    def _validate_structure(self) -> None:
        visited, visiting = set(), set()

        def visit(key: tuple[str, str]) -> None:
            if key in visiting:
                raise Invalid("containment cycle")
            if key in visited:
                return
            visiting.add(key)
            obj = self.artifacts[key]
            direct = set()
            for ref in obj.semantic["children"]:
                child = self.resolve(ref["artifact_id"], ref["revision"])
                child_key = (child.artifact_id, child.revision)
                direct.add(child_key)
                visit(child_key)
                self.resolve_ref(ref)
            mapped = set()
            for mapping in obj.semantic["exposed_ports"]:
                outer = (mapping["face"], mapping["port"])
                if outer in mapped:
                    raise Invalid("one boundary port cannot map to two children")
                mapped.add(outer)
                child_ep = Endpoint.from_dict(mapping["child_endpoint"])
                if (child_ep.artifact_id, child_ep.revision) not in direct:
                    raise Invalid("boundary mapping must target a directly contained child")
                public = obj.get_port(*outer)
                inner = self.endpoint_port(child_ep)
                if any(public[k] != inner[k] for k in ("direction", "schema", "contract_ref", "role")) or public["capacity"] > inner["capacity"]:
                    raise Invalid("boundary contract incompatibility")
            visiting.remove(key)
            visited.add(key)

        for key in self.artifacts:
            visit(key)

    def validate(self) -> None:
        self._validate_structure()
        # An added container can invalidate routes accepted in an earlier topology.
        # Replay on an isolated registry also rechecks aggregate alias capacities.
        replay = Registry(self.artifacts.values())
        for link in self.links.values():
            replay._connect_validated_structure(link)

    def _alias_path(self, endpoint: Endpoint) -> tuple[Endpoint, ...]:
        """Resolve boundary aliases so nested ports share the same capacity."""
        seen, path = set(), []
        while endpoint not in seen:
            seen.add(endpoint)
            path.append(endpoint)
            obj = self.resolve(endpoint.artifact_id, endpoint.revision)
            matching = [m for m in obj.semantic["exposed_ports"] if (m["face"], m["port"]) == (endpoint.face, endpoint.port)]
            if not matching:
                return tuple(path)
            endpoint = Endpoint.from_dict(matching[0]["child_endpoint"])
        raise Invalid("boundary mapping cycle")

    def _scopes(self, endpoint: Endpoint) -> set[tuple[str, str] | None]:
        key = (endpoint.artifact_id, endpoint.revision)
        parents = {parent for parent, obj in self.artifacts.items()
                   if any((r["artifact_id"], r["revision"]) == key for r in obj.semantic["children"])}
        return parents or {None}

    def connect(self, link: Link) -> None:
        self.validate()
        self._connect_validated_structure(link)

    def _connect_validated_structure(self, link: Link) -> None:
        _text(link.link_id, "link id")
        if link.link_id in self.links:
            if self.links[link.link_id] == link:
                return
            raise Invalid("link id collision")
        if link.source == link.target or len(link.accepted_by) != 2 or set(link.accepted_by) != {link.source, link.target}:
            raise Invalid("both distinct endpoints must explicitly accept")
        source, target = self.endpoint_port(link.source), self.endpoint_port(link.target)
        expected_role = {"dataflow": "data", "context": "context", "evidence": "evidence"}.get(link.relation_type)
        if expected_role is None or source["role"] != expected_role or target["role"] != expected_role:
            raise Invalid("relation type incompatible with port roles")
        if link.contract_ref != source["contract_ref"] or link.contract_ref != target["contract_ref"]:
            raise Invalid("link contract mismatch")
        if not self._scopes(link.source) & self._scopes(link.target):
            raise Invalid("boundary bypass: endpoints need a shared immediate container")
        if source["direction"] not in {"out", "duplex"} or target["direction"] not in {"in", "duplex"}:
            raise Invalid("direction mismatch")
        if any(source[k] != target[k] for k in ("schema", "contract_ref")):
            raise Invalid("schema/contract mismatch")
        # All aliases share every intermediate and terminal capacity budget.
        new_counts: dict[Endpoint, int] = {}
        for endpoint in (link.source, link.target):
            for address in self._alias_path(endpoint):
                new_counts[address] = new_counts.get(address, 0) + 1
        for address, increment in new_counts.items():
            used = sum(address in self._alias_path(endpoint) for old in self.links.values() for endpoint in (old.source, old.target))
            if used + increment > self.endpoint_port(address)["capacity"]:
                raise Invalid("port capacity exceeded")
        self.links[link.link_id] = link


@dataclass(frozen=True)
class Mosaic:
    """Lossless portable snapshot, including immutable specs and accepted links."""
    _json: str

    @classmethod
    def from_dict(cls, data: dict) -> Mosaic:
        _exact(data, {"schema", "root", "artifacts", "links"})
        if data["schema"] != "lion.polyhedral.mosaic.candidate.v1":
            raise Invalid("unknown mosaic schema")
        reg = Registry(Artifact.from_dict(a) for a in data["artifacts"])
        if len(reg.artifacts) != len(data["artifacts"]):
            raise Invalid("duplicate artifact in mosaic")
        reg.resolve_ref(data["root"])
        reg.validate()
        for raw in data["links"]:
            reg.connect(Link.from_dict(raw))
        if len(reg.links) != len(data["links"]):
            raise Invalid("duplicate link in mosaic")
        return cls(canonical(data))

    def decompose(self) -> dict:
        return json.loads(self._json)

    @property
    def digest(self) -> str:
        return sha256(self._json.encode("utf-8")).hexdigest()


def compose(root: Artifact, artifacts: Iterable[Artifact], links: Iterable[Link] = ()) -> Mosaic:
    """The supplied root descriptor names its children and public boundary maps."""
    all_artifacts = [root, *artifacts]
    return Mosaic.from_dict(dict(schema="lion.polyhedral.mosaic.candidate.v1", root=root.ref,
                                 artifacts=[a.to_dict() for a in all_artifacts], links=[l.to_dict() for l in links]))


@dataclass(frozen=True)
class RuntimeBinding:
    """A runtime observation has its own ID; creating this value starts nothing."""
    instance_id: str
    artifact_id: str
    revision: str
    semantic_digest: str
    observation_ref: str

    def __post_init__(self) -> None:
        for name in ("instance_id", "artifact_id", "revision", "observation_ref"):
            _text(getattr(self, name), name)
        _sha(self.semantic_digest)

    def to_dict(self) -> dict:
        return dict(instance_id=self.instance_id, artifact_id=self.artifact_id, revision=self.revision,
                    semantic_digest=self.semantic_digest, observation_ref=self.observation_ref)
