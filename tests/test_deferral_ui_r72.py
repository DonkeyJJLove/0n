"""Display the actual boundary without treating a missing peer as agreement."""
from pathlib import Path
import json
import shutil
import subprocess
import unittest


class DeferralStatusUITests(unittest.TestCase):
    def test_review_boundaries_are_specific_stopped_non_dispatching_projections(self):
        source = Path(__file__).resolve().parents[1] / 'src/lion_studio/web/problem-solving.js'
        script = r'''
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const context=vm.createContext({fetch(){throw Error('Projection dispatched an operation');}});
vm.runInContext(fs.readFileSync(process.argv[1],'utf8').replace(/^export /gm,''),context);
const cases=[
 ['DEFERRAL_REVIEW_UNAVAILABLE','Druga ocena propozycji odroczenia jest niedostępna','Odroczenie nie zostało potwierdzone'],
 ['DEFERRAL_REVIEW_INPUT_BUDGET','przekracza limit recenzenta','Ocena nie została wysłana'],
 ['DEFERRAL_REVIEW_INVALID','nie spełnia kontraktu','Nie wykonano proponowanego działania']
];
for(const [reason,explanation,effect] of cases){
 const before={state:'DEFERRED',step:1,active_call:null,defer:{reason},deferral_review:{status:'REQUIRES_REVIEW'}};
 const original=JSON.stringify(before),result=context.problemExecution(before);
 assert.equal(result.stopped,true);assert.equal(result.waiting,false);assert.equal(result.reason,reason);
 assert(result.text.includes(explanation));assert(result.text.includes(effect));
 assert(result.text.includes('Brak wykonywanej operacji'));
 assert(!result.text.includes('Szczegóły przeszkody są zapisane poniżej.'));
 assert.equal(JSON.stringify(before),original);
}
const unknown=context.problemExecution({state:'DEFERRED',step:1,defer:{reason:'UNRECOGNIZED_BOUNDARY'}});
assert(unknown.text.includes('Szczegóły przeszkody są zapisane poniżej.'));
console.log(JSON.stringify({status:'PASS',review_boundaries:cases.length}));
'''
        result = subprocess.run([shutil.which('node'), '-e', script, str(source)], capture_output=True,
                                text=True, encoding='utf-8', timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(json.loads(result.stdout)['review_boundaries'], 3)


if __name__ == '__main__':
    unittest.main()
