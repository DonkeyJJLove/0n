"""Explicit impact relationships; this is not an automatic code analyzer."""
from collections import deque
from copy import deepcopy
from .model import Invalid


class DependencyGraph:
    """Knowledge cycles are legal. Edges in the execution projection form a DAG."""
    def __init__(self):
        self.nodes: dict[str, dict] = {}
        self.edges: set[tuple[str, str, str]] = set()
        self.history: list[dict] = []

    def add_node(self, node_id: str, kind: str, ref: str) -> None:
        if node_id in self.nodes:
            raise Invalid("duplicate dependency node")
        self.nodes[node_id] = dict(kind=kind, ref=ref, status="valid")

    def _reachable(self, start: str, edge_type: str | None = None) -> set[str]:
        queue, visited = deque([start]), set()
        while queue:
            current = queue.popleft()
            if current in visited:
                continue
            visited.add(current)
            queue.extend(target for source, target, kind in sorted(self.edges)
                         if source == current and (edge_type is None or kind == edge_type))
        return visited

    def add_edge(self, source: str, target: str, kind: str = "knowledge") -> None:
        if source not in self.nodes or target not in self.nodes or kind not in {"knowledge", "execution"}:
            raise Invalid("invalid dependency edge")
        if kind == "execution" and source in self._reachable(target, "execution"):
            raise Invalid("execution dependency cycle")
        self.edges.add((source, target, kind))

    def impact(self, changed: str, reason: str) -> dict:
        if changed not in self.nodes:
            raise Invalid("unknown changed node")
        affected = sorted(self._reachable(changed))
        prior = deepcopy(self.nodes)
        for node in affected:
            self.nodes[node]["status"] = "needs_revalidation"
        event = dict(sequence=len(self.history), changed=changed, reason=reason, affected=affected, previous_state=prior)
        self.history.append(deepcopy(event))
        return event

    def to_dict(self) -> dict:
        return dict(nodes=deepcopy(self.nodes), edges=[dict(source=s, target=t, kind=k) for s,t,k in sorted(self.edges)], history=deepcopy(self.history))
