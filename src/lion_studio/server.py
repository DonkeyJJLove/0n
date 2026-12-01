"""Loopback-only HTTP adapter for the offline design workspace."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import io
import json
import mimetypes
import os
from hashlib import sha256
import secrets
import socket
import sys
import threading
import time
import webbrowser
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit, unquote

# Pin Tiger sources before loading owners shared with its lazy mission service.
from . import problem_adapter_contract
from . import model, seeds
from .deployment_bindings import binding
from .importers import scan_sources, materialize
from .store import Store, ConflictError, IntegrityError, canonical, digest
from .temporal import analyze_schedule
from .catalog_store import CatalogStore
from .workspace_db import WorkspaceMigrationError
from .supervision_http import Admission, Frozen, gate_for
from .functional_operations import R15_OPERATIONS

VERSION = "16.9.69-rc4"
CANONICAL_STARTUP_WAIT_SECONDS = 300
ROOT = Path(__file__).resolve().parents[2]
from .workspace_contracts import static_web_directory
WEB = static_web_directory(Path(__file__).parent)
MAX_BODY = 8 * 1024 * 1024
MAX_CATALOG_BODY = 64 * 1024 * 1024
DEFAULT_REPOSITORIES = binding("repositories_root") or str(Path.home() / "PycharmProjects")


def _safe_console(message):
    """A diagnostic console failure must never prevent an HTTP response."""
    try:
        print(message, flush=True)
    except Exception:
        # IDE, uv and redirected streams can be closed or unavailable. Console
        # diagnostics are best effort; no fallback may fail the request again.
        pass


def validated(document):
    project = model.normalize_workspace(document)
    issues = model.validate_workspace(project)
    if any(i.get("severity") == "error" for i in issues):
        raise ValidationFailure(issues)
    return project, issues


class ValidationFailure(ValueError):
    def __init__(self, issues):
        super().__init__("Projekt nie przeszedł walidacji struktury")
        self.issues = issues


def zip_bytes(files):
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, value in files.items():
            p = Path(name)
            if p.is_absolute() or ".." in p.parts or "\\" in name or ":" in name:
                raise ValueError("Niebezpieczna ścieżka eksportu")
            archive.writestr(name, value.encode("utf-8") if isinstance(value, str) else value)
    return result.getvalue()


def audit_projection(records):
    """Bound assistant exports; large results remain addressable by run ID."""
    projected = []
    for record in records:
        if len(canonical(record).encode("utf-8")) <= 256 * 1024:
            projected.append(record)
        else:
            projected.append({key: record.get(key) for key in (
                "id", "run_id", "status", "provider_outcome", "receipt", "receipt_digest", "plan_id")})
            projected[-1].update(result_omitted=True, original_record_digest=digest(record),
                                 qualification="BOUNDED_ASSISTANT_PROJECTION")
    return projected


def assistant_package(store, project_id, catalogs=None, control=None):
    integrity = store.verify(project_id)
    project = store.get(project_id)
    history = store.history(project_id)
    events = store.events(project_id)
    issues = model.validate_workspace(project)
    sources = [{"artifact_id": a["id"], **source} for a in project.get("artifacts", []) for source in a.get("sources", [])]
    changes = []
    before_nodes = {a["id"]: a for a in history[-2]["artifacts"]} if len(history) > 1 else {}
    after_nodes = {a["id"]: a for a in project["artifacts"]}
    for node_id in before_nodes.keys() | after_nodes.keys():
        if before_nodes.get(node_id) != after_nodes.get(node_id):
            changes.append(node_id)
    affected = set(changes)
    progress = True
    while progress:
        progress = False
        for rel in project["relations"]:
            left, right = rel["source"]["artifact_id"], rel["target"]["artifact_id"]
            if left in affected or right in affected:
                previous = len(affected)
                affected.update([left, right])
                progress |= len(affected) != previous
    context = f"""# LION — kontekst dalszej pracy

Projekt: {project['name']}
ID: {project_id}
Rewizja: {project['revision']}
Digest projektu SHA-256: {digest(project)}
Głowa dziennika: {integrity['head_hash']}

To zapis lokalnego modelowania. Opisy i actor są deklaracjami; źródłowe epoki nie dowodzą aktualnego deploymentu. Sam zapis modelu nie dowodzi wykonania kodu ani modelu AI; wykonanie ustal na podstawie właściwych receipts i readback. Bramka symulacji nie nadaje uprawnień runtime.

## Jak kontynuować

1. Odczytaj project.json i validation.json. Zachowaj identyfikatory artefaktów i źródłowe SHA/ref.
2. Odczytaj events.jsonl i revisions/ dla przyczyn oraz dokładnych zmian. Undo jest nową rewizją.
3. Sprawdź sources.json oraz impact.json. Impact to konserwatywne sąsiedztwo grafu, nie dowód zależności wykonawczej.
4. Hipotezy, falsyfikatory, plan badania i luki znajdują się w metadata artefaktów i opisach relacji.
5. schedule.json zachowuje analizę czasu tego zapisanego projektu, bez lokalnych nadpisań scenariusza. UNKNOWN, blokady i cykle pozostają jawne; plan nie dowodzi wykonania.
5. Przygotuj konkretne zmiany u wskazanych ownerów i ich testy. Oddziel wynik lokalnego testu, publikację, instalację, obserwację i rekonsyliację.

Ostatni powód zmiany: {events[-1]['reason']}
Artefakty: {len(project['artifacts'])}; relacje: {len(project['relations'])}; zgłoszenia walidacji: {len(issues)}.

Hash chain nie jest podpisem autora. Wykrywanie obcięcia historii wymaga zachowania tej głowy w niezależnym miejscu.
"""
    files = {
        "assistant_context.md": context,
        "project.json": json.dumps(project, ensure_ascii=False, indent=2),
        "events.jsonl": "".join(canonical(e) + "\n" for e in events),
        "validation.json": json.dumps(issues, ensure_ascii=False, indent=2),
        "sources.json": json.dumps(sources, ensure_ascii=False, indent=2),
        "integrity.json": json.dumps(integrity, indent=2),
        "schedule.json": json.dumps(analyze_schedule(project), ensure_ascii=False, indent=2),
        "impact.json": json.dumps({"changed_artifacts": sorted(changes), "potentially_affected": sorted(affected), "method": "conservative undirected relation reachability"}, ensure_ascii=False, indent=2),
    }
    for doc in history:
        files[f"revisions/{doc['revision']:06}.json"] = canonical(doc)
    binding = project.get("metadata", {}).get("catalog_view", {})
    cid = binding.get("catalog_id") or project.get("metadata", {}).get("architecture_catalog_id")
    if catalogs is not None and cid:
        try:
            catalog = catalogs.get(cid, binding.get("revision"))
            files["architecture/catalog.json"] = canonical(catalog)
            files["architecture/history.json"] = canonical(catalogs.history(cid))
            runs = catalogs.list_simulations(cid)
            files["architecture/simulations.json"] = canonical({"included": min(5, len(runs)), "available": len(runs), "runs": runs, "qualification": "SIMULATION_ONLY"})
            for i, run in enumerate(runs[:5]):
                files[f"architecture/simulations/{i + 1:03}.json"] = canonical(catalogs.get_simulation(run["run_id"]))
        except KeyError:
            files["architecture/gap.json"] = canonical({"catalog_id": cid, "revision": binding.get("revision"), "status": "REFERENCED_CATALOG_REVISION_NOT_AVAILABLE"})
    if control is not None:
        files["control/descriptions.json"] = canonical(control.knowledge.list(target_ref={"project_id": project_id}, limit=200))
        files["control/algorithms.json"] = canonical(control.knowledge.list_algorithms(target_ref={"project_id": project_id}, limit=200))
        files["control/programs-index.json"] = canonical({"scope": "WORKSPACE_RECENT_NOT_PROJECT_BOUND", "items": control.programs.list()})
        for i, program in enumerate(control.programs.list()[:5]):
            files[f"control/programs/{i + 1:03}.json"] = canonical(control.programs.get(program["id"]))
        try:
            files["control/routing-runs.json"] = canonical({"scope": "WORKSPACE_RECENT_NOT_PROJECT_BOUND", "items": audit_projection(control.routing.list_runs(20))})
            files["control/code-runs.json"] = canonical({"scope": "BROKER_WORKSPACE_RECENT_NOT_PROJECT_BOUND", "items": audit_projection(control.dispatch("code.runs", {"limit": 20})["result"])})
            files["control/reading-heads.json"] = canonical({"scope": "BROKER_WORKSPACE_RECENT_NOT_PROJECT_BOUND",
                **control.dispatch("artifact.readings", {"limit": 100})["result"],
                "resolution": "artifact.reading with reading_id or identity_ref; artifact.history with identity_ref"})
            files["control/broker-status.json"] = canonical(control.routing.status())
        except (OSError, ValueError) as exc:
            files["control/broker-gap.json"] = canonical({"status": "BROKER_UNAVAILABLE", "reason": str(exc)[:1000]})
        files["control/README.md"] = "Opisy i algorytmy są filtrowane po projekcie. Programy i przebiegi to jawnie oznaczony wycinek ostatnich działań workspace, bez twierdzenia, że wszystkie należą do tego projektu. Receipt routingu, wynik providera i readback są odrębnymi dowodami. Kompilacja LPCL nie oznacza rejestracji ani uruchomienia misji.\n"
    return zip_bytes(files)


def canonical_profile_failure(error):
    """Expose a bounded reason code, never raw configuration or credentials."""
    from .canonical_runtime import _error
    code, action = _error(error)
    return {'status': 'BLOCKED', 'reason': code, 'stage': 'PROFILE',
            'error_type': type(error).__name__, 'action': action}


from .diagnostics import recorder, traced, background, http_trace, TRACE, error_code


class StudioHTTPServer(ThreadingHTTPServer):
    """HTTP transport adapter. The shipped application composes SupervisedStudioServer."""
    supervised = False
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self):
        # Windows SO_REUSEADDR can permit two listeners on the same endpoint.
        # Claim the endpoint exclusively where Windows exposes this option.
        if sys.platform == "win32":
            self.allow_reuse_address = False
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        return super().server_bind()

    def __init__(self, address, workspace, routing=None, source_root=None):
        if address[0] != "127.0.0.1":
            raise ValueError("Studio udostępnia wyłącznie interfejs loopback 127.0.0.1")
        self.admission = None
        self._recovery_pending = False
        self.store = Store(workspace)
        self.diagnostics = recorder(workspace)
        self.diagnostics.record('studio','STARTUP',version=VERSION)
        self._catalogs = None
        self._catalog_lock = threading.RLock()
        self._control = None
        self._routing = routing
        self._registry = None
        self._versions = None
        self._holomosaic = None
        self._devices = None
        self._functional_spaces = None
        self._self_model = None
        self._help_service = None
        self._development = None
        self._development_advance_lock = threading.Lock()
        self._development_observer_error = None
        self._canonical_lock = threading.RLock()
        self._canonical_start_thread = None
        self._canonical_start_state = {"status": "NOT_STARTED"}
        self._canonical_login_thread = None
        self._canonical_login_state = {"status": "NOT_REQUESTED"}
        self._closing = threading.Event()
        self.token = secrets.token_urlsafe(32)
        from .self_workspace import SelfWorkspace
        self.self_workspace = SelfWorkspace(self.store, source_root or ROOT)
        self.self_workspace.ensure()
        from .live_workspace import LiveWorkspace
        self.live_workspace = LiveWorkspace(self.self_workspace)
        self.live_build = {'protocol': 'lion.studio-live/v1', 'pid': os.getpid(),
                           'workspace_module_sha256': sha256(Path(__file__).with_name('live_workspace.py').read_bytes()).hexdigest(),
                           'watch_module_sha256': sha256(Path(__file__).with_name('live_watch.py').read_bytes()).hexdigest()}
        if not self.supervised:
            for project in self.store.list_projects(include_archived=True):
                self.store.verify(project["id"])
        geometry_path = ROOT / "specs/geometry_profile.json"
        if not geometry_path.is_file():
            geometry_path = Path(__file__).with_name("data") / "geometry_profile.json"
        self.geometry = json.loads(geometry_path.read_text(encoding="utf-8"))
        super().__init__(address, Handler)

    def server_close(self):
        # Do not instantiate a broker just to close. Only this process's
        # already acquired stdin leases are released. Their local Python/job
        # children end; existing WSL units and external services remain owned
        # by their original hosts.
        self.diagnostics.record('studio','SHUTDOWN')
        self._closing.set()
        self.live_workspace.close()
        if self.admission is not None:
            self.supervision.close()
        with self._catalog_lock:
            control = getattr(self, "_control", None)
            hm = getattr(self, '_holomosaic', None)
            development = getattr(self, '_development', None)
        problems = getattr(development, '_problem_service', None) if development is not None else None
        if problems is not None:
            problems.stop_event.set()
        routing = getattr(control, "routing", None) if control is not None else None
        supervisor = getattr(routing, "_supervisor_owner", None) if routing is not None else None
        if supervisor is not None:
            supervisor.close_owned_leases()
        if hm is not None:
            hm.close()
        super().server_close()
        self.diagnostics.record('studio', 'SHUTDOWN_COMPLETED')

    @property
    def holomosaic(self):
        with self._catalog_lock:
            if self._closing.is_set():
                raise ValueError("STUDIO_CLOSED")
            if self._holomosaic is None:
                from .canonical_saas import CanonicalSaaSBroker
                self._holomosaic = CanonicalSaaSBroker(self.store.workspace, self.self_workspace.root,
                    invoke=self.control.dispatch, launch_provider=self.start_canonical_connection)
                self._holomosaic.on_readback = lambda request_id: self.advance_development(request_id=request_id)
            return self._holomosaic

    @property
    def devices(self):
        if self._devices is not None:
            return self._devices
        with self._catalog_lock:
            if self._devices is None:
                from .communication_devices import CommunicationDevices
                from .artifact_registry import ArtifactRegistry
                # Publication shares the registry DB, but must not trigger a
                # global source index on the first chat/configuration write.
                publication = ArtifactRegistry(self.store.workspace)
                self._devices = CommunicationDevices(self.store.workspace, self.holomosaic, self.store,
                    lambda: self.catalogs, lambda: self.registry, self.invoke_communication,
                    publish_registry=lambda: publication, functional_spaces=lambda: self.functional_spaces)
            return self._devices

    @property
    def functional_spaces(self):
        with self._catalog_lock:
            if self._closing.is_set():
                raise ValueError("STUDIO_CLOSED")
            if self._functional_spaces is None:
                from .operational_spaces import OperationalSpaces
                self._functional_spaces = OperationalSpaces(self.store.workspace, self.self_workspace.root)
            return self._functional_spaces

    def invoke_communication(self,doc):
        if self.admission is None:
            return self._invoke_communication(doc)
        with self.admission.operation():
            return self._invoke_communication(doc)

    def _invoke_communication(self,doc):
        if doc['route']=='WORKER':
            worker=doc['worker']
            plan=self.control.post('/api/communication/plan',{'request_id':'hm-worker-'+doc['id'],'source':{'artifact_id':doc['id']},'message':doc['message'],'context':{'artifacts':doc['artifacts'],'context_digest':doc['context_digest']},'legs':[{'leg_id':'worker','kind':'WORKER',**worker}]})
            run=self.control.post('/api/communication/execute',{'request_id':plan['request_id'],'plan_digest':plan['plan_digest']})
            leg=run['legs'][0]
            if leg['status']!='COMPLETED': raise ValueError('HM_WORKER_'+leg['status'])
            return {'answer':canonical(leg['result']),'worker_receipt':leg['result'],'status':'COMPLETED'}
        routed = self.control.dispatch('runtime.model.invoke', {'provider':'local_model','message':doc['payload'],'output_language':'pl'})
        return routed.get('result',routed)

    @property
    def catalogs(self):
        # The large bundled atlas is loaded only when the workbench is opened.
        with self._catalog_lock:
            if self._catalogs is None:
                self._catalogs = CatalogStore(self.store.workspace)
            return self._catalogs

    @property
    def self_model(self):
        with self._catalog_lock:
            if self._closing.is_set():
                raise ValueError("STUDIO_CLOSED")
            if self._self_model is None:
                from .self_model import SelfModel
                from .artifact_registry import ArtifactRegistry
                # Same registry, with no global atlas rescan on opening Help.
                publication = ArtifactRegistry(self.store.workspace)
                self._self_model = SelfModel(self.store.workspace, self.self_workspace.root, publication,
                                             store=self.store)
            return self._self_model

    @property
    def help_service(self):
        with self._catalog_lock:
            if self._closing.is_set():
                raise ValueError("STUDIO_CLOSED")
            if self._help_service is None:
                from .help_service import HelpService
                self._help_service = HelpService(self.store.workspace, self.self_model, self.devices,
                                                 self.self_model.registry)
            return self._help_service

    @property
    def development(self):
        with self._catalog_lock:
            if self._closing.is_set():
                raise ValueError("STUDIO_CLOSED")
            if self._development is None:
                from .branch_development import BranchDevelopment
                self._development = BranchDevelopment(self.store.workspace, self.self_model, self.devices,
                    self.self_model.registry, source_root=self.self_workspace.root,
                    ensure_provider=self.ensure_native_browser, invoke=self.control.dispatch,
                    ensure_local_provider=self.ensure_local_model, live_workspace=self.live_workspace)
            return self._development

    def ensure_local_model(self):
        """One owner-bound service ensure for an explicitly started LOCAL call.

        The existing service supervisor owns launch, deduplication and lifetime.
        This does not start SaaS, show a panel, replace an external process or
        change any runtime profile or model binding.
        """
        if self._closing.is_set():
            raise RuntimeError('RUNTIME_UNAVAILABLE:local_model;STUDIO_CLOSED')
        try:
            routed = self.control.dispatch('services.ensure', {'service_ids': ['local_model']})
        except Exception as exc:
            # This happens before runtime.model.invoke. It says nothing about
            # a previous model call or an uncertain inference outcome.
            raise RuntimeError('RUNTIME_UNAVAILABLE:local_model;SERVICE_ENSURE_' + type(exc).__name__) from exc
        value = routed.get('result', routed)
        if value.get('status') != 'READY':
            statuses = ','.join(str(item.get('status', 'UNKNOWN')) for item in value.get('items', []))
            raise RuntimeError('RUNTIME_UNAVAILABLE:local_model;SERVICE_ENSURE_' + (statuses or value.get('status', 'UNKNOWN')))
        return value

    def ensure_native_browser(self):
        """Compatibility name; the production session owner is canonical Node."""
        if self._closing.is_set():
            raise ValueError('CANONICAL_CONNECTION_CANCELLED: Studio jest zamykane; nie utworzono żądania SaaS')
        from .canonical_runtime import connection_phase
        state = self.canonical_status()
        if state['status'] == 'READY': return state
        # This is still the original explicit start request, before mission
        # admission or any SaaS message. Starting Node is a prerequisite to
        # satisfy, not a terminal refusal requiring another user click.
        self.start_canonical_connection(show=False)
        self.diagnostics.record('runtime', 'MISSION_AWAITING_CONNECTION', status='STARTING')
        deadline = time.monotonic() + CANONICAL_STARTUP_WAIT_SECONDS
        while not self._closing.is_set():
            state = self.canonical_status()
            if state['status'] == 'READY':
                self.diagnostics.record('runtime', 'MISSION_CONNECTION_READY', status='READY')
                return state
            phase = connection_phase(state)
            if state['status'] != 'STARTING' and phase != 'SESSION_STARTING':
                raise ValueError('CANONICAL_CONNECTION_' + state['status'] + ': ' + str(
                    state.get('cause_code') or state.get('reason') or state.get('stage') or 'Połączenie SaaS nie jest gotowe.'))
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ValueError('CANONICAL_CONNECTION_TIMEOUT: uruchomienie połączenia przekroczyło 300 s; nie utworzono żądania SaaS')
            self._closing.wait(min(1.0 if phase == 'SESSION_STARTING' else .1, remaining))
        raise ValueError('CANONICAL_CONNECTION_CANCELLED: Studio jest zamykane; nie utworzono żądania SaaS')

    def canonical_status(self):
        """Read existing owners; never start a service or submit a prompt."""
        with self._canonical_lock:
            starting, previous = self._canonical_start_thread, dict(self._canonical_start_state)
            login = dict(self._canonical_login_state)
        if (starting is not None and starting.is_alive()
                and previous.get('status', 'STARTING') == 'STARTING'):
            return {'schema': 'lion.studio-canonical-connection/v1', 'transport': 'CHATGPT_SENTINELX_MCP',
                **previous, 'status': previous.get('status', 'STARTING'), 'authority_effect': 'NONE', 'automatic_queue_dispatch': False,
                **({'login': login} if login['status'] != 'NOT_REQUESTED' else {})}
        from .canonical_runtime import observe_existing_stack
        current = observe_existing_stack(self.store.workspace, self.self_workspace.root, invoke=self.control.dispatch)
        if previous.get('status') == 'BLOCKED' and current['status'] != 'READY':
            current['last_start'] = previous
        if login['status'] != 'NOT_REQUESTED': current['login'] = login
        return current

    def start_canonical_connection(self, show=False):
        """One owner-bound prepare/start, without a prompt or queue draining."""
        with self._canonical_lock:
            if self._closing.is_set(): raise ValueError('STUDIO_CLOSED')
            if self._canonical_start_thread is not None and self._canonical_start_thread.is_alive():
                return {'schema': 'lion.studio-canonical-connection/v1', 'transport': 'CHATGPT_SENTINELX_MCP',
                    **self._canonical_start_state, 'status': 'STARTING'}
            self._canonical_start_state = {'status': 'STARTING', 'stage': 'PREPARING_EXISTING_NODE'}
            self._canonical_start_thread = threading.Thread(target=background(self._start_canonical_connection),
                args=(False,), name='0n-canonical-node-start', daemon=True)
            self._canonical_start_thread.start()
            return {'schema': 'lion.studio-canonical-connection/v1', 'transport': 'CHATGPT_SENTINELX_MCP',
                **self._canonical_start_state, 'automatic_queue_dispatch': False,
                'ui_mode': 'BACKGROUND', 'authority_effect': 'NONE'}

    @traced('runtime')
    def _start_canonical_connection(self, show):
        from .canonical_runtime import prepare_existing_stack, observe_existing_stack
        if self._closing.is_set():
            return
        try:
            preparation = prepare_existing_stack(self.store.workspace, self.self_workspace.root, apply=True)
            self.diagnostics.record('runtime','PREPARATION_RESULT',status=preparation['status'],stage=preparation.get('stage'),error_code=preparation.get('error'))
            if preparation['status'] not in {'PREPARED', 'ALREADY_PREPARED'}:
                with self._canonical_lock:
                    self._canonical_start_state = {'status': 'BLOCKED', 'stage': 'PREPARATION',
                        'reason': preparation.get('reason') or preparation.get('error') or preparation['status'], 'preparation': preparation}
                return
            if self._closing.is_set(): return
            with self._canonical_lock:
                self._canonical_start_state = {'status': 'STARTING', 'stage': 'STARTING_CONFIGURED_SERVICES', 'preparation': preparation}
            routed = self.control.dispatch('services.ensure', {'service_ids': ['mission_control', 'ingress', 'gateway', 'browser_bridge']})
            if self._closing.is_set(): return
            current = observe_existing_stack(self.store.workspace, self.self_workspace.root, invoke=self.control.dispatch)
            current['services'] = routed.get('result', routed)
            with self._canonical_lock: self._canonical_start_state = current
            if not self._closing.is_set():
                if self.admission is None:
                    self.restore_development()
                else:
                    with self.admission.lock:
                        self._recovery_pending = True
        except (ValueError, OSError, KeyError) as error:
            self.diagnostics.exception('runtime',error)
            code = str(error).split(':', 1)[0].split(' [run=', 1)[0]
            if not code.replace('_', '').isalnum(): code = 'CANONICAL_CONNECTION_START_FAILED'
            with self._canonical_lock:
                self._canonical_start_state = {'status': 'BLOCKED', 'stage': 'START', 'reason': code}

    def restore_development(self):
        try:
            self.development
            self.holomosaic.restore_pending_observations()
            self.advance_development()
        except (ValueError, OSError, KeyError) as error:
            code = error_code(error)
            self._development_observer_error = code
            with self._canonical_lock:
                self._canonical_start_state = {**self._canonical_start_state,
                    'recovery': {'status': 'BLOCKED', 'reason': code}}

    def open_canonical_login(self):
        """Explicit login navigation; connecting the background owner never opens UI."""
        with self._canonical_lock:
            if self._closing.is_set(): raise ValueError('STUDIO_CLOSED')
            if self._canonical_login_thread is not None and self._canonical_login_thread.is_alive():
                return dict(self._canonical_login_state)
            # A login action made during startup must not be lost to its ACK.
            self.start_canonical_connection(show=False)
            self._canonical_login_state = {'status': 'STARTING', 'stage': 'AWAITING_BACKGROUND_NODE',
                'target': 'login', 'external_send_count': 0, 'automatic_queue_dispatch': False,
                'authority_effect': 'NONE', 'qualification': 'LOGIN_NAVIGATION_NOT_SAAS_CONVERSATION'}
            self._canonical_login_thread = threading.Thread(target=background(self._open_canonical_login),
                name='0n-canonical-login', daemon=True)
            self._canonical_login_thread.start()
            return dict(self._canonical_login_state)

    @traced('runtime')
    def _open_canonical_login(self):
        try:
            deadline = time.monotonic() + 300
            while not self._closing.is_set():
                with self._canonical_lock: startup = self._canonical_start_thread
                if startup is None or not startup.is_alive(): break
                if time.monotonic() >= deadline:
                    raise ValueError('CANONICAL_LOGIN_STARTUP_TIMEOUT')
                self._closing.wait(.1)
            if self._closing.is_set(): return
            current = self.canonical_status()
            from .canonical_runtime import BACKGROUND_REVISION, _template
            expected = next(row for row in _template(self.self_workspace.root)['services'] if row['id']=='browser_bridge')['health_equals']['source_sha256']
            browser = current.get('browser', {})
            if browser.get('background_revision') != BACKGROUND_REVISION or browser.get('source_sha256') != expected:
                raise ValueError('CANONICAL_LOGIN_PROFILE_MISMATCH')
            if current.get('session', {}).get('session_observed') == 'COMPOSER_OBSERVED':
                with self._canonical_lock:
                    self._canonical_login_state = {'status':'SESSION_ALREADY_OBSERVED','ui_mode':'BACKGROUND','external_send_count':0}
                self.diagnostics.record('runtime','LOGIN_NOT_REQUIRED',status='SESSION_ALREADY_OBSERVED')
                return
            if current.get('browser', {}).get('status') != 'SCOPED_DISPATCH_READY':
                raise ValueError('CANONICAL_LOGIN_NODE_NOT_READY')
            if self._closing.is_set(): return
            opened = self.control.dispatch('runtime.browser.session.open', {'target': 'login'})
            opened = opened.get('result', opened)
            with self._canonical_lock:
                self._canonical_login_state = {**opened,
                    'qualification': 'LOGIN_NAVIGATION_NOT_SAAS_CONVERSATION'}
        except (ValueError, OSError, KeyError) as error:
            self.diagnostics.exception('runtime',error)
            code = str(error).split(':', 1)[0].split(' [run=', 1)[0]
            if not code.replace('_', '').isalnum(): code = 'CANONICAL_LOGIN_FAILED'
            with self._canonical_lock:
                self._canonical_login_state = {'status': 'BLOCKED', 'target': 'login', 'reason': code,
                    'external_send_count': 0, 'automatic_queue_dispatch': False, 'authority_effect': 'NONE'}

    def advance_development(self, request_id=None):
        if self.admission is None:
            return self._advance_development(request_id)
        try:
            with self.admission.operation():
                return self._advance_development(request_id)
        except Frozen:
            return

    def _advance_development(self, request_id):
        # A readback consumer, not a phase scheduler. Only the existing finite
        # canonical driver advances; this hook cannot admit a new model request.
        # Native worker events/heartbeats already arrive with the UI closed.
        service = self._development
        if service is None or self._closing.is_set() or not self._development_advance_lock.acquire(False):
            return
        try:
            service.advance_pending(limit=8, request_id=request_id)
            self._development_observer_error = None
        except Exception as error:
            # A completed transport receipt remains authoritative even when the
            # downstream projection fails. Repeated worker heartbeat retries readback.
            self.diagnostics.exception('mission',error,request_id=request_id)
            self._development_observer_error = error_code(error)
        finally:
            self._development_advance_lock.release()

    def self_model_operation(self, operation, arguments):
        if not isinstance(arguments, dict):
            raise ValueError("SELF_MODEL_ARGUMENTS_OBJECT_REQUIRED")
        service = self.self_model
        if operation == "catalog":
            return service.catalog()
        if operation == "instances":
            return service.report_instances(arguments)
        if operation == "subject":
            return service.subject(arguments.get("ref"), arguments.get("context", {}))
        if operation == "project":
            return service.project(arguments.get("ref"), arguments.get("context", {}))
        raise KeyError("Nie ma takiej operacji samomodelowania")

    def register_help_providers(self, routing):
        """Bind the same concrete services to CoreAPI; a catalog entry is no send."""
        if not callable(getattr(routing, "register_provider", None)):
            return
        for operation in ("catalog", "subject", "project", "instances"):
            key = "self_model." + operation
            routing.register_provider(key, lambda a, op=operation: self.self_model_operation(op, a),
                effects="DATABASE_CHANGE", contract_ref="lion.self-subject/v1")
            routing.providers[key]["arguments_contract"] = {"required": ["ref"] if operation in {"subject", "project"}
                else ["session_id", "project_id", "mount_epoch", "instances"] if operation == "instances" else [],
                "defaults": {}, "format": "JSON_OBJECT"}
        for operation in ("read", "prepare", "generate", "observe", "confront", "publish", "history", "rollback"):
            key = "help." + operation
            routing.register_provider(key, lambda a, op=operation: self.help_service.post_api(op, a)
                if op not in {"read", "history"} else self.help_service.get(a.get("ref"), a.get("context", {}))
                if op == "read" else self.help_service.history(a.get("ref"), a.get("context", {})),
                effects="EXTERNAL_SEND_ATTEMPT" if operation == "generate" else "DATABASE_CHANGE",
                contract_ref="lion.context-help/v1")
            routing.providers[key]["arguments_contract"] = {"required": ["ref", "revision", "expected_revision"] if operation == "rollback"
                else ["ref"] if operation in {"read", "history", "prepare"}
                else ["id", "expected_epoch"] if operation == "generate"
                else ["id", "expected_revision"] if operation == "publish" else ["id"],
                "defaults": {}, "format": "JSON_OBJECT"}

    @property
    def control(self):
        with self._catalog_lock:
            if self._closing.is_set():
                raise ValueError("STUDIO_CLOSED")
            if self._control is None:
                from .control_plane import ControlPlane
                self._control = ControlPlane(self.store.workspace, self._routing)
                if hasattr(self._control.routing, "set_source_root"):
                    self._control.routing.set_source_root(self.self_workspace.root)
                self.register_help_providers(self._control.routing)
            return self._control

    @property
    def registry(self):
        with self._catalog_lock:
            if self._registry is None:
                from .artifact_registry import ArtifactRegistry
                from .foundations import ensure_foundations
                registry = ArtifactRegistry(self.store.workspace)
                registry.sync()
                ensure_foundations(registry, self.self_workspace.root)
                self._registry = registry
            return self._registry

    @property
    def versions(self):
        with self._catalog_lock:
            if self._versions is None:
                from .version_organization import VersionOrganization
                self._versions = VersionOrganization(self.store.workspace, self.self_workspace.root, self.registry)
            return self._versions


class SupervisedStudioServer(StudioHTTPServer):
    """All production launchers (desktop, module and console entry) use this composition."""
    supervised = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            from .supervision import Supervisor
            from .supervision_agent import analyze_local
            from .supervision_probes import build_probes, SAAS_READBACK_WAIT_SECONDS
            probes = build_probes(self)
            self.supervision = Supervisor(self.self_workspace.root, self.store.workspace, probes,
                                          analyze=lambda report: analyze_local(self, report),
                                          probe_timeouts={'saas_e2e': SAAS_READBACK_WAIT_SECONDS + 45})
            self.admission = Admission(self, self.supervision, probes['saas_e2e'])
            selected = self.self_workspace.default_project_id()
            if selected:
                self.live_workspace.status(selected)
        except BaseException:
            self.server_close()
            raise

    def serve_forever(self, poll_interval=0.5):
        def qualify():
            deadline = time.monotonic() + CANONICAL_STARTUP_WAIT_SECONDS
            # A configured cold start may be loading model weights or bringing
            # up Node. The control panel remains reachable during that work.
            for name in ('runtime_bootstrap_thread', 'local_model_startup_thread'):
                owner = getattr(self, name, None)
                while owner and owner.is_alive() and not self._closing.is_set():
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    owner.join(min(remaining, 0.25))
            self.admission.start_boot()
        threading.Thread(target=qualify, name='studio-startup-qualification', daemon=True).start()
        super().serve_forever(poll_interval)

    def service_actions(self):
        # Recovery is scheduled only after this boot's complete qualification,
        # independent of an open UI. Observing a startup status cannot drain work.
        if self._recovery_pending:
            with self.admission.lock:
                if self._recovery_pending and self.admission.snapshot()['state'] == 'READY':
                    self._recovery_pending = False
                    threading.Thread(target=self._recover_once, name='studio-recover', daemon=True).start()

    def _recover_once(self):
        try:
            with self.admission.operation():
                self.restore_development()
        except Frozen:
            with self.admission.lock:
                self._recovery_pending = True


class Handler(BaseHTTPRequestHandler):
    server_version = "LION-Studio/" + VERSION

    def log_message(self, fmt, *args):
        # Parsing failures can reach this hook before command/path are set.
        # Error-message arguments can contain raw request data; log only a
        # numeric status, never headers, payloads, query strings or that text.
        command = getattr(self, "command", None)
        command = command if command in {"GET", "POST", "HEAD", "OPTIONS", "PUT", "PATCH", "DELETE"} else "OTHER"
        status = next((str(value) for value in args
                       if (isinstance(value, int) and not isinstance(value, bool) or isinstance(value, str) and value.isascii() and value.isdecimal())
                       and len(str(value)) == 3 and 100 <= int(value) <= 599), "-")
        raw_path = getattr(self, "path", None)
        if fmt != '"%s" %s %s' or not isinstance(raw_path, str):
            route = "<unparsed>"
        else:
            try:
                route = urlsplit(raw_path).path
                route = "".join(char if 32 <= ord(char) < 127 else "?" for char in route)[:160]
            except (ValueError, TypeError):
                route = "<invalid-target>"
        _safe_console(f"[HTTP] {command} {route} {status}")

    def allowed_request(self):
        self.startup_admission_refusal = False
        port = self.server.server_port
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host", "") not in allowed_hosts:
            self.send_json({"error": "Niedozwolony Host"}, 403)
            return False
        origin = self.headers.get("Origin")
        if origin and origin not in {f"http://{h}" for h in allowed_hosts}:
            self.send_json({"error": "Niedozwolone pochodzenie żądania"}, 403)
            return False
        return True

    def send_data(self, data, content_type="application/json; charset=utf-8", status=200, filename=None):
        try:
            return self._send_data(data, content_type, status, filename)
        except ConnectionError as error:
            # A response has already started. A second JSON error response on
            # the closed socket only creates another exception and false 500.
            self.close_connection = True
            self.server.diagnostics.record('http', 'CLIENT_DISCONNECTED', level='WARN',
                error_type=type(error).__name__)

    def _send_data(self, data, content_type="application/json; charset=utf-8", status=200, filename=None):
        self.debug_http_status = status
        self.send_response(status)
        if getattr(self,'debug_trace_id',None): self.send_header('X-Lion-Trace',self.debug_trace_id)
        if getattr(self, "startup_admission_refusal", False) and status == 503:
            self.send_header("X-Lion-Admission", "frozen")
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def send_frozen(self, refusal):
        self.startup_admission_refusal = True
        return self.send_json(refusal.payload, 503)

    def send_json(self, data, status=200):
        if isinstance(data,dict):
            run = data.get('run') if isinstance(data.get('run'),dict) else data
            if status >= 400:
                self.server.diagnostics.record('http','REJECTED',level='ERROR' if status>=500 and not getattr(self,'startup_admission_refusal',False) else 'WARN',
                    error_code=error_code(ValueError(str(data.get('error','HTTP_REJECTED')))),http_status=status)
            elif run.get('state') and run.get('id'):
                self.server.diagnostics.record('mission','HTTP_RESULT',request_id=run['id'],state=run['state'],reason=run.get('reason'))
        self.send_data(canonical(data).encode("utf-8"), status=status)

    def debug_get(self, path, query):
        if not secrets.compare_digest(self.headers.get('X-Lion-Token','').encode(),self.server.token.encode()):
            return self.send_json({'error':'DEBUG_SESSION_TOKEN_REQUIRED'},403)
        owner=self.server.diagnostics
        first=lambda key,default=None: query.get(key,[default])[0]
        if path=='/api/debug/status': return self.send_json(owner.status())
        if path=='/api/debug/events': return self.send_json(owner.events(after=int(first('after','0')),
            trace_id=first('trace_id'),component=first('component'),level=first('level'),request_id=first('request_id'),limit=int(first('limit','200'))))
        if path=='/api/debug/report':
            from .debug_report import collect
            return self.send_data(canonical(collect(self.server,VERSION)).encode('utf-8'),
                filename='0n-debug-report.json' if first('download')=='1' else None)
        raise KeyError('DEBUG_ROUTE_UNKNOWN')

    def debug_post(self, path, body):
        owner=self.server.diagnostics
        if path=='/api/debug/control' and set(body)=={'enabled'}:
            return self.send_json(owner.configure(body['enabled']))
        if path=='/api/debug/client' and set(body)=={'events'} and isinstance(body['events'],list) and len(body['events'])<=30:
            for item in body['events']:
                if not isinstance(item,dict): raise ValueError('DEBUG_CLIENT_EVENT_INVALID')
                if item.get('event') not in {'UI_ERROR','UI_REJECTION','UI_ACTION','FETCH_FAILED','HTTP_ERROR','UI_BOOT'}: raise ValueError('DEBUG_CLIENT_EVENT_UNKNOWN')
                owner.record('ui',item['event'],level='ERROR' if item['event'] in {'UI_ERROR','UI_REJECTION','FETCH_FAILED','HTTP_ERROR'} else 'INFO',
                    trace_id=item.get('trace_id'),**{k:item[k] for k in ('route','operation','http_status','error_type','error_code','duration_ms') if k in item})
            return self.send_json({'status':'RECORDED'})
        raise ValueError('DEBUG_ROUTE_OR_FIELDS_INVALID')

    def live_get(self, path, query):
        required = {
            '/api/live/status': {'project_id'},
            '/api/live/view': {'project_id', 'generation'},
            '/api/live/files': {'project_id', 'generation'},
            '/api/live/read': {'project_id', 'generation', 'path'},
        }
        if path not in required:
            raise KeyError('LIVE_ROUTE')
        if path == '/api/live/status' and not query:
            return self.server.live_workspace.status(self.server.self_workspace.default_project_id())
        optional = {'path', 'q', 'offset', 'limit'} if path == '/api/live/files' else set()
        if (not required[path].issubset(query) or set(query) - required[path] - optional
                or any(len(v) != 1 or len(v[0]) > 4096 for v in query.values())):
            raise ValueError('LIVE_QUERY')
        args = {k: v[0] for k, v in query.items()}
        for name in ('generation', 'offset', 'limit'):
            if name in args:
                args[name] = int(args[name])
        owner = self.server.live_workspace
        if path == '/api/live/status':
            return owner.status(**args)
        if path == '/api/live/view':
            return owner.view(**args)
        if path == '/api/live/read':
            return owner.read(**args)
        return owner.files(**args)

    def selected_id(self, query):
        return (query.get("project_id") or query.get("id") or [self.server.self_workspace.default_project_id()])[0]

    @staticmethod
    def self_query(query):
        values = {}
        for key in ("ref", "context"):
            supplied = query.get(key, [])
            if len(supplied) > 1:
                raise ValueError("Powtórzone pole kontekstu: " + key)
            if not supplied:
                continue
            text = supplied[0]
            if len(text.encode("utf-8")) > 150000:
                raise ValueError("Kontekst Help przekracza limit")
            try:
                values[key] = json.loads(text, parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
            except json.JSONDecodeError:
                if key == "ref" and text.startswith("ui:"):
                    values[key] = text
                else:
                    raise ValueError("Nieprawidłowy JSON kontekstu Help") from None
        return values

    def registry_get(self, path, query):
        operation = path.removeprefix("/api/registry/")
        if operation == "workspace":
            from .workspace_db import migration_status
            return {**self.server.self_workspace.info(), "database_migration": migration_status(self.server.store.workspace)}
        args = {key: values[0] for key, values in query.items()}
        for key in ("offset", "limit", "revision", "depth", "max_nodes"):
            if key in args:
                args[key] = int(args[key])
        if "include_deleted" in args:
            if args["include_deleted"] not in {"true", "false"}:
                raise ValueError("include_deleted wymaga true albo false")
            args["include_deleted"] = args["include_deleted"] == "true"
        if operation == "versions":
            self.server.registry.sync()
            return self.server.versions.get(args.get("id"), args.get("limit", 100))
        if operation not in {"summary", "query", "get", "history", "analyses", "neighbors"}:
            raise KeyError("Nie ma takiej operacji rejestru")
        self.server.registry.sync()
        return self.server.registry.dispatch(operation, args)

    def registry_post(self, path, body):
        operation = path.removeprefix("/api/registry/")
        if operation == "default-project":
            return self.server.self_workspace.set_default(body["project_id"])
        if operation == "self-refresh":
            result = self.server.self_workspace.refresh(body)
            if self.server._registry is not None:
                result["registry_sync"] = self.server.registry.sync()
            return result
        if operation == "git-observe":
            if set(body) - {"limit"}:
                raise ValueError("Odczyt Git przyjmuje tylko limit")
            return self.server.versions.observe_git(body.get("limit", 100))
        if operation == "versions-project":
            return self.server.versions.project(body["id"], body.get("limit", 100))
        if operation == "spawn":
            routed = self.server.control.dispatch("studio.spawn.prepare", body)
            result = {**routed["result"], "routing_receipt": routed["receipt"]}
            if result.get("status") == "PREPARED":
                identity = "0n:spawn:" + result["binding_id"]
                try:
                    existing = self.server.registry.get(identity)["artifact"]
                except KeyError:
                    existing = self.server.registry.put({"identity_ref": identity,
                        "name": "Kandydat aplikacji · " + result["binding_id"], "kind": "application_candidate",
                        "scope": "CANDIDATE", "stability": "DRAFT", "modality": "OBSERVED",
                        "payload": {key: result.get(key) for key in ("binding_id", "generation", "source_digest", "coverage", "file_count", "path")},
                        "qualifications": [{"basis": "SOURCE_SNAPSHOT", "status": "OBSERVED", "note": "Odczytany zestaw plików w zakresie brokera; nie uruchomiona aplikacja."}]}, 0)["artifact"]
                result["artifact_id"] = existing["id"]
            return result
        if operation not in {"put", "link", "analyze", "project", "sync", "merge-view", "projection.remove"}:
            raise KeyError("Nie ma takiej operacji rejestru")
        if operation != "sync":
            self.server.registry.sync()
        return self.server.registry.dispatch(operation, body)

    def catalog_id(self, query):
        if query.get("catalog_id"):
            return query["catalog_id"][0]
        catalogs = self.server.catalogs.list_catalogs()
        if not catalogs:
            raise ValueError("Brak aktywnych katalogów. Utwórz model lub przywróć go z archiwum.")
        return catalogs[0]["catalog_id"]

    def functional_spaces_get(self, path, query):
        operation = path.removeprefix("/api/functional-spaces/")
        allowed = {"list", "get", "preview", "snapshots", "snapshot", "snapshot-source", "compare", "compendium", "project", "memberships", "changes.get", "changes.list"}
        allowed.update(key for key, spec in R15_OPERATIONS.items() if spec["get"])
        if operation not in allowed:
            raise ValueError("FUNCTIONAL_SPACE_GET_READ_ONLY")
        args = {key: values[0] for key, values in query.items()}
        for key in ("revision", "expected_revision", "offset", "limit", "max_nodes", "max_depth"):
            if key in args:
                args[key] = int(args[key])
        if "described_only" in args:
            if args["described_only"] not in {"true", "false"}:
                raise ValueError("FUNCTIONAL_CATALOG_BOOLEAN_REQUIRED")
            args["described_only"] = args["described_only"] == "true"
        routed = self.server.control.dispatch("core.functional_spaces." + operation, args)
        return {**routed["result"], "routing_receipt": routed["receipt"]}

    def functional_spaces_post(self, path, body):
        operation = path.removeprefix("/api/functional-spaces/")
        allowed = {"list", "get", "save", "preview", "capture", "snapshots", "snapshot", "snapshot-source", "compare", "compendium", "project", "memberships", "bootstrap-broker", "index-sources", "changes.plan", "changes.get", "changes.list", "changes.execute", "changes.restore", "changes.reconcile"}
        allowed.update(R15_OPERATIONS)
        if operation not in allowed:
            raise ValueError("UNKNOWN_FUNCTIONAL_SPACE_OPERATION")
        routed = self.server.control.dispatch("core.functional_spaces." + operation, body)
        return {**routed["result"], "routing_receipt": routed["receipt"]}

    def modelling_get(self, path, query):
        """Read-only source/document views use the broker's configured root."""
        family = "source" if path.startswith("/api/source/") else "documentation"
        operation = path.rsplit("/", 1)[-1]
        allowed = {"source": {"info", "roots", "list", "read", "analyze", "plans", "receipts"},
                   "documentation": {"status", "list", "audit", "history"}}
        if operation not in allowed[family]:
            raise ValueError("Nieobsługiwany odczyt modelera")
        args = {key: values[0] for key, values in query.items()}
        for key in ("offset", "limit", "max_bytes", "line"):
            if key in args:
                args[key] = int(args[key])
        routed = self.server.control.dispatch(family + "." + operation, args)
        result = {**routed["result"], "routing_receipt": routed["receipt"]}
        return self.source_projection(result, args.get("symbol")) if family == "source" and operation == "analyze" else result

    def source_projection(self, result, symbol=None):
        from .source_model import project_source_reading
        from .structural_geometry import analyze_layout
        if result.get("readonly") or result.get("kind") != "file":
            return result
        projected = project_source_reading(result, result.get("source_root", self.server.self_workspace.root), symbol)
        geometry = analyze_layout(projected["project"], {"apply": True, "relation_kinds": ["*"]})
        return {**result, **projected, "project": geometry["project"],
                "geometry": {key: geometry[key] for key in ("schema", "profile", "legend", "coverage") if key in geometry}}

    def modelling_post(self, path, body):
        family = "source" if path.startswith("/api/source/") else "documentation"
        operation = path.rsplit("/", 1)[-1]
        allowed = {"source": {"plan", "execute", "restore", "analyze"},
                   "documentation": {"link", "audit", "materialize-plan", "reconcile-plan"}}
        if operation not in allowed[family]:
            raise ValueError("Nieobsługiwana operacja modelera")
        routed = self.server.control.dispatch(family + "." + operation, body)
        result = {**routed["result"], "routing_receipt": routed["receipt"]}
        return self.source_projection(result, body.get("symbol")) if family == "source" and operation == "analyze" else result

    def workbench_get(self, path, query):
        from . import architecture, evolution, repositories
        first = lambda key, default="": query.get(key, [default])[0]
        if path == "/api/architecture/catalogs":
            self.send_json({"catalogs": self.server.catalogs.list_catalogs(include_archived=first("include_archived") == "true", archived_only=first("archived_only") == "true")})
        elif path == "/api/architecture/catalog":
            self.send_json(self.server.catalogs.get(self.catalog_id(query), int(first("revision")) if first("revision") else None))
        elif path == "/api/architecture/history":
            self.send_json({"history": self.server.catalogs.history(self.catalog_id(query))})
        elif path == "/api/architecture/query":
            self.send_json(self.server.catalogs.query(self.catalog_id(query), query=first("q"), kind=first("kind"), layer=first("layer"), parent_id=first("parent_id", None), offset=int(first("offset", "0")), limit=int(first("limit", "100")), revision=int(first("revision")) if first("revision") else None))
        elif path == "/api/architecture/node":
            self.send_json(self.server.catalogs.node_detail(self.catalog_id(query), first("node_id"), offset=int(first("offset", "0")), limit=int(first("limit", "100")), revision=int(first("revision")) if first("revision") else None))
        elif path == "/api/architecture/export":
            self.send_data(canonical(self.server.catalogs.get(self.catalog_id(query))).encode("utf-8"), filename="lion-architecture.json")
        elif path == "/api/repositories":
            self.send_json(repositories.discover_repositories(first("root", DEFAULT_REPOSITORIES)))
        elif path == "/api/evolution/default":
            catalog = self.server.catalogs.get(first("catalog_id")) if first("catalog_id") else None
            saved = catalog.get("processes", []) if catalog else []
            process_id = first("process_id")
            selected = next((p for p in saved if isinstance(p, dict) and (not process_id or p.get("id") == process_id)), None)
            process = selected if selected and first("fresh") != "true" else evolution.default_process(catalog)
            self.send_json({"process": process, "saved_processes": [{"id": p.get("id"), "name": p.get("name")} for p in saved if isinstance(p, dict)]})
        elif path == "/api/evolution/runs":
            self.send_json({"runs": self.server.catalogs.list_simulations(first("catalog_id", None))})
        elif path == "/api/evolution/run":
            self.send_json(self.server.catalogs.get_simulation(first("run_id")))
        else:
            return False
        return True

    def workbench_post(self, path, body):
        from . import architecture, evolution, repositories
        if path == "/api/architecture/import":
            self.send_json(self.server.catalogs.save(body["catalog"], None, "Import pełnego modelu architektury"))
        elif path in {"/api/architecture/archive", "/api/architecture/restore-archive"}:
            method = self.server.catalogs.archive if path.endswith("/archive") else self.server.catalogs.restore_archive
            result = method(body["catalog_id"], body["expected_revision"])
            self.send_json({"catalog": result, "catalogs": self.server.catalogs.list_catalogs(include_archived=True),
                            "source_effect": "NONE", "history_preserved": True})
        elif path == "/api/architecture/update":
            catalog = body["catalog"]
            if body.get("catalog_id", catalog["catalog_id"]) != catalog["catalog_id"]:
                raise ValueError("Niezgodna tożsamość katalogu")
            self.send_json(self.server.catalogs.save(catalog, body["expected_revision"], body.get("reason", "Ręczna edycja modelu architektury")))
        elif path == "/api/architecture/restore":
            self.send_json(self.server.catalogs.restore(body["catalog_id"], body["revision"], body["expected_revision"]))
        elif path == "/api/architecture/view":
            catalog = self.server.catalogs.get(body["catalog_id"])
            view = architecture.project_view(catalog, body.get("node_id"), depth=body.get("depth", 1), max_nodes=body.get("max_nodes", 300))
            view, issues = validated(view)
            self.send_json({"project": view, "issues": issues})
        elif path == "/api/architecture/navigate":
            from .navigation import DRAFT_SCHEMA, scope_view
            from .view_edits import collect_draft
            revision = body.get("revision")
            if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
                raise ValueError("Nawigacja wymaga przypiętej rewizji katalogu")
            catalog = self.server.catalogs.get(body["catalog_id"], revision)
            draft = body.get("prior_draft")
            if body.get("project") is not None:
                project, _ = validated(body["project"])
                draft, _ = collect_draft(catalog, project, draft)
            if draft is None:
                draft = {"schema": DRAFT_SCHEMA, "catalog_id": catalog["catalog_id"], "revision": revision, "nodes": [], "relations": []}
            view = scope_view(catalog, body.get("node_id"), mode=body.get("mode", "design"),
                              offset=body.get("offset", 0), limit=body.get("limit", 120), draft=draft,
                              context_limit=body.get("context_limit", 12))
            view["metadata"]["navigation_draft"] = draft
            view, issues = validated(view)
            self.send_json({"project": view, "draft": draft, "issues": issues})
        elif path == "/api/architecture/merge-view":
            from .view_edits import collect_draft
            from .navigation import apply_draft
            catalog = self.server.catalogs.get(body["catalog_id"], body["expected_revision"])
            project, _ = validated(body["project"])
            prior = project.get("metadata", {}).get("navigation_draft")
            draft, changes = collect_draft(catalog, project, prior)
            merged = apply_draft(catalog, draft)
            summary = self.server.catalogs.save(merged, body["expected_revision"], "Edycje 3D jako nakładka projektu; źródła zachowane")
            self.send_json({**summary, "changes": {**changes, "accumulated_nodes": len(draft["nodes"]), "accumulated_relations": len(draft["relations"])}})
        elif path == "/api/repositories/inspect":
            self.send_json(repositories.inspect_repository(body["path"]))
        elif path == "/api/repositories/index":
            catalog = repositories.index_repository(body["path"], ref=body.get("ref", "HEAD"), include_symbols=body.get("include_symbols", True), max_files=body.get("max_files", 10000), source_mode=body.get("source_mode", "auto"))
            if catalog.get("coverage", {}).get("status") == "UNKNOWN" or not catalog.get("nodes"):
                detail = "; ".join(catalog.get("coverage", {}).get("diagnostics", [])) or "Sprawdź dostępność źródła i wybrany tryb indeksowania."
                raise ValueError("Indeksowanie nie utworzyło katalogu. " + detail)
            # Only a verified local observation may bind this catalog to a live root.
            try:
                from .view_edits import preserve_reindex
                existing = self.server.catalogs.get(catalog["catalog_id"])
                current = existing["revision"]
                catalog = preserve_reindex(existing, catalog)
            except KeyError:
                current = None
            saved = self.server.catalogs.save(catalog, current, "Rekurencyjny odczyt źródła: " + str(catalog.get("coverage", {}).get("source_basis", "Git")))
            if catalog.get("coverage", {}).get("source_basis") == "LOCAL_FILESYSTEM_SNAPSHOT":
                self.server.live_workspace.register_catalog(catalog["catalog_id"], body["path"])
            self.send_json(saved)
        elif path == "/api/repositories/clone":
            self.send_json(repositories.clone_repository(body["url"], body["destination"], branch=body.get("branch")))
        elif path == "/api/evolution/simulate":
            routed = self.server.control.dispatch("evolution.simulate", {"process": body["process"], "generations": body.get("generations", 3), "assumptions": body.get("assumptions")})
            result = {**routed["result"], "routing_receipt": routed["receipt"]}
            if result.get("status") != "INVALID":
                process = body["process"]
                cid = process.get("architecture_catalog_id") or body.get("catalog_id")
                run_id = self.server.catalogs.save_simulation(result, cid)
                result = {**result, "archive_ref": run_id}
            self.send_json(result)
        else:
            return False
        return True

    @http_trace
    def do_GET(self):
        if not self.allowed_request():
            return
        leases = ExitStack()
        try:
            url = urlsplit(self.path)
            query = parse_qs(url.query, keep_blank_values=True)
            if url.path == '/api/supervision' or url.path.startswith('/api/supervision/'):
                return self.supervision_get(url, query)
            leases.enter_context(gate_for(self.server, url.path))
            store = self.server.store
            if url.path.startswith('/api/live/'):
                return self.send_json(self.live_get(url.path, query))
            if url.path == '/api/project-definition':
                from .project_definition import export_definition
                if set(query) != {'project_id'} or len(query['project_id']) != 1:
                    raise ValueError('PROJECT_DEFINITION_QUERY')
                return self.send_json(export_definition(store.get(query['project_id'][0])))
            if url.path == '/api/meta-sbom/status':
                if not secrets.compare_digest(self.headers.get("X-Lion-Token", "").encode(), self.server.token.encode()):
                    return self.send_json({"error": "Brak tokenu sesji. Odśwież Studio."}, 403)
                from .meta_sbom import MetaSbom, pending_project_requests
                if set(query) == {"project_id"} and len(query["project_id"]) == 1:
                    project_id = query["project_id"][0]
                    if not project_id or len(project_id) > 4096:
                        raise ValueError("META_SBOM_STATUS_QUERY_INVALID")
                    root = self.server.self_workspace.root
                    binding = self.server.live_workspace.peek(project_id)
                    if binding.get("source_root") != str(root):
                        return self.send_json({"project_id": project_id, "requests": []})
                    return self.send_json(pending_project_requests(store.workspace, root, project_id))
                if set(query) - {"request_offset", "event_offset"} or any(len(v) != 1 for v in query.values()):
                    raise ValueError("META_SBOM_STATUS_QUERY_INVALID")
                offsets = {name: int(values[0]) for name, values in query.items()}
                return self.send_json(MetaSbom(store.workspace, self.server.self_workspace.root).status(**offsets))
            if url.path == '/api/ui/contracts':
                from .workspace_contracts import contract
                return self.send_json(contract())
            if url.path.startswith('/api/debug/'):
                return self.debug_get(url.path,query)
            if url.path == '/api/canonical/status':
                return self.send_json(self.server.canonical_status())
            if url.path.startswith('/api/self-model/'):
                operation = url.path.removeprefix('/api/self-model/')
                if operation == 'instances':
                    raise ValueError('Obserwacje instancji wymagają POST')
                return self.send_json(self.server.self_model_operation(operation, self.self_query(query)))
            if url.path.startswith('/api/development/'):
                return self.send_json(self.server.development.get_api(url.path.removeprefix('/api/development/'), query))
            if url.path.startswith('/api/help/'):
                normalized = {**query, **{key: [value] for key, value in self.self_query(query).items()}}
                return self.send_json(self.server.help_service.get_api(url.path.removeprefix('/api/help/'), normalized))
            if url.path.startswith('/api/functional-spaces/'):
                return self.send_json(self.functional_spaces_get(url.path, query))
            if url.path.startswith('/api/devices/'):
                return self.send_json(self.server.devices.get_api(url.path.removeprefix('/api/devices/'),query))
            if url.path == '/api/holomosaic/status':
                return self.send_json(self.server.holomosaic.snapshot())
            if url.path == '/api/holomosaic/exchange':
                return self.send_json(self.server.holomosaic.get(query.get('id',[''])[0]))
            if url.path.startswith(("/api/source/", "/api/documentation/")):
                return self.send_json(self.modelling_get(url.path, query))
            if url.path == "/api/projects":
                return self.send_json({"projects": store.list_projects(include_archived=query.get("include_archived", ["false"])[0] == "true"),
                    "default_project_id": self.server.self_workspace.default_project_id()})
            if url.path.startswith("/api/registry/"):
                return self.send_json(self.registry_get(url.path, query))
            if url.path.startswith(("/api/knowledge/", "/api/lpcl/", "/api/broker/", "/api/core/", "/api/control/", "/api/runtime/", "/api/artifacts/", "/api/services/", "/api/communication/")):
                return self.send_json(self.server.control.get(url.path, query, self.server))
            if url.path.startswith(("/api/architecture/", "/api/evolution/")) or url.path == "/api/repositories":
                if self.workbench_get(url.path, query):
                    return
            if url.path == "/api/health":
                return self.send_json({"ok": True, "version": VERSION, "mode": "LOCAL_DESIGN", "live_build": self.server.live_build})
            if url.path == "/api/state":
                project_id = self.selected_id(query)
                return self.send_json({"project": store.get(project_id), "projects": store.list_projects(), "events": store.events(project_id, 80), "token": self.server.token, "geometry": self.server.geometry, "version": VERSION, "source_root": str(self.server.self_workspace.root)})
            if url.path == "/api/project":
                project_id = self.selected_id(query)
                return self.send_json({"project": store.get(project_id), "events": store.events(project_id, 80)})
            if url.path == "/api/events":
                return self.send_json({"events": store.events(self.selected_id(query))})
            if url.path == "/api/export":
                project_id = self.selected_id(query)
                fmt = query.get("format", ["json"])[0]
                project = store.get(project_id)
                if fmt == "json":
                    return self.send_data(json.dumps(project, ensure_ascii=False, indent=2).encode(), filename="lion-project.json")
                if fmt == "assistant":
                    cid = project.get("metadata", {}).get("catalog_view", {}).get("catalog_id") or project.get("metadata", {}).get("architecture_catalog_id")
                    return self.send_data(assistant_package(store, project_id, self.server.catalogs if cid else None, self.server.control), "application/zip", filename="lion-assistant-context.zip")
                if fmt == "materialize":
                    files = materialize(project)
                    return self.send_data(zip_bytes(files), "application/zip", filename="lion-artifact-candidates.zip")
                raise ValueError("Nieznany format eksportu")
            if url.path.startswith("/api/"):
                return self.send_json({"error": "Nie ma takiej operacji"}, 404)
            name = unquote(url.path).lstrip("/") or "index.html"
            path = (WEB / name).resolve()
            if not path.is_relative_to(WEB.resolve()) or not path.is_file():
                return self.send_json({"error": "Nie ma takiego pliku"}, 404)
            content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if path.suffix == ".js":
                content_type = "text/javascript"
            return self.send_data(path.read_bytes(), content_type + ("; charset=utf-8" if path.suffix in {".html", ".css", ".js"} else ""))
        except Frozen as exc:
            self.send_frozen(exc)
        except ConflictError as exc:
            self.send_json({"error": str(exc)}, 409)
        except (KeyError, ValueError, TypeError, IntegrityError) as exc:
            self.server.diagnostics.exception("http",exc)
            self.send_json({"error": str(exc)}, 404 if isinstance(exc, KeyError) else 400)
        except (BrokenPipeError, ConnectionResetError):
            self.server.diagnostics.record('http','CLIENT_DISCONNECTED',level='WARN')
        except Exception as exc:
            self.server.diagnostics.exception("http",exc)
            _safe_console(f"[ERROR] {type(exc).__name__}")
            self.send_json({"error": "Błąd serwera; sprawdź lokalny terminal."}, 500)
        finally:
            leases.close()

    def supervision_get(self, url, query):
        admission = self.server.admission
        if admission is None:
            return self.send_json({'error': 'SUPERVISION_NOT_CONFIGURED'}, 503)
        if url.path == '/api/supervision/session' and not query:
            return self.send_json({'token': self.server.token})
        if not secrets.compare_digest(self.headers.get('X-Lion-Token', '').encode(), self.server.token.encode()):
            return self.send_json({'error': 'DEBUG_SESSION_TOKEN_REQUIRED'}, 403)
        if url.path == '/api/supervision' and not query:
            return self.send_json(admission.snapshot())
        if url.path == '/api/supervision/preferences' and not query:
            from .supervision_preferences import read_auto_saas
            return self.send_json({'auto_saas': read_auto_saas(self.server.store.workspace)})
        if url.path == '/api/supervision/history' and not query:
            return self.send_json({'runs': self.server.supervision.history()})
        if url.path == '/api/supervision/events' and set(query) == {'run_id'} and len(query['run_id']) == 1:
            return self.send_json({'events': self.server.supervision.events(query['run_id'][0])})
        if url.path == '/api/supervision/activity' and not query:
            from .supervision_activity import recent_activity
            return self.send_json(recent_activity(self.server.diagnostics))
        raise ValueError('SUPERVISION_ROUTE_OR_QUERY_INVALID')

    @http_trace
    def do_POST(self):
        if not self.allowed_request():
            return
        worker_route = urlsplit(self.path).path.startswith('/api/holomosaic/worker/')
        if worker_route and self.server.admission is not None:
            snapshot = self.server.admission.snapshot()
            if snapshot['state'] != 'READY':
                return self.send_frozen(Frozen(snapshot))
        if worker_route:
            valid = secrets.compare_digest(self.headers.get('X-Lion-Broker-Token','').encode('utf-8'), self.server.holomosaic.worker_token.encode('ascii'))
        else:
            valid = secrets.compare_digest(self.headers.get("X-Lion-Token", "").encode("utf-8"), self.server.token.encode("ascii"))
        if not valid:
            return self.send_json({"error": "Brak tokenu sesji. Odśwież Studio."}, 403)
        leases = ExitStack()
        try:
            path = urlsplit(self.path).path
            length = int(self.headers.get("Content-Length", "0"))
            limit = MAX_CATALOG_BODY if path in {"/api/architecture/import", "/api/architecture/update", "/api/architecture/navigate", "/api/architecture/merge-view"} else MAX_BODY
            if not 0 < length <= limit:
                return self.send_json({"error": f"Limit żądania: {limit // 1024 // 1024} MB"}, 413)
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.send_json({"error": "Wymagany application/json"}, 415)
            body = json.loads(self.rfile.read(length), parse_constant=lambda x: (_ for _ in ()).throw(ValueError("Nonfinite JSON")))
            leases.enter_context(gate_for(self.server, path, post=True, body=body))
            if path == '/api/live/reconcile':
                if type(body) is not dict or set(body) != {'project_id'} or not isinstance(body['project_id'], str):
                    raise ValueError('LIVE_RECONCILE_FIELDS')
                return self.send_json(self.server.live_workspace.status(body['project_id'], force=True))
            if path == '/api/project-definition/import':
                from .project_definition import import_definition
                if type(body) is not dict or set(body) != {'definition','expected_revision'}:
                    raise ValueError('PROJECT_DEFINITION_FIELDS')
                return self.send_json(import_definition(self.server.store, body['definition'], body['expected_revision']))
            if path == '/api/supervision/preferences':
                if type(body) is not dict or set(body) != {'auto_saas'} or type(body['auto_saas']) is not bool:
                    raise ValueError('SUPERVISION_PREFERENCES_INVALID')
                if self.server.admission is None:
                    return self.send_json({'error': 'SUPERVISION_NOT_CONFIGURED'}, 503)
                from .supervision_preferences import write_auto_saas
                return self.send_json({'auto_saas': write_auto_saas(self.server.store.workspace, body['auto_saas'])})
            if path in {'/api/supervision/retest', '/api/supervision/saas-retest'}:
                if body != {}:
                    raise ValueError('SUPERVISION_EMPTY_BODY_REQUIRED')
                if self.server.admission is None:
                    return self.send_json({'error': 'SUPERVISION_NOT_CONFIGURED'}, 503)
                return self.send_json(self.server.admission.retest(saas=path.endswith('/saas-retest')))
            if path == '/api/meta-sbom/control':
                from .meta_operator import OperatorCodeRequired, web_control
                try:
                    result = web_control(self.server.store.workspace, self.server.self_workspace.root, body,
                                         self.headers.get('X-Lion-Meta-Operator'))
                except OperatorCodeRequired as error:
                    return self.send_json({'error': str(error)}, 403)
                return self.send_json(result)
            if path.startswith('/api/debug/'):
                return self.debug_post(path,body)
            if not isinstance(body, dict):
                raise ValueError("Żądanie musi być obiektem JSON")
            store = self.server.store
            if path == '/api/canonical/login':
                if body: raise ValueError('CANONICAL_LOGIN_EMPTY_BODY_REQUIRED')
                return self.send_json(self.server.open_canonical_login())
            if path.startswith('/api/self-model/'):
                return self.send_json(self.server.self_model_operation(path.removeprefix('/api/self-model/'), body))
            if path.startswith('/api/development/'):
                return self.send_json(self.server.development.post_api(path.removeprefix('/api/development/'), body))
            if path.startswith('/api/help/'):
                return self.send_json(self.server.help_service.post_api(path.removeprefix('/api/help/'), body))
            if path.startswith('/api/functional-spaces/'):
                return self.send_json(self.functional_spaces_post(path, body))
            if path.startswith('/api/devices/'):
                return self.send_json(self.server.devices.post_api(path.removeprefix('/api/devices/'),body))
            if path.startswith('/api/holomosaic/'):
                hm = self.server.holomosaic
                operation = path.removeprefix('/api/holomosaic/')
                if operation == 'conversation': value = hm.conversation(body.get('name','Rozmowa SaaS'))
                elif operation == 'plan': value = hm.plan(body)
                elif operation == 'execute':
                    value = hm.execute(body['request_id'],body['identity_digest'],self.server.invoke_communication)
                elif operation == 'browser/start': value = hm.launch('http://127.0.0.1:%d/' % self.server.server_port, show=False)
                elif operation == 'resume': value = hm.resume(body['request_id'],body['identity_digest'])
                elif operation == 'recover': value = hm.recover(body['request_id'],body['native_url'])
                elif operation == 'worker/heartbeat': value = hm.heartbeat(body)
                elif operation == 'worker/claim': value = {'job':hm.claim(body.get('instance'))}
                elif operation == 'worker/event': value = hm.event(body)
                elif operation == 'worker/complete': value = hm.complete(body)
                else: raise KeyError(operation)
                if operation in {'worker/heartbeat','worker/event','worker/complete'}:
                    self.server.advance_development(request_id=body.get('request_id'))
                return self.send_json(value)
            if path.startswith(("/api/source/", "/api/documentation/")):
                return self.send_json(self.modelling_post(path, body))
            if path == "/api/geometry/analyze":
                from .structural_geometry import analyze_layout
                if not isinstance(body.get("project"), dict) or body["project"].get("schema") != "lion.polyhedral.studio/v2":
                    raise ValueError("Analiza geometrii wymaga projektu lion.polyhedral.studio/v2")
                project, _ = validated(body["project"])
                return self.send_json(analyze_layout(project, body.get("options")))
            if path in {"/api/projects/archive", "/api/projects/restore-archive"}:
                identifier = body["project_id"]
                if path.endswith("/archive") and identifier == self.server.self_workspace.default_project_id():
                    raise ValueError("To projekt startowy. Ustaw inny aktywny projekt jako startowy, a następnie archiwizuj ten model.")
                method = store.archive if path.endswith("/archive") else store.restore_archive
                result = method(identifier, body["expected_revision"])
                return self.send_json({"project": result, "projects": store.list_projects(include_archived=True),
                    "source_effect": "NONE", "history_preserved": True})
            if path.startswith("/api/registry/"):
                return self.send_json(self.registry_post(path, body))
            if path.startswith(("/api/knowledge/", "/api/lpcl/", "/api/broker/", "/api/core/", "/api/control/", "/api/runtime/", "/api/artifacts/", "/api/services/", "/api/communication/")):
                return self.send_json(self.server.control.post(path, body))
            if path.startswith(("/api/architecture/", "/api/repositories/", "/api/evolution/")):
                if self.workbench_post(path, body):
                    return
            if path == "/api/project":
                project, issues = validated(body["project"])
                result = store.save(project, body["expected_revision"], body.get("actor", "user"),
                                    body.get("reason", "Edycja w Studio"), verify_live="live_generation" in project["metadata"])
                return self.send_json({"project": result, "events": store.events(result["project_id"], 80), "validation": issues})
            if path == "/api/new":
                if body.get("template") == "ai_platform":
                    from .architecture import project_view, bundled_catalog
                    catalog = self.server.catalogs.get(bundled_catalog()["catalog_id"])
                    project = project_view(catalog, depth=1, max_nodes=300)
                else:
                    project = seeds.new_project(body.get("template", "blank"))
                if body.get("name"):
                    project["name"] = body["name"]
                project, _ = validated(project)
                project = store.create(project)
                return self.send_json({"project": project, "events": store.events(project["project_id"]), "projects": store.list_projects()})
            if path == "/api/validate":
                issues = model.validate_workspace(body["project"])
                return self.send_json({"issues": issues, "valid": not any(i["severity"] == "error" for i in issues)})
            if path == "/api/simulate":
                project, _ = validated(body["project"])
                routed = self.server.control.dispatch("model.simulate", {"project": project, "max_steps": body.get("max_steps", 20)}, project)
                result = {**routed["result"], "routing_receipt": routed["receipt"]}
                if body.get("selected_artifact_id") or body.get("selected_file") is not None:
                    from .source_process import selected_process
                    source = selected_process(self.server, project, body.get("selected_artifact_id"),
                                              body.get("selected_file"), body.get("scenario_choices"), body.get("scenario_sha256"))
                    if source is not None:
                        result.update(source_process=source, simulation_mode="SELECTED_SOURCE",
                                      primary_status=source.get("scenario", {}).get("status", source["status"]),
                                      routing_receipt_scope="PROJECT_PARAMETER_PROPAGATION")
                        self.server.diagnostics.record(
                            "simulation", "SOURCE_SCENARIO", project_id=project["project_id"],
                            run_id=source["run_id"], source_sha256=source.get("sha256"),
                            state=result["primary_status"], count=len(source["steps"]))
                return self.send_json(result)
            if path == "/api/schedule":
                project, _ = validated(body["project"])
                routed = self.server.control.dispatch("temporal.analyze", {"project": project, "duration_overrides": body.get("duration_overrides", {})}, project)
                return self.send_json({**routed["result"], "routing_receipt": routed["receipt"]})
            if path in {"/api/import", "/api/import/save"}:
                project, issues = validated(model.migrate_workspace(body["document"]))
                if path.endswith("/save"):
                    if body.get("name"):
                        project["name"] = str(body["name"])[:300]
                    project = store.create(project, "user", "Import jako odrębny projekt; źródłowe dane zachowane")
                    return self.send_json({"project": project, "events": store.events(project["project_id"]), "projects": store.list_projects(), "issues": issues})
                return self.send_json({"project": project, "issues": issues})
            if path == "/api/scan":
                project, _ = validated(body["project"])
                result = scan_sources(body["root"], project, body.get("limit", 150))
                result["issues"] = model.validate_workspace(result["project"])
                return self.send_json(result)
            if path == "/api/restore":
                result = store.restore(body["project_id"], body["revision"], body["expected_revision"], body.get("reason", "Przywrócenie rewizji"))
                return self.send_json({"project": result, "events": store.events(result["project_id"], 80)})
            return self.send_json({"error": "Nie ma takiej operacji"}, 404)
        except Frozen as exc:
            self.send_frozen(exc)
        except ValidationFailure as exc:
            self.send_json({"error": str(exc), "issues": exc.issues}, 422)
        except ConflictError as exc:
            self.send_json({"error": str(exc)}, 409)
        except (KeyError, ValueError, TypeError, OSError) as exc:
            self.send_json({"error": str(exc)}, 400)
        except (BrokenPipeError, ConnectionResetError):
            self.server.diagnostics.record('http','CLIENT_DISCONNECTED',level='WARN')
        except Exception as exc:
            self.server.diagnostics.exception("http",exc)
            _safe_console(f"[ERROR] {type(exc).__name__}")
            self.send_json({"error": "Błąd serwera; sprawdź lokalny terminal."}, 500)
        finally:
            leases.close()


def main(argv=None):
    # Redirected Windows terminals may use an encoding without Polish letters.
    # Logging must never prevent startup or replace an HTTP response with an error.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="LION Polyhedral Studio — lokalny edytor 3D")
    parser.add_argument("--port", type=int, default=18765)
    default_workspace = ROOT / "workspace" if (ROOT / "run_studio.py").is_file() else Path.home() / "LION-Polyhedral-Studio"
    parser.add_argument("--workspace", type=Path, default=default_workspace)
    parser.add_argument("--no-browser", action="store_true", help="Nie otwieraj karty interfejsu w przeglądarce systemowej")
    parser.add_argument("--no-native-browser", action="store_true", help="Nie uruchamiaj w tle przeglądarkowego transportu SaaS")
    parser.add_argument("--no-runtime", action="store_true", help="Nie uruchamiaj usług z profilu runtime-services.json")
    parser.add_argument("--broker-url", help="Adres niezależnego brokera na loopback; bez flagi działa lokalna instancja")
    parser.add_argument("--broker-token-file", type=Path, help="Plik tokenu niezależnego brokera")
    options = parser.parse_args(argv)
    try:
        routing = None
        if options.broker_url:
            from .routing_broker import RemoteRoutingBroker
            if not options.broker_token_file:
                parser.error("--broker-url wymaga --broker-token-file")
            routing = RemoteRoutingBroker(options.broker_url, options.broker_token_file)
        server = SupervisedStudioServer(("127.0.0.1", options.port), options.workspace, routing)
    except WorkspaceMigrationError as exc:
        parser.exit(1, f"Migracja workspace zatrzymana: {exc}. Zachowaj pliki baz i sprawdź kopię workspace; danych nie resetowano.\n")
    except OSError as exc:
        parser.exit(1, f"Nie można uruchomić Studio: {exc}. Wybierz wolny port, np. --port 18766.\n")
    url = f"http://127.0.0.1:{server.server_port}/"
    _safe_console(f"LION Polyhedral Studio {VERSION}\n{url}\nProjekty: {server.store.path}\nCtrl+C kończy serwer.\n")
    from .studio_runtime_owner import run_bootstrap
    from .canonical_runtime import canonical_autostart_requested
    server.runtime_bootstrap_thread = None
    server.holomosaic_startup_thread = None
    profile_path = server.store.workspace / 'runtime-services.json'
    if not options.no_runtime and profile_path.exists():
        if options.no_native_browser:
            # The explicit CLI opt-out still starts selected non-browser owners.
            def without_browser(operation, arguments):
                if operation == 'services.ensure':
                    arguments = {**arguments, 'service_ids': [sid for sid in arguments.get('service_ids', []) if sid != 'browser_bridge']}
                return server.control.dispatch(operation, arguments)
            server.runtime_bootstrap_thread = threading.Thread(target=run_bootstrap,
                args=(server.store.workspace, server.self_workspace.root, without_browser), daemon=True)
            server.runtime_bootstrap_thread.start()
        else:
            try:
                if canonical_autostart_requested(server.store.workspace, server.self_workspace.root):
                    server.start_canonical_connection(show=False)
                    server.runtime_bootstrap_thread = server._canonical_start_thread
            except (ValueError, OSError) as error:
                server.diagnostics.exception('runtime',error)
                server._canonical_start_state = canonical_profile_failure(error)
        # LOCAL has its own lifecycle and readiness. SaaS session setup must
        # neither stand in for it nor depend on its model loading successfully.
        try:
            from .studio_runtime_owner import local_autostart_requested
            if local_autostart_requested(server.store.workspace, server.self_workspace.root):
                def wake_local_model():
                    try: server.ensure_local_model()
                    except Exception as error:
                        if not server._closing.is_set():server.diagnostics.exception('local_model', error)
                server.local_model_startup_thread = threading.Thread(target=wake_local_model,
                    name='lion-local-model-bootstrap',daemon=True)
                server.local_model_startup_thread.start()
        except (ValueError, OSError) as error:
            server.diagnostics.exception('local_model',error)
    if not options.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    close_server = server.server_close
    if sys.platform == "win32":
        from .studio_lifecycle import register_desktop_shutdown
        close_server = register_desktop_shutdown(server)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _safe_console("\nZamykam Studio.")
    finally:
        close_server()


if __name__ == "__main__":
    main()
