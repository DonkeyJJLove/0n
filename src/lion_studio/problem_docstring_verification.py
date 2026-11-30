"""Verify an edit to a Python module's opening docstring without importing it."""
import ast
import codecs
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import tokenize

from .source_workspace import _format_facts


POLICY = 'PYTHON_MODULE_DOCSTRING_ONLY_V1'
CONTRACT = {
    'policy': POLICY,
    'scope': 'One existing pinned Python module. Compare the exact bytes around its '
             'opening docstring, encoding, line endings and remaining AST. Compile both versions.',
    'configuration': 'Optional ordered field labels (without colons) and literal text '
                     'fragments check the actual candidate docstring. Field values must be nonempty.',
    'qualification': 'STATIC_DOCUMENTATION_CHANGE;FACTUAL_ACCURACY_REQUIRES_SOURCE_REVIEW',
}
SCHEMA = {'type': 'object', 'additionalProperties': False, 'properties': {
    key: {'type': 'array', 'maxItems': 16,
          'items': {'type': 'string', 'minLength': 1, 'maxLength': limit}}
    for key, limit in [('fields', 80), ('required_text', 240)]}}
_MODULE = Path(__file__)
IMPLEMENTATION_SHA256 = sha256(_MODULE.read_bytes()).hexdigest()


def check_currentness():
    if sha256(_MODULE.read_bytes()).hexdigest() != IMPLEMENTATION_SHA256:
        raise ValueError('DOCSTRING_CHECKER_IMPLEMENTATION_CHANGED')


def _doc(tree):
    if ast.get_docstring(tree, clean=False) is not None:
        return tree.body[0]
    return None


def supports(run):
    changes = run['candidate_changes']
    if len(changes) != 1:
        return False
    change = changes[0]
    path = change['path']
    if not path.lower().endswith('.py') or path not in run['source_baseline']:
        return False
    before, after = run['source_baseline'][path], change['content']
    try:
        first = ast.get_docstring(ast.parse(before.encode('utf-8'), path), clean=False)
        second = ast.get_docstring(ast.parse(after.encode('utf-8'), path), clean=False)
    except (SyntaxError, ValueError, RecursionError):
        return False
    return first != second


def _span(raw, node):
    # AST columns count UTF-8 bytes from the start of the physical line.
    bom = len(codecs.BOM_UTF8) if raw.startswith(codecs.BOM_UTF8) else 0
    starts = [bom, *(m.end() for m in re.finditer(rb'\r\n|\r|\n', raw))]
    return starts[node.lineno - 1] + node.col_offset, starts[node.end_lineno - 1] + node.end_col_offset


def _only_doc_changed(before, old_node, after, new_node):
    if new_node is None:
        return False
    start, end = _span(after, new_node)
    if old_node is not None:
        old_start, old_end = _span(before, old_node)
        return after[:start] == before[:old_start] and after[end:] == before[old_end:]
    # Adding a first statement may introduce exactly its terminating newline.
    # Preserve the position of a shebang or PEP 263 cookie at the file head.
    preamble = before.removeprefix(codecs.BOM_UTF8).splitlines(keepends=True)[:2]
    protected = len(before) - len(before.removeprefix(codecs.BOM_UTF8))
    line_end = protected
    for index, line in enumerate(preamble):
        line_end += len(line)
        if (index == 0 and line.startswith(b'#!')) or re.match(rb'^[ \t\f]*\#.*?coding[:=][ \t]*[-\w.]+', line):
            protected = line_end
    if start < protected:
        return False
    suffix = after[end:]
    match = re.match(rb'\r\n|\n|\r', suffix)
    return (after[:start] + suffix == before or
            bool(match and after[:start] + suffix[match.end():] == before))


def _fields_match(header, labels):
    # Match exact labels at line starts. A field may continue on indented lines.
    lines = header.splitlines()
    headings = [(i, s.partition(':')[0].casefold(), s.partition(':')[2].strip())
                for i, s in enumerate(lines) if s and not s[0].isspace() and ':' in s]
    previous = -1
    for label in labels:
        matches = [(j, pos, value) for j, (pos, name, value) in enumerate(headings)
                   if name == label.strip().casefold()]
        if len(matches) != 1:
            return False
        j, pos, value = matches[0]
        stop = headings[j + 1][0] if j + 1 < len(headings) else len(lines)
        if pos <= previous or not (value or any(s.strip() for s in lines[pos + 1:stop])):
            return False
        previous = pos
    return True


def verify(run, configuration):
    change, = run['candidate_changes']
    path = change['path']
    original = run['source_baseline'][path]
    candidate = change['content']
    before, after = original.encode('utf-8'), candidate.encode('utf-8')
    expected = next((p['sha256'] for p in run['source_pins'] if p['path'] == path), None)
    before_sha, after_sha = sha256(before).hexdigest(), sha256(after).hexdigest()
    checks = {'baseline_pin': before_sha == expected == change['expected_sha256']}
    details = {'path': path, 'baseline_sha256': before_sha, 'candidate_sha256': after_sha}
    try:
        old_tree, new_tree = ast.parse(before, path), ast.parse(after, path)
        old_node, new_node = _doc(old_tree), _doc(new_tree)
        header = ast.get_docstring(new_tree, clean=False) or ''
        encodings = [codecs.lookup(tokenize.detect_encoding(BytesIO(raw).readline)[0]).name
                     for raw in (before, after)]
        checks['encoding'] = encodings[0] == encodings[1] and encodings[0] in ('utf-8', 'utf-8-sig')
        checks['line_endings'] = (_format_facts(original)['newline_mode'] in ('NONE', 'MIXED') or
                                  _format_facts(original)['newline_mode'] == _format_facts(candidate)['newline_mode'])
        checks['docstring_changed'] = bool(header.strip()) and header != ast.get_docstring(old_tree, clean=False)
        checks['outside_bytes_identical'] = _only_doc_changed(before, old_node, after, new_node)
        if old_node is not None:
            del old_tree.body[0]
        if new_node is not None:
            del new_tree.body[0]
        checks['remaining_ast_identical'] = ast.dump(old_tree) == ast.dump(new_tree)
        for raw in (before, after):
            compile(raw, path, 'exec', dont_inherit=True, optimize=0)
        checks['compilation'] = True
        checks['ordered_fields'] = _fields_match(header, configuration.get('fields', []))
        checks['required_text'] = all(s in header for s in configuration.get('required_text', []))
        if new_node is not None:
            details['candidate_docstring_lines'] = [new_node.lineno, new_node.end_lineno]
    except (SyntaxError, ValueError, LookupError, RecursionError) as exc:
        checks['compilation'] = False
        details['error'] = type(exc).__name__ + ': ' + str(exc)[:240]
    findings = [name for name, passed in checks.items() if not passed]
    return {'status': 'FAIL' if findings else 'PASS', 'provider': POLICY, **details,
            'checks': checks, 'findings': findings, 'qualification': CONTRACT['qualification']}
