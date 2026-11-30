"""Source-bound UI acquisition through the existing isolated browser owner.

This reads a fixture of the pinned production module. It is neither a live
application observation nor acceptance evidence, and never chooses a repair.
"""
from copy import deepcopy
from hashlib import sha256
import re
from .store import digest

POLICY='SOURCE_BOUND_UI_V1'


def anchors(content, path):
    """Lexical DOM constructor locations, with exact source-read coordinates."""
    if not path.casefold().endswith(('.js','.mjs','.cjs','.jsx','.ts','.tsx','.html','.htm')):return []
    rows=[]
    for number,line in enumerate(content.splitlines(),1):
        for match in re.finditer(r"\bel\(\s*(['\"])(h[1-6]|header|dialog|main|nav|section|button|input|output)\1\s*,\s*\{([^}]{0,500})\}",line):
            attrs=match.group(3)
            found=re.search(r"\bid\s*:\s*(['\"])([^'\"]+)\1",attrs)
            if not found and match.group(2) not in {'header','dialog','h1','h2','h3'}:continue
            offset=max(0,match.start()-120)
            rows.append({'kind':'dom_anchor','tag':match.group(2),'name':found.group(2) if found else match.group(2),
                'line':number,'needle':match.group(0)[:180],
                'read':{'path':path,'start_line':number,'end_line':number,'offset':offset,
                        'limit':min(1200,len(line)-offset)},
                'qualification':'LEXICAL_SOURCE_LOCATION;NOT_RENDERING_OR_BEHAVIOR_PROOF'})
    return sorted(rows,key=lambda row:(row['tag'] not in {'h1','h2','h3'},row['tag'] not in {'header','dialog'},row['line']))


def acquire(state, source):
    """One finite non-effectful read after the real UI source has been pinned."""
    from . import problem_ui_verification as ui
    if (state.get('bound_subject') or {}).get('historical'):return None
    if state.get('perception_policy')!=POLICY or any(
            a.get('kind')=='SOURCE_CHANGES' for a in state.get('artifacts',{}).values()):return None
    paths=[path for path in ui.STUDIO_PATHS if state.get('source_pins',{}).get(path)]
    if ui.STUDIO_PATHS[0] not in paths:return None
    pins={path:state['source_pins'][path] for path in paths};key=digest(pins)
    if key in state.setdefault('perception_attempts',[]):return None
    state['perception_attempts'].append(key)
    baseline={}
    for path,pin in pins.items():
        row=source.read(path)
        if row['sha256']!=pin:raise ValueError('PROBLEM_PERCEPTION_SOURCE_STALE')
        baseline[path]=row['text']
    specification={'surface':{'kind':'STUDIO_COMMUNICATION'},'viewport':{'width':1200,'height':800},
        'cases':[{'id':'source-perception','actions':[{'action':'click','selector':'#communication-devices-button'}],
            'assertions':[{'id':'mounted','selector':'#communication-devices','property':'count','op':'gte','value':{'number':0}}]}]}
    observed=ui.verify({'source_baseline':baseline,'source_pins':[{'path':p,'sha256':pin} for p,pin in pins.items()],
        'candidate_changes':[]},specification)
    surface=observed.get('surface_observation')
    return {'status':'OBSERVED' if type(surface) is dict else 'UNAVAILABLE',
        'source_basis':pins,'surface_observation':deepcopy(surface),
        'source_anchors':{path:anchors(text,path) for path,text in baseline.items()},
        'process_scope':deepcopy(observed.get('process_scope')),'findings':deepcopy(observed.get('findings',[])),
        'qualification':'PINNED_MODULE_FIXTURE_DOM_AFTER_OPEN;READ_ONLY;NOT_LIVE_BACKEND_OR_GOAL_ACCEPTANCE'}


def view(state):
    from .problem_context import child
    from .problem_selection import perception
    selected=perception(state)
    for observed in reversed(state.get('observations',[])):
        if observed['operation']['capability']!='source.perception':continue
        result=observed['result'];basis=result.get('source_basis',{})
        if not basis or any(state.get('source_pins',{}).get(p)!=pin for p,pin in basis.items()):continue
        root=child('/observations',observed['id'])+'/result';surface=result.get('surface_observation') or {}
        rows=[]
        for item in sorted(surface.get('items',[]),key=lambda row:(row.get('tag') not in {'h1','h2','h3'},row.get('tag') not in {'header','dialog'})):
            if item.get('tag') not in {'h1','h2','h3','header','dialog'}:continue
            row={key:deepcopy(item[key]) for key in ('selector','tag','label','visible') if key in item}
            matches=[a for group in result.get('source_anchors',{}).values() for a in group
                if row.get('selector')=='#'+a['name']]
            if len(matches)==1:row['source_read']=deepcopy(matches[0]['read'])
            rows.append(row)
            if len(rows)==4:break
        selected_components=[]
        if selected:
            locators=set((selected.get('ui_locators') or {}).get('selectors',[]))
            selected_components=[{key:deepcopy(item[key]) for key in ('selector','tag','label','visible') if key in item}
                for item in surface.get('items',[]) if item.get('selector') in locators]
        return {**(selected or {}),'status':result['status'],'components':rows,'read':root,
            **({'selected_components':selected_components,'selected_component_measurement':
                'PINNED_FIXTURE_EXACT_LOCATOR' if selected_components else 'UNMEASURED;DECLARED_OBJECT_ONLY'} if selected else {}),
            'basis':'ORIGINAL_PINNED_SOURCE;BEFORE_EDITING;NOT_CURRENT_DRAFT_OR_GOAL_PROOF'}
    return selected
