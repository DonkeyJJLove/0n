"""Resolve a proposed text representation against the unchanged pinned source.

No approximate matching, recursive unescaping, model call, or file write.
The receipt proves an exact anchor, never that the proposed code is correct.
"""
from hashlib import sha256
import json
import re


POLICY = 'PINNED_ANCHOR_SINGLE_JSON_LAYER_V1'
_ESCAPE = re.compile(r'\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4})')


class AnchorError(ValueError):
    def __init__(self, detail):
        self.detail = detail
        super().__init__('DEVELOPMENT_WORKER_ANCHOR_NOT_UNIQUE: ' + detail['status'])


def _matches(text, fragment):
    """Count overlapping matches, capped at two: only exactly one is usable."""
    if not fragment:
        return 0
    first = text.find(fragment)
    if first < 0:
        return 0
    return 2 if text.find(fragment, first + 1) >= 0 else 1


def _decode_layer(text):
    # Unlike json.loads('"' + text + '"'), literal quotes may coexist with
    # JSON escapes, as observed in a model-quoted Python triple docstring.
    # Every backslash must belong to one strict JSON escape. Consume its
    # original bytes once; never rescan newly produced characters.
    parts = []
    index = 0
    while index < len(text):
        if text[index] != '\\':
            parts.append(text[index]); index += 1
            continue
        match = _ESCAPE.match(text, index)
        if match is None:
            raise ValueError('INVALID_JSON_ESCAPE')
        token = match.group()
        end = match.end()
        if token.startswith('\\u') and 0xD800 <= int(token[2:], 16) <= 0xDBFF:
            low = _ESCAPE.match(text, end)
            if low is not None and low.group().startswith('\\u') and 0xDC00 <= int(low.group()[2:], 16) <= 0xDFFF:
                token += low.group(); end = low.end()
        parts.append(json.loads('"' + token + '"'))
        index = end
    result = ''.join(parts)
    result.encode('utf-8')  # reject lone surrogates; never use replacement bytes
    return result


def resolve_anchor(original, old, new, *, allow_crlf=False):
    """Return exact (old, new, receipt), preferring the literal representation.

    A second JSON layer is considered only if the literal anchor has zero
    matches. The same one-pass transform is applied to both proposed fields.
    Uniform CRLF adaptation is separately admitted by the source-window policy.
    The caller retains scope, overlap, syntax, behavior and write admission.
    """
    raw_matches = _matches(original, old)
    attempts = []
    uniform_crlf = ('\r\n' in original and '\n' not in original.replace('\r\n', '')
                    and '\r' not in original.replace('\r\n', ''))

    def candidate(before, after, representation):
        matches = _matches(original, before)
        attempts.append({'representation': representation, 'matches_capped_at_two': matches})
        if matches != 1:
            return None
        if not before or before == after or '\0' in before or '\0' in after:
            raise ValueError('DEVELOPMENT_WORKER_EDIT_TEXT')
        before.encode('utf-8'); after.encode('utf-8')
        receipt = {'policy': POLICY, 'representation': representation,
            'raw_anchor_matches_capped_at_two': raw_matches, 'resolved_anchor_matches': 1,
            'raw_old_sha256': sha256(old.encode('utf-8')).hexdigest(),
            'raw_new_sha256': sha256(new.encode('utf-8')).hexdigest(),
            'resolved_old_sha256': sha256(before.encode('utf-8')).hexdigest(),
            'resolved_new_sha256': sha256(after.encode('utf-8')).hexdigest(),
            'authority_effect': 'NONE', 'qualification': 'EXACT_ANCHOR_ONLY;POSTIMAGE_AND_OWNER_GATES_REQUIRED'}
        return before, after, receipt

    def crlf_pair(before, after, representation):
        if (allow_crlf and uniform_crlf and '\n' in before
                and '\r' not in before and '\r' not in after):
            return candidate(before.replace('\n', '\r\n'), after.replace('\n', '\r\n'), representation + '_TO_CRLF')
        return None

    value = candidate(old, new, 'LITERAL')
    if value is not None:
        return value  # matching literal escapes are code, not extra encoding
    if raw_matches == 0:
        value = crlf_pair(old, new, 'LITERAL')
        if value is not None:
            return value
        try:
            decoded_old, decoded_new = _decode_layer(old), _decode_layer(new)
        except (ValueError, UnicodeError):
            decoded_old = decoded_new = None
        if decoded_old is not None and decoded_old != old:
            value = candidate(decoded_old, decoded_new, 'JSON_ESCAPES_ONE_LAYER')
            if value is not None:
                return value
            if _matches(original, decoded_old) == 0:
                value = crlf_pair(decoded_old, decoded_new, 'JSON_ESCAPES_ONE_LAYER')
                if value is not None:
                    return value
    status = 'AMBIGUOUS' if any(item['matches_capped_at_two'] > 1 for item in attempts) else 'NOT_FOUND'
    raise AnchorError({'policy': POLICY, 'status': status, 'attempts': attempts,
        'authority_effect': 'NONE', 'source_write_count': 0})
