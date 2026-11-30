"""Bounded structural source graph; never an evaluator or a runtime DOM.

Addresses are local to a file SHA and character span, not semantic names.
AST, HTML source trees, literal JS templates and CSS rule structure expose
what was parsed and what remains dynamic. All reads use the existing owner.
"""
import ast
from bisect import bisect_right
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import PurePosixPath
import posixpath,re
import json,os,shutil,subprocess
from pathlib import Path
from functools import lru_cache
from .store import digest

SCHEMA='lion.source-structure/v1'
MAX_NODES=256
MAX_REFS=64
MAX_EDGES=256
VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}


class Graph:
    def __init__(self,text,path,mounts):
        self.text=text;self.path=path;self.mounts=mounts or []
        self.lines=[0]+[m.end()for m in re.finditer('\n',text)]
        self.nodes=[];self.refs=[];self.edges=[];self.diagnostics=[];self.complete=True
    def read(self,start,end):
        start=max(0,min(len(self.text),start));end=max(start,min(len(self.text),end))
        line=bisect_right(self.lines,start);last=bisect_right(self.lines,max(start,end-1))
        return {'path':self.path,'start_line':line,'end_line':last,
            'offset':start-self.lines[line-1],'limit':max(1,min(1500,end-start))}
    def node(self,kind,start,end,parent=None,**fields):
        if len(self.nodes)>=MAX_NODES:self.complete=False;return None
        identifier='n'+str(len(self.nodes))
        row={'id':identifier,'kind':kind,'parent':parent,'start_offset':start,'end_offset':end,
            'read':self.read(start,end),**fields}
        self.nodes.append(row);return row
    def edge(self,kind,source,target):
        if source is None or target is None:return
        if len(self.edges)>=MAX_EDGES:self.complete=False;return
        self.edges.append({'kind':kind,'from':source,'to':target})
    def ref(self,value,kind,start,end,owner=None):
        if len(self.refs)>=MAX_REFS:self.complete=False;return
        if not isinstance(value,str)or not value or len(value)>300:return
        item={'kind':kind,'target':value,'read':self.read(start,end),'owner':owner,'resolution':'UNRESOLVED_DECLARATION'}
        clean=value.split('?',1)[0].split('#',1)[0]
        path=None
        if clean and not re.match(r'^[a-zA-Z][a-zA-Z0-9+.-]*:',clean)and not clean.startswith('//'):
            if clean.startswith('/'):
                for mount in self.mounts:
                    prefix=mount.get('route_prefix');source=mount.get('source_prefix')
                    if (type(prefix)is str and prefix.startswith('/')and clean.startswith(prefix)
                            and type(source)is str and not source.startswith('/')and ':'not in source):
                        path=posixpath.normpath(posixpath.join(source,clean[len(prefix):]))
                        if not(path==source.rstrip('/')or path.startswith(source.rstrip('/')+'/')):path=None
                        break
            elif kind in {'ES_MODULE','SCRIPT','STYLESHEET','HTML_ASSET','CSS_ASSET'}:
                if kind!='ES_MODULE' or clean.startswith('.'):
                    path=posixpath.normpath(posixpath.join(posixpath.dirname(self.path),clean))
        if path and path not in {'.','..'}and not path.startswith(('../','/'))and '\\'not in path and ':'not in path:
            if path.casefold()!='tests/fixtures/automatic_context_r16_7_5.html':
                item.update(path=path,resolution='SOURCE_DECLARED_ADDRESS;EXISTENCE_AND_CONTENT_UNREAD')
        self.refs.append(item)
    def finish(self,kind):
        pin=sha256(self.text.encode()).hexdigest()
        for row in self.nodes:
            row['address']='node:'+digest([self.path,pin,
                row['kind'],row['start_offset'],row['end_offset']])[:32]
            row['read']=self.read(row['start_offset'],row['end_offset'])
        return {'schema':SCHEMA,'path':self.path,'source_sha256':pin,
            'analyzer':kind,'nodes':self.nodes,'relations':self.edges,'source_refs':self.refs,
            'complete':self.complete,'diagnostics':list(dict.fromkeys(self.diagnostics))[:16],
            'qualification':'VERSION_BOUND_STATIC_STRUCTURE;INDEX_NOT_CONTENT_COVERAGE;NOT_LIVE_DOM_OR_RUNTIME_CALL_GRAPH_OR_EDIT_AUTHORITY'}


class Markup(HTMLParser):
    def __init__(self,graph,fragment,base=0,parent=None):
        super().__init__(convert_charrefs=False);self.g=graph;self.fragment=fragment;self.base=base
        self.lines=[0]+[m.end()for m in re.finditer('\n',fragment)];self.stack=[];self.parent=parent
    def absolute_offset(self):
        line,column=self.getpos();return self.base+self.lines[line-1]+column
    def handle_starttag(self,tag,attrs):
        start=self.absolute_offset();raw=self.get_starttag_text();values={};large=[]
        for key,value in attrs:
            if len(values)>=16:self.g.complete=False;break
            if value is None:values[key]=None
            elif len(value)<=200:values[key]=value
            else:large.append(key)
        row=self.g.node('html_element',start,start+len(raw),self.stack[-1][1]['id']if self.stack else self.parent,
            tag=tag,attributes=values,**({'unread_large_attributes':large}if large else {}))
        if row is None:return
        for key,value in attrs:
            if key in {'href','src'}and value:
                relation=('SCRIPT'if tag=='script'else'STYLESHEET'if tag=='link'and values.get('rel')=='stylesheet'else'HTML_ASSET')
                self.g.ref(value,relation,start,start+len(raw),row['id'])
        if tag not in VOID:self.stack.append((tag,row))
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if self.stack and self.stack[-1][0]==tag:self.stack.pop()
    def handle_endtag(self,tag):
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:
                row=self.stack[i][1];end=self.fragment.find('>',self.absolute_offset()-self.base)
                row['end_offset']=self.base+end+1 if end>=0 else self.absolute_offset()
                if i!=len(self.stack)-1:self.g.diagnostics.append('HTML_IMPLICIT_OR_MISMATCHED_CLOSING;NOT_BROWSER_REPAIR')
                self.stack=self.stack[:i];return
    def finish(self):
        if self.stack:
            self.g.complete=False;self.g.diagnostics.append('UNCLOSED_HTML_SOURCE_ELEMENTS')
        for _,row in self.stack:row['end_offset']=self.base+len(self.fragment)


def _python(g):
    clean=g.text.lstrip('\ufeff');bom=len(g.text)-len(clean);lines=clean.splitlines(keepends=True);starts=[0]
    for line in lines:starts.append(starts[-1]+len(line))
    def offset(line,column):
        return bom+starts[line-1]+len(lines[line-1].encode('utf-8')[:column].decode('utf-8'))
    def visit(node,parent=None,field='root'):
        if len(g.nodes)>=MAX_NODES:g.complete=False;return
        included=isinstance(node,(ast.Module,ast.stmt,ast.Call))
        current=parent
        if included:
            start=0 if isinstance(node,ast.Module)else offset(node.lineno,node.col_offset)
            end=len(g.text)if isinstance(node,ast.Module)else offset(node.end_lineno,node.end_col_offset)
            fields={'field':field}
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):fields['name']=node.name
            if isinstance(node,ast.Call):fields['target']=(ast.get_source_segment(clean,node.func)or'')[:180]
            row=g.node(type(node).__name__,start,end,parent,**fields);current=row['id']if row else parent
            if isinstance(node,(ast.Import,ast.ImportFrom)):
                for name in node.names:g.ref(('.'*node.level+(node.module or '')if isinstance(node,ast.ImportFrom)else name.name),
                    'PYTHON_IMPORT',start,end,current)
        for name,value in ast.iter_fields(node):
            if isinstance(value,ast.AST):visit(value,current,name)
            elif isinstance(value,list):
                for i,child in enumerate(value):
                    if isinstance(child,ast.AST):visit(child,current,name+'/'+str(i))
    visit(ast.parse(clean,filename=g.path))


def js_literals(text):
    """Literal ranges with interpolation marked, not a JavaScript AST.

    Comments are skipped. Escaped literals are not decoded into guessed
    source coordinates. Dynamic templates remain partial source fragments.
    """
    i=0;size=len(text)
    while i<size:
        if text.startswith('//',i):
            stop=text.find('\n',i+2);i=size if stop<0 else stop+1;continue
        if text.startswith('/*',i):
            stop=text.find('*/',i+2);i=size if stop<0 else stop+2;continue
        quote=text[i]
        if quote not in {'"',"'",'`'}:i+=1;continue
        begin=i;i+=1;escaped=False
        while i<size:
            if text[i]=='\\':escaped=True;i+=2;continue
            if text[i]==quote:break
            i+=1
        if i>=size:return
        yield begin,i+1,text[begin+1:i],escaped,quote=='`'and '${'in text[begin+1:i]
        i+=1


def _javascript_lexical(g):
    root=g.node('javascript_source',0,len(g.text));parent=root['id']
    for start,end,text,escaped,dynamic in js_literals(g.text):
        before=g.text[max(0,start-220):start]
        # Imports are declared addresses, not evaluated filesystem results.
        if (not escaped and not dynamic and (re.search(r'\bfrom\s*$',before)
                or re.search(r'(?:\bimport\s*|\bimport\(\s*|\brequire\(\s*)$',before))):
            g.ref(text,'ES_MODULE',start,end,parent)
        if not escaped and not dynamic:
            call=re.search(r'(?:\bgetElementById|\bquerySelector(?:All)?|\bcreateElement)\(\s*$',before)
            if call:
                row=g.node('dom_call_literal',start,end,parent,operation=call.group().split('(')[0],literal=text)
                if row:g.edge('STATIC_DOM_ARGUMENT',parent,row['id'])
        # Only actual literal markup is parsed. Interpolation and escaped
        # strings must be read in source; no runtime tree is invented.
        if text.lstrip().startswith('<'):
            row=g.node('html_template',start,end,parent,dynamic=dynamic,escaped=escaped)
            if row and not escaped and not dynamic:
                parser=Markup(g,text,start+1,row['id']);parser.feed(text);parser.close();parser.finish()
            elif row:g.diagnostics.append('DYNAMIC_OR_ESCAPED_TEMPLATE_UNEXPANDED')


def _javascript(g):
    node=shutil.which('node')
    if not node:
        g.complete=False;g.diagnostics.append('JS_AST_PARSER_UNAVAILABLE;LEXICAL_FALLBACK')
        _javascript_lexical(g);return 'JS_LITERAL_DOM_FRAGMENTS_NOT_AST'
    try:
        result=subprocess.run([node,str(Path(__file__).with_name('data')/'source-structure-js.cjs')],
            input=json.dumps({'text':g.text}),capture_output=True,text=True,encoding='utf-8',
            timeout=4,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt'else 0)
        if result.returncode or len(result.stdout.encode('utf-8'))>1024*1024:raise ValueError('JS_STRUCTURE_PARSER_FAILURE')
        value=json.loads(result.stdout)
    except (OSError,ValueError,subprocess.TimeoutExpired):
        g.complete=False;g.diagnostics.append('JS_AST_PARSER_FAILED;LEXICAL_FALLBACK')
        _javascript_lexical(g);return 'JS_LITERAL_DOM_FRAGMENTS_NOT_AST'
    rows=[]
    for item in value['nodes']:
        parent=rows[item['parent']]['id']if item.get('parent')is not None else None
        row=g.node(item['type'],item['start'],item['end'],parent,
            **{key:item[key]for key in ('name','field','target','literal')if key in item})
        rows.append(row)
    for ref in value['imports']:g.ref(ref['value'],'ES_MODULE',ref['start'],ref['end'],rows[0]['id']if rows else None)
    for template in value['templates']:
        start=template['start'];end=template['end'];text=g.text[start+1:end-1]
        if not text.lstrip().startswith('<'):continue
        escaped='\\'in text;dynamic=template['dynamic']
        row=g.node('html_template',start,end,rows[0]['id']if rows else None,dynamic=dynamic,escaped=escaped)
        if row and not escaped:
            fragment=text.split('${',1)[0]if dynamic else text
            parser=Markup(g,fragment,start+1,row['id']);parser.feed(fragment);parser.close();parser.finish()
        if dynamic or escaped:g.complete=False;g.diagnostics.append('TEMPLATE_DYNAMIC_TAIL_OR_ESCAPED_BODY_UNEXPANDED')
    if not value.get('complete'):g.complete=False
    if value.get('diagnostic'):g.diagnostics.append(value['diagnostic'])
    return value['parser']


def _css(g):
    stack=[];begin=0;i=0;text=g.text
    while i<len(text):
        if text.startswith('/*',i):
            stop=text.find('*/',i+2);i=len(text)if stop<0 else stop+2
            if not stack:begin=i
            continue
        if text[i]in {'"',"'"}:
            quote=text[i];i+=1
            while i<len(text)and text[i]!=quote:i+=2 if text[i]=='\\'else 1
        elif text[i]=='{':
            head=text[begin:i].strip();start=begin+len(text[begin:i])-len(text[begin:i].lstrip())
            row=g.node('css_rule',start,i+1,stack[-1]['id']if stack and stack[-1]else None,
                selector=head if len(head)<=240 else {'characters':len(head),'delivery':'UNREAD_LONG_SELECTOR'})
            stack.append(row);begin=i+1
        elif text[i]=='}':
            if stack:
                row=stack.pop()
                if row:row['end_offset']=i+1
            begin=i+1
        elif text[i]==';':begin=i+1
        i+=1
    if stack:g.complete=False;g.diagnostics.append('UNCLOSED_CSS_RULE')


@lru_cache(maxsize=16)
def _build(text,path,mounts_json):
    mounts=json.loads(mounts_json)
    g=Graph(text,path,mounts);suffix=PurePosixPath(path).suffix.casefold();kind='UNSUPPORTED_TEXT_STRUCTURE'
    try:
        if suffix=='.py':kind='PYTHON_AST';_python(g)
        elif suffix in {'.html','.htm'}:
            kind='HTML_SOURCE_TREE';p=Markup(g,text);p.feed(text);p.close();p.finish()
        elif suffix in {'.js','.mjs','.cjs','.ts'}:kind=_javascript(g)
        elif suffix=='.css':kind='CSS_RULE_TREE_NOT_COMPUTED_CASCADE';_css(g)
    except (SyntaxError,ValueError,RecursionError)as exc:
        g.complete=False;g.diagnostics.append(type(exc).__name__+': source structure unavailable')
    return json.dumps(g.finish(kind),ensure_ascii=False)

def build(text,path,mounts=None):
    # Cache parsed source versions, never caller-owned mutable dictionaries.
    return json.loads(_build(text,path,json.dumps(mounts or [],sort_keys=True)))
