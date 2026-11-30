'use strict';
// Parse source as data. No evaluation/import of the inspected program.
const fs=require('node:fs');const acorn=require('../_vendor/acorn/acorn.cjs');
const raw=fs.readFileSync(0,'utf8');if(Buffer.byteLength(raw)>2*1024*1024)throw Error('STRUCTURE_INPUT_LIMIT');
const input=JSON.parse(raw),text=input.text;
if(typeof text!=='string'||text.length>1024*1024)throw Error('STRUCTURE_SOURCE_LIMIT');
let tree;try{tree=acorn.parse(text,{ecmaVersion:'latest',sourceType:'module',allowHashBang:true});}
catch(moduleError){try{tree=acorn.parse(text,{ecmaVersion:'latest',sourceType:'script',allowHashBang:true});}
catch(scriptError){process.stdout.write(JSON.stringify({parser:'ACORN_'+acorn.version,nodes:[],imports:[],templates:[],complete:false,diagnostic:'JS_SYNTAX_UNAVAILABLE',line:moduleError.loc?.line}));process.exit(0);}}
const positions=new Uint32Array(text.length+1);let cp=0,u16=0;for(const char of text){positions[u16]=cp;if(char.length===2)positions[u16+1]=cp;u16+=char.length;positions[u16]=++cp;}
const facts=[],imports=[],templates=[];let visited=0,truncated=false;
const important=new Set(['Program','ImportDeclaration','ExportNamedDeclaration','FunctionDeclaration','FunctionExpression','ArrowFunctionExpression','ClassDeclaration','ClassExpression','VariableDeclarator','AssignmentExpression','CallExpression','NewExpression']);
function visit(node,parent=null,field='root'){
 if(!node||typeof node.type!=='string')return;if(++visited>50000){truncated=true;return;}
 let current=parent;
 if(important.has(node.type)){
  const rank=/Function|Class/.test(node.type)||node.type==='Program'||node.type==='ImportDeclaration'?0:
    node.type==='CallExpression'&&typeof node.arguments[0]?.value==='string'?1:2;
  const record={type:node.type,start:positions[node.start],end:positions[node.end],parent,field,rank};
  if(node.id?.name)record.name=node.id.name;
  if(node.callee){const target=text.slice(node.callee.start,node.callee.end);if(target.length<=180)record.target=target;}
  if(node.arguments&&typeof node.arguments[0]?.value==='string'&&node.arguments[0].value.length<=200)record.literal=node.arguments[0].value;
  current=facts.length;facts.push(record);
 }
 if((node.type==='ImportDeclaration'||node.type==='ExportNamedDeclaration'||node.type==='ExportAllDeclaration')&&typeof node.source?.value==='string')imports.push({value:node.source.value,start:positions[node.source.start],end:positions[node.source.end]});
 if(node.type==='ImportExpression'&&typeof node.source?.value==='string')imports.push({value:node.source.value,start:positions[node.source.start],end:positions[node.source.end]});
 if(node.type==='TemplateLiteral'&&templates.length<32)templates.push({start:positions[node.start],end:positions[node.end],dynamic:node.expressions.length>0});
 for(const[key,value]of Object.entries(node)){
  if(['start','end','loc','range'].includes(key))continue;
  if(Array.isArray(value))value.forEach((child,i)=>visit(child,current,key+'/'+i));
  else if(value&&typeof value.type==='string')visit(value,current,key);
 }
}
visit(tree);let indices=facts.map((_,i)=>i).sort((a,b)=>facts[a].rank-facts[b].rank||facts[a].start-facts[b].start).slice(0,128).sort((a,b)=>facts[a].start-facts[b].start||a-b);
const mapping=new Map(indices.map((old,i)=>[old,i]));const nodes=indices.map(old=>{const row={...facts[old]};let parent=row.parent;while(parent!==null&&!mapping.has(parent))parent=facts[parent].parent;row.parent=parent===null?null:mapping.get(parent);delete row.rank;return row;});
process.stdout.write(JSON.stringify({parser:'ACORN_'+acorn.version+'_ESTREE_SCOPE_PROJECTION',nodes,imports:imports.slice(0,64),templates,complete:!truncated&&indices.length===facts.length&&imports.length<=64,total_nodes:facts.length}));
