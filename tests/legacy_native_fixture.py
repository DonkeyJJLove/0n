"""Explicit transport injection for historical R10–R16 protocol regressions.

These fixtures do not qualify the production canonical Node/MCP composition.
Production composition and cross-contract tests live in test_canonical_*.
"""
from lion_studio.holomosaic import HolomosaicBroker

def use_legacy_native(server):
    if server._holomosaic is not None:
        raise AssertionError('Historical fixture must be chosen before broker construction')
    server._holomosaic = HolomosaicBroker(server.store.workspace, server.self_workspace.root)
    server.ensure_native_browser = lambda: server._holomosaic.snapshot()['runtime']
    return server._holomosaic
