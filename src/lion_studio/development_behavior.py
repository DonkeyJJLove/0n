"""Versioned, bounded launcher behavior checks; no general source execution.

V1 observations remain byte-for-byte reproducible through the legacy adapter.
V2 validates a small Python grammar before evaluating only the main guard with
fixed clocks, argv, exceptions and captured output. No Studio imports or tools.
"""
import ast
import math
import re
from types import SimpleNamespace
from .store import digest
from . import development_behavior_legacy as legacy

POLICY='LAUNCHER_STATS_STUB_CASES_V2'
REPAIR_POLICY='FINITE_REVIEW_REPAIR_V2'
CONTRACT={'policy':POLICY,'path':'run_studio.py','scope':'main guard only; preserve argv and original exception identity',
    'format':'one newline-terminated line: duration_seconds=<elapsed> outcome=SUCCESS|FAILED|INTERRUPTED',
    'cases':['return','SystemExit(None/0/1/2/message)','KeyboardInterrupt','Exception','argv override'],
    'exit_status':'None/0 are SUCCESS; all other SystemExit codes are FAILED; propagate the same exception',
    'supported':'time.monotonic/perf_counter or direct imports; local assignments, try/except/finally, if, raise, in/not in, f-strings, argv slicing; main, print, round, float, str and standard exception constructors',
    'clock':'same clock before/after main; finite nonnegative elapsed must be measured, not hardcoded',
    'limits':'no loops, definitions, other imports/calls or writes; unsupported=UNAVAILABLE; stubs only'}


def applicable(description,paths):
    return legacy.applicable(description,paths)


class UnavailableCheck(ValueError):
    def __init__(self,reason,node=None):
        super().__init__(reason);self.line=getattr(node,'lineno',None);self.column=getattr(node,'col_offset',None)


def _is_guard(node):
    if not isinstance(node,ast.If) or node.orelse:return False
    t=node.test
    if not isinstance(t,ast.Compare) or len(t.ops)!=1 or not isinstance(t.ops[0],ast.Eq) or len(t.comparators)!=1:return False
    def pair(a,b):return isinstance(a,ast.Name) and a.id=='__name__' and isinstance(b,ast.Constant) and b.value=='__main__'
    return pair(t.left,t.comparators[0]) or pair(t.comparators[0],t.left)


def _guard(tree):
    guards=[n for n in tree.body if _is_guard(n)]
    if len(guards)!=1:raise UnavailableCheck('exactly one supported __main__ guard is required')
    return guards[0]


def supports_baseline(text):
    """Recognize the pinned entrypoint shape; no source is evaluated here."""
    try:_guard(ast.parse(text));return True
    except (SyntaxError,UnavailableCheck):return False


def _time_import(node):
    if isinstance(node,ast.Import) and len(node.names)==1 and node.names[0].name=='time':
        return {node.names[0].asname or 'time':'MODULE'}
    if isinstance(node,ast.ImportFrom) and node.module=='time' and not node.level and node.names and all(a.name in {'monotonic','perf_counter'} for a in node.names):
        return {a.asname or a.name:a.name for a in node.names}
    return None


_CAPABILITIES={'main','print','sys','time','monotonic','perf_counter','round','float','str','SystemExit','KeyboardInterrupt','Exception','RuntimeError'}
_NUMBERS=(int,float)


def _compiled(before,after):
    if len(after.encode())>32768:raise UnavailableCheck('launcher checker source budget exceeded')
    old,new=ast.parse(before),ast.parse(after);oldguard,guard=_guard(old),_guard(new)
    def outer(tree,g):
        return ast.dump(ast.Module(body=[n for n in tree.body if n is not g and not _time_import(n)],type_ignores=[]))
    if outer(old,oldguard)!=outer(new,guard):raise UnavailableCheck('changes outside main guard require another trusted checker',guard)
    aliases={'time':'MODULE','monotonic':'monotonic','perf_counter':'perf_counter'}
    for node in new.body:
        if _time_import(node):aliases.update(_time_import(node))
    module=ast.Module(body=guard.body,type_ignores=[]);nodes=list(ast.walk(module))
    if len(nodes)>1000:raise UnavailableCheck('launcher AST budget exceeded',guard)
    for node in nodes:
        imported=_time_import(node)
        if imported:aliases.update(imported)
    protected=_CAPABILITIES|set(aliases)
    allowed=(ast.Module,ast.Assign,ast.Expr,ast.Try,ast.ExceptHandler,ast.Raise,ast.If,ast.Pass,
        ast.Import,ast.ImportFrom,ast.alias,ast.Name,ast.Load,ast.Store,ast.Constant,ast.Call,ast.keyword,
        ast.Attribute,ast.List,ast.Tuple,ast.Starred,ast.Subscript,ast.Slice,ast.UnaryOp,ast.USub,ast.UAdd,ast.Not,
        ast.BinOp,ast.Add,ast.Sub,ast.Mult,ast.Div,ast.FloorDiv,ast.Mod,ast.Compare,ast.Eq,ast.NotEq,ast.Is,ast.IsNot,
        ast.In,ast.NotIn,ast.Lt,ast.LtE,ast.Gt,ast.GtE,ast.BoolOp,ast.Or,ast.And,ast.IfExp,ast.JoinedStr,ast.FormattedValue)
    handlers={n.name for n in nodes if isinstance(n,ast.ExceptHandler) and n.name}
    for node in nodes:
        if not isinstance(node,allowed):raise UnavailableCheck('unsupported AST: '+type(node).__name__,node)
        if isinstance(node,ast.Name) and (node.id.startswith('__') or node.id.startswith('_lion_')):raise UnavailableCheck('reserved name',node)
        if isinstance(node,ast.Constant):
            if type(node.value) not in (str,int,float,bool,type(None)) or isinstance(node.value,str) and len(node.value)>2048 or type(node.value) in _NUMBERS and (abs(node.value)>1e9 or not math.isfinite(node.value)):raise UnavailableCheck('literal budget or type',node)
        if isinstance(node,ast.Assign) and any(not isinstance(t,ast.Name) or t.id in protected or t.id.startswith('_lion_') for t in node.targets):raise UnavailableCheck('only unreserved local assignment targets are supported',node)
        if isinstance(node,ast.ExceptHandler) and node.name and node.name in protected:raise UnavailableCheck('exception alias shadows a capability',node)
        if isinstance(node,(ast.Import,ast.ImportFrom)) and not _time_import(node):raise UnavailableCheck('only monotonic/perf_counter time imports are supported',node)
        if isinstance(node,ast.Attribute):
            if not isinstance(node.value,ast.Name) or not ((node.value.id=='sys' and node.attr=='argv') or
                    (aliases.get(node.value.id)=='MODULE' and node.attr in {'monotonic','perf_counter'}) or
                    (node.value.id in handlers and node.attr=='code')):raise UnavailableCheck('unsupported attribute access',node)
        if isinstance(node,ast.Call):
            name=node.func.id if isinstance(node.func,ast.Name) else None
            clock=isinstance(node.func,ast.Attribute) and isinstance(node.func.value,ast.Name) and aliases.get(node.func.value.id)=='MODULE' and node.func.attr in {'monotonic','perf_counter'}
            if name not in _CAPABILITIES|{n for n,v in aliases.items() if v!='MODULE'} or name in {'sys','time'}:
                if not clock:raise UnavailableCheck('unsupported call target; use supported clocks and bounded calls in contract',node)
            if node.keywords and (name!='print' or any(k.arg not in {'sep','end','flush'} for k in node.keywords)):raise UnavailableCheck('unsupported call keywords',node)
            if len(node.args)>20:raise UnavailableCheck('call argument budget',node)
        if isinstance(node,ast.FormattedValue) and node.format_spec:
            if not isinstance(node.format_spec,ast.JoinedStr) or not all(isinstance(v,ast.Constant) and isinstance(v.value,str) for v in node.format_spec.values):raise UnavailableCheck('dynamic formatting requires another checker',node)
            spec=''.join(v.value for v in node.format_spec.values)
            match=re.fullmatch(r'(?:(\d{1,2}))?(?:\.(\d{1,2}))?[fFgGeEd]?',spec)
            if not match or int(match[1] or 0)>64 or int(match[2] or 0)>12:raise UnavailableCheck('format width/precision budget',node)
    class Restricted(ast.NodeTransformer):
        def visit_Import(self,node):return ast.copy_location(ast.Pass(),node)
        def visit_ImportFrom(self,node):return ast.copy_location(ast.Pass(),node)
        def visit_Assign(self,node):
            self.generic_visit(node);node.value=ast.copy_location(ast.Call(func=ast.Name(id='_lion_bound',ctx=ast.Load()),args=[node.value],keywords=[]),node.value);return node
        def visit_List(self,node):
            self.generic_visit(node);return ast.copy_location(ast.Call(func=ast.Name(id='_lion_bound',ctx=ast.Load()),args=[node],keywords=[]),node)
        def visit_Tuple(self,node):
            self.generic_visit(node);return ast.copy_location(ast.Call(func=ast.Name(id='_lion_bound',ctx=ast.Load()),args=[node],keywords=[]),node)
        def visit_FormattedValue(self,node):
            self.generic_visit(node);node.value=ast.copy_location(ast.Call(func=ast.Name(id='_lion_bound',ctx=ast.Load()),args=[node.value],keywords=[]),node.value);return node
        def visit_BinOp(self,node):
            self.generic_visit(node)
            return ast.copy_location(ast.Call(func=ast.Name(id='_lion_binary',ctx=ast.Load()),args=[ast.Constant(type(node.op).__name__),node.left,node.right,ast.Constant(node.lineno)],keywords=[]),node)
    return compile(ast.fix_missing_locations(Restricted().visit(module)),'<launcher-v2>','exec'),aliases


def _validated(before,after):
    return _compiled(before,after)[0]


def _bound(value):
    remaining=[192]
    def walk(item,depth):
        remaining[0]-=1
        if remaining[0]<0 or depth>8:raise UnavailableCheck('value depth/size budget')
        if type(item) in (list,tuple):
            if len(item)>64:raise UnavailableCheck('container budget')
            for child in item:walk(child,depth+1)
        elif isinstance(item,BaseException):
            for child in item.args:walk(child,depth+1)
        elif isinstance(item,str) and len(item)>4096:raise UnavailableCheck('text budget')
        elif type(item) in _NUMBERS and (abs(item)>1e12 or not math.isfinite(item)):raise UnavailableCheck('numeric value budget')
    walk(value,0);return value


def _binary(op,left,right,line):
    def fail(reason):
        error=UnavailableCheck(reason);error.line=line;raise error
    if op=='Add' and type(left) is type(right) and type(left) in (str,list,tuple):
        if len(left)+len(right)>(4096 if isinstance(left,str) else 64):fail('sequence operation budget')
        return left+right
    if op=='Mult' and (type(left) in (str,list,tuple) and type(right) is int or type(right) in (str,list,tuple) and type(left) is int):
        seq,count=(left,right) if type(right) is int else (right,left)
        if len(seq)*max(0,count)>(4096 if isinstance(seq,str) else 64):fail('sequence repetition budget')
        return seq*count
    if type(left) not in _NUMBERS or type(right) not in _NUMBERS:raise TypeError('unsupported operand types')
    if abs(left)>1e12 or abs(right)>1e12:fail('numeric operation budget')
    result={'Add':lambda:left+right,'Sub':lambda:left-right,'Mult':lambda:left*right,'Div':lambda:left/right,
        'FloorDiv':lambda:left//right,'Mod':lambda:left%right}[op]()
    if abs(result)>1e12 or not math.isfinite(result):fail('numeric result budget')
    return result


def _exception(error,expected=None):
    if error is None:return None
    result={'type':type(error).__name__,'same_instance':error is expected}
    if isinstance(error,SystemExit):result['code']=error.code
    elif error.args:result['message']=str(error)[:160]
    return result


def _exercise(code,aliases,argv,exception,elapsed):
    calls=[];clock_reads=[];output=[];state={'finished':False};caught=None
    def clock(name):
        value=1000.0+(elapsed if state['finished'] else 0.0)
        if len(clock_reads)>=32:raise UnavailableCheck('clock read budget')
        clock_reads.append({'clock':name,'value':value,'when':'after_main' if state['finished'] else 'before_main'})
        return value
    def main(args):
        calls.append(args);state['finished']=True
        if len(calls)>2:raise UnavailableCheck('main call budget')
        if exception is not None:raise exception
    def emit(*parts,sep=' ',end='\n',flush=False):
        if not isinstance(sep,str) or not isinstance(end,str) or len(sep)>16 or len(end)>16:raise UnavailableCheck('print option budget')
        text=sep.join(str(_bound(x)) for x in parts)+end
        if sum(map(len,output))+len(text)>4096:raise UnavailableCheck('output budget')
        output.append(text)
    def bounded_str(value=''):
        return _bound(str(_bound(value)))
    def bounded_float(value=0):
        return _bound(float(_bound(value)))
    def bounded_round(number,ndigits=0):
        if type(ndigits) is not int or not -12<=ndigits<=12:raise UnavailableCheck('round precision budget')
        return _bound(round(_bound(number),ndigits))
    env={'__builtins__':{},'main':main,'print':emit,'sys':SimpleNamespace(argv=list(argv)),
        'Exception':Exception,'SystemExit':SystemExit,'KeyboardInterrupt':KeyboardInterrupt,'RuntimeError':RuntimeError,
        'round':bounded_round,'float':bounded_float,'str':bounded_str,'_lion_binary':_binary,'_lion_bound':_bound}
    for name,kind in aliases.items():
        env[name]=SimpleNamespace(monotonic=lambda:clock('monotonic'),perf_counter=lambda:clock('perf_counter')) if kind=='MODULE' else (lambda kind=kind:clock(kind))
    line=None
    if exception is not None:exception.__traceback__=None
    try:exec(code,env,env)
    except BaseException as error:
        caught=error
        tb=error.__traceback__
        while tb:
            if tb.tb_frame.f_code.co_filename=='<launcher-v2>':line=tb.tb_lineno
            tb=tb.tb_next
        if isinstance(error,UnavailableCheck):line=error.line or line
    return {'calls':calls,'clock':clock_reads,'stdout':''.join(output),'error':caught,'line':line}


def verify_behavior(run):
    if (run.get('selected_behavior_contract') or {}).get('policy') == 'CAD_UI_NATIVE_BROWSER_V1':
        from .development_cad_verification import verify
        return verify(run)
    # Unlabelled historical direct checks keep their original interpretation.
    if run.get('repair_policy')!=REPAIR_POLICY:return legacy.verify_behavior(run)
    changes=run.get('candidate_changes',[]);baseline=run.get('source_baseline',{})
    paths=set(baseline)|{c['path'] for c in changes}
    declared=run.get('selected_behavior_contract') or (run.get('planning_data') or {}).get('trusted_behavior_contract') or run.get('trusted_behavior_contract')
    result={'policy':POLICY,'status':'NOT_RUN','cases':[],'findings':[],'candidate_digest':digest(changes),'qualification':'NO_GENERAL_BEHAVIORAL_RUNNER','required':False}
    # Required acceptance checks belong to the declared/pinned scope. Omitting
    # or reverting a launcher change cannot downgrade its check to NOT_RUN.
    # A filename used only as an import facade is not a process main launcher.
    recognized=(run.get('plan_requirements_policy') != 'STAGED_PLAN_REQUIREMENTS_V1'
        and applicable(run['description'],paths) and supports_baseline(baseline.get('run_studio.py','')))
    if not declared and not recognized:return result
    result.update(qualification='RESTRICTED_AST_STUBS;NO_REAL_IMPORTS_OR_APPLICATION_EXECUTION',contract=CONTRACT,required=True)
    if 'run_studio.py' not in baseline:
        result.update(status='UNAVAILABLE',findings=['Required launcher checker lacks the pinned run_studio.py baseline']);return result
    before=baseline['run_studio.py'];after=next((c['content'] for c in changes if c['path']=='run_studio.py'),before)
    try:code,aliases=_compiled(before,after);original,original_aliases=_compiled(before,before)
    except SyntaxError as error:
        result.update(status='FAIL',findings=['Syntax error in launcher: '+str(error)],location={'line':error.lineno,'column':error.offset});return result
    except UnavailableCheck as error:
        result.update(status='UNAVAILABLE',findings=['Checker unavailable: '+str(error)],location={'line':error.line,'column':error.column});return result
    specs=[('normal return',None,'SUCCESS'),('SystemExit(None)',SystemExit(None),'SUCCESS'),('SystemExit(0)',SystemExit(0),'SUCCESS'),
        ('SystemExit(1)',SystemExit(1),'FAILED'),('SystemExit(2)',SystemExit(2),'FAILED'),('SystemExit(message)',SystemExit('CONTROLLED_EXIT_ERROR'),'FAILED'),('KeyboardInterrupt',KeyboardInterrupt(),'INTERRUPTED'),('Exception',RuntimeError('CONTROLLED_LAUNCHER_ERROR'),'FAILED'),('argv override',None,'SUCCESS')]
    for index,(name,exception,outcome) in enumerate(specs):
        argv=['run_studio.py','--fixture'] if name!='argv override' else ['run_studio.py','--port','18766','--fixture']
        elapsed=(index+1)*.25
        baseline=_exercise(original,original_aliases,argv,exception,elapsed)
        if isinstance(baseline['error'],UnavailableCheck) or len(baseline['calls'])!=1:
            result.update(status='UNAVAILABLE',findings=['Original main arguments cannot be resolved by restricted checker']);return result
        observed=_exercise(code,aliases,argv,exception,elapsed);error=observed['error'];stdout=observed['stdout'];lines=stdout.splitlines()
        match=re.fullmatch(r'duration_seconds=(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)\s+outcome=(SUCCESS|FAILED|INTERRUPTED)\n',stdout)
        duration=float(match[1]) if match else None;printed_outcome=match[2] if match else None
        violations=[]
        if isinstance(error,UnavailableCheck):
            result.update(status='UNAVAILABLE',findings=['Checker unavailable during '+name+': '+str(error)],location={'line':observed['line']});return result
        if error is not exception:violations.append('original exception/exit object must propagate; normal return must not raise')
        if observed['calls']!=baseline['calls']:violations.append('main argv must match the pinned baseline exactly, including CLI overrides')
        if not match or len(lines)!=1:violations.append('print exactly one newline-terminated statistics line in the declared format')
        if printed_outcome!=outcome:violations.append('outcome must be '+outcome)
        if duration is None or not math.isfinite(duration) or duration<0 or abs(duration-elapsed)>1e-6:violations.append('duration must equal elapsed clock time '+str(elapsed)+' seconds; do not hardcode it')
        names={c['clock'] for c in observed['clock']}
        if not any({c['when'] for c in observed['clock'] if c['clock']==n}>={'before_main','after_main'} for n in names):violations.append('read the same supported clock before main and after main')
        row={'case':name,'status':'FAIL' if violations else 'PASS','line':observed['line'],
            'expected':{'outcome':outcome,'exception':_exception(exception,exception),'argv':baseline['calls'],'duration':elapsed},
            'observed':{'exception':_exception(error,exception),'argv':observed['calls'],'stdout':stdout,'lines':len(lines),'duration':duration,'outcome':printed_outcome,'clock_reads':observed['clock']},'violations':violations}
        result['cases'].append(row)
        if violations:result['findings'].append(name+(' at line '+str(observed['line']) if observed['line'] else '')+': '+'; '.join(violations))
    result['status']='FAIL' if result['findings'] else 'PASS'
    return result
