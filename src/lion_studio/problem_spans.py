"""Owner-bound edit coordinates for small proposal models.

The model emits replacement text once. It selects captured span ids instead
of copying old text, inventing hashes or resolving repeated anchors. Only an
exact current source capture can resolve these ids. This module never writes.
"""
from .store import digest

POLICY = 'OWNER_BOUND_SOURCE_SPANS_V1'
SPAN_CHARACTERS = 900
REPLACE_CHARACTERS = 1800
NEW_CHARACTERS = 4000
SINGLE_POLICY = 'OWNER_BOUND_SINGLE_SOURCE_SPAN_V1'
LITERAL_POLICY = 'OWNER_BOUND_CAPTURED_LITERAL_V2'
UNIT_POLICY = 'OWNER_BOUND_REPLACEMENT_UNITS_V1'


class SpanBindingError(ValueError):
    """Location facts for model repair, never an automatically rebound edit."""
    def __init__(self, reason, diagnostic):
        super().__init__(reason)
        self.diagnostic = diagnostic


def literal_schema(files):
    """An exact selected file/window plus a literal; no guessed span number.

    Scope is the captured window, not the repository or an arbitrary whole
    file. The owner resolves exactly one occurrence and refuses ambiguity.
    """
    return {'type':'object','properties':{
        'edits':{'type':'array','maxItems':4,'items':{'type':'object','properties':{
            'file':{'type':'integer','enum':list(range(len(files)))},
            'match':{'type':'string','maxLength':240},
            'end_match':{'type':'string','minLength':1,'maxLength':240},
            'replacement':{'type':'string','maxLength':NEW_CHARACTERS}},
            'required':['file','match','replacement'],'additionalProperties':False}},
        'needs':{'type':'array','maxItems':4,'items':{
            'type':'string','minLength':1,'maxLength':400}}},
        'required':['edits','needs'],'additionalProperties':False}


def resolve_literal(value, files):
    from .communication_contracts import validate
    validate(value,literal_schema(files),'captured_patch')
    replacements={}
    for edit in value['edits']:
        index=edit['file']
        if type(index) is not int or not 0<=index<len(files):
            raise ValueError('PROBLEM_LITERAL_SOURCE_INDEX')
        row=files[index];match=edit['match'];text=edit['replacement']
        if '\0' in match or '\0' in text:raise ValueError('PROBLEM_LITERAL_NUL')
        content=row['content'];start=row['start_offset']
        if not match:
            if not row.get('new_file') or content or start!=0:
                raise ValueError('PROBLEM_LITERAL_EMPTY_MATCH_REQUIRES_NEW_EMPTY_FILE')
            end=start
        else:
            count=content.count(match)
            if count!=1:
                offsets=[];cursor=0
                while len(offsets)<8:
                    at=content.find(match,cursor)
                    if at<0:break
                    offsets.append(row['start_offset']+at);cursor=at+len(match)
                raise SpanBindingError('PROBLEM_LITERAL_MATCH_NOT_UNIQUE_OR_ABSENT',{
                    'selected_file':index,'path':row['path'],'selected_occurrences':count,
                    'match_characters':len(match),'rejected_match':match,'captured_match_offsets':offsets,
                    'qualification':'EXACT_CAPTURED_LOCATIONS_ONLY;NO_PATCH_ADOPTED;SELECT_MORE_LITERAL_CONTEXT_OR_A_NARROWER_WINDOW'})
            start+=content.index(match);end=start+len(match)
        if 'end_match' in edit:
            boundary=edit['end_match']
            if not match or '\0' in boundary or content.count(boundary)!=1:
                # Keep the rejection exact, but expose the actual failed
                # selection. A generic error made the coordinator reread
                # unrelated metadata and repeat the same ambiguous endpoint.
                offsets=[];cursor=0
                while boundary and len(offsets)<8:
                    at=content.find(boundary,cursor)
                    if at<0:break
                    offsets.append(row['start_offset']+at);cursor=at+len(boundary)
                raise SpanBindingError('PROBLEM_LITERAL_END_MATCH_REQUIRES_UNIQUE_CAPTURED_BOUNDARY',{
                    'selected_file':index,'path':row['path'],
                    'match':match,'match_start_offset':start,'match_end_offset':end,
                    'end_match':boundary,'selected_end_occurrences':content.count(boundary),
                    'captured_end_offsets':offsets,
                    'next':'OMIT_END_MATCH_TO_REPLACE_ONLY_MATCH_OR_SELECT_A_UNIQUE_FOLLOWING_BOUNDARY',
                    'qualification':'EXACT_CAPTURED_LOCATIONS_ONLY;NO_PATCH_ADOPTED'})
            stop=row['start_offset']+content.index(boundary)
            diagnostic={'selected_file':index,'path':row['path'],
                'match_start_offset':start,'match_end_offset':end,'end_match_start_offset':stop,
                'span_characters':stop-start,'max_span_characters':REPLACE_CHARACTERS,
                'qualification':'EXACT_CAPTURED_POSITIONS;NO_PATCH_ADOPTED'}
            if stop<end:
                raise SpanBindingError('PROBLEM_LITERAL_END_MATCH_RANGE: exclusive boundary precedes the matched literal end',
                    {**diagnostic,'kind':'END_BOUNDARY_PRECEDES_MATCH_END'})
            if stop-start>REPLACE_CHARACTERS:
                raise SpanBindingError('PROBLEM_LITERAL_END_MATCH_RANGE: at most 1800 captured characters before exclusive boundary',
                    {**diagnostic,'kind':'REPLACEMENT_SPAN_TOO_LARGE'})
            end=stop
        old=content[start-row['start_offset']:end-row['start_offset']]
        if old==text:continue
        if any(start<hi and lo<end or start==end==lo==hi
                for lo,hi,_ in replacements.get(row['path'],[])):
            raise ValueError('PROBLEM_LITERAL_OVERLAP')
        replacements.setdefault(row['path'],[]).append((start,end,text))
    return replacements,{'policy':LITERAL_POLICY,'captured_files_digest':digest(files),
        'raw_output_digest':digest(value),'authority_effect':'NONE',
        'qualification':'EXACT_LITERAL_WITHIN_EXPLICITLY_CAPTURED_INPUT;NO_REBASE_OR_SOURCE_WRITE_OR_GOAL_PROOF'}


LITERAL_INSTRUCTION=(
    'Implement ONE bounded DATA.task on the exact current DATA.files. '
    'DATA.work_obligation is the parent work; DATA.task is only a tactic inside it, not permission to solve sibling work. '
    'If the tactic conflicts with that scope or requires an absent file, report the concrete needs instead of an unrelated edit. '
    'Return JSON {edits:[{file:0,match:"exact literal",replacement:"complete new text"}],needs:[string]}. '
    'file is source_index. match<=240 characters must occur exactly once INSIDE that captured content; '
    'Without end_match ONLY match is replaced, never the rest of its function/block. '
    'Omit end_match when match already contains the entire text to replace. '
    'For a complete block, end_match is a unique literal AFTER the block: replace from match start to end_match start, '
    'preserving end_match and all other text; range<=1800 captured characters. Do not supply span ids or hashes. '
    'Use a longer exact literal or request a narrower input if it is ambiguous. Empty match is only for a new empty file. '
    'At most 4 edits, replacement<=4000 characters each; preserve complete syntax. '
    'PRIMARY_GOAL and DATA.work_obligation constrain the task. The original_delta compares the pinned ORIGINAL '
    'with the current draft; do not repeat an existing change. Existing correct behavior must survive. '
    'If required code is absent from the input, return edits=[] and needs naming that exact missing input. '
    'If THIS scoped work is already implemented, use DATA.no_change_reply exactly. '
    'needs contains only missing inputs, never no-delta explanations or pending tests/review/sibling work. '
    'Use the actual supplied identifiers; invented CSS classes have no effect without matching UI code. '
    'Descriptions and CSS cursors do not implement event handling. Never claim tools, writes, tests, proof or authority.')

LITERAL_SAAS_INSTRUCTION='Implement one task under PRIMARY_GOAL, work_obligation and criteria. JSON {edits:[{file:0,match:string,replacement:string}],needs:[string]}; obey reply_limits. file=source_index. match unique in captured code: ONLY it changes. Optional end_match is a unique literal AFTER a block: replace [match start,end_match start), <=1800 chars; keep end_match. Empty match only new empty file, no end_match. Preserve syntax/behavior. refs literal; indexes unread. Missing input/conflicting scope: edits=[], short specific needs; no guessing, status/tests/review/sibling needs. Critic blockers remain. Already done: no_change_reply. No tool/write/test/proof/authority claims.'


def compact_table(files):
    """All captured source bytes once; coordinates remain owner-bound."""
    spans=table(files)
    columns=['id','source_index','start_offset','end_offset','text']
    return {'columns':columns,'rows':[[row[key] for key in columns] for row in spans],
        'source_paths':[row['path'] for row in files], 'table_digest':digest(spans)}


def unit_schema(view):
    """Replace an exact captured unit; no copied anchors or invented ranges."""
    value=single_schema(view)
    edit=value['properties']['edits']['items']
    edit['properties']['unit']=edit['properties'].pop('span')
    edit['properties'].pop('match')
    edit['required']=['unit','replacement']
    return value


def resolve_units(value, files):
    from .communication_contracts import validate
    validate(value,unit_schema(compact_table(files)),'replacement_units')
    lowered={'edits':[{'span':row['unit'],'match':'','replacement':row['replacement']}
        for row in value['edits']], 'needs':value['needs']}
    resolved,receipt=resolve_single(lowered,files)
    receipt.update(policy=UNIT_POLICY,raw_output_digest=digest(value))
    return resolved,receipt


UNIT_INSTRUCTION=(
    'Implement ONE bounded DATA.task under PRIMARY_GOAL, criteria and work_obligation. '
    'Return JSON {edits:[{unit:integer,replacement:string}],needs:[string]}. '
    'DATA.edit_units rows contain ALL captured source text once; columns name each cell. '
    'unit is that row id. replacement replaces the COMPLETE row, including unchanged text that must survive. '
    'Never copy a match/end_match or invent coordinates. At most 4 edits; replacement<=4000 characters each. '
    'Choose only units needed for this step; preserve complete syntax, other units and existing behavior. '
    'This is a NEW proposal after a rejected/truncated attempt; rejected output was not applied. '
    'The parent work may require further steps and checks; a small patch does not complete it. '
    'Explicit refs are literal inputs; indexes are unread. Missing needed code: edits=[], concrete needs. '
    'Already implemented: no_change_reply. No tools, writes, test, proof or authority claims.')

UNIT_SAAS_INSTRUCTION=(
    'Implement one DATA.task under FULL PRIMARY_GOAL, criteria and work_obligation. '
    'JSON {edits:[{unit:integer,replacement:string}],needs:[string]}; obey reply_limits. '
    'edit_units columns name row cells; unit=row id. Replace the COMPLETE row, retaining unchanged text. '
    'No match/end_match or invented coordinates. Preserve syntax, other units and behavior. '
    'Rejected output was not applied; this new step does not complete the parent work. '
    'refs literal, indexes unread. Missing needed code: edits=[], specific needs. Already done: no_change_reply. '
    'No tools, writes, test, proof or authority claims.')


def single_schema(view):
    ids=[row[0] for row in view['rows']]
    if not ids or ids!=list(range(len(ids))):raise ValueError('PROBLEM_SPAN_TABLE_INDICES')
    return {'type':'object','properties':{
        'edits':{'type':'array','maxItems':4,'items':{'type':'object','properties':{
            'span':{'type':'integer','enum':ids},'match':{'type':'string','maxLength':240},
            'replacement':{'type':'string','maxLength':NEW_CHARACTERS}},
            'required':['span','match','replacement'],'additionalProperties':False}},
        'needs':{'type':'array','maxItems':4,'items':{'type':'string','minLength':1,'maxLength':400}}},
        'required':['edits','needs'],'additionalProperties':False}


def resolve_single(value, files):
    if type(value) is not dict or set(value)!={'edits','needs'} or type(value['edits']) is not list:
        raise ValueError('PROBLEM_SINGLE_SPAN_FIELDS')
    lowered=[]
    for edit in value['edits']:
        if type(edit) is not dict or set(edit)!={'span','match','replacement'} or type(edit['span']) is not int:
            raise ValueError('PROBLEM_SINGLE_SPAN_EDIT_FIELDS')
        lowered.append({'start_span':edit['span'],'end_span':edit['span'],
            'match':edit['match'],'replacement':edit['replacement']})
    spans, receipt=resolve({'edits':lowered,'needs':value['needs']}, files)
    receipt.update(policy=SINGLE_POLICY,raw_output_digest=digest(value))
    return spans,receipt


SINGLE_INSTRUCTION = (
    'Implement ONE bounded DATA.task on the captured source. DATA.edit_spans.columns names each row cell; '
    'source_index refers to DATA.files. Return JSON {edits:[{span:integer,match:string,replacement:string}],needs:[string]}. '
    'span is one captured row id. Use a literal match<=240 characters unique INSIDE that row; only it is replaced. '
    'Empty match replaces that whole row: preserve its unchanged text in replacement. '
    'At most 4 edits, replacement<=4000 characters each. Never invent source coordinates. '
    'Goal, criteria and work_obligation constrain this step. Relative changes refer to the pinned original; '
    'source_workspace.original_delta shows prior changes. Never repeat an already completed transform. '
    'Missing code requires needs with the concrete missing input and no guessed edit. '
    'Existing correct behavior must survive. No tools, writes, test claims, proof or authority.')


def table(files):
    result = []
    for index, row in enumerate(files):
        content = row['content']; start = 0
        while start < len(content) or not content and start == 0:
            end = min(len(content), start + SPAN_CHARACTERS)
            if end < len(content):
                boundary = content.rfind('\n', start, end)
                if boundary >= start + SPAN_CHARACTERS // 2: end = boundary + 1
            result.append({'id': len(result), 'source_index': index, 'path': row['path'],
                'start_offset': row['start_offset'] + start, 'end_offset': row['start_offset'] + end,
                'text': content[start:end]})
            if end == len(content): break
            start = end
    return result


def schema(spans):
    if not spans: raise ValueError('PROBLEM_SPAN_TABLE_EMPTY')
    choices = []
    for row in spans:
        ends = [end['id'] for end in spans[row['id']:]
            if end['source_index'] == row['source_index'] and 0 <= end['end_offset'] - row['start_offset'] <= REPLACE_CHARACTERS]
        choices.append({'type':'object','properties':{
            'start_span': {'type':'integer','enum':[row['id']]},
            'end_span': {'type':'integer','enum':ends},
            'match': {'type':'string','maxLength':240},
            'replacement': {'type':'string','maxLength':NEW_CHARACTERS}},
            'required':['start_span','end_span','match','replacement'],'additionalProperties':False})
    return {'type':'object','properties':{
        'edits': {'type':'array','maxItems':4,'items':{'oneOf':choices}},
        'needs': {'type':'array','maxItems':4,'items':{'type':'string','minLength':1,'maxLength':400}}},
        'required':['edits','needs'],'additionalProperties':False}


def resolve(value, files):
    if (type(value) is not dict or set(value) != {'edits','needs'}
            or type(value['edits']) is not list or len(value['edits']) > 4
            or type(value['needs']) is not list or len(value['needs']) > 4
            or any(type(n) is not str or not n.strip() or len(n)>400 or '\0' in n for n in value['needs'])):
        raise ValueError('PROBLEM_SPAN_OUTPUT_FIELDS')
    spans = table(files); replacements = {}
    for edit in value['edits']:
        if (type(edit) is not dict or not {'start_span','end_span','replacement'} <= set(edit)
                or set(edit) - {'start_span','end_span','match','replacement'}):
            raise ValueError('PROBLEM_SPAN_EDIT_FIELDS')
        lo, hi, text = edit['start_span'], edit['end_span'], edit['replacement']
        if type(lo) is not int or type(hi) is not int or not 0 <= lo <= hi < len(spans):
            raise ValueError('PROBLEM_SPAN_INDEX')
        a, b = spans[lo], spans[hi]
        if a['source_index'] != b['source_index'] or b['end_offset'] - a['start_offset'] > REPLACE_CHARACTERS:
            raise ValueError('PROBLEM_SPAN_RANGE')
        if type(text) is not str or len(text) > NEW_CHARACTERS or '\0' in text:
            raise ValueError('PROBLEM_SPAN_REPLACEMENT_SIZE')
        old = ''.join(s['text'] for s in spans[lo:hi+1])
        start, end = a['start_offset'], b['end_offset']; key = a['path']
        match = edit.get('match','')
        if type(match) is not str or len(match)>240 or '\0' in match: raise ValueError('PROBLEM_SPAN_MATCH_SIZE')
        if match:
            if old.count(match) != 1:
                raise SpanBindingError('PROBLEM_SPAN_MATCH_NOT_UNIQUE_OR_ABSENT', {
                    'selected_span_ids': [lo, hi], 'selected_occurrences': old.count(match),
                    'match_characters': len(match),
                    'unique_match_span_ids': [row['id'] for row in spans if row['text'].count(match) == 1],
                    'span_table_digest': digest(spans),
                    'qualification': 'CAPTURED_LOCATION_FACTS_ONLY;NO_EDIT_ADOPTED;MODEL_MUST_PROPOSE_AGAIN'})
            start += old.index(match); end = start + len(match); old = match
        if old == text: continue
        if any(start < y and x < end or start == end == x == y for x,y,_ in replacements.get(key, [])):
            raise ValueError('PROBLEM_SPAN_OVERLAP')
        replacements.setdefault(key, []).append((start,end,text))
    return replacements, {'policy':POLICY,'span_table_digest':digest(spans),
        'raw_output_digest':digest(value),'authority_effect':'NONE',
        'qualification':'EXACT_CAPTURED_COORDINATES;NOT_SOURCE_WRITE_OR_GOAL_PROOF'}


INSTRUCTION = ('Implement ONE bounded DATA.task in the current captured edit_spans. '
    'If DATA.work_obligation is present, it binds the parent work and editable files; DATA.task is a tactic inside that scope. '
    'A conflicting tactic or missing required file needs a concrete needs entry, never an unrelated edit. '
    'Return only JSON {"edits":[{"start_span":0,"end_span":0,"match":"exact small literal","replacement":"new literal"}],"needs":[]}. '
    'Prefer a nonempty match of at most 240 characters, unique INSIDE the selected inclusive span range. '
    'Only that literal is replaced; the application preserves every other character, including line endings and long comments. '
    'For inserting a complete block you may use match="" to replace the entire span range, preserving its unchanged text in replacement. '
    'Prefer one span, never rewrite a whole file. '
    'At most 4 edits, 1800 captured characters per range, 4000 replacement characters per edit. '
    'Write source text once, not old_text/new_text. Use exactly the ids present in DATA.edit_spans. '
    'DATA.goal constrains the whole result, DATA.task selects this step. Relative changes refer to the pinned ORIGINAL before this mission, '
    'not to the last draft; source_workspace.original_delta records both sides. Never repeat a completed transformation. '
    'If this task is already implemented return edits=[] and needs=[]. If necessary code is missing, return edits=[] '
    'and needs with the specific missing input; do not invent classes or pretend CSS implements events. '
    'Existing correct behavior must survive. No tools, file writes or test execution. This is a proposal, not proof.')
