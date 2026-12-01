"""The running Studio's editable source world and its persistent start project.

Source observations are versioned catalogs; reopening never overwrites the
operator's model. Refresh produces an explicit preview on a new source pin.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path

from .store import ConflictError, canonical, digest, now
from .workspace_db import connect_workspace


class SelfWorkspace:
    def __init__(self, store, root):
        self.store = store
        self.workspace = store.workspace
        self.root = Path(root).resolve()
        self.lock = threading.RLock()
        with connect_workspace(self.workspace) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS workspace_preferences(
                key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)""")

    def _get(self, key, default=None):
        with connect_workspace(self.workspace) as db:
            row = db.execute("SELECT value FROM workspace_preferences WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def _set(self, key, value):
        with connect_workspace(self.workspace) as db:
            db.execute("INSERT INTO workspace_preferences VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
                       (key, canonical(value), now()))

    def default_project_id(self):
        identity = self._get("default_project_id")
        if identity:
            try:
                project = self.store.get(identity)
                if project.get("metadata", {}).get("lifecycle", {}).get("status") != "ARCHIVED":
                    return identity
            except KeyError:
                pass
        rows = self.store.list_projects()
        return rows[0]["id"] if rows else None

    def set_default(self, project_id):
        if type(project_id) is not str or not project_id.strip():
            raise ValueError("Wskaż zapisany projekt startowy")
        project = self.store.get(project_id)
        if project.get("metadata", {}).get("lifecycle", {}).get("status") == "ARCHIVED":
            raise ValueError("Przywróć projekt z archiwum przed ustawieniem go jako startowego")
        self._set("default_project_id", project_id)
        return {"status": "UPDATED", "default_project_id": project_id,
                "project": {"project_id": project_id, "name": project["name"], "revision": project["revision"]}}

    def ensure(self):
        """Create the source-bound self project once, keeping all older projects."""
        with self.lock:
            identity = self._get("self_project_id")
            if identity:
                try:
                    self.store.get(identity)
                    return self.info()
                except KeyError:
                    pass
            # Installed wheel dependencies are not the editable project root.
            if not (self.root / "run_studio.py").is_file() and not (self.root / "configs/self-model.json").is_file():
                from . import seeds
                project = seeds.new_project("studio")
                project["metadata"]["self_spawn"] = {"schema": "lion.studio-spawn/v1",
                    "source_root": str(self.root), "qualification": "SOURCE_ROOT_NOT_CONFIGURED",
                    "code_executed": False, "runtime_effect": "NONE"}
            else:
                project = self.refresh({"max_files": 3000, "max_artifacts": 160})["project"]
            project["project_id"] = "self-workspace:" + digest(str(self.root))[:32]
            try:
                saved = self.store.save(project, 0, "studio", "Pierwsza przestrzeń własnego rozwoju Studio R7", create=True)
            except ConflictError:
                saved = self.store.get(project["project_id"])
            self._set("self_project_id", saved["project_id"])
            # A prior explicit start selection is retained. Old R6 work has no
            # such preference and remains available in the project selector.
            if not self._get("default_project_id"):
                self._set("default_project_id", saved["project_id"])
            return self.info()

    def refresh(self, options=None):
        """Read the running source root; persist its catalog, return a new view.

        This is an explicit user action. It never saves over a design project
        or changes any source file, Git branch, runtime or provider binding.
        """
        options = {} if options is None else options
        if type(options) is not dict or set(options) - {"source_mode", "ref", "max_files", "max_artifacts"}:
            raise ValueError("Nieobsługiwane opcje odczytu własnego Studio")
        mode = options.get("source_mode", "filesystem")
        ref = options.get("ref", "HEAD")
        count = options.get("max_artifacts", 160)
        files = options.get("max_files", 3000)
        if mode not in {"filesystem", "git"}:
            raise ValueError("Wybierz filesystem albo git")
        if type(ref) is not str or not ref.strip() or len(ref) > 512:
            raise ValueError("Ref wymaga niepustej nazwy lub SHA")
        if type(count) is not int or not 1 <= count <= 450 or type(files) is not int or not 1 <= files <= 20000:
            raise ValueError("Zakres: 1..450 obiektów widoku i 1..20000 plików odczytu")
        from .self_reading import read_self_model
        from .catalog_store import CatalogStore
        from .artifact_service import ReadingStore
        from .architecture import project_view
        with self.lock:
            reading = read_self_model(self.root, source_mode=mode, ref=ref,
                                      max_files=files, max_artifacts=count, include_catalog=True)
            catalog = reading.pop("catalog", None)
            if not catalog or not catalog.get("nodes"):
                raise ValueError("Źródło Studio nie jest dostępne w wybranej perspektywie: " + str(reading["status"]))
            source_root = next(node for node in catalog["nodes"] if node.get("parent_id") is None)
            source_root["metadata"]["source_kind"] = source_root["kind"]
            source_root["kind"] = "application"
            source_root["name"] = "0!n · Polyhedral Studio"
            source_root["semantic"] = {"role": "self_modeling_application", "qualification": "DESCRIPTOR_DECLARATION_ON_OBSERVED_SOURCE"}
            # The full static call graph belongs to the immutable source
            # snapshot. Carrying it in every scene/command exceeds algorithm
            # JSON budgets even when only a few objects are visible.
            composition = reading["composition_root"]
            catalog.setdefault("metadata", {})["self_reading_composition_root"] = composition
            # This instance does not eagerly load the historical federation
            # atlas. The regular workbench still seeds it on first use.
            catalogs = CatalogStore(self.workspace, seed=False)
            # Content and analysis are distinct identities. Each new parser/config
            # or changed derived call graph can create a new revision of one source pin.
            coverage = catalog.get("coverage", {})
            key = digest({"schema": 1, "analyzer": "self-reading-r2", "mode": mode, "ref": ref,
                          "files": files, "artifacts": count, "descriptor": reading["descriptor_digest"],
                          "source_catalog": catalog["catalog_id"], "composition": composition,
                          "coverage": {k: coverage.get(k) for k in ("status", "files_indexed", "diagnostics")}})
            catalog.setdefault("metadata", {})["self_observation_key"] = key
            try:
                existing = catalogs.get(catalog["catalog_id"])
            except KeyError:
                existing = None
            reused = existing is not None and existing.get("metadata", {}).get("self_observation_key") == key
            if reused:
                catalog = existing
            else:
                from .view_edits import preserve_reindex
                if existing is not None:
                    catalog = preserve_reindex(existing, catalog)
                try:
                    catalogs.save(catalog, existing["revision"] if existing else None,
                                  "Jawny odczyt źródeł własnego Studio; bez wykonania kodu")
                except ConflictError:
                    concurrent = catalogs.get(catalog["catalog_id"])
                    if concurrent.get("metadata", {}).get("self_observation_key") != key:
                        raise ConflictError("Katalog samoopisu zmienił się równolegle. Ponów odczyt na nowej rewizji.")
                catalog = catalogs.get(catalog["catalog_id"])
            root_id = next(node["id"] for node in catalog["nodes"] if node.get("parent_id") is None)
            project = project_view(catalog, root_id, depth=1, max_nodes=count)
            project["name"] = "0!n · Studio jako własna przestrzeń pracy"
            project["metadata"]["self_spawn"] = {"schema": "lion.studio-spawn/v1",
                "source_root": str(self.root), "source_mode": mode, "ref": ref if mode == "git" else None,
                "descriptor_digest": reading["descriptor_digest"], "observed_at": now(),
                "catalog_id": catalog["catalog_id"], "catalog_revision": catalog["revision"],
                "qualification": "SOURCE_BOUND_DESIGN_NOT_RUNTIME",
                "code_executed": False, "runtime_effect": "NONE"}
            project["metadata"]["self_reading"] = {"schema": reading["schema"],
                "descriptor_digest": reading["descriptor_digest"], "coverage": reading["coverage"],
                "composition_root": {**{key: value for key, value in composition.items() if key != "call_edges"},
                    "call_edge_count": len(composition.get("call_edges", [])),
                    "call_edges_ref": {"catalog_id": catalog["catalog_id"], "revision": catalog["revision"],
                        "pointer": "/metadata/self_reading_composition_root/call_edges",
                        "sha256": digest(composition.get("call_edges", [])),
                        "qualification": "FULL_STATIC_CANDIDATES_IN_PINNED_CATALOG_NOT_RUNTIME_TRACE"}}}
            events = ReadingStore(self.workspace).append_many(reading["readings"],
                batch_owner="self-reading:" + digest(str(self.root)), batch_digest=key)
            self._set("self_source", {"source_mode": mode, "ref": ref,
                "catalog_id": catalog["catalog_id"], "catalog_revision": catalog["revision"],
                "coverage": reading["coverage"], "observed_at": now()})
            return {"status": "PREVIEW", "project": project, "coverage": reading["coverage"],
                "default_project_id": self.default_project_id(),
                "reading_events": len(events), "saved_design": False,
                "qualification": "SOURCE_READ_AND_CATALOG_SNAPSHOT_NOT_CODE_CHANGE"}

    def info(self):
        default = self.default_project_id()
        project = self.store.get(default) if default else None
        source = self._get("self_source", {})
        return {"schema": "lion.studio-workspace/v1", "root": str(self.root),
            "source_mode": source.get("source_mode", "filesystem"), "ref": source.get("ref", "HEAD"),
            "default_project_id": default,
            "default_project": {"project_id": project["project_id"], "name": project["name"], "revision": project["revision"]} if project else None,
            "available_self_project": self._get("self_project_id"),
            "source": source, "database": str(self.workspace / "studio.sqlite3"),
            "qualification": "LOCAL_SOURCE_AND_DESIGN_WORKSPACE"}
