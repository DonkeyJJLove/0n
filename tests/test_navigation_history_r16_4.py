"""The view alias and the actual artifact share mission history in the UI."""
import json
from pathlib import Path
import subprocess
import unittest

class NavigationHistoryTests(unittest.TestCase):
    def test_boundary_and_actual_node_query_the_same_history_but_prepare_keeps_display_reference(self):
        source = Path(__file__).resolve().parents[1] / 'src/lion_studio/web/branch-development.js'
        script = '''import fs from 'node:fs'; import assert from 'node:assert/strict';
const source=fs.readFileSync(process.argv[1],'utf8');
const {createBranchClient}=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
const ref={kind:'ARTIFACT',id:'file:server',revision:1,project_id:'project'};
const run={subject_ref:ref,id:'mission'}; const calls=[];
const client=createBranchClient(async(path,body)=>{calls.push({path,body}); return path.includes('/runs?')?{items:[run]}:{run};});
const boundary={subject:{ref:{...ref,id:'scope-boundary:display'},context:{project_id:'project'}},record:{metadata:{navigation_role:'context_boundary',navigation_target_id:ref.id}}};
const actual={subject:{ref},record:{metadata:{catalog_node_id:ref.id}}};
assert.deepEqual(await client.list(boundary),await client.list(actual));
assert.equal(calls[0].path,calls[1].path);
await client.prepare({id:'request',description:'plan',context:boundary});
assert.equal(calls[2].body.ref.id,'scope-boundary:display');
assert.equal(boundary.subject.ref.id,'scope-boundary:display');
console.log('PASS');'''
        result = subprocess.run(['node', '--input-type=module', '-e', script, str(source)],
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'PASS')

class StableMissionProjectionTests(unittest.TestCase):
    def test_preview_and_long_mission_envelope_choose_identical_representatives(self):
        from copy import deepcopy
        from lion_studio.catalog_scope_projection import project_catalog_scope
        full = {'schema':'0n.operating-space/v1', 'source':{'kind':'PROJECT',
            'source':'CATALOG','projection':'BRANCH_OVERVIEW_V1','id':'catalog:'+'x'*100,'revision':1,'root_id':'root'},
            'source_digest':'a'*64,'complete_subtree':True,
            'nodes':[{'id':'root','name':'root','kind':'file','parent_id':None}]+
                [{'id':'symbol:'+str(i)+'x'*80,'name':'symbol'+str(i),'kind':'class',
                  'parent_id':'root'} for i in range(20)],
            'relations':[],'boundary_relations':[]}
        before = project_catalog_scope(full)
        mission = deepcopy(full)
        mission['source'].update(kind='MISSION',mission_id='mission-'+'x'*100,
            expected_digest=before['full_scope_ref']['subtree_digest'])
        after = project_catalog_scope(mission)
        self.assertEqual(before['nodes'], after['nodes'])
        self.assertEqual(before['communication_projection'], after['communication_projection'])
        self.assertEqual(before['full_scope_ref'], after['full_scope_ref'])
