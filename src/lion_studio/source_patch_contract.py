"""Bind a compact model patch to owner-captured source metadata.

The model proposes text replacements and a bounded source index. Paths, source
hashes and order identity come from the captured input. This projection grants
no write authority: the existing edit verifier still checks anchors, scope,
syntax, behavior and the later owner write gate.
"""
from copy import deepcopy
from pathlib import PurePosixPath
import re

from .store import digest

POLICY = 'OWNER_BOUND_SOURCE_PATCH_V2'
LEGACY_POLICY = 'LEGACY_WORKER_OUTPUT_STRICT_V1'
EDIT_SCHEMA = 'lion.source-worker-edits/v1'


def _pins(files):
    if type(files) is not list or not 1 <= len(files) <= 4:
        raise ValueError('DEVELOPMENT_COMPACT_SOURCE_TABLE')
    pins=[];seen=set()
    for index,row in enumerate(files):
        if type(row) is not dict:
            raise ValueError('DEVELOPMENT_COMPACT_SOURCE_TABLE')
        path=row.get('path');pin=row.get('sha256')
        if (not isinstance(path,str) or not path or len(path)>1000 or '\\' in path or '\0' in path
                or PurePosixPath(path).is_absolute() or any(p in ('','.','..') for p in path.split('/'))
                or path in seen or not isinstance(pin,str) or re.fullmatch(r'[0-9a-f]{64}',pin) is None
                or 'source_index' in row and (type(row['source_index']) is not int or row['source_index']!=index)):
            raise ValueError('DEVELOPMENT_COMPACT_SOURCE_TABLE')
        seen.add(path);pins.append({'source_index':index,'path':path,'sha256':pin})
    return pins


def resolve_output(output, files, order_digest):
    """Return (old verifier input, receipt); never repair legacy model hashes.

    ``files`` must be the owner capture used by this invocation, in its exact
    presented order. Only the explicit compact shape is projected. Legacy
    schema-bearing responses pass unchanged to the existing strict verifier.
    """
    pins=_pins(files)
    if not isinstance(order_digest,str) or re.fullmatch(r'[0-9a-f]{64}',order_digest) is None:
        raise ValueError('DEVELOPMENT_COMPACT_ORDER_BINDING')
    if type(output) is not dict:
        raise ValueError('DEVELOPMENT_COMPACT_OUTPUT_FIELDS')
    raw_digest=digest(output)
    if 'schema' in output:
        # No normalization of legacy paths, order digests or expected hashes.
        # The caller must still invoke verify_edits on this exact response.
        normalized=deepcopy(output);policy=LEGACY_POLICY
    else:
        if set(output)!={'changes'} or type(output['changes']) is not list or len(output['changes'])>8:
            raise ValueError('DEVELOPMENT_COMPACT_OUTPUT_FIELDS')
        changes=[]
        for change in output['changes']:
            if type(change) is not dict or set(change)!={'source_index','old_text','new_text'}:
                raise ValueError('DEVELOPMENT_COMPACT_EDIT_FIELDS')
            index=change['source_index']
            if type(index) is not int or not 0<=index<len(pins):
                raise ValueError('DEVELOPMENT_COMPACT_SOURCE_INDEX')
            if (not isinstance(change['old_text'],str) or not change['old_text']
                    or not isinstance(change['new_text'],str) or '\0' in change['old_text'] or '\0' in change['new_text']):
                raise ValueError('DEVELOPMENT_COMPACT_EDIT_TEXT')
            pin=pins[index]
            changes.append({'path':pin['path'],'expected_sha256':pin['sha256'],
                'old_text':change['old_text'],'new_text':change['new_text']})
        normalized={'schema':EDIT_SCHEMA,'order_digest':order_digest,'changes':changes};policy=POLICY
    return normalized,{'policy':policy,'raw_output_digest':raw_digest,'normalized_output_digest':digest(normalized),
        'source_index_table':pins,'order_digest':order_digest,'authority_effect':'NONE',
        'qualification':'SOURCE_METADATA_PROJECTION_ONLY;EXISTING_EDIT_AND_OWNER_WRITE_GATES_REQUIRED'}
