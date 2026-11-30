"""Per-request transport selection must not alter other gateway callers."""
from concurrent.futures import ThreadPoolExecutor
import builtins
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ENTRY = Path(__file__).resolve().parents[1] / "tools/runtime_gateway.py"
spec = importlib.util.spec_from_file_location("studio_runtime_gateway", ENTRY)
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class GatewayTransportTests(unittest.TestCase):
    def test_scoped_parallel_request_leaves_original_gateway_and_payload_unchanged(self):
        observed = []
        def control(operation, value):
            observed.append((operation, dict(value)))
            return value
        gateway = SimpleNamespace(control_provider=control)
        def original(threads, view, cid, payload):
            self.assertNotIn(adapter.REQUEST_FIELD, payload)
            return view.control_provider("saas_request", {"question": cid, "authority_effect": "NONE"})
        submit = adapter.wrap_submit(original)
        marked = {"route": "SAAS", adapter.REQUEST_FIELD: adapter.TRANSPORT}
        ordinary = {"route": "SAAS"}
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(submit, None, gateway, "studio", marked)
            second = pool.submit(submit, None, gateway, "ordinary", ordinary)
            self.assertEqual(first.result()["transport"], adapter.TRANSPORT)
            self.assertNotIn("transport", second.result())
        self.assertIs(gateway.control_provider, control)
        self.assertEqual(marked[adapter.REQUEST_FIELD], adapter.TRANSPORT)
        self.assertEqual(len(observed), 2)

    def test_only_typed_saas_selection_is_accepted_and_other_operations_are_unchanged(self):
        calls = []
        gateway = SimpleNamespace(control_provider=lambda op, value: calls.append((op, value)))
        submit = adapter.wrap_submit(lambda *args: self.fail("invalid request reached upstream"))
        for body in ({"route": "LOCAL", adapter.REQUEST_FIELD: adapter.TRANSPORT},
                     {"route": "SAAS", adapter.REQUEST_FIELD: "other"}):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "SELECTION_INVALID"):
                submit(None, gateway, "c1", body)
        view = adapter._GatewayView(gateway)
        request = {"request_id": "existing"}
        view.control_provider("saas_request_status", request)
        self.assertIs(calls[0][1], request)
        with self.assertRaisesRegex(ValueError, "COGNITION_ONLY"):
            view.control_provider("saas_request", {"authority_effect": "EXECUTE"})
        self.assertFalse(adapter.capability()["global_mediator_heartbeat"])
        self.assertEqual(adapter.capability()["session_attestation"], "NOT_ASSERTED")

    def test_verify_only_never_imports_or_executes_the_external_runtime(self):
        with patch.object(adapter, "verify_release", return_value=(Path("/fixture"), {"status": "VERIFIED"})), \
                patch.object(adapter.importlib, "import_module", side_effect=AssertionError("must not import")), \
                patch.object(builtins, "print"):
            self.assertEqual(adapter.main(["--runtime-entry", "fixture", "--verify-only"]), 0)


if __name__ == "__main__":
    unittest.main()
