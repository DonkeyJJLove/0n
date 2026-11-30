"""Exact bounded source windows, including single very long/minified lines.

Coordinates are Python text offsets, not JSON-escaped bytes. Whole-source
hashes remain the source owner's responsibility. Pagination never pretends
that a requested range or a file has been returned in full.
"""

LIMIT = 10000


def select(content, arguments, *, require_end=False):
    lines = content.splitlines(keepends=True)
    total = max(1, len(lines))
    start = arguments.get('start_line', 1)
    end = arguments.get('end_line', min(total, start + 99))
    if (type(start) is not int or type(end) is not int
            or not 1 <= start <= end <= total or require_end and 'end_line' not in arguments):
        raise ValueError('PROBLEM_SOURCE_RANGE: use 1-based existing line numbers; total_lines=' + str(total) +
                         '; use source.search to locate an exact range instead of guessing')
    prefix = sum(map(len, lines[:start - 1]))
    requested = ''.join(lines[start - 1:end])
    explicit_slice = 'offset' in arguments or 'limit' in arguments
    offset = arguments.get('offset', 0)
    limit = arguments.get('limit', LIMIT)
    if (type(offset) is not int or type(limit) is not int or not 0 <= offset <= len(requested)
            or not 1 <= limit <= LIMIT):
        raise ValueError('PROBLEM_SOURCE_SLICE: offset is relative to the selected LINE RANGE, '
                         'not the whole file; start_line=' + str(start) + '; end_line=' + str(end) +
                         '; range_characters=' + str(len(requested)) + '; range_start_offset=' + str(prefix) +
                         '; file_characters=' + str(len(content)) +
                         '; limit must be 1..10000; use source.search matches[].read unchanged')
    # An unspecified end is a page request: prefer complete lines. Explicit
    # oversized ranges are also paged and labelled, rather than rejected.
    if not explicit_slice and len(requested) > LIMIT:
        chosen = []
        for line in lines[start - 1:end]:
            if sum(map(len, chosen)) + len(line) > LIMIT: break
            chosen.append(line)
        if chosen:
            end = start + len(chosen) - 1
            requested = ''.join(chosen)
    selected = requested[offset:offset + limit]
    next_read = None
    if offset + len(selected) < len(requested):
        next_read = {'start_line': start, 'end_line': end, 'offset': offset + len(selected), 'limit': limit}
    elif end < total:
        next_read = {'start_line': end + 1}
    return {'content': selected, 'start_line': start, 'end_line': end,
            'total_lines': len(lines), 'start_offset': prefix + offset,
            'end_offset': prefix + offset + len(selected),
            'selection': {'offset': offset, 'length': len(selected), 'range_characters': len(requested),
                          'range_complete': offset == 0 and len(selected) == len(requested)},
            'file_complete': start == 1 and end == total and offset == 0 and len(selected) == len(requested),
            'next_read': next_read}


def search(content, arguments):
    """A finite literal search, with exact draft character and line coordinates."""
    needle = arguments['needle']; offset = arguments.get('offset', 0)
    if type(needle) is not str or not 1 <= len(needle) <= 200 or '\0' in needle:
        raise ValueError('PROBLEM_SOURCE_SEARCH_NEEDLE')
    if type(offset) is not int or not 0 <= offset <= len(content):
        raise ValueError('PROBLEM_SOURCE_SEARCH_OFFSET')
    from bisect import bisect_right
    line_ends = []; length = 0
    for line in content.splitlines(keepends=True):
        length += len(line); line_ends.append(length)
    matches = []; cursor = offset; next_offset = None
    # Search windows are distinct from full-file proof. At most 4 * 1200
    # literal characters, with pagination; long lines remain addressable.
    while len(matches) < 4:
        at = content.find(needle, cursor)
        if at < 0: break
        first = bisect_right(line_ends, at); last = bisect_right(line_ends, at + len(needle) - 1)
        line_start = line_ends[first - 1] if first else 0
        line_end = line_ends[last] if last < len(line_ends) else len(content)
        lo = max(line_start, at - 400); hi = min(line_end, at + len(needle) + 600)
        start_line, end_line = first + 1, last + 1
        selection = {'path': arguments['path'], 'start_line': start_line, 'end_line': end_line,
                     'offset': lo - line_start, 'limit': hi - lo}
        read = {**selection}
        if arguments.get('artifact_id'): read['artifact_id'] = arguments['artifact_id']
        matches.append({'match_offset': at, 'start_offset':lo,'end_offset':hi,
            'content': content[lo:hi], 'selection': selection, 'read': read})
        cursor = at + len(needle)
    if len(matches) == 4 and content.find(needle, cursor) >= 0: next_offset = cursor
    hints = {}
    if not matches:
        # Exact code searches remain case-sensitive. These literal spellings
        # are navigation choices, not silent matches or object identification.
        # Regex offsets refer to the original text, including Unicode; folded
        # strings can change length and cannot provide source coordinates.
        import re
        variants = []
        for match in re.finditer(re.escape(needle), content[offset:], re.IGNORECASE):
            at = offset + match.start(); end = offset + match.end()
            first = bisect_right(line_ends, at); last = bisect_right(line_ends, end - 1)
            line_start = line_ends[first - 1] if first else 0
            lo = max(line_start, at - 240)
            read = {'path': arguments['path'], 'start_line': first + 1, 'end_line': last + 1,
                    'offset': lo - line_start, 'limit': min(1200, end - lo + 240)}
            if arguments.get('artifact_id'): read['artifact_id'] = arguments['artifact_id']
            variants.append({'literal': content[at:end], 'match_offset': at, 'read': read})
            if len(variants) == 4: break
        if variants:
            hints['case_variants'] = {'items': variants,
                'qualification': 'CASE_VARIANT_NAVIGATION_ONLY;EXACT_MATCHES_EMPTY;READ_ACTUAL_SOURCE_BEFORE_IDENTITY_INFERENCE'}
    return {'needle': needle, 'matches': matches, 'next_offset': next_offset, **hints,
            'total_lines': max(1, len(content.splitlines())), 'characters': len(content),
            'scope': 'LITERAL_MATCH_WINDOWS;ABSENCE_ONLY_FOR_THIS_NEEDLE_IN_THIS_SOURCE'}
