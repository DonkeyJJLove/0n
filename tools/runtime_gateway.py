"""Launch the pinned LION gateway with per-request Studio SaaS transport.

The upstream release stays unchanged. Only an explicitly marked canonical chat
uses CHATGPT_SENTINELX_MCP; other requests retain the upstream behavior. This
does not announce global mediator readiness, resume a queue, or attest a reply.
"""
from __future__ import annotations

import argparse
from contextvars import ContextVar
import hashlib
import importlib
import json
from pathlib import Path
import re
import runpy
import sys
import threading
from urllib.parse import unquote, urlsplit

STUDIO_ROOT = Path(__file__).resolve().parents[1]
if str(STUDIO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT / "src"))

from lion_studio.runtime_bootstrap import verify_git_tree

SCHEMA = "lion.studio-canonical-transport/v1"
TRANSPORT = "CHATGPT_SENTINELX_MCP"
REQUEST_FIELD = "studio_saas_transport"
REQUEST_HEADER = "X-LION-Studio-SaaS-Transport"
ADAPTER_REVISION = "CANONICAL_HTTP_ENVELOPE_V4"
_REQUEST_TRANSPORT = ContextVar("studio_gateway_request_transport", default=None)
RELEASE = {"head": "3aaaf2e97a71193cab604d0b033e9a2f46d931cb",
           "tree": "28d47bac687fbcd14d78957640fa5d54e13e5f7d"}
ENTRY_SHA256 = "6c6b40d5355bffe1e654c05b94938f05a16fe65e492f9ce40a2c0a7cc77f9e05"


def capability():
    return {"schema": SCHEMA, "status": "ok", "transport": TRANSPORT,
            "request_field": None, "request_header": REQUEST_HEADER,
            "adapter_revision": ADAPTER_REVISION, "http_body_contract": "UPSTREAM_UNCHANGED",
            "selection_scope": "EXPLICIT_CANONICAL_CHAT_REQUEST",
            "global_mediator_heartbeat": False, "automatic_queue_dispatch": False,
            "session_attestation": "NOT_ASSERTED", "authority_effect": "NONE",
            "upstream_head": RELEASE["head"], "upstream_tree": RELEASE["tree"],
            "projection_revision": "EXPLICIT_HISTORY_REFERENCES_V1",
            "budget": {"broker_question_characters":8000, "current_message_characters":6500,
                       "history_policy":"EXACT_DIGEST_REFERENCE_FULL_HISTORY_RETAINED"}}


def wrap_saas_prompt(original):
    def project(plan, leg, *args, **kwargs):
        if _REQUEST_TRANSPORT.get() != TRANSPORT:
            return original(plan, leg, *args, **kwargs)
        history = plan.get('history') or []
        raw = json.dumps(history, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        # The durable canonical transcript and native SaaS conversation retain
        # every earlier byte. Do not append that entire transcript to each turn.
        projection = dict(plan, history=[])
        annotation = ('CANONICAL_HISTORY_REFERENCE=' + hashlib.sha256(raw.encode()).hexdigest() +
            '; messages=' + str(len(history)) + '; policy=FULL_HISTORY_RETAINED_NOT_REPEATED\n')
        question = original(projection, leg, *args, **kwargs)
        result = annotation + question
        if len(result) > 8000:
            raise ValueError('CANONICAL_CURRENT_PACKET_BUDGET_EXCEEDED')
        return result
    project._studio_history_projection = True
    return project


class _GatewayView:
    """Request-local provider view; never changes a shared gateway instance."""
    def __init__(self, gateway):
        self._gateway = gateway
        self.handoff_observation = None

    def __getattr__(self, name):
        return getattr(self._gateway, name)

    def control_provider(self, operation, arguments):
        if operation == "saas_request":
            if not isinstance(arguments, dict) or arguments.get("authority_effect") != "NONE":
                raise ValueError("STUDIO_TRANSPORT_COGNITION_ONLY")
            question = arguments.get('question')
            if isinstance(question, str) and len(question) > 8000:
                self.handoff_observation = {'stage':'BROKER_QUESTION_PREFLIGHT', 'error_code':'CANONICAL_BROKER_QUESTION_8000_LIMIT',
                    'question_characters':len(question), 'limit':8000, 'control_provider_called':False}
                raise ValueError('CANONICAL_BROKER_QUESTION_8000_LIMIT')
            arguments = {**arguments, "transport": TRANSPORT}
        try:
            return self._gateway.control_provider(operation, arguments)
        except Exception:
            if operation == 'saas_request':
                self.handoff_observation = {'stage':'CANONICAL_HANDOFF', 'error_code':'CANONICAL_HANDOFF_FAILED', 'control_provider_called':True}
            raise


def wrap_submit(original):
    def submit(threads, gateway, conversation_id, payload):
        # The HTTP handler's strict upstream JSON validation runs before this
        # function. Transport selection must therefore arrive out of band.
        # Keep the old direct-call hint for callers of this Python wrapper;
        # it is intentionally not accepted by the original HTTP JSON schema.
        selection = _REQUEST_TRANSPORT.get()
        legacy = isinstance(payload, dict) and REQUEST_FIELD in payload
        if selection is None and not legacy:
            return original(threads, gateway, conversation_id, payload)
        if not isinstance(payload, dict) or payload.get("route") not in ("SAAS", "DUAL") or selection not in (None, TRANSPORT) or legacy and payload[REQUEST_FIELD] != TRANSPORT:
            raise ValueError("STUDIO_TRANSPORT_SELECTION_INVALID")
        clean = {key: value for key, value in payload.items() if key != REQUEST_FIELD}
        view = _GatewayView(gateway)
        token = _REQUEST_TRANSPORT.set(TRANSPORT)
        try:
            result = original(threads, view, conversation_id, clean)
        finally:
            _REQUEST_TRANSPORT.reset(token)
        if isinstance(result, dict) and view.handoff_observation:
            result = {**result, 'studio_saas_handoff':view.handoff_observation}
        return result
    return submit


def _canonical_chat_path(path):
    match = re.fullmatch(r"/api/conversations/([^/]+)/chat", urlsplit(path).path)
    if match is None:
        return False
    try:
        identifier = unquote(match[1], errors="strict")
    except UnicodeError:
        return False
    return re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,191}", identifier) is not None


class _LeaseAwareThreadProvider:
    """Recover only a transient heartbeat of the same pinned store owner.

    The upstream heartbeat permanently latches the first SQLite lock timeout.
    Its read API then raises before opening a connection, while /health stays
    green. Recovery uses its existing UPDATE ... WHERE owner_id operation,
    never a lease claim, new owner, conversation replay or chat retry.
    """
    def __init__(self, store):
        self.store=store
        self.lock=threading.RLock()
        self.recoveries=0

    def __getattr__(self, name):
        return getattr(self.store,name)

    @staticmethod
    def _transient(value):
        return value in {'OperationalError:database is locked',
            'OperationalError:database table is locked','OperationalError:database schema is locked'}

    def observation(self):
        lost=getattr(self.store,'_lease_lost',None)
        closing=getattr(self.store,'_lease_stop',None)
        return {'status':'CLOSING' if closing is not None and closing.is_set() else
                'READBACK_REQUIRED' if lost else 'OBSERVED',
            'recoverable_same_owner_lock':self._transient(lost),
            'same_owner_heartbeat_recoveries':self.recoveries,
            'qualification':'LOCAL_STORE_LEASE_ONLY;NOT_MODEL_OR_SAAS_DELIVERY_PROOF'}

    def _ensure_lease(self):
        if not getattr(self.store,'_lease_lost',None):return
        with self.lock, self.store.lock:
            lost=self.store._lease_lost
            if not lost:return
            if (not self._transient(lost) or not self.store.runtime_owner
                    or self.store._lease_stop.is_set()):
                raise RuntimeError('STUDIO_CANONICAL_THREAD_STORE_UNAVAILABLE')
            previous=self.store._lease_thread
            if previous is not None and previous is not threading.current_thread():
                previous.join(timeout=2)
                if previous.is_alive():raise RuntimeError('STUDIO_CANONICAL_THREAD_STORE_HEARTBEAT_STILL_ACTIVE')
            # The pinned owner rejects a missing/different owner row. Never
            # change this to claim=True or discard a failed renewal.
            try:self.store._lease_write(claim=False)
            except Exception:
                raise RuntimeError('STUDIO_CANONICAL_THREAD_STORE_RENEWAL_FAILED') from None
            self.store._lease_lost=None
            thread=threading.Thread(target=self.store._lease_loop,daemon=True,name='studio-thread-store-heartbeat')
            self.store._lease_thread=thread
            thread.start()
            self.recoveries+=1

    def __call__(self, operation, arguments):
        self._ensure_lease()
        # Exactly one invocation. No retry of an operation that could already
        # have written a user message or admitted an external send.
        return self.store(operation,arguments)


def _store_provider(gateway):
    store=getattr(gateway,'thread_provider',None)
    required=('_lease_lost','_lease_stop','_lease_thread','_lease_write','_lease_loop','runtime_owner','lock')
    if store is not None and not isinstance(store,_LeaseAwareThreadProvider) and all(hasattr(store,k) for k in required):
        gateway.thread_provider=_LeaseAwareThreadProvider(store)
    return getattr(gateway,'thread_provider',None)


def _handler_error(error):
    # Never return exception text, request bodies, credentials or a traceback.
    code=('STUDIO_CANONICAL_THREAD_STORE_UNAVAILABLE' if isinstance(error,RuntimeError)
        and (str(error).startswith('canonical thread store ') or str(error).startswith('STUDIO_CANONICAL_THREAD_STORE_'))
        else 'STUDIO_GATEWAY_OWNER_OPERATION_FAILED')
    return {'error':code,'error_type':type(error).__name__,'retry_policy':'READ_EXACT_REQUEST;NO_AUTOMATIC_RESEND',
        'authority_effect':'NONE'}


def install(module):
    if getattr(module, "_studio_transport_adapter", False):
        raise RuntimeError("STUDIO_TRANSPORT_ALREADY_INSTALLED")
    prompt = module.submit_chat.__globals__.get('_saas_prompt')
    if callable(prompt) and not getattr(prompt, '_studio_history_projection', False):
        module.submit_chat.__globals__['_saas_prompt'] = wrap_saas_prompt(prompt)
    module.submit_chat = wrap_submit(module.submit_chat)
    original_handler = module.make_handler

    def make_handler(gateway):
        store=_store_provider(gateway)
        base = original_handler(gateway)

        class Handler(base):
            def do_GET(self):
                if urlsplit(self.path).path == "/api/studio/transport":
                    value=capability()
                    if isinstance(store,_LeaseAwareThreadProvider):
                        value={**value,'thread_store':store.observation(),'store_observation_revision':'SAME_OWNER_THREAD_LEASE_V1'}
                    return self.out(value)
                try:return super().do_GET()
                except (RuntimeError,OSError) as error:
                    if not urlsplit(self.path).path.startswith('/api/conversations'):raise
                    return self.out(_handler_error(error),503)

            def do_POST(self):
                selections = self.headers.get_all(REQUEST_HEADER, [])
                selected = None
                if selections:
                    if len(selections) != 1 or selections[0] != TRANSPORT or not _canonical_chat_path(self.path):
                        return self.out({"error": "STUDIO_TRANSPORT_SELECTION_INVALID"}, 400)
                    selected = TRANSPORT
                # Delegate the request body, authentication and canonical
                # validation unchanged. Context is local to this request and
                # is cleared even if the upstream handler raises or returns.
                token = _REQUEST_TRANSPORT.set(selected)
                try:
                    return super().do_POST()
                except (RuntimeError,OSError) as error:
                    if not urlsplit(self.path).path.startswith('/api/conversations'):raise
                    return self.out(_handler_error(error),503)
                finally:
                    _REQUEST_TRANSPORT.reset(token)
        return Handler

    module.make_handler = make_handler
    module._studio_transport_adapter = True


def verify_release(entry):
    entry = Path(entry)
    if entry.name != "lion_local_intelligence_runtime.py" or entry.parent.name != "tools":
        raise ValueError("STUDIO_GATEWAY_ENTRY_INVALID")
    if entry.is_symlink() or not entry.is_file() or entry.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("STUDIO_GATEWAY_ENTRY_INVALID")
    if hashlib.sha256(entry.read_bytes()).hexdigest() != ENTRY_SHA256:
        raise ValueError("STUDIO_GATEWAY_ENTRY_PIN_CHANGED")
    root = entry.resolve().parents[1]
    attestation = verify_git_tree(root, RELEASE)
    return root, attestation


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-entry", required=True)
    parser.add_argument("--verify-only", action="store_true")
    args, forwarded = parser.parse_known_args(argv)
    root, attestation = verify_release(args.runtime_entry)
    if args.verify_only:
        import json
        print(json.dumps({**capability(), "verification": attestation}, sort_keys=True))
        return 0
    if "--repo" not in forwarded or "--staging-model-chat-only" not in forwarded:
        raise ValueError("STUDIO_GATEWAY_REQUIRES_EXPLICIT_REPO_AND_STAGING_MODE")
    repo_index = forwarded.index("--repo")
    if repo_index + 1 >= len(forwarded) or Path(forwarded[repo_index + 1]).resolve() != root:
        raise ValueError("STUDIO_GATEWAY_REPO_IDENTITY_MISMATCH")
    # Avoid an inherited PYTHONPATH selecting another cyber_lion package.
    sys.path.insert(0, str(root))
    module = importlib.import_module("cyber_lion.app_coordination.local_intelligence_gateway")
    if Path(module.__file__).resolve() != root / "cyber_lion/app_coordination/local_intelligence_gateway.py":
        raise ValueError("STUDIO_GATEWAY_IMPORT_IDENTITY_MISMATCH")
    install(module)
    sys.argv = [str(Path(args.runtime_entry).resolve()), *forwarded]
    runpy.run_path(sys.argv[0], run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
