"""Lower a closed pinned module graph into the existing bounded function IR.

No import machinery, filesystem, eval, source execution or supplied callable.
Only scalar literal constants and absolute from-imports between bound .py
inputs are allowed. Existing global IR size/step/call limits still apply.
"""
import ast
from copy import deepcopy
from hashlib import sha256


def compile_module(files, selected):
    from .problem_python_verification import (_compile, _path, _value, Unsupported,
        MAX_SOURCE_BYTES, MAX_AST_NODES, MAX_DEPTH)
    modules={};visiting=set();size=nodes=0
    def visit(path):
        nonlocal size,nodes
        _path(path)
        if path in visiting:raise Unsupported('PYTHON_MODULE_IMPORT_CYCLE')
        if path in modules:return
        if path not in files:raise Unsupported('PYTHON_MODULE_DEPENDENCY_NOT_BOUND:'+path)
        text=files[path]
        if type(text) is not str:raise Unsupported('PYTHON_MODULE_SOURCE_TYPE')
        size+=len(text.encode('utf-8'))
        if size>MAX_SOURCE_BYTES:raise Unsupported('PYTHON_FUNCTION_SOURCE_BOUND')
        tree=ast.parse(text);nodes+=sum(1 for _ in ast.walk(tree))
        if nodes>MAX_AST_NODES or len(visiting)>=MAX_DEPTH:raise Unsupported('PYTHON_FUNCTION_AST_BOUND')
        visiting.add(path);functions={};constants={};imports={};names=set()
        def bind(name):
            if name in names:raise Unsupported('PYTHON_MODULE_DUPLICATE_BINDING')
            names.add(name)
        for node in tree.body:
            if isinstance(node,ast.Expr) and isinstance(node.value,ast.Constant) and type(node.value.value) is str:continue
            if isinstance(node,ast.FunctionDef):bind(node.name);functions[node.name]=node
            elif isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
                try:value=ast.literal_eval(node.value)
                except (ValueError,TypeError):raise Unsupported('PYTHON_FUNCTION_TOP_LEVEL_EFFECT:Assign') from None
                if type(value) not in {str,int,float,bool,type(None)}:raise Unsupported('PYTHON_FUNCTION_TOP_LEVEL_EFFECT:Assign')
                bind(node.targets[0].id);constants[node.targets[0].id]=_value(value)
            elif isinstance(node,ast.ImportFrom) and node.level==0 and node.module:
                target=node.module.replace('.','/')+'.py';_path(target);visit(target)
                for alias in node.names:
                    if alias.name=='*' or alias.name not in modules[target]['functions']:raise Unsupported('PYTHON_MODULE_IMPORT_NOT_PURE_FUNCTION')
                    name=alias.asname or alias.name;bind(name);imports[name]=(target,alias.name)
            else:raise Unsupported('PYTHON_FUNCTION_TOP_LEVEL_EFFECT:'+type(node).__name__)
        # Check binding syntax too; discard the code object, never execute it.
        compile(tree,'<bounded-module-validation>','exec',dont_inherit=True,optimize=0)
        visiting.remove(path);modules[path]={'functions':functions,'constants':constants,'imports':imports}
    multiple=type(selected) is list
    roots=list(dict.fromkeys(selected if multiple else [selected]))
    if not roots:raise Unsupported('PYTHON_MODULE_ROOTS_REQUIRED')
    # Validate every explicit target before consulting even the in-memory
    # source mapping. All roots then share one source/AST budget and IR.
    for root in roots:_path(root)
    for root in roots:visit(root)
    qualified=lambda path,name:'m'+sha256(path.encode()).hexdigest()[:16]+'_'+name
    output=[]
    for path,module in modules.items():
        for name,original in module['functions'].items():
            function=deepcopy(original)
            local={arg.arg for arg in function.args.args}|{target.id for n in ast.walk(function)
                if isinstance(n,ast.Assign) for target in n.targets if isinstance(target,ast.Name)}
            class Lower(ast.NodeTransformer):
                def visit_Name(self,node):
                    if not isinstance(node.ctx,ast.Load) or node.id in local:return node
                    if node.id in module['constants']:return ast.copy_location(ast.Constant(module['constants'][node.id]),node)
                    if node.id in module['functions']:return ast.copy_location(ast.Name(qualified(path,node.id),ast.Load()),node)
                    if node.id in module['imports']:
                        target,remote=module['imports'][node.id]
                        return ast.copy_location(ast.Name(qualified(target,remote),ast.Load()),node)
                    return node
            function=Lower().visit(function);function.name=qualified(path,name);output.append(function)
    tree=ast.fix_missing_locations(ast.Module(body=output,type_ignores=[]))
    functions=_compile(ast.unparse(tree))
    entrypoints={root:{name:qualified(root,name) for name in modules[root]['functions']} for root in roots}
    return functions,entrypoints if multiple else entrypoints[selected],list(modules)
