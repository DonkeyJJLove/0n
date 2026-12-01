"""One bounded modeled Python path. Source objects and call targets are never invoked."""
import ast
import operator
from dataclasses import dataclass

from .self_reading import _call_name

MAX_STEPS = 160
MAX_DEPTH = 12
MAX_CHOICES = 64
# Name-only matching for standard exceptions. Never import a class from the source.
EXCEPTIONS = {
    'Exception': 'BaseException', 'KeyboardInterrupt': 'BaseException', 'SystemExit': 'BaseException',
    'ValueError': 'Exception', 'TypeError': 'Exception', 'RuntimeError': 'Exception',
    'OSError': 'Exception', 'FileNotFoundError': 'OSError', 'PermissionError': 'OSError',
    'LookupError': 'Exception', 'KeyError': 'LookupError', 'IndexError': 'LookupError',
}


@dataclass(frozen=True)
class Unknown:
    preferred: bool = False


UNKNOWN = Unknown()


@dataclass(frozen=True)
class Imported:
    name: str



class Frame(dict):
    def __init__(self, scope, line, parent=None, site=None):
        super().__init__()
        self.scope, self.line, self.parent, self.site = scope, line, parent, site

    def lookup(self, name):
        if name in self:
            return self[name]
        return self.parent.lookup(name) if self.parent is not None else UNKNOWN


@dataclass
class Function:
    node: ast.FunctionDef
    closure: Frame


class Returned(Exception):
    pass


class Raised(Exception):
    pass


class Halt(Exception):
    pass


def _label(expr):
    if isinstance(expr, ast.Constant):
        if expr.value == '__main__':
            return '__main__'
        return str(expr.value) if type(expr.value) in (bool, type(None)) else '…'
    if isinstance(expr, ast.Call):
        return (_call_name(expr.func) or 'wywołanie') + '(…)'
    if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
        return 'not ' + _label(expr.operand)
    if isinstance(expr, ast.BoolOp):
        return (' and ' if isinstance(expr.op, ast.And) else ' or ').join(_label(n) for n in expr.values)[:160]
    if isinstance(expr, ast.Compare) and len(expr.ops) == 1:
        op = {ast.Eq: '==', ast.NotEq: '!=', ast.Is: 'is', ast.IsNot: 'is not'}.get(type(expr.ops[0]), '?')
        return _label(expr.left) + ' ' + op + ' ' + _label(expr.comparators[0])
    return _call_name(expr) or type(expr).__name__


class Scenario:
    def __init__(self, choices):
        self.choices = choices
        self.steps, self.decisions, self.conditions = [], {}, []
        self.depth, self.visits = 0, 0

    def emit(self, frame, node, kind, label, **extra):
        if len(self.steps) >= MAX_STEPS:
            raise Halt('STEP_LIMIT')
        step = dict(id='p' + str(len(self.steps) + 1), kind=kind, label=label[:180],
                    scope=frame.scope, line=node.lineno, conditions=self.conditions.copy(),
                    parent_id=frame.site, **extra)
        self.steps.append(step)
        return step['id']

    def halt(self, frame, node, reason):
        self.emit(frame, node, 'LIMIT', 'Granica modelu · ' + reason)
        raise Halt(reason)

    def truth(self, value, frame, node, expression, default=None):
        if isinstance(value, Imported):
            value = UNKNOWN
        if isinstance(value, Unknown):
            key = f'decision:L{frame.line}.L{node.lineno}:{node.col_offset}'
            selected = self.choices.get(key, value.preferred if default is None else default)
            if key not in self.decisions and len(self.decisions) >= MAX_CHOICES:
                self.halt(frame, node, 'DECISION_LIMIT')
            origin = 'OPERATOR' if key in self.choices else 'ASSUMED'
            self.decisions[key] = dict(id=key, label=_label(expression), scope=frame.scope,
                                       line=node.lineno, value=selected, origin=origin)
            self.emit(frame, node, 'DECISION', f'{_label(expression)} → {selected}', decision_id=key, origin=origin)
            return selected
        selected = bool(value)
        self.emit(frame, node, 'DECISION', f'{_label(expression)} → {selected}', origin='DERIVED')
        return selected

    def expr(self, node, frame):
        self.visits += 1
        if self.visits > 12000:
            self.halt(frame, node, 'AST_VISIT_LIMIT')
        if isinstance(node, ast.Name):
            return frame.lookup(node.id)
        if isinstance(node, ast.Constant):
            return node.value if type(node.value) in (bool, int, float, str, type(None)) else UNKNOWN
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return [self.expr(item, frame) for item in node.elts]
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if k is None:
                    self.halt(frame, node, 'DICT_UNPACK_UNMODELED')
                self.expr(k, frame)
                self.expr(v, frame)
            return UNKNOWN if node.keys else {}
        if isinstance(node, ast.Attribute):
            value = self.expr(node.value, frame)
            return Imported(value.name + '.' + node.attr) if isinstance(value, Imported) else UNKNOWN
        if isinstance(node, ast.BoolOp):
            conjunction = isinstance(node.op, ast.And)
            for operand in node.values[:-1]:
                stable = self.expr(operand, frame)
                branch = self.truth(stable, frame, operand, operand, default=conjunction)
                if branch != conjunction:
                    return branch if isinstance(stable, Unknown) else stable
            return self.expr(node.values[-1], frame)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            value = self.expr(node.operand, frame)
            if isinstance(value, Imported):
                value = UNKNOWN
            return Unknown(not value.preferred) if isinstance(value, Unknown) else not value
        if isinstance(node, ast.Compare):
            if len(node.ops) != 1:
                self.halt(frame, node, 'CHAINED_COMPARISON_UNMODELED')
            a, b = self.expr(node.left, frame), self.expr(node.comparators[0], frame)
            if type(a) in (str,int,bool,type(None),float) and type(b) in (str,int,bool,type(None),float):
                op = node.ops[0]
                if isinstance(op, (ast.Is, ast.IsNot)) and type(a) in (bool,type(None)) and type(b) in (bool,type(None)):
                    return (a is b) != isinstance(op, ast.IsNot)
                if isinstance(op, (ast.Eq, ast.NotEq)):
                    return (a == b) != isinstance(op, ast.NotEq)
                order = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}
                if type(op) in order and (type(a) is type(b) is str or type(a) in (int,float) and type(b) in (int,float)):
                    return order[type(op)](a, b)
            return UNKNOWN
        if isinstance(node, ast.IfExp):
            value = self.truth(self.expr(node.test, frame), frame, node.test, node.test)
            return self.expr(node.body if value else node.orelse, frame)
        if isinstance(node, ast.Call):
            target = self.expr(node.func, frame)
            args = [self.expr(a, frame) for a in node.args]
            kwargs = {kw.arg: self.expr(kw.value, frame) for kw in node.keywords}
            name = _call_name(node.func) or 'wywołanie dynamiczne'
            local = isinstance(target, Function)
            site = self.emit(frame, node, 'CALL', name, modeled_local=local,
                             target_ref=target.name if isinstance(target, Imported) else name,
                             outcome='LOCAL_MODEL' if local else 'EXTERNAL_OR_DYNAMIC_RETURN_UNKNOWN')
            if isinstance(target, Function):
                if None in kwargs or any(isinstance(a, ast.Starred) for a in node.args):
                    self.halt(frame, node, 'LOCAL_ARGUMENT_UNPACK_UNMODELED')
                return self.invoke(target, args, kwargs, site)
            return UNKNOWN
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = self.expr(node.operand, frame)
            if type(value) in (int, float):
                return -value if isinstance(node.op, ast.USub) else value
            return UNKNOWN
        if isinstance(node, ast.BinOp):
            left, right = self.expr(node.left, frame), self.expr(node.right, frame)
            arithmetic = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}
            if type(left) is int and type(right) is int and type(node.op) in arithmetic and max(left.bit_length(), right.bit_length()) <= 128:
                return arithmetic[type(node.op)](left, right)
            return UNKNOWN
        if isinstance(node, (ast.Subscript, ast.Slice, ast.JoinedStr, ast.FormattedValue, ast.Starred)):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.expr):
                    self.expr(child, frame)
            return UNKNOWN
        self.halt(frame, node, 'EXPRESSION_' + type(node).__name__.upper())

    def invoke(self, fn, args, kwargs, site, selected_scope=False):
        node = fn.node
        if self.depth >= MAX_DEPTH:
            self.halt(fn.closure, node, 'CALL_DEPTH_LIMIT')
        scope = (fn.closure.scope + '.' if fn.closure.line else '') + node.name
        sub = Frame(scope, node.lineno, fn.closure, site)
        if node.args.vararg or node.args.kwarg:
            self.halt(sub, node, 'VARARGS_UNMODELED')
        names = [a.arg for a in [*node.args.posonlyargs, *node.args.args]]
        allowed = [*names, *(a.arg for a in node.args.kwonlyargs)]
        pos_only = {a.arg for a in node.args.posonlyargs}
        if len(args) > len(names) or set(kwargs) - set(allowed) or set(kwargs) & (set(names[:len(args)]) | pos_only):
            self.halt(sub, node, 'ARGUMENT_BINDING_UNMODELED')
        sub.update(zip(names, args))
        sub.update(kwargs)
        for arg in allowed:
            if arg not in sub:
                if not selected_scope:
                    self.halt(sub, node, 'REQUIRED_ARGUMENT_MISSING')
                sub[arg] = UNKNOWN
        self.depth += 1
        try:
            self.block(node.body, sub)
            return None
        except Returned as done:
            return done.args[0]
        finally:
            self.depth -= 1

    def bind(self, frame, target, value):
        if isinstance(target, ast.Name):
            frame[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)):
            for element in target.elts:
                self.bind(frame, element, UNKNOWN)
        else:
            self.expr(target, frame)

    def block(self, statements, frame):
        for st in statements:
            if isinstance(st, ast.FunctionDef):
                if st.decorator_list or st.args.defaults or any(st.args.kw_defaults):
                    self.halt(frame, st, 'DECORATED_OR_DEFAULT_FUNCTION_UNMODELED')
                frame[st.name] = Function(st, frame)
            elif isinstance(st, (ast.Pass, ast.Import, ast.ImportFrom)):
                if not isinstance(st, ast.Pass):
                    for alias in st.names:
                        if alias.name == '*':
                            self.halt(frame, st, 'STAR_IMPORT_UNMODELED')
                        key = alias.asname or alias.name.split('.')[0]
                        if isinstance(st, ast.ImportFrom):
                            target = '.' * st.level + ((st.module + '.') if st.module else '') + alias.name
                        else:
                            target = alias.name if alias.asname else key
                        frame[key] = Imported(target)
            elif isinstance(st, ast.Expr):
                self.expr(st.value, frame)
            elif isinstance(st, (ast.Assign, ast.AnnAssign)):
                value = self.expr(st.value, frame) if st.value is not None else UNKNOWN
                for target in st.targets if isinstance(st, ast.Assign) else [st.target]:
                    self.bind(frame, target, value)
            elif isinstance(st, ast.If):
                value = self.truth(self.expr(st.test, frame), frame, st, st.test)
                self.conditions.append(f'L{st.lineno} {"tak" if value else "nie"}: {_label(st.test)}')
                try:
                    self.block(st.body if value else st.orelse, frame)
                finally:
                    self.conditions.pop()
            elif isinstance(st, ast.Return):
                value = self.expr(st.value, frame) if st.value is not None else None
                self.emit(frame, st, 'RETURN', 'Powrót z ' + frame.scope)
                raise Returned(value)
            elif isinstance(st, ast.With):
                for item in st.items:
                    self.expr(item.context_expr, frame)
                    if item.optional_vars:
                        self.bind(frame, item.optional_vars, UNKNOWN)
                self.emit(frame, st, 'CONTEXT', 'Wejście i wyjście z kontekstu założone bez błędu')
                self.block(st.body, frame)
            elif isinstance(st, ast.Raise):
                if st.exc is None:
                    self.halt(frame, st, 'RERAISE_UNMODELED')
                self.expr(st.exc, frame)
                name = _call_name(st.exc.func if isinstance(st.exc, ast.Call) else st.exc)
                self.emit(frame, st, 'RAISE', name or 'wyjątek nieokreślony')
                raise Raised(name)
            elif isinstance(st, ast.Try):
                try:
                    try:
                        self.block(st.body, frame)
                    except Raised as error:
                        self.handle(error, st.handlers, frame)
                    else:
                        self.block(st.orelse, frame)
                except (Raised, Returned):
                    self.block(st.finalbody, frame)
                    raise
                self.block(st.finalbody, frame)
            else:
                self.halt(frame, st, 'STATEMENT_' + type(st).__name__.upper())

    def handle(self, error, handlers, frame):
        raised_type = error.args[0]
        ancestry = {raised_type}
        candidate = raised_type
        while candidate in EXCEPTIONS:
            candidate = EXCEPTIONS[candidate]
            ancestry.add(candidate)
        for handler in handlers:
            names = set()
            if handler.type:
                kinds = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
                names = {_call_name(n) for n in kinds}
            if handler.type is None or ancestry.intersection(names):
                self.emit(frame, handler, 'EXCEPT', 'Obsługa ' + str(raised_type))
                if handler.name:
                    frame[handler.name] = UNKNOWN
                self.block(handler.body, frame)
                return
            # Custom exception inheritance is outside the static model.
            if raised_type not in EXCEPTIONS or not names.issubset(EXCEPTIONS):
                self.halt(frame, handler, 'EXCEPTION_SUBTYPE_UNMODELED')
        raise error


def model_scenario(text, path, symbol_line=None, choices=None):
    """Model a single path from verified text. Callers bind explicit choices to its digest."""
    if choices is None:
        choices = {}
    if not isinstance(choices, dict) or len(choices) > MAX_CHOICES or any(
        not isinstance(k, str) or len(k) > 160 or type(v) is not bool for k,v in choices.items()
    ):
        raise ValueError('SOURCE_SCENARIO_CHOICES_INVALID')
    scenario = Scenario(choices)
    status, reason = 'MODELED', None
    try:
        if len(text.encode('utf-8')) > 256 * 1024:
            raise Halt('SOURCE_SIZE_LIMIT')
        tree = ast.parse(text.lstrip('\ufeff'), filename=path)
        if sum(1 for _ in ast.walk(tree)) > 12000:
            raise Halt('AST_NODE_LIMIT')
        frame = Frame('<moduł>', 0)
        frame['__name__'] = '__main__'
        if symbol_line is None:
            scenario.block(tree.body, frame)
        else:
            selected = next((n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                             and n.lineno == symbol_line), None)
            if not isinstance(selected, ast.FunctionDef):
                raise Halt('SELECTED_SCOPE_UNMODELED')
            # Selected functions start with unknown inputs; neighboring functions
            # are known only if declared directly at module level.
            for fn in tree.body:
                if isinstance(fn, ast.FunctionDef) and not fn.decorator_list:
                    frame[fn.name] = Function(fn,frame)
            scenario.invoke(Function(selected, frame), [], {}, None, selected_scope=True)
        if not scenario.steps:
            status = 'NO_STEPS'
    except Halt as stopped:
        status, reason = 'PARTIAL', stopped.args[0]
    except Raised as stopped:
        status, reason = 'RAISED', stopped.args[0]
    except (SyntaxError, RecursionError, ValueError):
        status, reason = 'PARTIAL', 'SYNTAX_OR_DEPTH_UNMODELED'
    return dict(qualification='MODELED_SINGLE_PATH', runtime_observed=False, status=status,
                reason=reason, steps=scenario.steps, decisions=list(scenario.decisions.values()),
                truncated=reason in {'STEP_LIMIT','CALL_DEPTH_LIMIT','AST_VISIT_LIMIT','AST_NODE_LIMIT','SOURCE_SIZE_LIMIT','DECISION_LIMIT'},
                assumptions=['EXTERNAL_CALLS_RETURN_UNKNOWN_WITHOUT_EXCEPTION',
                             'MODULE_ENTRY_AS_MAIN' if symbol_line is None else 'SELECTED_SCOPE_WITH_UNKNOWN_INPUTS'],
                unused_choices=sorted(set(choices) - set(scenario.decisions)))
