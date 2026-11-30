"""Explicit historical fixture; never used by application code.

The R16.9 tests exercise the original one-phase outline owner. They deliberately
do not fabricate a modern durable-invocation receipt for their inert stub.
Current recovery tests use RuntimeBridge/LocalModelInvocations independently.
"""
from contextlib import contextmanager
from unittest.mock import patch


@contextmanager
def historical_outline_factory():
    from lion_studio.development_outline import prepare_outline
    def prepare(run):
        run.pop('outline_recovery_policy', None)
        run.pop('outline_input_contract', None)
        run.pop('outline_format_contract', None)
        run.pop('interpretation_contract', None)
        run.pop('subject_profile', None)
        return prepare_outline(run)
    with patch('lion_studio.development_outline.prepare_outline', side_effect=prepare), \
            patch('lion_studio.development_task_interpretation.contract',return_value=None):
        yield
