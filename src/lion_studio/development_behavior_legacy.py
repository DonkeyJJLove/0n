"""Trusted launcher checks without importing Studio or executing general source.

Only a small, bounded AST grammar is evaluated against fixed stubs. Generated
commands/tests, imports, file/network access, loops and definitions are rejected.
Other code remains explicitly NOT_RUN, not imaginary behavioral evidence.
"""
import ast
import re
from types import SimpleNamespace
from .store import digest

POLICY='LAUNCHER_STATS_STUB_CASES_V1'
CONTRACT={'policy':POLICY,'path':'run_studio.py','scope':'main guard only; preserve other code and main argv',
    'format':'duration_seconds=<nonnegative number> outcome=SUCCESS|FAILED|INTERRUPTED',
    'cases':['normal return','SystemExit(None)','SystemExit(0)','SystemExit(2)','KeyboardInterrupt','Exception'],
    'note':'process lifetime statistics, not mission statistics; no real Studio launch'}

def applicable(description,paths):
    text=description.casefold()
    return 'run_studio.py' in paths and ('statyst' in text or 'statistic' in text) and ('wykon' in text or 'program' in text or 'execution' in text)

def _guard(tree):
    result=[n for n in tree.body if isinstance(n,ast.If) and ast.dump(n.test)==ast.dump(ast.parse('__name__ == "__main__"',mode='eval').body)]
    if len(result)!=1 or result[0].orelse:raise ValueError('one __main__ guard required')
    return result[0]

def _validated(before,after):
    old,new=ast.parse(before),ast.parse(after);guard=_guard(new);oldguard=_guard(old)
    # The checker never runs module imports. Ensure the rest of the module is
    # unchanged (a standard time import is permitted and replaced by a stub).
    def outer(tree,g):
        return ast.dump(ast.Module(body=[n for n in tree.body if n is not g and not (isinstance(n,ast.Import) and len(n.names)==1 and n.names[0].name=='time' and n.names[0].asname is None)],type_ignores=[]))
    if outer(old,oldguard)!=outer(new,guard):raise ValueError('unsupported changes outside main guard')
    allowed=(ast.Module,ast.Assign,ast.AnnAssign,ast.Expr,ast.Try,ast.ExceptHandler,ast.Raise,ast.If,ast.Pass,
        ast.Import,ast.alias,ast.Name,ast.Load,ast.Store,ast.Constant,ast.Call,ast.Attribute,ast.List,ast.Tuple,
        ast.Starred,ast.Subscript,ast.Slice,ast.UnaryOp,ast.USub,ast.BinOp,ast.Sub,ast.Compare,ast.Eq,
        ast.NotEq,ast.Is,ast.IsNot,ast.BoolOp,ast.Or,ast.And,ast.IfExp,ast.JoinedStr,ast.FormattedValue)
    module=ast.Module(body=guard.body,type_ignores=[]);nodes=list(ast.walk(module))
    if len(nodes)>600:raise ValueError('AST budget exceeded')
    for n in nodes:
        if not isinstance(n,allowed):raise ValueError('unsupported AST: '+type(n).__name__)
        if isinstance(n,ast.Constant) and (type(n.value) is str and len(n.value)>500 or type(n.value) in (int,float) and abs(n.value)>1e9):raise ValueError('literal budget')
        if isinstance(n,ast.Name) and n.id.startswith('__'):raise ValueError('reserved name')
        if isinstance(n,(ast.Assign,ast.AnnAssign)):
            targets=n.targets if isinstance(n,ast.Assign) else [n.target]
            if any(not isinstance(t,ast.Name) or t.id in {'main','print','time','sys','Exception','SystemExit','KeyboardInterrupt'} for t in targets):raise ValueError('assignment target')
        if isinstance(n,ast.Attribute) and not (isinstance(n.value,ast.Name) and
                (n.value.id,n.attr) in {('time','perf_counter'),('sys','argv'),*[(h.name,'code') for h in nodes if isinstance(h,ast.ExceptHandler) and h.name]}):raise ValueError('attribute access')
        if isinstance(n,ast.Call):
            if n.keywords:raise ValueError('call keywords')
            if not (isinstance(n.func,ast.Name) and n.func.id in {'main','print'} or isinstance(n.func,ast.Attribute) and ast.unparse(n.func)=='time.perf_counter'):raise ValueError('call target')
        if isinstance(n,ast.Import) and not (len(n.names)==1 and n.names[0].name=='time' and n.names[0].asname is None):raise ValueError('import')
        if isinstance(n,ast.FormattedValue) and n.format_spec and not (isinstance(n.format_spec,ast.JoinedStr) and all(isinstance(v,ast.Constant) and isinstance(v.value,str) and re.fullmatch(r'\.?[0-9]?[fg]',v.value) for v in n.format_spec.values)):raise ValueError('format budget')
    # Imports have been validated; replace rather than provide __import__.
    class StubImports(ast.NodeTransformer):
        def visit_Import(self,node):return ast.copy_location(ast.Pass(),node)
    return compile(ast.fix_missing_locations(StubImports().visit(module)),'<trusted-launcher-stub>','exec')

def verify_behavior(run):
    changes=run.get('candidate_changes',[]);paths=[c['path'] for c in changes]
    result={'policy':POLICY,'status':'NOT_RUN','cases':[],'findings':[],
        'candidate_digest':digest(changes),'qualification':'NO_GENERAL_BEHAVIORAL_RUNNER'}
    if not applicable(run['description'],paths):return result
    before=run.get('source_baseline',{}).get('run_studio.py','')
    after=next(c['content'] for c in changes if c['path']=='run_studio.py')
    result.update(status='FAIL',qualification='RESTRICTED_AST_STUBS; NO_REAL_IMPORTS_OR_APPLICATION_EXECUTION',contract=CONTRACT)
    try:code=_validated(before,after)
    except (ValueError,SyntaxError) as error:
        result['findings']=['Launcher behavior cannot be checked: '+str(error)];return result
    for name,kind,code_value,expected in [('normal return',None,None,'SUCCESS'),('SystemExit(None)',SystemExit,None,'SUCCESS'),
        ('SystemExit(0)',SystemExit,0,'SUCCESS'),('SystemExit(2)',SystemExit,2,'FAILED'),
        ('KeyboardInterrupt',KeyboardInterrupt,None,'INTERRUPTED'),('Exception',RuntimeError,'fixture','FAILED')]:
        calls=[];output=[];ticks=iter([1.0,1.25]);caught=None
        def main(args):
            calls.append(args)
            if kind:raise kind(code_value) if kind not in {KeyboardInterrupt} else kind()
        def emit(*parts):
            if len(output)>=8:raise ValueError('print budget')
            output.append(' '.join(str(x) for x in parts)[:1000])
        env={'__builtins__':{},'main':main,'print':emit,'time':SimpleNamespace(perf_counter=lambda:next(ticks)),
            'sys':SimpleNamespace(argv=['run_studio.py','--fixture']),
            'Exception':Exception,'SystemExit':SystemExit,'KeyboardInterrupt':KeyboardInterrupt}
        try:exec(code,env,env)
        except BaseException as error:caught=error
        status_ok=caught is None if kind is None else type(caught) is kind and (not isinstance(caught,SystemExit) or caught.code==code_value)
        printed='\n'.join(output);match=re.search(r'duration_seconds=(\d+(?:\.\d+)?)\s+outcome=(SUCCESS|FAILED|INTERRUPTED)',printed)
        passed=bool(status_ok and calls==[['--port','18765','--fixture']] and match and match[2]==expected)
        row={'case':name,'status':'PASS' if passed else 'FAIL','exception':type(caught).__name__ if caught else None,'argv_preserved':calls==[['--port','18765','--fixture']]}
        result['cases'].append(row)
        if not passed:result['findings'].append(name+': require original exit/exception and argv, '+CONTRACT['format']+'; expected '+expected+'; observed '+str(row['exception']))
    result['status']='PASS' if not result['findings'] else 'FAIL'
    return result
