"""Run: PYTHONPATH=src python -m lion_polyhedral.demo --output results"""
from __future__ import annotations
import argparse
from hashlib import sha256
import json
from pathlib import Path
from .model import Artifact, Endpoint, Link, Mosaic, RuntimeBinding, compose, port
from .protocol import OfflineReducer, delta_message
from .evidence import EvidenceArchive
from .evolution import DependencyGraph


def fixture() -> tuple[Mosaic, dict[str, Artifact]]:
    artifacts = {}
    for name, kind in (("assumption", "assumption"), ("contract", "contract"), ("evidence", "evidence")):
        text = f"offline fixture {name}: not a live observation"
        artifacts[name] = Artifact.create(name, "r1", kind, payload=dict(ref=f"fixture:{name}", bytes_sha256=sha256(text.encode()).hexdigest()))
    worker = Artifact.create("worker", "r1", "model", face_ports={"input": [port("job", "in", "schema:job:v1", "contract:flow:v1")]})
    artifacts["worker"] = worker
    component = Artifact.create("component", "r1", "component", children=[worker.ref],
        face_ports={"input": [port("job", "in", "schema:job:v1", "contract:flow:v1")]},
        exposed_ports=[dict(face="input", port="job", child_endpoint=Endpoint("worker", "r1", "input", "job").to_dict())])
    artifacts["component"] = component
    broker = Artifact.create("broker", "r1", "broker", face_ports={"output": [port("dispatch", "out", "schema:job:v1", "contract:flow:v1")]})
    artifacts["broker"] = broker
    source, target = Endpoint("broker", "r1", "output", "dispatch"), Endpoint("component", "r1", "input", "job")
    link = Link("route-001", source, target, (source, target), "dataflow", "contract:flow:v1")
    root = Artifact.create("application", "r1", "application", children=[a.ref for name,a in artifacts.items() if name != "worker"])
    mosaic = compose(root, artifacts.values(), [link])
    artifacts["application"] = root
    return mosaic, artifacts


def impact_fixture() -> DependencyGraph:
    graph = DependencyGraph()
    for name in ("assumption", "contract", "code", "tests", "evidence", "projection"):
        graph.add_node(name, name, f"fixture:{name}:r1")
    for source, target in zip(("assumption", "contract", "code", "tests", "evidence"), ("contract", "code", "tests", "evidence", "projection")):
        graph.add_edge(source, target)
    graph.add_edge("projection", "assumption")  # feedback: legal knowledge cycle
    graph.add_edge("code", "tests", "execution")
    return graph


def run(output: Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    mosaic, artifacts = fixture()
    context = dict(shared_context_digest=sha256(b"shared source").hexdigest(), projection_digest=sha256(b"worker projection").hexdigest())
    reducer = OfflineReducer(artifacts["assumption"], {"context:demo:r1": context})
    message = delta_message("msg-001", artifacts["assumption"], "r2", {"contract_ref": "contract:base:v2"}, "context:demo:r1", **context)
    applied = reducer.apply(message)
    duplicate = reducer.apply(message)
    graph = impact_fixture()
    impact = graph.impact("assumption", "offline assumption contract changed")
    archive = EvidenceArchive(output / "demo_evidence.jsonl")
    archive.append(dict(event="offline_composition", mosaic_digest=mosaic.digest, artifact_count=len(artifacts), accepted_routes=1))
    archive.append(dict(event="offline_candidate_delta", result=applied, affected=impact["affected"]))
    archive_result = archive.verify()
    replay = Mosaic.from_dict(mosaic.decompose())
    summary = dict(status="PASS_OFFLINE_DEMONSTRATOR", live_lion="NOT_TESTED", artifact_count=len(artifacts), accepted_routes=1,
        profile="truncated-octahedron-14", roundtrip_equal=mosaic.decompose() == replay.decompose(), mosaic_digest=mosaic.digest,
        delta=applied, duplicate=duplicate, impact=impact["affected"], evidence=archive_result,
        handshake="structural declarations only; no authentication", authority="not granted by geometry or prototype",
        runtime_binding=RuntimeBinding("offline-instance-001", "application", "r1", artifacts["application"].semantic_digest, "fixture:offline-run").to_dict())
    for name, data in (("mosaic_fixture.json", mosaic.decompose()), ("message_candidate.json", message), ("impact_graph.json", graph.to_dict()), ("demo_result.json", summary)):
        (output / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("results"))
    args = parser.parse_args()
    print(json.dumps(run(args.output), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
