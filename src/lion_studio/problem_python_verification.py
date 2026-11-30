"""Observe sample calls in a bounded Python-like pure-function subset.

Source is parsed into a small data-only IR. The interpreter never executes
Python source, imports it, invokes supplied callables, or reads project files.
Evidence concerns only the selected samples and this subset, not all Python.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path, PurePosixPath
import ast
import math
import re

from .communication_contracts import validate
from .store import digest

POLICY = 'BOUNDED_PYTHON_FUNCTION_BEHAVIOR_V1'
MAX_SOURCE_BYTES, MAX_AST_NODES, MAX_STEPS = 65536, 2048, 4096
MAX_CALLS, MAX_DEPTH, MAX_VALUE_ITEMS = 128, 32, 64
MAX_STRING, MAX_NUMBER, MAX_CASES = 1024, 10**12, 16
EXCLUDED = 'tests/fixtures/automatic_context_r16_7_5.html'
OPS = ['equals', 'contains', 'gte', 'lte', 'length_equals']
OWNER_MODULES = ('problem_python_verification.py', 'problem_python_modules.py', 'problem_verifiers.py', 'problem_tools.py',
                 'communication_contracts.py', 'store.py')
CONTRACT = {'policy': POLICY,
    'scope': 'Sample calls of pure functions in a closed owner-bound .py module graph. Scalar literal globals, absolute from-imports of bound pure functions, local helpers, literal defaults, positional/keyword helper calls, simple f-strings, arithmetic, comparisons, if/return/local assignments. No Python imports or general source execution; no dynamic exports, external modules, attributes or format specifications.',
    'configuration': 'path/function are defaults. cases[{id: actual EVIDENCE id,args: numeric positional arguments,predicate:{op,value},path?: bound .py target,function?: target callable}]. Generated cases explicitly name function; path remains optional. Use per-case targets for several functions/modules in one scenario. One EVIDENCE id may repeat; every sample is executed and retained.',
    'sample_binding': 'Each sample is identified by the complete ordered scenario_digest and its zero-based sample_index. All assigned samples must pass; an obligation id is not a unique sample id.',
    'limits': {'source_bytes': MAX_SOURCE_BYTES, 'ast_nodes': MAX_AST_NODES, 'steps': MAX_STEPS,
               'calls': MAX_CALLS, 'depth': MAX_DEPTH, 'value_items': MAX_VALUE_ITEMS,
               'string_characters': MAX_STRING, 'number_magnitude': MAX_NUMBER, 'cases': MAX_CASES},
    'qualification': 'BOUNDED_PURE_FUNCTION_SUBSET_SAMPLE_OBSERVATIONS;NOT_WHOLE_PYTHON_PROJECT_OR_GENERAL_GOAL_PROOF'}


class Unsupported(ValueError):
    pass


def _obj(props, required):
    return {'type': 'object', 'properties': props, 'required': list(required), 'additionalProperties': False}


def configuration_schema():
    text = lambda size: {'type': 'string', 'minLength': 1, 'maxLength': size}
    # The public schema vocabulary has no union type. Predicate operands are
    # semantically bounded below; generation supplies typed union variants.
    rule = {'type': 'object', 'properties': {'op': {'type': 'string', 'enum': OPS}},
            'required': ['op'], 'additionalProperties': True}
    case = _obj({'id': text(80), 'path':text(1000),'function':text(80), 'args': {'type': 'array', 'maxItems': 8,
        'items': {'type': 'number', 'minimum': -MAX_NUMBER, 'maximum': MAX_NUMBER}},
        'predicate': rule}, ['id', 'args', 'predicate'])
    return _obj({'path': text(1000), 'function': text(80),
        'cases': {'type': 'array', 'maxItems': MAX_CASES, 'items': case}}, ['path', 'function', 'cases'])


def generation_schema(obligation_ids, source_paths=(), baseline_paths=None):
    result = configuration_schema()
    paths = sorted({p for p in source_paths if type(p) is str and p.endswith('.py')
                    and p.casefold() != EXCLUDED.casefold()})
    result['properties']['path'] = {'type': 'string', 'enum': paths}
    result['properties']['function']['pattern'] = r'^[A-Za-z_][A-Za-z0-9_]{0,79}$'
    cases = result['properties']['cases']; cases['minItems'] = 1
    cases['items']['properties']['id'] = {'type': 'string', 'enum': list(obligation_ids)}
    cases['items']['properties']['path']={'type':'string','enum':paths}
    cases['items']['properties']['function']['pattern']=r'^[A-Za-z_][A-Za-z0-9_]{0,79}$'
    # Explicit callable identity prevents a case's module override from
    # accidentally inheriting an unrelated root function. The owner API
    # retains legacy defaults; the generated representation is unambiguous.
    cases['items']['required'].append('function')
    variants = []
    for op, value in [('equals', {'type': 'number', 'minimum': -MAX_NUMBER, 'maximum': MAX_NUMBER}),
                      ('equals', {'type': 'string', 'maxLength': MAX_STRING}),
                      ('equals', {'type': 'boolean'}), ('equals', {'type': 'null'}),
                      ('contains', {'type': 'string', 'maxLength': MAX_STRING}),
                      ('gte', {'type': 'number'}), ('lte', {'type': 'number'}),
                      ('length_equals', {'type': 'integer', 'minimum': 0, 'maximum': MAX_STRING})]:
        variants.append(_obj({'op': {'type': 'string', 'enum': [op]}, 'value': value}, ['op', 'value']))
    cases['items']['properties']['predicate'] = {'oneOf': variants}
    return result


def _path(value, *, python=True):
    if (type(value) is not str or not value or len(value) > 1000 or '\\' in value
            or '\0' in value or value.startswith('/') or ':' in value
            or any(p in {'', '.', '..'} for p in value.split('/'))
            or value.casefold() == EXCLUDED.casefold() or (python and PurePosixPath(value).suffix != '.py')):
        raise ValueError('PYTHON_FUNCTION_SOURCE_PATH')
    return value


def _value(value, depth=0, budget=None):
    if budget is None: budget = [512]
    budget[0] -= 1
    if budget[0] < 0: raise Unsupported('PYTHON_FUNCTION_VALUE_BOUND')
    if depth > 8: raise Unsupported('PYTHON_FUNCTION_VALUE_DEPTH')
    kind = type(value)
    if kind is int:
        if value.bit_length() > 48 or abs(value) > MAX_NUMBER: raise Unsupported('PYTHON_FUNCTION_NUMBER_BOUND')
    elif kind is float:
        if not math.isfinite(value) or abs(value) > MAX_NUMBER: raise Unsupported('PYTHON_FUNCTION_NUMBER_BOUND')
    elif kind is str:
        if len(value) > MAX_STRING: raise Unsupported('PYTHON_FUNCTION_STRING_BOUND')
    elif kind in {list, dict}:
        if len(value) > MAX_VALUE_ITEMS: raise Unsupported('PYTHON_FUNCTION_COLLECTION_BOUND')
        if kind is dict:
            if any(type(key) is not str or len(key) > MAX_STRING for key in value): raise Unsupported('PYTHON_FUNCTION_KEY_BOUND')
            values = value.values()
        else: values = value
        for item in values: _value(item, depth + 1, budget)
    elif kind not in {bool, type(None)}: raise Unsupported('PYTHON_FUNCTION_VALUE_TYPE')
    return value


def _weight(value):
    _value(value)
    if type(value) is list: return 1 + sum(_weight(v) for v in value)
    if type(value) is dict: return 1 + sum(_weight(v) for v in value.values())
    return 1


def _compile(text):
    if type(text) is not str or len(text.encode('utf-8')) > MAX_SOURCE_BYTES:
        raise Unsupported('PYTHON_FUNCTION_SOURCE_BOUND')
    tree = ast.parse(text)
    count = 0; stack = [(tree, 0)]
    while stack:
        node, depth = stack.pop(); count += 1
        if count > MAX_AST_NODES or depth > MAX_DEPTH: raise Unsupported('PYTHON_FUNCTION_AST_BOUND')
        stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    def expression(node):
        if isinstance(node, ast.Constant): return ('value', _value(node.value))
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load): return ('name', node.id)
        if isinstance(node, ast.UnaryOp) and type(node.op) in {ast.UAdd, ast.USub, ast.Not}:
            return ('unary', type(node.op).__name__, expression(node.operand))
        if isinstance(node, ast.BinOp) and type(node.op) in {ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod}:
            return ('binary', type(node.op).__name__, expression(node.left), expression(node.right))
        if isinstance(node, ast.Compare) and all(type(op) in {ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE} for op in node.ops):
            return ('compare', expression(node.left), [(type(op).__name__, expression(right)) for op, right in zip(node.ops, node.comparators)])
        if isinstance(node, ast.BoolOp) and type(node.op) in {ast.And, ast.Or}:
            return ('boolean', type(node.op).__name__, [expression(v) for v in node.values])
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and all(k.arg is not None for k in node.keywords):
            if len(node.keywords)>8 or len({k.arg for k in node.keywords})!=len(node.keywords):raise Unsupported('PYTHON_FUNCTION_ARGUMENT_COUNT')
            return ('call', node.func.id, [expression(arg) for arg in node.args],[(k.arg,expression(k.value)) for k in node.keywords])
        if isinstance(node,ast.JoinedStr):
            values=[]
            for part in node.values:
                if isinstance(part,ast.Constant) and type(part.value) is str:values.append(('value',_value(part.value)))
                elif isinstance(part,ast.FormattedValue) and part.conversion==-1 and part.format_spec is None:values.append(expression(part.value))
                else:raise Unsupported('PYTHON_FUNCTION_FORMAT_SPECIFICATION')
            return ('format',values)
        if isinstance(node, ast.List): return ('list', [expression(v) for v in node.elts])
        if isinstance(node, ast.Dict) and all(isinstance(k, ast.Constant) and type(k.value) is str for k in node.keys):
            return ('dict', [(k.value, expression(v)) for k, v in zip(node.keys, node.values)])
        raise Unsupported('PYTHON_FUNCTION_UNSUPPORTED_EXPRESSION:' + type(node).__name__)
    def statements(nodes):
        result = []
        for node in nodes:
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and type(node.value.value) is str: continue
            if isinstance(node, ast.Return): result.append(('return', expression(node.value) if node.value else ('value', None)))
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                result.append(('assign', node.targets[0].id, expression(node.value)))
            elif isinstance(node, ast.If): result.append(('if', expression(node.test), statements(node.body), statements(node.orelse)))
            else: raise Unsupported('PYTHON_FUNCTION_UNSUPPORTED_STATEMENT:' + type(node).__name__)
        return result
    functions = {}; constants = {}
    for node in tree.body:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and type(node.value.value) is str: continue
        if not isinstance(node, ast.FunctionDef): raise Unsupported('PYTHON_FUNCTION_TOP_LEVEL_EFFECT:' + type(node).__name__)
        args = node.args
        if (node.decorator_list or node.returns or getattr(node,'type_params',[]) or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg
                or any(arg.annotation for arg in args.args) or len(args.args) > 8 or node.name in functions
                or len({arg.arg for arg in args.args}) != len(args.args)):
            raise Unsupported('PYTHON_FUNCTION_SIGNATURE')
        local_names={arg.arg for arg in args.args}|{target.id for part in ast.walk(node)
            if isinstance(part,ast.Assign) for target in part.targets if isinstance(target,ast.Name)}
        if any(isinstance(part,ast.Call) and isinstance(part.func,ast.Name) and part.func.id in local_names
               for part in ast.walk(node)):
            raise Unsupported('PYTHON_FUNCTION_LOCAL_CALL_SHADOW')
        defaults=[]
        for value in args.defaults:
            try: literal=_value(ast.literal_eval(value))
            except (ValueError,TypeError): raise Unsupported('PYTHON_FUNCTION_LITERAL_DEFAULT_REQUIRED') from None
            defaults.append(('value',literal))
        functions[node.name] = ([arg.arg for arg in args.args], defaults, statements(node.body))
    if not functions or len(functions) > 32: raise Unsupported('PYTHON_FUNCTION_COUNT')
    # Validate all helper references before running any sample, even in an
    # unreachable branch. No builtin, file/network or arbitrary callable exists.
    def inspect(value):
        if type(value) in {tuple, list}:
            if type(value) is tuple and len(value) in {3,4} and value[0] == 'call' and type(value[1]) is str and type(value[2]) is list and value[1] not in functions: raise Unsupported('PYTHON_FUNCTION_EXTERNAL_CALL')
            for part in value: inspect(part)
    inspect(list(functions.values()))
    # ast.parse does not perform all CPython binding/scoping checks. Compile
    # only the already bounded, fully whitelisted AST to reject impossible
    # Python (for example reserved __debug__ bindings). The code object is
    # discarded: it is never executed, imported or used by the interpreter.
    compile(tree, '<bounded-python-function-validation>', 'exec', dont_inherit=True, optimize=0)
    return functions


class Interpreter:
    def __init__(self, functions):
        self.functions = functions; self.steps = self.calls = 0

    def tick(self):
        self.steps += 1
        if self.steps > MAX_STEPS: raise Unsupported('PYTHON_FUNCTION_STEP_BOUND')

    def call(self, name, args, depth=0, kwargs=None):
        self.tick(); self.calls += 1
        if depth > MAX_DEPTH or self.calls > MAX_CALLS: raise Unsupported('PYTHON_FUNCTION_CALL_BOUND')
        if name not in self.functions: raise Unsupported('PYTHON_FUNCTION_UNKNOWN_FUNCTION')
        names, defaults, body = self.functions[name]
        if len(args)>len(names): raise Unsupported('PYTHON_FUNCTION_ARGUMENT_COUNT')
        local = dict(zip(names, deepcopy(args)))
        for key,value in (kwargs or {}).items():
            if key not in names or key in local:raise Unsupported('PYTHON_FUNCTION_ARGUMENT_COUNT')
            local[key]=deepcopy(value)
        for index,key in enumerate(names):
            if key in local:continue
            if index<len(names)-len(defaults):raise Unsupported('PYTHON_FUNCTION_ARGUMENT_COUNT')
            local[key]=self.expr(defaults[index-(len(names)-len(defaults))],{},depth)
        returned, value = self.block(body, local, depth)
        return _value(value if returned else None)

    def block(self, nodes, local, depth):
        for node in nodes:
            self.tick(); kind = node[0]
            if kind == 'assign': local[node[1]] = self.expr(node[2], local, depth)
            elif kind == 'return': return True, self.expr(node[1], local, depth)
            else:
                branch = node[2] if self.expr(node[1], local, depth) else node[3]
                returned, value = self.block(branch, local, depth)
                if returned: return True, value
        return False, None

    def expr(self, node, local, depth):
        self.tick(); kind = node[0]
        if kind == 'value': return deepcopy(node[1])
        if kind == 'name':
            if node[1] not in local: raise Unsupported('PYTHON_FUNCTION_UNBOUND_NAME')
            return deepcopy(local[node[1]])
        if kind == 'call': return self.call(node[1], [self.expr(n, local, depth) for n in node[2]], depth+1,
            {key:self.expr(value,local,depth) for key,value in node[3]} if len(node)>3 else {})
        if kind=='format':
            parts=[];size=0
            for part in node[1]:
                value=self.expr(part,local,depth)
                if type(value) not in {str,int,float,bool,type(None)}:raise Unsupported('PYTHON_FUNCTION_FORMAT_VALUE_TYPE')
                text=str(value);size+=len(text)
                if size>MAX_STRING:raise Unsupported('PYTHON_FUNCTION_STRING_BOUND')
                parts.append(text)
            return ''.join(parts)
        if kind == 'list':
            if len(node[1]) > MAX_VALUE_ITEMS: raise Unsupported('PYTHON_FUNCTION_COLLECTION_BOUND')
            values=[]; total=1
            for part in node[1]:
                item=self.expr(part,local,depth); total+=_weight(item)
                if total>512: raise Unsupported('PYTHON_FUNCTION_ALLOCATION_BOUND')
                values.append(item)
            return _value(values)
        if kind == 'dict':
            if len(node[1]) > MAX_VALUE_ITEMS: raise Unsupported('PYTHON_FUNCTION_COLLECTION_BOUND')
            values={}; total=1
            for key,part in node[1]:
                item=self.expr(part,local,depth); total+=_weight(item)
                if total>512: raise Unsupported('PYTHON_FUNCTION_ALLOCATION_BOUND')
                values[key]=item
            return _value(values)
        if kind == 'unary':
            value = self.expr(node[2], local, depth)
            if node[1] == 'Not': return not value
            if type(value) not in {int,float}: raise Unsupported('PYTHON_FUNCTION_NUMERIC_OPERAND')
            return _value(value if node[1] == 'UAdd' else -value)
        if kind == 'boolean':
            value = None
            for part in node[2]:
                value = self.expr(part, local, depth)
                if (node[1] == 'And' and not value) or (node[1] == 'Or' and value): break
            return value
        left = self.expr(node[2] if kind == 'binary' else node[1], local, depth)
        if kind == 'compare':
            for op, right_ir in node[2]:
                right = self.expr(right_ir, local, depth)
                if op == 'Eq': ok = left == right
                elif op == 'NotEq': ok = left != right
                elif type(left) in {int,float} and type(right) in {int,float}:
                    ok = {'Lt':lambda:left<right,'LtE':lambda:left<=right,'Gt':lambda:left>right,'GtE':lambda:left>=right}[op]()
                else: raise Unsupported('PYTHON_FUNCTION_COMPARISON_TYPE')
                if not ok: return False
                left = right
            return True
        right = self.expr(node[3], local, depth); op = node[1]
        # Guard allocations before concatenation/repetition, not afterward.
        if op == 'Add' and type(left) is type(right) and type(left) in {str,list}:
            if len(left)+len(right) > (MAX_STRING if type(left) is str else MAX_VALUE_ITEMS): raise Unsupported('PYTHON_FUNCTION_ALLOCATION_BOUND')
            if type(left) is list and _weight(left)+_weight(right)-1 > 512: raise Unsupported('PYTHON_FUNCTION_ALLOCATION_BOUND')
            return _value(left+right)
        if op == 'Mult' and ((type(left) in {str,list} and type(right) is int) or (type(right) in {str,list} and type(left) is int)):
            seq, count = (left,right) if type(left) in {str,list} else (right,left)
            if len(seq)*max(0,count) > (MAX_STRING if type(seq) is str else MAX_VALUE_ITEMS): raise Unsupported('PYTHON_FUNCTION_ALLOCATION_BOUND')
            if type(seq) is list and (_weight(seq)-1)*max(0,count)+1 > 512: raise Unsupported('PYTHON_FUNCTION_ALLOCATION_BOUND')
            return _value(seq*count)
        if type(left) not in {int,float} or type(right) not in {int,float}: raise Unsupported('PYTHON_FUNCTION_NUMERIC_OPERAND')
        if op == 'Mult' and left and abs(right) > MAX_NUMBER/abs(left): raise Unsupported('PYTHON_FUNCTION_NUMBER_BOUND')
        if op == 'Add': value = left+right
        elif op == 'Sub': value = left-right
        elif op == 'Mult': value = left*right
        elif op == 'Div': value = left/right
        elif op == 'FloorDiv': value = left//right
        else: value = left%right
        return _value(value)


def provider():
    return {'id': POLICY, 'kind': 'BEHAVIOR', 'contract': deepcopy(CONTRACT),
            'implementation_sha256': {name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() for name in OWNER_MODULES}}


_OWNER_BINDING = provider()
def check_currentness():
    global _OWNER_BINDING
    current = provider()
    if _OWNER_BINDING is None: _OWNER_BINDING = current
    elif current != _OWNER_BINDING: raise ValueError('PYTHON_FUNCTION_CHECKER_IMPLEMENTATION_CHANGED')


def support_diagnostic(run):
    """Explain the existing parser scope without observing any sample calls.

    Unsupported syntax is a limit of this observer, not an implementation
    counterexample. Keep its actual reason so a model can choose an explicit
    repair or a different capability without guessing why discovery refused.
    """
    names = set(run.get('source_baseline', {})) | {row['path'] for row in run.get('candidate_changes', [])}
    files=dict(run.get('source_baseline',{}))
    files.update({row['path']:row['content'] for row in run.get('candidate_changes',[])})
    diagnostics=[];available=False
    for name in sorted(name for name in names if type(name) is str):
        if not name.endswith('.py') or name.casefold()==EXCLUDED.casefold(): continue
        try:
            from .problem_python_modules import compile_module
            _path(name);compile_module(files,name)
        except (Unsupported,SyntaxError,RecursionError,MemoryError,ArithmeticError,TypeError,ValueError,KeyError) as error:
            if len(diagnostics)<8:
                row={'path':name[:1000],'reason':str(error)[:200] or type(error).__name__,
                    'error_type':type(error).__name__}
                if isinstance(error,SyntaxError):
                    row.update({key:value for key,value in (('line',error.lineno),('offset',error.offset))
                        if type(value) is int})
                diagnostics.append(row)
            continue
        available=True
    return {'status':'AVAILABLE' if available else 'UNAVAILABLE',
        'reason':'PYTHON_FUNCTION_SCOPE_AVAILABLE' if available else
            diagnostics[0]['reason'] if diagnostics else 'PYTHON_FUNCTION_NO_BOUND_SUPPORTED_SOURCE',
        'diagnostics':diagnostics,
        'qualification':'OWNER_SUPPORT_METADATA;NOT_BEHAVIOR_PROOF'}


def supports(run):
    return support_diagnostic(run)['status']=='AVAILABLE'


def verify(run, configuration):
    validate(configuration, configuration_schema(), 'python_function')
    selected = _path(configuration['path']); name = configuration['function']
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,79}', name): raise ValueError('PYTHON_FUNCTION_IDENTIFIER')
    cases = configuration['cases']
    if not cases or len({digest(row) for row in cases}) != len(cases): raise ValueError('PYTHON_FUNCTION_CASE_IDS')
    for case in cases:
        _path(case.get('path',selected))
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,79}',case.get('function',name)):
            raise ValueError('PYTHON_FUNCTION_IDENTIFIER')
        _value(case['args']); rule = case['predicate']
        if set(rule) != {'op','value'} or rule['op'] not in OPS: raise ValueError('PYTHON_FUNCTION_PREDICATE')
        _value(rule['value'])
    base = {'policy': POLICY, 'contract': deepcopy(CONTRACT), 'qualification': CONTRACT['qualification'],
            'candidate_digest': digest(run.get('candidate_changes', [])), 'source_pins_digest': digest(run.get('source_pins', [])),
            'scenario_digest': digest(configuration), 'specification': deepcopy(configuration), 'cases': []}
    try:
        check_currentness(); files = dict(run.get('source_baseline', {})); seen = set()
        pins = {row['path']:row['sha256'] for row in run.get('source_pins', [])}
        for change in run.get('candidate_changes', []):
            path = _path(change['path'], python=False)
            if path in seen or path not in pins or pins[path] != change['expected_sha256']: raise Unsupported('PYTHON_FUNCTION_SOURCE_BASIS')
            seen.add(path); files[path] = change['content']
        if selected not in files: raise Unsupported('PYTHON_FUNCTION_SOURCE_NOT_BOUND')
        if selected not in seen and (selected not in pins or sha256(files[selected].encode()).hexdigest() != pins[selected]): raise Unsupported('PYTHON_FUNCTION_SOURCE_BASIS')
        from .problem_python_modules import compile_module
        targets=list(dict.fromkeys([selected,*[case.get('path',selected) for case in cases]]))
        functions,entrypoints,used=compile_module(files,targets)
        for dependency in used:
            if dependency not in seen and (dependency not in pins or sha256(files[dependency].encode()).hexdigest()!=pins[dependency]):
                raise Unsupported('PYTHON_FUNCTION_SOURCE_BASIS')
        requested=[(None,selected,name),*[(i,case.get('path',selected),case.get('function',name))
            for i,case in enumerate(cases)]]
        for sample_index,target,function in requested:
            if function not in entrypoints[target]:
                # The owner supports these exact bound source modules. A
                # nonexistent callable is a model configuration error, not a
                # missing runtime capability or a measured behavior failure.
                return {**base,'status':'UNAVAILABLE','function_calls':0,'steps':0,
                    'configuration_error':{'kind':'CALLABLE_TARGET','sample_index':sample_index,
                        'path':target,'function':function,'available_functions':sorted(entrypoints[target]),
                        'required':'Select the actual function explicitly for this sample; preserve the full goal.'},
                    'findings':['PYTHON_FUNCTION_UNKNOWN_FUNCTION: '+target+'::'+function]}
        engine = Interpreter(functions); observed = []
        from .problem_tools import predicate
        for sample_index,case in enumerate(cases):
            target=case.get('path',selected);function=case.get('function',name)
            value = engine.call(entrypoints[target][function], case['args'])
            try: passed = predicate(value, case['predicate'])
            except ValueError: raise Unsupported('PYTHON_FUNCTION_PREDICATE_TYPE') from None
            observed.append({'case':case['id'], 'status':'PASS' if passed else 'FAIL', 'observed':value,
                             'predicate':deepcopy(case['predicate']),'sample_index':sample_index})
            if 'path' in case or 'function' in case:observed[-1].update(path=target,function=function)
        return {**base, 'status':'PASS' if all(row['status']=='PASS' for row in observed) else 'FAIL',
                'cases':observed, 'steps':engine.steps, 'function_calls':engine.calls,
                'postimage_sha256':sha256(files[selected].encode()).hexdigest(),
                **({'postimage_sha256_by_path':{path:sha256(files[path].encode()).hexdigest() for path in targets}} if len(targets)>1 else {}),
                'provider_digest':digest(provider()), 'findings':[]}
    except (Unsupported, SyntaxError, RecursionError, MemoryError, ArithmeticError, TypeError) as error:
        return {**base, 'status':'UNAVAILABLE', 'findings':[str(error)[:200]]}
