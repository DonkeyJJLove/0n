"""Admission at the Studio process boundary. Safe reads and repairs stay reachable."""
from contextlib import contextmanager, nullcontext
from threading import RLock

from .store import ConflictError


class Frozen(Exception):
    def __init__(self, snapshot):
        self.payload = {'error': 'STUDIO_SUPERVISION_FROZEN', 'state': snapshot['state'],
                        'run_id': snapshot['run_id'], 'diagnostics': '/api/supervision'}


READS = frozenset({
    '/api/live/status', '/api/live/view', '/api/live/files',
    '/api/state', '/api/health', '/api/registry/workspace', '/api/ui/contracts',
    '/api/projects', '/api/project', '/api/events', '/api/canonical/status', '/api/runtime/status',
    '/api/debug/status', '/api/debug/report', '/api/debug/events', '/api/meta-sbom/status',
})


def gate_for(server, path, *, post=False, body=None):
    if server.admission is None:
        return nullcontext()  # isolated transport adapter, not the standalone application
    if not post:
        if not path.startswith('/api/') or path in READS:
            return nullcontext()
    elif (path in {'/api/supervision/retest', '/api/supervision/saas-retest', '/api/supervision/preferences',
                   '/api/debug/client', '/api/runtime/conversations/read-waiting',
                   '/api/runtime/conversations/close-waiting'}
          or path == '/api/debug/control' and isinstance(body, dict) and set(body) == {'enabled'}
          and body['enabled'] is True
          or path == '/api/canonical/login' and body == {}
          or path == '/api/holomosaic/browser/start' and (body == {} or isinstance(body, dict)
              and set(body) == {'show'} and body['show'] is False)
          or path == '/api/services/ensure' and body == {'service_ids': ['local_model']}):
        return nullcontext()
    return server.admission.operation()


class Admission:
    def __init__(self, app, supervisor, saas_probe):
        self.app = app
        self.supervisor = supervisor
        self.saas_probe = saas_probe
        self.lock = RLock()
        self.working = 0
        self.waiting_for_runtime = True

    def snapshot(self):
        with self.lock:
            value = self.supervisor.snapshot()
            if self.waiting_for_runtime:
                value.update(state='TESTING', error_code='SUPERVISION_WAITING_FOR_RUNTIME')
            return value

    def start_boot(self):
        with self.lock:
            if self.app._closing.is_set():
                return
            self.waiting_for_runtime = False
            from .supervision_preferences import read_auto_saas
            if read_auto_saas(self.app.store.workspace):
                self.supervisor.start(armer=self.saas_probe.authorize)
            else:
                self.supervisor.start()

    @contextmanager
    def operation(self):
        with self.lock:
            value = self.snapshot()
            if value['state'] != 'READY' or self.app._closing.is_set():
                raise Frozen(value)
            self.working += 1
        try:
            yield
        finally:
            with self.lock:
                self.working -= 1

    def _background_busy(self):
        development = self.app._development
        fleet = getattr(development, 'fleet', None)
        problems = getattr(development, '_problem_service', None)
        broker = self.app._holomosaic
        return (getattr(development, '_worker_jobs', None) or getattr(fleet, 'jobs', None)
                or getattr(fleet, 'outline_jobs', None) or getattr(problems, 'jobs', None)
                or getattr(broker, '_jobs', None))

    def retest(self, saas=False):
        with self.lock:
            value = self.snapshot()
            if value['state'] == 'TESTING':
                if saas:
                    raise ConflictError('SUPERVISION_TEST_IN_PROGRESS')
                return value
            if self.working or value['state'] == 'READY' and self._background_busy():
                raise ConflictError('SUPERVISION_WORK_IN_PROGRESS')
            return self.supervisor.start(armer=self.saas_probe.authorize) if saas else self.supervisor.start()
