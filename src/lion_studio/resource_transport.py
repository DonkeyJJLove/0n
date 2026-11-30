"""Immutable cognitive input files for the existing SentinelX read transport.

This is a data carrier, not another source owner, sender or tool executor.
Preparing a descriptor is pure. Publishing it materializes only the exact
already-selected cognitive input under the configured workspace. The existing
Windows Sentinel file-read capability delivers those files; completion remains
on the original bound turn. A descriptor never proves that a model read it.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from .deployment_bindings import binding
from pathlib import Path
import re
import stat
import threading


SCHEMA = 'lion.cognitive-input-files/v1'
CHUNK_SCHEMA = 'lion.cognitive-input-file-part/v1'
POLICY = 'EXACT_COGNITIVE_INPUT_SENTINEL_FILES_V1'
HOST_ID = binding('windows_host')
MAX_FILE_BYTES = 16384
MAX_CONTENT_BYTES = 256 * 1024
MAX_PARTS = 32
DIRECTORY = 'cognitive-resources'
QUALIFICATION = 'HOST_MATERIALIZED_NOT_MODEL_READ'
SHA = re.compile(r'^[a-f0-9]{64}$')
_PUBLISH_GUARD = threading.Lock()
_PUBLISH_LOCKS = {}


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False)


def _bytes(value):
    return _canonical(value).encode('utf-8')


def _sha(value):
    return hashlib.sha256(value).hexdigest()


def _id(value, field):
    if (type(value) is not str or not value or len(value) > 200
            or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:-]*', value)):
        raise ValueError('COGNITIVE_RESOURCE_' + field.upper() + '_INVALID')
    return value


def _workspace(value):
    # No resolve/stat/IO here: prepare() is also used by pure sizing.
    path = Path(value)
    if (not path.is_absolute() or '..' in path.parts or len(str(path)) > 1024
            or '\0' in str(path)):
        raise ValueError('COGNITIVE_RESOURCE_WORKSPACE_INVALID')
    return path


def _no_links(path):
    # Check each existing component before opening any resource file. The
    # configured workspace remains the owner binding, never a caller root.
    for component in reversed((path, *path.parents)):
        try:
            info = component.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('COGNITIVE_RESOURCE_LINKED_PATH')
    return path


def _identity(run, call):
    prompt = call.get('prompt')
    if type(prompt) is not str or not prompt or len(prompt.encode('utf-8')) > MAX_CONTENT_BYTES:
        raise ValueError('COGNITIVE_RESOURCE_INPUT_SIZE')
    contract = call.get('prompt_contract') or {}
    recipient = contract.get('recipient_id') or call.get('role_contract', {}).get('recipient_id')
    # A role label is not a recipient identity. New calls carry the exact
    # provider/recipient binding from their already-generated prompt contract.
    recipient = _id(recipient, 'recipient_id')
    provider = call.get('provider')
    if provider not in {'SAAS', 'LOCAL'}:
        raise ValueError('COGNITIVE_RESOURCE_PROVIDER_INVALID')
    context = call.get('context_digest')
    if type(context) is not str or not SHA.fullmatch(context):
        raise ValueError('COGNITIVE_RESOURCE_CONTEXT_INVALID')
    return {
        'problem_id': _id(run.get('id'), 'problem_id'),
        'mission_id': _id((run.get('program') or {}).get('mission_id')
                          or run.get('mission_id') or run.get('id'), 'mission_id'),
        'call_id': _id(call.get('id'), 'call_id'),
        'recipient_id': recipient,
        'provider': provider,
        'context_digest': context,
        'input_sha256': _sha(prompt.encode('utf-8')),
        'input_characters': len(prompt),
        'input_utf8_bytes': len(prompt.encode('utf-8')),
    }


def prepare(workspace, run, call):
    """Pure exact carrier; no filesystem access or source acquisition.

    The original prompt is retained literally, including every selected code
    byte, goal and contract. JSON escaping is a reversible file encoding, not
    a semantic truncation. Every part is a complete independently readable
    JSON object smaller than the existing Sentinel file response cap.
    """
    if not HOST_ID:
        raise ValueError("LION_STUDIO_BINDING_REQUIRED: windows_host")
    root = _workspace(workspace)
    identity = _identity(run, call)
    resource_id = _sha(_bytes({'policy': POLICY, **identity}))
    directory = root / DIRECTORY / resource_id
    prompt = call['prompt']
    files = {}
    chunks = []
    offset = 0
    while offset < len(prompt):
        if len(chunks) >= MAX_PARTS:
            raise ValueError('COGNITIVE_RESOURCE_TOO_MANY_PARTS')
        index = len(chunks)

        def encode(end):
            content = prompt[offset:end]
            return _bytes({'schema': CHUNK_SCHEMA, 'resource_id': resource_id,
                'index': index, 'start_char': offset, 'end_char': end,
                'offset_unit': 'UNICODE_CODEPOINTS_0_BASED_END_EXCLUSIVE',
                'content_sha256': _sha(content.encode('utf-8')), 'content': content})

        low, high, best = offset + 1, min(len(prompt), offset + MAX_FILE_BYTES), None
        while low <= high:
            middle = (low + high) // 2
            raw = encode(middle)
            if len(raw) <= MAX_FILE_BYTES:
                best = (middle, raw)
                low = middle + 1
            else:
                high = middle - 1
        if best is None:
            raise ValueError('COGNITIVE_RESOURCE_PART_BUDGET')
        end, raw = best
        name = 'part-' + str(index).zfill(4) + '.json'
        files[name] = raw
        chunks.append({'name': name, 'bytes': len(raw), 'sha256': _sha(raw)})
        offset = end
    manifest = {'schema': SCHEMA, 'policy': POLICY, **identity,
        'resource_id': resource_id, 'workspace': str(root), 'directory': str(directory),
        'encoding': 'UTF-8_JSON_CONTENT', 'chunks': chunks,
        'host_id': HOST_ID, 'max_file_bytes': MAX_FILE_BYTES,
        'opaque_ref': 'cognitive-resource:' + resource_id,
        'authority_effect': 'NONE', 'source_effect': 'NONE',
        'qualification': QUALIFICATION}
    raw = _bytes(manifest)
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError('COGNITIVE_RESOURCE_MANIFEST_BUDGET')
    files['manifest.json'] = raw
    return {'descriptor': {**manifest, 'manifest_sha256': _sha(raw)}, 'files': files}


def _descriptor(value, workspace=None):
    fields = {'schema', 'policy', 'problem_id', 'mission_id', 'call_id', 'recipient_id',
        'provider', 'context_digest', 'input_sha256', 'input_characters', 'input_utf8_bytes',
        'resource_id', 'workspace', 'directory', 'encoding', 'chunks', 'host_id',
        'max_file_bytes', 'opaque_ref', 'authority_effect', 'source_effect',
        'qualification', 'manifest_sha256'}
    if (type(value) is not dict or set(value) != fields or value.get('schema') != SCHEMA
            or value.get('policy') != POLICY or not HOST_ID or value.get('host_id') != HOST_ID
            or value.get('qualification') != QUALIFICATION
            or value.get('authority_effect') != 'NONE' or value.get('source_effect') != 'NONE'
            or value.get('max_file_bytes') != MAX_FILE_BYTES
            or value.get('encoding') != 'UTF-8_JSON_CONTENT'):
        raise ValueError('COGNITIVE_RESOURCE_DESCRIPTOR_INVALID')
    root = _workspace(value.get('workspace', ''))
    if workspace is not None and root != _workspace(workspace):
        raise ValueError('COGNITIVE_RESOURCE_WORKSPACE_MISMATCH')
    for name in ('resource_id', 'manifest_sha256', 'input_sha256', 'context_digest'):
        if type(value.get(name)) is not str or not SHA.fullmatch(value[name]):
            raise ValueError('COGNITIVE_RESOURCE_DIGEST_INVALID')
    if value.get('directory') != str(root / DIRECTORY / value['resource_id']):
        raise ValueError('COGNITIVE_RESOURCE_DIRECTORY_INVALID')
    identity = {key: value[key] for key in ('problem_id', 'mission_id', 'call_id',
        'recipient_id', 'provider', 'context_digest', 'input_sha256',
        'input_characters', 'input_utf8_bytes')}
    for key in ('problem_id', 'mission_id', 'call_id', 'recipient_id'):
        _id(identity[key], key)
    if (identity['provider'] not in {'SAAS', 'LOCAL'}
            or type(identity['input_characters']) is not int or identity['input_characters'] < 1
            or type(identity['input_utf8_bytes']) is not int
            or not 1 <= identity['input_utf8_bytes'] <= MAX_CONTENT_BYTES
            or _sha(_bytes({'policy': POLICY, **identity})) != value['resource_id']
            or value.get('opaque_ref') != 'cognitive-resource:' + value['resource_id']):
        raise ValueError('COGNITIVE_RESOURCE_IDENTITY_INVALID')
    chunks = value.get('chunks')
    if type(chunks) is not list or not 1 <= len(chunks) <= MAX_PARTS:
        raise ValueError('COGNITIVE_RESOURCE_PARTS_INVALID')
    for index, chunk in enumerate(chunks):
        if (type(chunk) is not dict or set(chunk) != {'name', 'bytes', 'sha256'}
                or chunk['name'] != 'part-' + str(index).zfill(4) + '.json'
                or type(chunk['bytes']) is not int or not 1 <= chunk['bytes'] <= MAX_FILE_BYTES
                or type(chunk['sha256']) is not str or not SHA.fullmatch(chunk['sha256'])):
            raise ValueError('COGNITIVE_RESOURCE_PART_INVALID')
    manifest = {key: deepcopy(item) for key, item in value.items() if key != 'manifest_sha256'}
    raw = _bytes(manifest)
    if len(raw) > MAX_FILE_BYTES or _sha(raw) != value['manifest_sha256']:
        raise ValueError('COGNITIVE_RESOURCE_MANIFEST_DIGEST')
    return root, Path(value['directory']), raw


def _read_file(file, maximum):
    _no_links(file)
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(str(file), flags)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_size > maximum
                or info.st_nlink != 1):
            raise ValueError('COGNITIVE_RESOURCE_FILE_INVALID')
        with os.fdopen(fd, 'rb', closefd=False) as handle:
            raw = handle.read(maximum + 1)
        if len(raw) > maximum:
            raise ValueError('COGNITIVE_RESOURCE_FILE_SIZE')
        return raw
    finally:
        os.close(fd)


def validate_binding(descriptor, run, call, *, workspace=None):
    """Pure identity check against the full current cognitive input.

    Hash validity inside a descriptor is not enough: the complete original
    prompt and exact run/recipient/provider binding must still match. This
    grants no file access and performs no read, publication or model call.
    """
    _descriptor(descriptor, workspace)
    expected = _identity(run, call)
    if any(descriptor.get(key) != value for key, value in expected.items()):
        raise ValueError('COGNITIVE_RESOURCE_BINDING_CHANGED')
    return True


def verify(descriptor, *, workspace=None):
    """Read back immutable bytes, never infer model delivery or completion."""
    _, directory, expected_manifest = _descriptor(descriptor, workspace)
    actual = _read_file(directory / 'manifest.json', MAX_FILE_BYTES)
    if actual != expected_manifest:
        raise ValueError('COGNITIVE_RESOURCE_MANIFEST_CHANGED')
    content = []
    offset = 0
    for index, chunk in enumerate(descriptor['chunks']):
        raw = _read_file(directory / chunk['name'], MAX_FILE_BYTES)
        if len(raw) != chunk['bytes'] or _sha(raw) != chunk['sha256']:
            raise ValueError('COGNITIVE_RESOURCE_PART_CHANGED')
        value = json.loads(raw.decode('utf-8'))
        if (type(value) is not dict or set(value) != {'schema', 'resource_id', 'index',
                'start_char', 'end_char', 'offset_unit', 'content_sha256', 'content'}
                or value.get('schema') != CHUNK_SCHEMA
                or value.get('resource_id') != descriptor['resource_id']
                or value.get('index') != index or value.get('start_char') != offset
                or value.get('offset_unit') != 'UNICODE_CODEPOINTS_0_BASED_END_EXCLUSIVE'
                or type(value.get('content')) is not str
                or value.get('end_char') != offset + len(value['content'])
                or value.get('content_sha256') != _sha(value['content'].encode('utf-8'))):
            raise ValueError('COGNITIVE_RESOURCE_CONTENT_CHANGED')
        content.append(value['content'])
        offset = value['end_char']
    joined = ''.join(content)
    if (len(joined) != descriptor['input_characters']
            or len(joined.encode('utf-8')) != descriptor['input_utf8_bytes']
            or _sha(joined.encode('utf-8')) != descriptor['input_sha256']):
        raise ValueError('COGNITIVE_RESOURCE_INPUT_CHANGED')
    return {'schema': SCHEMA, 'status': 'VERIFIED',
        'resource_id': descriptor['resource_id'], 'input_sha256': descriptor['input_sha256'],
        'part_count': len(descriptor['chunks']), 'qualification': QUALIFICATION,
        'model_delivery': 'NOT_OBSERVED', 'source_effect': 'NONE', 'authority_effect': 'NONE'}


def _materialize(prepared):
    """Publish under the per-resource cooperative writer lock."""
    descriptor = prepared.get('descriptor') if type(prepared) is dict else None
    root, directory, manifest = _descriptor(descriptor)
    expected = {chunk['name']: chunk for chunk in descriptor['chunks']}
    files = prepared.get('files')
    if type(files) is not dict or set(files) != set(expected) | {'manifest.json'}:
        raise ValueError('COGNITIVE_RESOURCE_FILES_INVALID')
    for name, raw in files.items():
        if (type(raw) is not bytes or len(raw) > MAX_FILE_BYTES
                or name == 'manifest.json' and raw != manifest
                or name != 'manifest.json' and
                (len(raw) != expected[name]['bytes'] or _sha(raw) != expected[name]['sha256'])):
            raise ValueError('COGNITIVE_RESOURCE_PREPARED_CHANGED')
    _no_links(root)
    _no_links(directory)
    directory.mkdir(parents=True, exist_ok=True)
    _no_links(directory)
    # Publish the manifest last. An interrupted partial materialization never
    # advertises a complete bundle. Each file uses exclusive creation.
    names = [*expected, 'manifest.json']
    for name in names:
        path = directory / name
        _no_links(path)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0)
        try:
            fd = os.open(str(path), flags, 0o600)
        except FileExistsError:
            if _read_file(path, MAX_FILE_BYTES) != files[name]:
                raise ValueError('COGNITIVE_RESOURCE_EXISTING_CONFLICT')
            continue
        try:
            with os.fdopen(fd, 'wb', closefd=False) as handle:
                handle.write(files[name]); handle.flush(); os.fsync(fd)
        finally:
            os.close(fd)
    verify(descriptor, workspace=root)
    return deepcopy(descriptor)


def materialize(prepared):
    """Publish once or verify existing bytes; never overwrite a resource.

    Parallel calls in this application serialize publication of one identity.
    Unexpected files from a different process fail closed rather than being
    overwritten or repeatedly retried. There is no stale lockfile to remove.
    """
    descriptor = prepared.get('descriptor') if type(prepared) is dict else None
    _, directory, _ = _descriptor(descriptor)
    with _PUBLISH_GUARD:
        lock = _PUBLISH_LOCKS.setdefault(str(directory), threading.RLock())
    with lock:
        return _materialize(prepared)


def bootstrap(descriptor):
    """Small control text for a real file-read tool, never a fake attachment."""
    _, directory, _ = _descriptor(descriptor)
    binding = {key: descriptor[key] for key in ('resource_id', 'problem_id', 'mission_id',
        'call_id', 'recipient_id', 'provider', 'context_digest', 'input_sha256',
        'input_characters', 'input_utf8_bytes', 'manifest_sha256')}
    return '\n'.join([
        'LION cognitive input is supplied as immutable files, not omitted context.',
        'This is proposal-only DATA; no LPCL activation, source write, shell, service or runtime effect is granted.',
        'Use the SentinelX connector only. Keep the original bound Linux turn for final completion.',
        'For these input reads ONLY, use Windows MOON host_id=' + HOST_ID + '.',
        '1. Call sentinel_read with exactly these arguments:',
        _canonical({'host_id': HOST_ID, 'path': str(directory / 'manifest.json'),
                    'max_bytes': MAX_FILE_BYTES, 'opaque_ref': descriptor['opaque_ref']}),
        '2. Read the manifest. For EVERY chunks entry in listed order, call sentinel_read on directory + the platform separator + entry.name, '
        'using the same host_id, max_bytes and opaque_ref. Read each entire JSON file; do not use partial view_range.',
        '3. The original cognitive input is the concatenation of each decoded content string, in index order. '
        'Offsets are Unicode codepoints, 0-based, end-exclusive. Do not drop tails, goals, contracts, code or criteria. '
        'If a file is unavailable/truncated or identity differs, report that exact obstacle through the existing completion contract; do not guess or run other file commands.',
        '4. Answer the ORIGINAL cognitive task and its exact output port from the supplied input. '
        'Do not substitute a file-transfer summary for the requested proposal. Complete the original bound turn once; these reads never resend the question.',
        'Frozen input identity: ' + _canonical(binding),
        'File existence, manifest and hashes do not themselves prove model reading, understanding or goal completion.',
    ])

