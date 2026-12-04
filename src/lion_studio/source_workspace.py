"""A fixed-root source reader and reversible, pinned source transaction owner.

This provider is deliberately separate from StudioBroker: StudioBroker owns only
candidate worktrees; this provider owns the explicitly configured source root.
Only the independent routing broker should expose execute/restore as effects.
No shell, import, Git write, dynamic attribute evaluation or client-supplied root
is used. Preimages and durable journals live in the common workspace SQLite.

Captured-byte verification and exclusive publication preserve cooperative
atomic-replace editor saves, including the tested PyCharm-style save races.
This is not atomic compare-and-swap against every external writer: an already
open descriptor can mutate a captured inode after verification. Such writers
must be stopped while applying a plan. Windows/NTFS is not validated here.
"""
from __future__ import annotations

from copy import deepcopy

import ast
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import difflib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import threading
import uuid

from .meta_sbom import MetaSbom
from .workspace_db import connect_workspace, database_path

MAX_FILES = 128
MAX_BYTES = 4 * 1024 * 1024
MAX_FILE_BYTES = 1024 * 1024
MAX_ENTRIES = 4096
EXTENSIONS = frozenset({'.py', '.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx', '.json', '.md', '.markdown', '.txt', '.css', '.html', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.ps1', '.sh', '.xml', '.csv', '.sql', '.rst', '.tex'})
PROTECTED = frozenset({'.git', '.hg', '.svn', '.venv', 'venv', 'node_modules', '__pycache__', '.idea', '.ssh', '.aws', '.azure', '.kube', 'workspace', 'broker-worktrees', '.lion-upgrade-backups', '.source-trash', 'results'})
RESERVED = frozenset({'con', 'prn', 'aux', 'nul', *(f'com{i}' for i in range(1, 10)), *(f'lpt{i}' for i in range(1, 10))})
LOCKS = {}
LOCK_GUARD = threading.Lock()


class SourceError(ValueError):
    """Source request is outside the fixed, bounded contract."""


class SourceConflict(SourceError):
    """Pinned bytes, tree membership or a precondition changed."""


class SourceMandateRequired(SourceConflict):
    """The gate recorded a denial before the source writer started."""


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _digest(value):
    return _sha(_json(value).encode('utf-8'))


def _now():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _integer(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise SourceError(f'{name}: expected integer {low}..{high}')
    return value


def _relative_parts(relative, *, allow_root=False):
    """Validate a source locator without opening or requiring its current file."""
    if isinstance(relative,str) and relative.casefold()=='tests/fixtures/automatic_context_r16_7_5.html':
        raise SourceError('QUARANTINED_SOURCE_NOT_ACCESSED')
    if not isinstance(relative, str) or '\\' in relative or '\0' in relative or ':' in relative or relative.startswith('/'):
        raise SourceError('INVALID_SOURCE_PATH')
    if relative == '' and allow_root:
        return []
    parts = relative.split('/')
    if not relative or len(parts) > 64 or len(relative) > 2048 or any(part in {'', '.', '..'} or part.endswith(('.', ' ')) or any(ord(c) < 32 or c in '<>"|?*' for c in part) or part.split('.')[0].casefold() in RESERVED for part in parts):
        raise SourceError('INVALID_SOURCE_PATH')
    return parts


def _history_matches(record_path, scope):
    return not scope or record_path == scope or record_path.startswith(scope + '/')


def _linked(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


def _secret(name):
    lower = name.casefold()
    return (lower == '.env' or lower.startswith('.env.') or lower in {'credentials', 'credentials.json', 'secrets.json', 'secrets.yaml', 'secrets.yml', 'id_rsa', 'id_ed25519', '.netrc', '.npmrc', 'api_keys.json', 'tokens.json', 'token.json', 'oauth.json', 'auth.json'}
            or lower.endswith(('.pem', '.key', '.pfx', '.p12', '.keystore', '.sqlite', '.sqlite3', '.db', '.sqlite3-wal', '.sqlite3-shm'))
            or lower.startswith(('.lion-source-tmp-', '.lion-source-quarantine-')))


def _text(data):
    if b'\0' in data:
        raise SourceError('BINARY_READONLY')
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise SourceError('NON_UTF8_READONLY') from exc


def _format_facts(text):
    """Describe exact UTF-8 bytes without making display normalization a write."""
    crlf = text.count('\r\n')
    lf = text.count('\n') - crlf
    cr = text.count('\r') - crlf
    kinds = sum(bool(value) for value in (crlf, lf, cr))
    mode = 'NONE' if not kinds else 'MIXED' if kinds > 1 or cr else 'CRLF' if crlf else 'LF'
    return {'encoding': 'UTF-8', 'bom': text.startswith('\ufeff'), 'newline_mode': mode,
            'trailing_newline': text.endswith(('\n', '\r'))}


def _preserve_text_format(old, new):
    # Browser textareas expose LF. Keep a uniform original file convention and
    # BOM by default; mixed files retain explicitly supplied replacement bytes.
    facts = _format_facts(old)
    if facts['newline_mode'] in {'LF', 'CRLF'}:
        normalized = new.replace('\r\n', '\n')
        new = normalized.replace('\n', '\r\n') if facts['newline_mode'] == 'CRLF' else normalized
    if facts['bom'] and not new.startswith('\ufeff'):
        new = '\ufeff' + new
    return new


def _syntax(text, path):
    """Extract static declarations; byte column offsets are never text offsets."""
    output = {'symbols': [], 'sections': [], 'calls': [], 'imports': [], 'diagnostics': []}
    if path.casefold().endswith('.py'):
        try:
            tree = ast.parse(text.lstrip('\ufeff'), filename=path)
        except SyntaxError as exc:
            output['diagnostics'].append({'kind': 'PYTHON_SYNTAX_ERROR', 'line': exc.lineno, 'message': exc.msg})
            return output
        def declarations(items, parents=(), parent_kind=None, *, requires_statement=False):
            for node in items:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    kind = 'class' if isinstance(node, ast.ClassDef) else ('method' if parent_kind == 'class' else 'function')
                    decorators = [{'line': item.lineno, 'expression': ast.unparse(item)} for item in node.decorator_list]
                    output['symbols'].append({'name': node.name, 'qualified_name': '.'.join((*parents, node.name)), 'kind': kind,
                                              'line': node.lineno, 'start_line': min([node.lineno] + [item.lineno for item in node.decorator_list]),
                                              'end_line': node.end_lineno, 'decorators': decorators,
                                              'async': isinstance(node, ast.AsyncFunctionDef),
                                              'sole_body': len(items) == 1, 'parent_kind': parent_kind,
                                              'suite_requires_statement': requires_statement})
                    declarations(node.body, (*parents, node.name), kind, requires_statement=True)
                else:
                    # Definitions under if/try/with remain visible with lexical qualification.
                    for field in ('body', 'orelse', 'finalbody'):
                        body = getattr(node, field, None)
                        if isinstance(body, list):
                            declarations(body, parents, parent_kind, requires_statement=True)
                    for handler in getattr(node, 'handlers', []):
                        declarations(handler.body, parents, parent_kind, requires_statement=True)
                    for case in getattr(node, 'cases', []):
                        declarations(case.body, parents, parent_kind, requires_statement=True)
        declarations(tree.body)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                output['calls'].append({'target': ast.unparse(node.func), 'line': node.lineno, 'qualification': 'STATIC_CANDIDATE'})
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    output['imports'].append({'module': alias.name, 'name': None, 'alias': alias.asname, 'line': node.lineno, 'level': 0})
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    output['imports'].append({'module': node.module or '', 'name': alias.name, 'alias': alias.asname, 'line': node.lineno, 'level': node.level})
    elif path.casefold().endswith(('.md', '.markdown')):
        headings = []
        stack = []
        fence = None
        lines = text.splitlines()
        for index, line in enumerate(lines, 1):
            match = re.match(r'^ {0,3}(`{3,}|~{3,})', line)
            if match:
                marker = match.group(1)
                if fence is None:
                    fence = (marker[0], len(marker))
                elif marker[0] == fence[0] and len(marker) >= fence[1] and not line[match.end():].strip():
                    fence = None
                continue
            if fence:
                continue
            match = re.match(r'^ {0,3}(#{1,6})\s+(.+?)\s*#*\s*$', line)
            if not match:
                continue
            level, name = len(match.group(1)), match.group(2)
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, name))
            headings.append({'name': name, 'qualified_name': ' / '.join(item[1] for item in stack), 'level': level,
                             'line': index, 'start_line': index, 'kind': 'section', 'decorators': []})
        for index, heading in enumerate(headings):
            heading['end_line'] = next((item['line'] - 1 for item in headings[index + 1:] if item['level'] <= heading['level']), len(lines))
        output['symbols'] = headings
        output['sections'] = headings
    for field in ('symbols', 'sections', 'calls', 'imports'):
        if len(output[field]) > 2048:
            output[field] = output[field][:2048]
            output['diagnostics'].append({'kind': 'STATIC_ITEMS_TRUNCATED', 'field': field, 'limit': 2048})
    return output


@contextmanager
def source_writer_lock(workspace, source_root):
    """Serialize policy decisions and source effects without instantiating an effect owner."""
    workspace = Path(workspace).resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    key = (str(database_path(workspace)), str(Path(source_root).resolve()))
    with LOCK_GUARD:
        thread_lock = LOCKS.setdefault(key, threading.RLock())
    with thread_lock:
        path = workspace / '.source-provider.lock'
        if path.is_symlink():
            raise SourceError('SOURCE_LOCK_LINK')
        with path.open('a+b') as handle:
            if os.name == 'nt':
                import msvcrt
                handle.seek(0, 2)
                if handle.tell() == 0:
                    handle.write(b'0'); handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                try:
                    yield
                finally:
                    handle.seek(0); msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class SourceWorkspace:
    def __init__(self, workspace, source_root, *, recover=True):
        supplied = Path(source_root).absolute()
        if not supplied.is_dir() or _linked(supplied):
            raise SourceError('SOURCE_ROOT_NOT_A_REAL_DIRECTORY')
        self.root = supplied.resolve()
        root_stat = self.root.stat()
        self._root_identity = (root_stat.st_dev, root_stat.st_ino)
        self._active_run = None
        self._desired_modes = {}
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.path = database_path(self.workspace)
        self.meta_sbom = MetaSbom(self.workspace, source_root)
        with connect_workspace(self.workspace) as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS source_workspace_plans (
                    id TEXT PRIMARY KEY, digest TEXT NOT NULL, document TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS source_workspace_runs (
                    id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, kind TEXT NOT NULL, status TEXT NOT NULL,
                    document TEXT NOT NULL, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS source_workspace_receipts (
                    id TEXT PRIMARY KEY, digest TEXT NOT NULL, document TEXT NOT NULL, created_at TEXT NOT NULL);
            ''')
        if recover:
            with self._lock():
                self._recover()

    def _lock(self):
        return source_writer_lock(self.workspace, self.root)

    def _stamp(self):
        if _linked(self.root):
            raise SourceConflict('SOURCE_ROOT_BECAME_LINK')
        info = self.root.stat()
        if (info.st_dev, info.st_ino) != self._root_identity:
            raise SourceConflict('SOURCE_ROOT_IDENTITY_CHANGED')
        return {'path': str(self.root), 'device': info.st_dev, 'inode': info.st_ino}

    @contextmanager
    def _parent_fd(self, relative):
        """Anchor POSIX effects to no-follow directory handles, not path aliases."""
        path = self._path(relative)
        if os.name != 'posix':
            yield None, path
            return
        descriptors = []
        try:
            flags = os.O_RDONLY | os.O_DIRECTORY | getattr(os, 'O_NOFOLLOW', 0)
            descriptor = os.open(self.root, flags)
            descriptors.append(descriptor)
            info = os.fstat(descriptor)
            if (info.st_dev, info.st_ino) != self._root_identity:
                raise SourceConflict('SOURCE_ROOT_IDENTITY_CHANGED')
            parts = relative.split('/')
            for part in parts[:-1]:
                descriptor = os.open(part, flags, dir_fd=descriptor)
                descriptors.append(descriptor)
            yield descriptor, parts[-1]
        finally:
            for descriptor in reversed(descriptors):
                os.close(descriptor)

    def _mkdir(self, relative):
        with self._parent_fd(relative) as (descriptor, leaf):
            try:
                os.mkdir(leaf, dir_fd=descriptor) if descriptor is not None else leaf.mkdir()
            except FileExistsError:
                info = os.stat(leaf, dir_fd=descriptor, follow_symlinks=False) if descriptor is not None else leaf.lstat()
                if not stat.S_ISDIR(info.st_mode):
                    raise SourceConflict('EXPECTED_REAL_DIRECTORY')

    def _rmdir(self, relative):
        with self._parent_fd(relative) as (descriptor, leaf):
            os.rmdir(leaf, dir_fd=descriptor) if descriptor is not None else leaf.rmdir()

    def _chmod(self, relative, mode):
        with self._parent_fd(relative) as (descriptor, leaf):
            if descriptor is None:
                os.chmod(leaf, mode)
            else:
                target = os.open(leaf, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0), dir_fd=descriptor)
                try:
                    os.fchmod(target, mode)
                finally:
                    os.close(target)

    def _path(self, relative, *, allow_root=False, allow_protected=False):
        self._stamp()
        parts = _relative_parts(relative, allow_root=allow_root)
        if not parts:
            return self.root
        candidate = self.root
        for part in parts:
            if not allow_protected and (part.casefold() in PROTECTED or _secret(part)):
                raise SourceError('PROTECTED_SOURCE_PATH: ' + part)
            # Reject ambiguous case aliases even on case-sensitive hosts.
            if candidate.exists() and candidate.is_dir():
                matches = [item.name for item in candidate.iterdir() if item.name.casefold() == part.casefold()]
                if len(matches) > 1 or (matches and matches[0] != part):
                    raise SourceError('CASE_ALIAS_SOURCE_PATH')
            candidate = candidate / part
            try:
                if _linked(candidate):
                    raise SourceError('LINK_OR_REPARSE_READONLY')
            except FileNotFoundError:
                pass
        if self.workspace == candidate or self.workspace in candidate.parents:
            raise SourceError('WORKSPACE_DATA_READONLY')
        return candidate

    def _reason(self, relative, file=None):
        try:
            path = self._path(relative)
            if file is None:
                file = path.is_file()
            if file and path.suffix.casefold() not in EXTENSIONS and path.name not in {'LICENSE', 'Dockerfile', 'Makefile'}:
                return 'UNKNOWN_FILE_TYPE_READONLY'
            if file and path.stat().st_nlink > 1:
                return 'HARDLINK_READONLY'
            return None
        except (OSError, SourceError) as exc:
            return str(exc)

    def info(self):
        return {'schema': 'lion.source-workspace/v1', 'scope': 'SOURCE_ROOT', 'source_root': str(self.root), 'root': str(self.root),
                'database': str(self.path), 'limits': {'max_files': MAX_FILES, 'max_bytes': MAX_BYTES, 'max_file_bytes': MAX_FILE_BYTES, 'max_entries': MAX_ENTRIES},
                'write_protocol': 'PINNED_PLAN_THROUGH_ROUTING_BROKER', 'trash': 'SQLITE_PREIMAGES',
                'authority': 'FIXED_SOURCE_ROOT_PROVIDER_SEPARATE_FROM_OWNED_CANDIDATE_BROKER'}

    roots = info

    def _file(self, relative, max_bytes=MAX_FILE_BYTES):
        path = self._path(relative)
        reason = self._reason(relative, True)
        if reason:
            raise SourceError(reason)
        with self._parent_fd(relative) as (parent, leaf):
            info = os.stat(leaf, dir_fd=parent, follow_symlinks=False) if parent is not None else leaf.lstat()
            if not stat.S_ISREG(info.st_mode):
                raise SourceError('NOT_REGULAR_FILE')
            if info.st_size > max_bytes:
                raise SourceError('FILE_SIZE_LIMIT_READONLY')
            descriptor = os.open(leaf, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0), dir_fd=parent) if parent is not None else os.open(leaf, os.O_RDONLY)
            try:
                opened = os.fstat(descriptor)
                if opened.st_ino != info.st_ino or opened.st_dev != info.st_dev or opened.st_nlink > 1:
                    raise SourceConflict('FILE_IDENTITY_CHANGED')
                with os.fdopen(descriptor, 'rb', closefd=False) as handle:
                    data = handle.read(max_bytes + 1)
            finally:
                os.close(descriptor)
        if len(data) > max_bytes:
            raise SourceError('FILE_SIZE_LIMIT_READONLY')
        _text(data)
        return data

    def _snapshot(self, relative, *, contents=False, missing=False):
        path = self._path(relative, allow_root=True)
        if not path.exists():
            if missing:
                return {'exists': False, 'kind': None, 'entries': []}
            raise SourceError('SOURCE_NOT_FOUND')
        entries, payload = [], {}
        count, size = 0, 0
        def walk(current, rel):
            nonlocal count, size
            if len(entries) >= MAX_ENTRIES:
                raise SourceError('TREE_ENTRY_LIMIT_READONLY')
            self._path(rel, allow_root=True)
            if current.is_dir():
                entries.append({'path': rel, 'kind': 'directory', 'mode': stat.S_IMODE(current.stat().st_mode)})
                for item in sorted(current.iterdir(), key=lambda x: (x.name.casefold(), x.name)):
                    child=(rel + '/' if rel else '') + item.name
                    if child.casefold()=='tests/fixtures/automatic_context_r16_7_5.html':continue
                    walk(item, child)
            else:
                data = self._file(rel)
                count += 1; size += len(data)
                if count > MAX_FILES or size > MAX_BYTES:
                    raise SourceError('TREE_BUDGET_EXCEEDED_READONLY')
                entries.append({'path': rel, 'kind': 'file', 'bytes': len(data), 'sha256': _sha(data), 'mode': stat.S_IMODE(current.stat().st_mode)})
                if contents:
                    payload[rel] = base64.b64encode(data).decode('ascii')
        walk(path, relative)
        result = {'exists': True, 'kind': 'directory' if path.is_dir() else 'file', 'entries': entries}
        if contents:
            result['contents'] = payload
        return result

    def list(self, path='', q='', offset=0, limit=100):
        _integer(offset, 'offset', 0, 1000000); _integer(limit, 'limit', 1, 500)
        if not isinstance(q, str) or len(q) > 500:
            raise SourceError('INVALID_QUERY')
        folder = self._path(path, allow_root=True)
        if not folder.is_dir():
            raise SourceError('NOT_A_DIRECTORY')
        result, hash_bytes = [], 0
        candidates=[]
        for item in folder.iterdir():
            relative=(path+'/' if path else '')+item.name
            if relative.casefold()=='tests/fixtures/automatic_context_r16_7_5.html':continue
            if q.casefold() not in item.name.casefold():continue
            try:
                info=item.lstat()
                linked=stat.S_ISLNK(info.st_mode) or bool(getattr(info,'st_file_attributes',0)&0x400)
                kind='link' if linked else 'directory' if stat.S_ISDIR(info.st_mode) else 'file'
                error=None
            except OSError as exc:
                info=None;kind='unavailable';error=type(exc).__name__
            candidates.append((item,relative,info,kind,error))
        candidates.sort(key=lambda row:(row[3]!='directory',row[0].name.casefold(),row[0].name))
        for item,relative,info,kind,error in candidates[offset:offset+limit]:
            if error:
                result.append({'name':item.name,'path':relative,'kind':'unavailable','readonly':True,'reason':'METADATA_UNAVAILABLE:'+error})
                continue
            reason = self._reason(relative, kind != 'directory')
            row = {'name': item.name, 'path': relative, 'kind': kind, 'readonly': bool(reason), 'reason': reason}
            if kind == 'file':
                row['bytes'] = info.st_size
                if not reason:
                    if info.st_size > MAX_FILE_BYTES:
                        row.update(readonly=True, reason='FILE_SIZE_LIMIT_READONLY')
                    elif hash_bytes + info.st_size > MAX_BYTES:
                        row['hash_deferred'] = True
                    else:
                        try:
                            data = self._file(relative)
                            hash_bytes += len(data)
                            row['sha256'] = _sha(data)
                        except (SourceError, OSError) as exc:
                            row.update(readonly=True, reason=str(exc))
            result.append(row)
        tree_digest, diagnostic = None, None
        if path:
            try:
                tree_digest = _digest(self._snapshot(path))
            except (SourceError, OSError) as exc:
                diagnostic = str(exc)
        return {'path': path, 'parent': path.rpartition('/')[0] if path else None,
                'items': result, 'total': len(candidates), 'offset': offset, 'limit': limit,
                'tree_digest': tree_digest, 'tree_diagnostic': diagnostic, 'query_scope': 'CURRENT_DIRECTORY'}

    def read(self, path, max_bytes=MAX_FILE_BYTES):
        _integer(max_bytes, 'max_bytes', 1, MAX_FILE_BYTES)
        file = self._path(path)
        if file.is_dir():
            snapshot = self._snapshot(path)
            return {'path': path, 'source_root': str(self.root), 'kind': 'directory', 'tree_digest': _digest(snapshot), 'manifest': snapshot['entries'], 'readonly': False, 'reason': None}
        data = self._file(path, max_bytes)
        text = _text(data)
        return {'path': path, 'source_root': str(self.root), 'kind': 'file', 'text': text, 'sha256': _sha(data), 'bytes': len(data),
                'readonly': False, 'reason': None, **_format_facts(text), **_syntax(text, path)}

    def analyze(self, path, symbol=None):
        self._validate_symbol(symbol)
        reading = self.read(path)
        reading['impact'] = self._impact(path, symbol)
        return reading

    def _impact(self, relative, symbol=None):
        self._validate_symbol(symbol)
        module = relative.removesuffix('.py').replace('/', '.')
        module_leaf = Path(relative).stem
        leaf = (symbol or {}).get('qualified_name', '').split('.')[-1]
        items, files, byte_count, visited, truncated = [], 0, 0, 0, False
        def visit(folder):
            nonlocal files, byte_count, visited, truncated
            for file in sorted(folder.iterdir(), key=lambda p: p.name):
                visited += 1
                if visited > MAX_ENTRIES:
                    truncated = True; return
                rel = file.relative_to(self.root).as_posix()
                if self._reason(rel, file.is_file()):
                    continue
                if file.is_dir():
                    visit(file)
                    if truncated:
                        return
                elif file.suffix == '.py' and (rel != relative or symbol is not None):
                    if files >= MAX_FILES:
                        truncated = True; return
                    try:
                        data = self._file(rel)
                    except (OSError, SourceError):
                        continue
                    if byte_count + len(data) > MAX_BYTES:
                        truncated = True; return
                    byte_count += len(data); files += 1
                    reading = _syntax(_text(data), rel)
                    selected = next((item for item in reading['symbols'] if rel == relative and symbol is not None and item['qualified_name'] == symbol['qualified_name'] and item['line'] == symbol['line']), None)
                    def removed_line(line):
                        return selected is not None and selected['start_line'] <= line <= selected['end_line']
                    for imp in reading['imports']:
                        if removed_line(imp['line']):
                            continue
                        if imp['module'] in {module, module_leaf} or imp['module'].endswith('.' + module_leaf) or (leaf and imp.get('name') == leaf):
                            items.append({'path': rel, 'line': imp['line'], 'kind': 'IMPORT_CANDIDATE', 'reference': imp['module'] + ('.' + imp['name'] if imp.get('name') else '')})
                    if leaf:
                        for call in reading['calls']:
                            if not removed_line(call['line']) and call['target'].split('.')[-1] == leaf:
                                items.append({'path': rel, 'line': call['line'], 'kind': 'CALL_CANDIDATE', 'reference': call['target']})
                    if len(items) > 200:
                        truncated = True; return
        visit(self.root)
        return {'qualification': 'STATIC_CANDIDATES_NOT_RUNTIME_CALL_GRAPH', 'items': items[:200],
                'coverage': {'scanned_python_files': files, 'scanned_bytes': byte_count, 'truncated': truncated},
                'caller_rewrite': 'NONE', 'diagnostic': 'Callers and contracts require review; dynamic dispatch is unresolved.'}

    @staticmethod
    def _validate_symbol(symbol):
        if symbol is not None and (not isinstance(symbol, dict) or set(symbol) != {'qualified_name', 'line'} or not isinstance(symbol.get('qualified_name'), str) or not symbol['qualified_name'] or type(symbol.get('line')) is not int or symbol['line'] < 1):
            raise SourceError('QUALIFIED_SYMBOL_AND_LINE_PIN_REQUIRED')

    def plan(self, kind, path, expected_sha256, symbol=None, content=None, dependencies=None, *, origin=None):
        self._validate_symbol(symbol)
        if kind not in {'delete_file', 'delete_tree', 'delete_symbol', 'replace_text'}:
            raise SourceError('UNSUPPORTED_SOURCE_OPERATION')
        if not isinstance(expected_sha256, str) or not re.fullmatch('[0-9a-f]{64}', expected_sha256):
            raise SourceError('EXPECTED_SHA256_REQUIRED')
        self._path(path)  # no deletion or replacement of the source root
        before = self._snapshot(path, contents=True)
        public_before = {key: value for key, value in before.items() if key != 'contents'}
        actual_pin = _digest(public_before) if kind == 'delete_tree' else next((item['sha256'] for item in before['entries'] if item['kind'] == 'file'), None)
        if actual_pin != expected_sha256:
            raise SourceConflict('SOURCE_PIN_CHANGED')
        if kind == 'delete_tree' and before['kind'] != 'directory':
            raise SourceError('DELETE_TREE_REQUIRES_DIRECTORY')
        if kind != 'delete_tree' and before['kind'] != 'file':
            raise SourceError('FILE_OPERATION_REQUIRES_FILE')
        dependencies = [] if dependencies is None else dependencies
        if not isinstance(dependencies, list) or len(dependencies) > 16:
            raise SourceError('SOURCE_DEPENDENCIES_REQUIRE_LIST_MAX16')
        dependency_bytes, dependency_paths = 0, set()
        for item in dependencies:
            if not isinstance(item, dict) or set(item) != {'path', 'sha256'} or not isinstance(item['sha256'], str) or not re.fullmatch('[0-9a-f]{64}', item['sha256']):
                raise SourceError('SOURCE_DEPENDENCY_REQUIRES_PATH_AND_SHA256')
            if item['path'] in dependency_paths:
                raise SourceError('DUPLICATE_SOURCE_DEPENDENCY')
            if item['path'] in before['contents']:
                raise SourceError('DEPENDENCY_OVERLAPS_EFFECT_TARGET')
            dependency_paths.add(item['path'])
            data = self._file(item['path'])
            dependency_bytes += len(data)
            if _sha(data) != item['sha256']:
                raise SourceConflict('SOURCE_DEPENDENCY_CHANGED: ' + item['path'])
        if len(before['contents']) + len(dependency_paths) > MAX_FILES or sum(len(base64.b64decode(item)) for item in before['contents'].values()) + dependency_bytes > MAX_BYTES:
            raise SourceError('SOURCE_AND_DEPENDENCIES_BUDGET_EXCEEDED')
        after = {'exists': False, 'kind': None, 'entries': [], 'contents': {}}
        diagnostic = None
        if kind in {'replace_text', 'delete_symbol'}:
            old = _text(base64.b64decode(before['contents'][path]))
            if kind == 'replace_text':
                if not isinstance(content, str):
                    raise SourceError('UTF8_CONTENT_REQUIRED')
                new = _preserve_text_format(old, content)
            else:
                if not isinstance(symbol, dict) or set(symbol) - {'qualified_name', 'line'} or not isinstance(symbol.get('qualified_name'), str) or type(symbol.get('line')) is not int:
                    raise SourceError('QUALIFIED_SYMBOL_AND_LINE_PIN_REQUIRED')
                reading = _syntax(old, path)
                matches = [item for item in reading['symbols'] if item['qualified_name'] == symbol['qualified_name'] and item['line'] == symbol['line']]
                if len(matches) != 1:
                    raise SourceConflict('SYMBOL_PIN_NOT_UNIQUE_OR_MISSING')
                selected = matches[0]
                lines = old.splitlines(keepends=True)
                replacement = []
                # Keep an otherwise empty Python suite syntactically valid; explicit in preview.
                if path.casefold().endswith('.py') and selected.get('sole_body') and selected.get('suite_requires_statement'):
                    indent = re.match(r'^[ \t]*', lines[selected['start_line'] - 1]).group(0)
                    newline = '\r\n' if '\r\n' in old else '\n'
                    replacement = [indent + 'pass' + newline]
                    diagnostic = 'EMPTY_SUITE_REPLACED_WITH_PASS'
                new = ''.join(lines[:selected['start_line'] - 1] + replacement + lines[selected['end_line']:])
            data = new.encode('utf-8')
            if len(data) > MAX_FILE_BYTES or b'\0' in data:
                raise SourceError('REPLACEMENT_SIZE_OR_BINARY_LIMIT')
            if path.casefold().endswith('.py'):
                try:
                    ast.parse(new.lstrip('\ufeff'), filename=path)
                except SyntaxError as exc:
                    raise SourceError('REPLACEMENT_INVALID_PYTHON: ' + exc.msg) from exc
            after = {'exists': True, 'kind': 'file', 'entries': [{'path': path, 'kind': 'file', 'bytes': len(data), 'sha256': _sha(data), 'mode': before['entries'][0]['mode']}],
                     'contents': {path: base64.b64encode(data).decode('ascii')}}
        changes, diff = [], []
        for item in before['entries']:
            if item['kind'] != 'file':
                continue
            replacement = next((value for value in after['entries'] if value['path'] == item['path']), None)
            changes.append({'path': item['path'], 'before_sha256': item['sha256'], 'after_sha256': replacement['sha256'] if replacement else None, 'bytes': item['bytes']})
            old_text = _text(base64.b64decode(before['contents'][item['path']]))
            new_text = _text(base64.b64decode(after['contents'][item['path']])) if replacement else ''
            diff.extend(difflib.unified_diff(old_text.splitlines(), new_text.splitlines(), fromfile=item['path'], tofile=item['path'] if replacement else '/dev/null', lineterm=''))
        plan_id = 'source-plan-' + uuid.uuid4().hex
        public = {'schema': 'lion.source-plan/v1', 'plan_id': plan_id, 'scope': 'SOURCE_ROOT', 'kind': kind, 'path': path,
                  'status': 'PLANNED', 'created_at': _now(), 'preview': {'files': changes, 'diff': '\n'.join(diff)[:262144],
                  'diff_truncated': len('\n'.join(diff)) > 262144, 'removed_directories': [item['path'] for item in before['entries'] if item['kind'] == 'directory'], 'diagnostic': diagnostic},
                  'impact': self._impact(path, symbol), 'source_root': str(self.root), 'dependencies': dependencies}
        document = {**public, 'source_stamp': self._stamp(), 'before': before, 'after': after}
        return self._save_plan(document, origin)

    def _save_plan(self, document, origin=None):
        if origin is not None:
            document['origin'] = deepcopy(origin)
        fingerprint = _digest(document)
        with self._lock():
            self._assert_state(document, document['before'])
            self._assert_dependencies(document)
            with connect_workspace(self.workspace) as db:
                db.execute('INSERT INTO source_workspace_plans VALUES(?,?,?,?)',
                           (document['plan_id'], fingerprint, _json(document), document['created_at']))
            item = self.meta_sbom.prepare(document, fingerprint, 'EXECUTE', document['before'], document['after'])
        public = {k: v for k, v in document.items() if k not in {'source_stamp', 'before', 'after'}}
        if item['protected']:
            public['meta_sbom'] = item
        return {**public, 'plan_digest': fingerprint}

    def plan_create_text(self, path, content, dependencies=None):
        return self._save_plan(self._create_document(path, content, dependencies))

    def _create_document(self, path, content, dependencies):
        """Plan an ABSENT text output through the existing journal/rollback.

        Creation is distinct from a missing input. The plan binds the first
        absent path in a new subtree; concurrent foreign leaves invalidate it.
        The existing exclusive-link publisher never replaces such a leaf.
        """
        target = self._path(path)
        if target.exists(): raise SourceConflict('CREATE_TARGET_ALREADY_EXISTS')
        if target.suffix.casefold() not in EXTENSIONS and target.name not in {'LICENSE', 'Dockerfile', 'Makefile'}:
            raise SourceError('UNKNOWN_FILE_TYPE_READONLY')
        if not isinstance(content, str) or '\0' in content:
            raise SourceError('UTF8_CONTENT_REQUIRED')
        data = content.encode('utf-8')
        if len(data) > MAX_FILE_BYTES: raise SourceError('REPLACEMENT_SIZE_OR_BINARY_LIMIT')
        if PurePosixPath(path).suffix.casefold() == '.py':
            try: ast.parse(content.lstrip('\ufeff'), filename=path)
            except SyntaxError as exc: raise SourceError('REPLACEMENT_INVALID_PYTHON: ' + exc.msg) from exc
        parts = PurePosixPath(path).parts
        first = next(i for i in range(1, len(parts) + 1) if not self._path('/'.join(parts[:i])).exists())
        anchor = '/'.join(parts[:first])
        before = {'exists': False, 'kind': None, 'entries': [], 'contents': {}}
        entries = [{'path': '/'.join(parts[:i]), 'kind': 'directory', 'mode': 0o777 if os.name == 'nt' else 0o700}
                   for i in range(first, len(parts))]
        entries.append({'path': path, 'kind': 'file', 'bytes': len(data), 'sha256': _sha(data), 'mode': 0o666 if os.name == 'nt' else 0o600})
        after = {'exists': True, 'kind': 'file' if anchor == path else 'directory',
                 'entries': entries, 'contents': {path: base64.b64encode(data).decode('ascii')}}
        dependencies = deepcopy(dependencies or [])
        if len(dependencies) > 16: raise SourceError('SOURCE_DEPENDENCIES_REQUIRE_LIST_MAX16')
        seen = set(); dependency_bytes = 0
        for item in dependencies:
            if (type(item) is not dict or set(item) != {'path', 'sha256'}
                    or item['path'] in seen or item['path'] == path):
                raise SourceError('SOURCE_DEPENDENCY_REQUIRES_PATH_AND_SHA256')
            seen.add(item['path'])
            dependency = self._file(item['path']); dependency_bytes += len(dependency)
            if _sha(dependency) != item['sha256']:
                raise SourceConflict('SOURCE_DEPENDENCY_CHANGED: ' + item['path'])
        if len(data) + dependency_bytes > MAX_BYTES:
            raise SourceError('SOURCE_AND_DEPENDENCIES_BUDGET_EXCEEDED')
        plan_id = 'source-plan-' + uuid.uuid4().hex
        public = {'schema': 'lion.source-plan/v1', 'plan_id': plan_id, 'scope': 'SOURCE_ROOT',
                  'kind': 'create_text', 'path': anchor, 'target_path': path, 'status': 'PLANNED',
                  'created_at': _now(), 'preview': {'files': [{'path': path, 'before_sha256': None,
                  'after_sha256': _sha(data), 'bytes': len(data)}],
                  'diff': '\n'.join(difflib.unified_diff([], content.splitlines(), fromfile='/dev/null', tofile=path, lineterm=''))[:262144],
                  'diff_truncated': False, 'removed_directories': [], 'diagnostic': 'EXPLICIT_ABSENT_OUTPUT'},
                  'impact': {'qualification': 'NEW_OUTPUT;NO_EXISTING_SYMBOL_CLAIM'},
                  'source_root': str(self.root), 'dependencies': dependencies}
        return {**public, 'source_stamp': self._stamp(), 'before': before, 'after': after}

    def plan_create_texts(self, outputs, dependencies=None, *, origin=None):
        """Group new siblings under their common absent ancestor atomically."""
        if type(outputs) is not list or not 1 <= len(outputs) <= 16:
            raise SourceError('CREATE_OUTPUT_COUNT')
        seen, groups = set(), {}
        for item in outputs:
            if type(item) is not dict or set(item) != {'path', 'content'}:
                raise SourceError('CREATE_OUTPUT_FIELDS')
            folded = item['path'].casefold()
            if folded in seen: raise SourceError('CREATE_OUTPUT_PATH_COLLISION')
            seen.add(folded)
            doc = self._create_document(item['path'], item['content'], dependencies)
            groups.setdefault(doc['path'], []).append(doc)
        result = []
        for items in groups.values():
            if len(items) == 1:
                result.append(self._save_plan(items[0], origin)); continue
            document = deepcopy(items[0]); entries, contents = {}, {}
            for item in items:
                for entry in item['after']['entries']:
                    key = entry['path'].casefold()
                    if key in entries and entries[key] != entry:
                        raise SourceError('CREATE_OUTPUT_TREE_COLLISION')
                    entries[key] = entry
                contents.update(item['after']['contents'])
            document['plan_id'] = 'source-plan-' + uuid.uuid4().hex
            document['target_paths'] = [item['target_path'] for item in items]
            document.pop('target_path', None)
            document['after']['entries'] = sorted(entries.values(), key=lambda e: tuple((p.casefold(), p) for p in e['path'].split('/')))
            document['after']['contents'] = contents
            total = sum(e.get('bytes', 0) for e in entries.values())
            total += sum(len(self._file(d['path'])) for d in document['dependencies'])
            if total > MAX_BYTES: raise SourceError('SOURCE_AND_DEPENDENCIES_BUDGET_EXCEEDED')
            document['preview']['files'] = [row for item in items for row in item['preview']['files']]
            diff = '\n'.join(item['preview']['diff'] for item in items)
            document['preview'].update(diff=diff[:262144], diff_truncated=len(diff) > 262144)
            result.append(self._save_plan(document, origin))
        return result

    def _load_plan(self, plan_id, expected=None):
        with connect_workspace(self.workspace) as db:
            row = db.execute('SELECT * FROM source_workspace_plans WHERE id=?', (plan_id,)).fetchone()
        if row is None:
            raise SourceError('SOURCE_PLAN_NOT_FOUND')
        document = json.loads(row['document'])
        if _digest(document) != row['digest'] or (expected is not None and expected != row['digest']):
            raise SourceConflict('SOURCE_PLAN_DIGEST_CHANGED')
        if document['source_stamp'] != self._stamp():
            raise SourceConflict('SOURCE_ROOT_BINDING_CHANGED')
        return document, row['digest']

    def _state(self, path):
        snapshot = self._snapshot(path, missing=True)
        return snapshot

    @staticmethod
    def _public_state(snapshot):
        return {key: value for key, value in snapshot.items() if key != 'contents'}

    def _assert_state(self, plan, expected):
        if self._state(plan['path']) != self._public_state(expected):
            raise SourceConflict('SOURCE_PRECONDITION_CHANGED_WHOLE_PLAN_ABORTED')

    def _assert_dependencies(self, plan):
        for item in plan.get('dependencies', []):
            try:
                current = _sha(self._file(item['path']))
            except (SourceError, OSError) as exc:
                raise SourceConflict('SOURCE_DEPENDENCY_UNAVAILABLE: ' + item['path']) from exc
            if current != item['sha256']:
                raise SourceConflict('SOURCE_DEPENDENCY_CHANGED: ' + item['path'])

    @staticmethod
    def _named_stat(parent, leaf):
        return os.stat(leaf, dir_fd=parent, follow_symlinks=False) if parent is not None else leaf.lstat()

    @staticmethod
    def _named_unlink(parent, leaf):
        os.unlink(leaf, dir_fd=parent) if parent is not None else leaf.unlink()

    def _named_bytes(self, parent, leaf):
        info = self._named_stat(parent, leaf)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1 or info.st_size > MAX_FILE_BYTES:
            raise SourceConflict('CAPTURED_LEAF_NOT_BOUNDED_REGULAR_FILE')
        fd = os.open(leaf, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0), dir_fd=parent) if parent is not None else os.open(leaf, os.O_RDONLY)
        try:
            opened = os.fstat(fd)
            if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
                raise SourceConflict('CAPTURED_LEAF_IDENTITY_CHANGED')
            with os.fdopen(fd, 'rb', closefd=False) as handle:
                data = handle.read(MAX_FILE_BYTES + 1)
        finally:
            os.close(fd)
        if len(data) > MAX_FILE_BYTES:
            raise SourceConflict('CAPTURED_LEAF_SIZE_CHANGED')
        return data

    @staticmethod
    def _publish_link(parent, source, target):
        # link is exclusive: unlike rename/replace it cannot overwrite a newly
        # appeared editor save. NTFS hardlinks support the same contract. If a
        # filesystem does not support it, the transaction fails and compensates.
        if parent is not None:
            os.link(source, target, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
        else:
            os.link(source, target, follow_symlinks=False)

    def _atomic_write(self, relative, data, mode=None):
        """Publish to an ABSENT final leaf only; never overwrite an editor save."""
        with self._parent_fd(relative) as (parent, leaf):
            temporary = '.lion-source-tmp-' + uuid.uuid4().hex
            if parent is None:
                temporary = leaf.parent / temporary
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent) if parent is not None else os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(fd, 'wb') as handle:
                    handle.write(data)
                    if mode is not None:
                        os.fchmod(handle.fileno(), mode) if parent is not None else os.chmod(temporary, mode)
                    handle.flush(); os.fsync(handle.fileno())
                self._path(relative)
                self._publish_link(parent, temporary, leaf)
            finally:
                try:
                    self._named_unlink(parent, temporary)
                except FileNotFoundError:
                    pass

    def _journal_capture(self, relative, quarantine, expected):
        if self._active_run is None:
            raise SourceError('SOURCE_CAPTURE_REQUIRES_DURABLE_TRANSACTION')
        with connect_workspace(self.workspace) as db:
            row = db.execute('SELECT document FROM source_workspace_runs WHERE id=?', (self._active_run,)).fetchone()
            document = json.loads(row[0])
            document.setdefault('captures', []).append({'path': relative, 'quarantine': quarantine, 'expected_sha256': _sha(expected)})
            db.execute('UPDATE source_workspace_runs SET document=? WHERE id=?', (_json(document), self._active_run))
            return len(document['captures']) - 1

    def _journal_reservation(self, index, information):
        with connect_workspace(self.workspace) as db:
            row = db.execute('SELECT document FROM source_workspace_runs WHERE id=?', (self._active_run,)).fetchone()
            document = json.loads(row[0])
            document['captures'][index]['reservation_identity'] = [information.st_dev, information.st_ino]
            db.execute('UPDATE source_workspace_runs SET document=? WHERE id=?', (_json(document), self._active_run))

    def _restore_capture_if_absent(self, parent, quarantine, leaf):
        try:
            self._publish_link(parent, quarantine, leaf)
        except FileExistsError:
            return False
        self._named_unlink(parent, quarantine)
        return True

    def _apply_entry(self, relative, before, after):
        old = base64.b64decode(before) if before is not None else None
        new = base64.b64decode(after) if after is not None else None
        if old is None:
            if new is not None:
                self._atomic_write(relative, new, self._desired_modes.get(relative))
            return
        with self._parent_fd(relative) as (parent, leaf):
            quarantine_name = '.lion-source-quarantine-' + uuid.uuid4().hex
            quarantine = quarantine_name if parent is not None else leaf.parent / quarantine_name
            quarantine_relative = str(PurePosixPath(relative).parent / quarantine_name)
            journal_index = self._journal_capture(relative, quarantine_relative, old)
            # Reserve the private destination exclusively before capture.
            reserve = os.open(quarantine, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=parent) if parent is not None else os.open(quarantine, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            reserved_identity = os.fstat(reserve)
            os.close(reserve)
            self._journal_reservation(journal_index, reserved_identity)
            captured = False
            try:
                if parent is not None:
                    os.replace(leaf, quarantine, src_dir_fd=parent, dst_dir_fd=parent)
                else:
                    os.replace(leaf, quarantine)
                captured = True
                try:
                    captured_bytes = self._named_bytes(parent, quarantine)
                except (SourceError, OSError) as exc:
                    restored = self._restore_capture_if_absent(parent, quarantine, leaf)
                    captured = not restored
                    raise SourceConflict('CAPTURED_FOREIGN_LEAF_PRESERVED: ' + quarantine_relative) from exc
                if captured_bytes != old:
                    restored = self._restore_capture_if_absent(parent, quarantine, leaf)
                    captured = not restored
                    raise SourceConflict('CAPTURED_FOREIGN_BYTES_PRESERVED: ' + quarantine_relative)
                # The captured exact old bytes are also retained in SQLite.
                if new is not None:
                    self._atomic_write(relative, new, self._desired_modes.get(relative))
                self._named_unlink(parent, quarantine)
                captured = False
            finally:
                if not captured:
                    try:
                        self._named_unlink(parent, quarantine)
                    except FileNotFoundError:
                        pass
                # If publication failed after capture, restore only into an
                # absent leaf. A concurrent foreign leaf is never overwritten.
                else:
                    try:
                        if self._named_bytes(parent, quarantine) == old:
                            if not self._restore_capture_if_absent(parent, quarantine, leaf):
                                self._named_unlink(parent, quarantine)  # exact old bytes remain in SQLite
                    except (SourceError, OSError):
                        pass  # foreign quarantine is retained for explicit review
        current = self._file(relative) if self._path(relative).exists() else None
        if current != new:
            raise SourceConflict('SOURCE_READBACK_FAILED: ' + relative)

    def _transition(self, plan, before, after):
        self._desired_modes = {item['path']: item['mode'] for item in after['entries'] if item['kind'] == 'file'}
        for item in sorted((item for item in after['entries'] if item['kind'] == 'directory'), key=lambda item: item['path'].count('/')):
            self._mkdir(item['path'])
        for relative in sorted(set(before['contents']) | set(after['contents'])):
            self._apply_entry(relative, before['contents'].get(relative), after['contents'].get(relative))
        removed = [item['path'] for item in before['entries'] if item['kind'] == 'directory' and item not in after['entries']]
        for relative in sorted(removed, key=lambda value: value.count('/'), reverse=True):
            self._rmdir(relative)
        for item in sorted((item for item in after['entries'] if item['kind'] == 'directory'), key=lambda item: item['path'].count('/'), reverse=True):
            self._chmod(item['path'], item['mode'])
        self._assert_state(plan, after)

    def _compensate(self, plan, original, intended):
        """Undo only our exact postimages. Concurrent foreign bytes remain intact."""
        conflicts = []
        self._desired_modes = {item['path']: item['mode'] for item in original['entries'] if item['kind'] == 'file'}
        for item in sorted((item for item in original['entries'] if item['kind'] == 'directory'), key=lambda item: item['path'].count('/')):
            try:
                self._mkdir(item['path'])
            except (SourceError, OSError):
                conflicts.append(item['path'])
        for relative in sorted(set(original['contents']) | set(intended['contents'])):
            try:
                path = self._path(relative)
                current = self._file(relative) if path.exists() else None
                original_bytes = base64.b64decode(original['contents'][relative]) if relative in original['contents'] else None
                intended_bytes = base64.b64decode(intended['contents'][relative]) if relative in intended['contents'] else None
                if current == original_bytes:
                    continue
                if current != intended_bytes:
                    conflicts.append(relative); continue
                self._apply_entry(relative, intended['contents'].get(relative), original['contents'].get(relative))
            except (SourceError, OSError):
                conflicts.append(relative)
        for item in sorted((item for item in intended['entries'] if item['kind'] == 'directory' and item not in original['entries']), key=lambda item: item['path'].count('/'), reverse=True):
            try:
                directory = self._path(item['path'])
                if directory.exists():
                    self._rmdir(item['path'])
            except (SourceError, OSError):
                conflicts.append(item['path'])
        for item in sorted((item for item in original['entries'] if item['kind'] == 'directory'), key=lambda item: item['path'].count('/'), reverse=True):
            try:
                self._chmod(item['path'], item['mode'])
            except (SourceError, OSError):
                conflicts.append(item['path'])
        try:
            self._assert_state(plan, original)
        except (SourceError, OSError):
            conflicts.append(plan['path'])
        return sorted(set(conflicts))

    def _run(self, plan, digest, kind, original, intended, restored_receipt=None):
        item = self._prepare_effect(plan, digest, kind, original, intended, restored_receipt)
        run_id = 'source-run-' + uuid.uuid4().hex
        run = {'plan_id': plan['plan_id'], 'plan_digest': digest, 'source_root': str(self.root), 'kind': kind, 'restored_receipt': restored_receipt}
        if item['protected']:
            run['meta_sbom_digest'] = item['digest']
        with connect_workspace(self.workspace) as db:
            db.execute('BEGIN IMMEDIATE')
            claim = self.meta_sbom.claim(db, item, run_id)
            if claim['allowed']:
                db.execute('INSERT INTO source_workspace_runs VALUES(?,?,?,?,?,?)',
                           (run_id, plan['plan_id'], kind, 'RUNNING', _json(run), _now()))
        if not claim['allowed']:
            # The denied attempt commits independently. No file operation was started.
            raise SourceMandateRequired(f"{claim['reason']}: {item['digest']}")
        self._active_run = run_id
        try:
            self._transition(plan, original, intended)
            if kind == 'EXECUTE':
                self._assert_dependencies(plan)
            receipt = {'schema': 'lion.source-receipt/v1', 'receipt_id': 'source-receipt-' + uuid.uuid4().hex,
                       'plan_id': plan['plan_id'], 'plan_digest': digest, 'run_id': run_id, 'scope': 'SOURCE_ROOT',
                       'source_root': str(self.root), 'path': plan['path'], 'kind': kind, 'status': 'RESTORED' if kind == 'RESTORE' else 'APPLIED',
                       'created_at': _now(), 'readback': {'verified': True, 'qualification': 'AT_RECEIPT_TIME', 'state_digest': _digest(self._public_state(intended)), 'files': sum(item['kind'] == 'file' for item in intended['entries'])},
                       'trash_reference': 'sqlite:source_workspace_plans/' + plan['plan_id'], 'restored_receipt': restored_receipt,
                       'caller_rewrite': 'NONE', 'reindex_required': True}
            if item['protected']:
                receipt['meta_sbom_digest'] = item['digest']
            with connect_workspace(self.workspace) as db:
                db.execute('BEGIN IMMEDIATE')
                if item['protected']:
                    witness = self.meta_sbom.finish(db, run_id, receipt['status'], receipt['receipt_id'])
                    receipt['meta_readback'] = witness
                    receipt['readback']['verified'] = witness == 'CONFIRMED'
                    receipt['current_matches_recorded_postimage'] = witness == 'CONFIRMED'
                receipt_digest = _digest(receipt)
                db.execute('INSERT INTO source_workspace_receipts VALUES(?,?,?,?)', (receipt['receipt_id'], receipt_digest, _json(receipt), receipt['created_at']))
                db.execute('UPDATE source_workspace_runs SET status=? WHERE id=?', (receipt['status'], run_id))
            return {**receipt, 'receipt_digest': receipt_digest}
        except BaseException as exc:
            conflicts = self._compensate(plan, original, intended)
            with connect_workspace(self.workspace) as db:
                row = db.execute('SELECT document FROM source_workspace_runs WHERE id=?', (run_id,)).fetchone()
                run = json.loads(row[0])
            run.update(error=type(exc).__name__ + ': ' + str(exc), compensation_conflicts=conflicts)
            with connect_workspace(self.workspace) as db:
                state = 'NEEDS_REVIEW' if conflicts else 'COMPENSATED'
                db.execute('UPDATE source_workspace_runs SET status=?,document=? WHERE id=?', (state, _json(run), run_id))
                if item['protected']:
                    self.meta_sbom.finish(db, run_id, state)
            raise SourceConflict('SOURCE_EFFECT_FAILED_' + ('NEEDS_REVIEW' if conflicts else 'COMPENSATED') + ': ' + str(exc)) from exc
        finally:
            self._active_run = None

    def _recover_captures(self, run):
        conflicts = []
        for capture in run.get('captures', []):
            relative = capture['path']
            quarantine_path = PurePosixPath(capture['quarantine'])
            if quarantine_path.parent != PurePosixPath(relative).parent or not quarantine_path.name.startswith('.lion-source-quarantine-'):
                raise SourceConflict('INVALID_SOURCE_CAPTURE_JOURNAL')
            try:
                with self._parent_fd(relative) as (parent, leaf):
                    quarantine = quarantine_path.name if parent is not None else leaf.parent / quarantine_path.name
                    try:
                        information = self._named_stat(parent, quarantine)
                    except FileNotFoundError:
                        continue
                    if [information.st_dev, information.st_ino] == capture.get('reservation_identity'):
                        self._named_unlink(parent, quarantine)
                        continue
                    try:
                        exact_preimage = _sha(self._named_bytes(parent, quarantine)) == capture['expected_sha256']
                    except (SourceError, OSError):
                        exact_preimage = False
                    if not self._restore_capture_if_absent(parent, quarantine, leaf):
                        if exact_preimage:
                            self._named_unlink(parent, quarantine)
                        else:
                            conflicts.append(capture['quarantine'])
                    elif not exact_preimage:
                        conflicts.append(relative)
            except (SourceError, OSError):
                conflicts.append(capture['quarantine'])
        return conflicts

    def _recover(self):
        with connect_workspace(self.workspace) as db:
            rows = db.execute("SELECT * FROM source_workspace_runs WHERE status='RUNNING'").fetchall()
        for row in rows:
            run = json.loads(row['document'])
            if run.get('source_root') != str(self.root):
                continue
            plan, _ = self._load_plan(row['plan_id'], run['plan_digest'])
            original, intended = (plan['after'], plan['before']) if row['kind'] == 'RESTORE' else (plan['before'], plan['after'])
            self._active_run = row['id']
            try:
                conflicts = self._recover_captures(run)
                conflicts += self._compensate(plan, original, intended)
            finally:
                self._active_run = None
            with connect_workspace(self.workspace) as db:
                current = db.execute('SELECT document FROM source_workspace_runs WHERE id=?', (row['id'],)).fetchone()
                run = json.loads(current[0])
            conflicts = sorted(set(conflicts))
            run.update(recovered_at=_now(), compensation_conflicts=conflicts)
            with connect_workspace(self.workspace) as db:
                state = 'NEEDS_REVIEW' if conflicts else 'COMPENSATED'
                db.execute('UPDATE source_workspace_runs SET status=?,document=? WHERE id=?', (state, _json(run), row['id']))
                if run.get('meta_sbom_digest'):
                    self.meta_sbom.finish(db, row['id'], state)

    def execute(self, plan_id, plan_digest):
        with self._lock():
            self._recover()
            plan, digest = self._load_plan(plan_id, plan_digest)
            with connect_workspace(self.workspace) as db:
                receipts = db.execute('SELECT * FROM source_workspace_receipts ORDER BY created_at').fetchall()
            for row in receipts:
                item = json.loads(row['document'])
                if item['plan_id'] == plan_id and item['kind'] == 'EXECUTE':
                    if _digest(item) != row['digest']:
                        raise SourceConflict('RECEIPT_CORRUPT')
                    try:
                        current_matches = self._state(plan['path']) == self._public_state(plan['after'])
                    except (SourceError, OSError):
                        current_matches = False
                    if item.get('meta_sbom_digest') and item.get('meta_readback') != 'CONFIRMED':
                        current_matches = False
                    return {**item, 'receipt_digest': row['digest'], 'idempotent': True, 'current_matches_recorded_postimage': current_matches}
            return self._run(plan, digest, 'EXECUTE', plan['before'], plan['after'])

    def _prepare_effect(self, plan, fingerprint, kind, before, after, restored_receipt=None):
        item = self.meta_sbom.prepare(plan, fingerprint, kind, before, after, restored_receipt)
        reason = 'TARGET_PREIMAGE_CHANGED'
        try:
            self._assert_state(plan, before)
            if kind == 'EXECUTE':
                reason = 'DEPENDENCY_CHANGED'
                self._assert_dependencies(plan)
        except (SourceError, OSError) as exc:
            if item['protected']:
                self.meta_sbom.reject_precondition(item, 'SOURCE_INPUT_UNREADABLE' if isinstance(exc, OSError) else reason)
            raise
        return item

    def publication_preflight(self, refs, *, restoring=False):
        """Check all exact source inputs and grants without claiming any."""
        decisions = []
        with self._lock():
            for ref in refs:
                if restoring:
                    receipt = self._load_applied_receipt(ref['receipt_id'], ref['receipt_digest'])
                    plan, fingerprint = self._load_plan(receipt['plan_id'], receipt['plan_digest'])
                    item = self._prepare_effect(plan, fingerprint, 'RESTORE', plan['after'], plan['before'], receipt['receipt_id'])
                else:
                    plan, fingerprint = self._load_plan(ref['plan_id'], ref['plan_digest'])
                    item = self._prepare_effect(plan, fingerprint, 'EXECUTE', plan['before'], plan['after'])
                with connect_workspace(self.workspace) as db:
                    decision = self.meta_sbom.preflight(db, item)
                decisions.append({**decision, 'plan_id': plan['plan_id'], 'plan_digest': fingerprint,
                                  'path': plan['path'], 'protected': item['protected']})
        return decisions

    def execution_readback(self, plan_id, plan_digest):
        """Observe one exact plan without executing, recovering or restoring it."""
        with self._lock():
            plan, _ = self._load_plan(plan_id, plan_digest)
            with connect_workspace(self.workspace) as db:
                rows = db.execute('SELECT * FROM source_workspace_receipts ORDER BY created_at').fetchall()
                runs = db.execute('SELECT id,status FROM source_workspace_runs WHERE plan_id=? ORDER BY created_at', (plan_id,)).fetchall()
            receipts = []
            for row in rows:
                item = json.loads(row['document'])
                if _digest(item) != row['digest']: raise SourceConflict('RECEIPT_CORRUPT')
                if item.get('plan_id') != plan_id: continue
                receipts.append({**item, 'receipt_digest': row['digest']})
            current = self._state(plan['path'])
            return {'plan_id': plan_id, 'plan_digest': plan_digest, 'receipts': receipts,
                    'runs': [dict(row) for row in runs],
                    'current_matches_before': current == self._public_state(plan['before']),
                    'current_matches_after': current == self._public_state(plan['after']),
                    'qualification': 'EXACT_PLAN_OBSERVATION;NO_EXECUTE_RESTORE_OR_RECOVERY'}

    def _load_applied_receipt(self, receipt_id, receipt_digest):
        with connect_workspace(self.workspace) as db:
            row = db.execute('SELECT * FROM source_workspace_receipts WHERE id=?', (receipt_id,)).fetchone()
        if row is None:
            raise SourceError('RECEIPT_NOT_FOUND')
        receipt = json.loads(row['document'])
        if receipt_digest != row['digest'] or _digest(receipt) != row['digest']:
            raise SourceConflict('RECEIPT_PIN_CHANGED')
        if receipt['kind'] != 'EXECUTE' or receipt['status'] != 'APPLIED':
            raise SourceError('ONLY_APPLIED_SOURCE_EFFECT_CAN_BE_RESTORED')
        return receipt

    def restore(self, receipt_id, receipt_digest):
        with self._lock():
            self._recover()
            receipt = self._load_applied_receipt(receipt_id, receipt_digest)
            with connect_workspace(self.workspace) as db:
                previous = db.execute('SELECT * FROM source_workspace_receipts ORDER BY created_at').fetchall()
            for item in previous:
                value = json.loads(item['document'])
                if value.get('restored_receipt') == receipt_id:
                    if _digest(value) != item['digest']:
                        raise SourceConflict('RECEIPT_CORRUPT')
                    plan, _ = self._load_plan(receipt['plan_id'], receipt['plan_digest'])
                    try:
                        current_matches = self._state(plan['path']) == self._public_state(plan['before'])
                    except (SourceError, OSError):
                        current_matches = False
                    if value.get('meta_sbom_digest') and value.get('meta_readback') != 'CONFIRMED':
                        current_matches = False
                    return {**value, 'receipt_digest': item['digest'], 'idempotent': True, 'current_matches_recorded_postimage': current_matches}
            plan, digest = self._load_plan(receipt['plan_id'], receipt['plan_digest'])
            return self._run(plan, digest, 'RESTORE', plan['after'], plan['before'], receipt_id)

    def _history(self, table, offset=0, limit=100, path=''):
        _integer(offset, 'offset', 0, 1000000); _integer(limit, 'limit', 1, 500)
        _relative_parts(path, allow_root=True)
        with connect_workspace(self.workspace) as db:
            rows = db.execute('SELECT * FROM ' + table + ' ORDER BY created_at DESC,id DESC').fetchall()
        items = []
        for row in rows:
            value = json.loads(row['document'])
            if value.get('source_root') != str(self.root):
                continue
            if _digest(value) != row['digest']:
                raise SourceConflict('SOURCE_HISTORY_DIGEST_CHANGED')
            if not _history_matches(value['path'], path):
                continue
            if table.endswith('plans'):
                value = {key: item for key, item in value.items() if key not in {'source_stamp', 'before', 'after'}}
                value['plan_digest'] = row['digest']
            else:
                value['receipt_digest'] = row['digest']
            items.append(value)
        return {'items': items[offset:offset + limit], 'total': len(items), 'offset': offset, 'limit': limit, 'path': path}

    def plans(self, offset=0, limit=100, path=''):
        return self._history('source_workspace_plans', offset, limit, path)

    def receipts(self, offset=0, limit=100, path=''):
        result = self._history('source_workspace_receipts', offset, limit, path)
        result['recovery'] = []
        with connect_workspace(self.workspace) as db:
            rows = db.execute("""SELECT r.*,p.document AS plan_document,p.digest AS plan_hash
                FROM source_workspace_runs r LEFT JOIN source_workspace_plans p ON p.id=r.plan_id
                WHERE r.status IN ('NEEDS_REVIEW','COMPENSATED') ORDER BY r.created_at DESC,r.id DESC""").fetchall()
        for row in rows:
            run = json.loads(row['document'])
            if run.get('source_root') != str(self.root):
                continue
            if row['plan_document'] is None:
                raise SourceConflict('SOURCE_RECOVERY_PLAN_MISSING')
            plan = json.loads(row['plan_document'])
            if _digest(plan) != row['plan_hash'] or run.get('plan_digest') != row['plan_hash'] or plan.get('source_root') != str(self.root):
                raise SourceConflict('SOURCE_RECOVERY_PLAN_CHANGED')
            if _history_matches(plan['path'], path):
                result['recovery'].append({**run, 'run_id': row['id'], 'status': row['status'], 'path': plan['path']})
                if len(result['recovery']) == 100:
                    break
        return result

    def dispatch(self, operation, args=None):
        if not isinstance(args or {}, dict):
            raise SourceError('SOURCE_ARGUMENTS_MUST_BE_OBJECT')
        if 'origin' in (args or {}):
            raise SourceError('SOURCE_ORIGIN_IS_OWNER_SUPPLIED')
        method = {'info': self.info, 'roots': self.roots, 'list': self.list, 'read': self.read, 'analyze': self.analyze,
                  'plan': self.plan, 'execute': self.execute, 'restore': self.restore, 'plans': self.plans, 'receipts': self.receipts}.get(operation)
        if method is None:
            raise SourceError('UNKNOWN_SOURCE_OPERATION')
        try:
            return method(**(args or {}))
        except TypeError as exc:
            raise SourceError('INVALID_SOURCE_ARGUMENTS: ' + str(exc)) from exc
