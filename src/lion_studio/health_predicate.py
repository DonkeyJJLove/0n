"""Shared, bounded shape of local service health equality requirements.

Predicates remain conjunctive: raising the metadata capacity never removes a
required revision or source pin. No expressions or executable checks are used.
"""

MAX_HEALTH_FIELDS = 32


def valid_health_predicate(value):
    return value is None or (
        isinstance(value, dict)
        and 1 <= len(value) <= MAX_HEALTH_FIELDS
        and all(isinstance(key, str) and type(expected) in (str, bool, int)
                for key, expected in value.items())
    )
