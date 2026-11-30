"""Opt-in, bounded computation adapter; no Docker shell or effect admission.

This is an implementable Studio adapter contract, not a claim that the existing
swarm implements it. With no host-owned registration it remains NOT_CONFIGURED.
"""
from __future__ import annotations

from ipaddress import ip_address
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .communication_profiles import canonical, digest

SCHEMA = "lion.studio-worker-compute/v1"


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def _text(value, field):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", value):
        raise ValueError("WORKER_" + field.upper())
    return value


class WorkerAdapters:
    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve()
        self.path = self.workspace / "communication-workers.json"

    def _rows(self):
        if not self.path.exists():
            return []
        if self.path.is_symlink() or self.path.stat().st_size > 64000:
            raise ValueError("WORKER_HOST_CONFIGURATION_INVALID")
        value = json.loads(self.path.read_text(encoding="utf-8-sig"))
        if not isinstance(value, dict) or set(value) != {"schema", "workers"} or value["schema"] != SCHEMA:
            raise ValueError("WORKER_CONFIGURATION_SCHEMA")
        rows = value["workers"]
        if not isinstance(rows, list) or len(rows) > 32:
            raise ValueError("WORKER_REGISTRY_LIMIT")
        seen = set()
        for row in rows:
            if not isinstance(row, dict) or set(row) - {"worker_ref", "origin", "contract_ref", "capabilities", "token_file", "timeout_seconds"} or not {"worker_ref", "origin", "contract_ref", "capabilities"} <= set(row):
                raise ValueError("WORKER_CONFIGURATION_FIELDS")
            reference = _text(row["worker_ref"], "reference")
            if reference in seen or row["contract_ref"] != SCHEMA:
                raise ValueError("WORKER_CONFIGURATION_CONTRACT_OR_DUPLICATE")
            seen.add(reference)
            origin = urlsplit(row["origin"])
            try:
                ip = ip_address(origin.hostname or "")
                allowed = ip.is_loopback or ip.version == 4 and any(ip in network for network in _PRIVATE_NETWORKS)
                port = origin.port
            except ValueError:
                raise ValueError("WORKER_NUMERIC_PRIVATE_ORIGIN_REQUIRED") from None
            if not allowed or origin.scheme not in ("http", "https") or not port or origin.username or origin.password or origin.path or origin.query or origin.fragment:
                raise ValueError("WORKER_NUMERIC_PRIVATE_ORIGIN_REQUIRED")
            capabilities = row["capabilities"]
            if not isinstance(capabilities, list) or not 1 <= len(capabilities) <= 32 or len(set(capabilities)) != len(capabilities):
                raise ValueError("WORKER_CAPABILITIES")
            for capability in capabilities:
                _text(capability, "capability")
            if type(row.get("timeout_seconds", 10)) not in (int, float) or not 1 <= row.get("timeout_seconds", 10) <= 30:
                raise ValueError("WORKER_TIMEOUT")
            if "token_file" in row and (not isinstance(row["token_file"], str) or not Path(row["token_file"]).is_absolute()):
                raise ValueError("WORKER_TOKEN_FILE")
        return rows

    def catalog(self):
        return [{"worker_ref": row["worker_ref"], "contract_ref": row["contract_ref"],
                 "capabilities": row["capabilities"], "status": "CONFIGURED_NOT_LIVE_ATTESTED",
                 "effect_ceiling": "NONE", "configuration_digest": digest(row)} for row in self._rows()]

    def binding(self, reference, capability):
        row = next((row for row in self._rows() if row["worker_ref"] == reference), None)
        if row is None:
            return None
        if capability not in row["capabilities"]:
            raise ValueError("WORKER_CAPABILITY_NOT_BOUND")
        return {"worker_ref": reference, "configuration_digest": digest(row), "contract_ref": SCHEMA}

    def _binding(self, binding):
        row = next((row for row in self._rows() if row["worker_ref"] == binding["worker_ref"]), None)
        if row is None or digest(row) != binding["configuration_digest"]:
            raise ValueError("WORKER_CONFIGURATION_CHANGED_SINCE_PLAN")
        return row

    @staticmethod
    def _request(row, path, body=None):
        headers = {"Accept": "application/json"}
        if row.get("token_file"):
            token_path = Path(row["token_file"])
            if token_path.is_symlink() or token_path.stat().st_size > 4096:
                raise ValueError("WORKER_TOKEN_FILE_INVALID")
            token = token_path.read_text(encoding="utf-8").strip()
            if not token or "\n" in token or "\r" in token:
                raise ValueError("WORKER_TOKEN_FILE_INVALID")
            headers["Authorization"] = "Bearer " + token
        data = None if body is None else canonical(body).encode("utf-8")
        if data is not None:
            headers["Content-Type"] = "application/json"
        request = Request(row["origin"] + path, data=data, headers=headers)
        try:
            with build_opener(ProxyHandler({}), _NoRedirect).open(request, timeout=row.get("timeout_seconds", 10)) as response:
                raw = response.read(262145)
        except (HTTPError, URLError, OSError):
            # No response/error text, token or arbitrary worker content in logs.
            raise ValueError("WORKER_TRANSPORT_OUTCOME_UNCONFIRMED") from None
        if len(raw) > 262144:
            raise ValueError("WORKER_RESPONSE_SIZE")
        return json.loads(raw.decode("utf-8"), parse_constant=lambda _: (_ for _ in ()).throw(ValueError("WORKER_NONFINITE_JSON")))

    @staticmethod
    def _validate(value, row, task):
        if not isinstance(value, dict) or value.get("schema") != SCHEMA or value.get("worker_ref") != row["worker_ref"] or value.get("request_id") != task["request_id"] or value.get("payload_digest") != task["payload_digest"] or value.get("authority_effect") != "NONE" or value.get("execution_effect") != "NONE":
            raise ValueError("WORKER_RESPONSE_BINDING_MISMATCH")
        if value.get("status") not in ("ACCEPTED", "RUNNING", "COMPLETED", "FAILED", "NOT_FOUND"):
            raise ValueError("WORKER_RESPONSE_STATUS")
        if value["status"] == "COMPLETED" and ("output" not in value or value.get("output_digest") != digest(value["output"])):
            raise ValueError("WORKER_RESULT_DIGEST")
        if value["status"] == "COMPLETED" and (value.get("task_digest") != digest(task) or value.get("source") != task["payload"]["source"] or value.get("context_digest") != task["payload"]["context_digest"]):
            raise ValueError("WORKER_RESULT_PROVENANCE")
        return value

    def submit(self, binding, task):
        row = self._binding(binding)
        return self._validate(self._request(row, "/v1/artifact/compute", task), row, task)

    def observe(self, binding, task):
        row = self._binding(binding)
        return self._validate(self._request(row, "/v1/artifact/compute/" + quote(task["request_id"], safe="") + "?payload_digest=" + task["payload_digest"]), row, task)


from ipaddress import ip_network
_PRIVATE_NETWORKS = tuple(map(ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
