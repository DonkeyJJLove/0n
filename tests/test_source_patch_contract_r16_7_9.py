"""Owner metadata stays deterministic; model patches keep the old write gates."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from lion_studio.source_patch_contract import resolve_output, POLICY, LEGACY_POLICY
from lion_studio.store import digest


class SourcePatchContractTests(unittest.TestCase):
    def setUp(self):
        self.files=[{'path':'run_studio.py','sha256':'a'*64,'content':'main()\n','source_index':0},
            {'path':'src/second.py','sha256':'b'*64,'content':'value = 1\n','source_index':1}]
        self.order='c'*64
        self.output={'changes':[{'source_index':1,'old_text':'value = 1','new_text':'value = 2'}]}

    def test_compact_response_uses_owner_metadata_and_retains_raw_digest(self):
        output=deepcopy(self.output);files=deepcopy(self.files)
        normalized,receipt=resolve_output(output,files,self.order)
        self.assertEqual(normalized,{'schema':'lion.source-worker-edits/v1','order_digest':self.order,
            'changes':[{'path':'src/second.py','expected_sha256':'b'*64,'old_text':'value = 1','new_text':'value = 2'}]})
        self.assertEqual(receipt['policy'],POLICY);self.assertEqual(receipt['raw_output_digest'],digest(output))
        self.assertEqual(receipt['normalized_output_digest'],digest(normalized))
        self.assertEqual(receipt['source_index_table'][1],{'source_index':1,'path':'src/second.py','sha256':'b'*64})
        self.assertEqual(receipt['authority_effect'],'NONE')
        self.assertEqual(output,self.output);self.assertEqual(files,self.files)

    def test_model_cannot_supply_a_path_hash_or_order_identity(self):
        for key,value in [('path','../foreign.py'),('expected_sha256','d'*64),('order_digest','e'*64)]:
            output=deepcopy(self.output);output['changes'][0][key]=value
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'EDIT_FIELDS'):
                resolve_output(output,self.files,self.order)
        output=deepcopy(self.output);output['order_digest']='e'*64
        with self.assertRaisesRegex(ValueError,'OUTPUT_FIELDS'):resolve_output(output,self.files,self.order)

    def test_index_is_an_exact_integer_inside_the_presented_source_table(self):
        for index in (True,False,-1,2,'1',1.0,None):
            output=deepcopy(self.output);output['changes'][0]['source_index']=index
            with self.subTest(index=index),self.assertRaisesRegex(ValueError,'SOURCE_INDEX'):
                resolve_output(output,self.files,self.order)

    def test_count_and_source_table_ambiguity_are_rejected(self):
        with self.assertRaisesRegex(ValueError,'OUTPUT_FIELDS'):
            resolve_output({'changes':self.output['changes']*9},self.files,self.order)
        for change in ({'source_index':0,'old_text':'','new_text':'x'}, {'source_index':0,'old_text':'x','new_text':None}):
            with self.assertRaisesRegex(ValueError,'EDIT_TEXT'):resolve_output({'changes':[change]},self.files,self.order)
        for mutate in (lambda rows:rows[1].update(path=rows[0]['path']),lambda rows:rows[0].update(source_index=1),
                       lambda rows:rows[0].update(path='../foreign.py'),lambda rows:rows[0].update(sha256='<new_sha256>')):
            files=deepcopy(self.files);mutate(files)
            with self.assertRaisesRegex(ValueError,'SOURCE_TABLE'):resolve_output(self.output,files,self.order)

    def test_legacy_bad_metadata_is_preserved_for_the_existing_strict_verifier(self):
        legacy={'schema':'lion.source-worker-edits/v1','order_digest':'d'*64,
            'changes':[{'path':'run_studio.py','expected_sha256':'<new_sha256>','old_text':'main()','new_text':'other()'}]}
        normalized,receipt=resolve_output(legacy,self.files,self.order)
        self.assertEqual(normalized,legacy);self.assertIsNot(normalized,legacy)
        self.assertEqual(receipt['policy'],LEGACY_POLICY)
        self.assertEqual(normalized['changes'][0]['expected_sha256'],'<new_sha256>')
        self.assertEqual(normalized['order_digest'],'d'*64)
        from lion_studio.development_worker import verify_edits,intent_digest,WORKER_REF
        run={'id':'compact-owner-test','description':'Zmień wartość','source_writable':True,
            'source_pins':[{'path':r['path'],'sha256':r['sha256']} for r in self.files]}
        order={'schema':'lion.source-worker-order/v1','request_id':run['id'],'intent_digest':intent_digest(run),
            'worker_ref':WORKER_REF,'instruction':'Zmień wartość','source_refs':['run_studio.py'],'verification':['Sprawdź składnię']}
        legacy['order_digest']=digest(order)
        normalized,_=resolve_output(legacy,self.files,digest(order))
        files=self.files
        class Source:
            def read(self,path):
                row=next(r for r in files if r['path']==path)
                return {'text':row['content'],'sha256':row['sha256'],'readonly':False}
        with self.assertRaisesRegex(ValueError,'EDIT_OUTSIDE_SCOPE'):
            verify_edits(Source(),run,order,normalized)

    def test_noop_is_only_projected_and_does_not_claim_work_or_authority(self):
        normalized,receipt=resolve_output({'changes':[]},self.files,self.order)
        self.assertEqual(normalized['changes'],[]);self.assertEqual(receipt['authority_effect'],'NONE')
        self.assertIn('GATES_REQUIRED',receipt['qualification'])

    def test_worker_lpcl_compact_reply_reaches_existing_verifier_with_exact_owner_order(self):
        from lion_studio.cognitive_prompt import prompt_data
        from lion_studio.development_worker import invoke_worker,verify_edits,intent_digest,WORKER_REF
        original={'unused.py':'unused = 0\n','src/b.py':'b = 2\n','src/a.py':'a = 1\n'}
        pins=[{'path':path,'sha256':sha256(text.encode()).hexdigest()} for path,text in original.items()]
        run={'id':'compact-lpcl-integration','description':'Zmień b z 2 na 3','source_writable':True,
            'source_pins':pins,'prompt_language':'LPCL/1.2','model_output_contract':'OWNER_BOUND_PATCH_V2',
            'model_output_tokens':4096,'model_reasoning_effort':'medium','model_output_format':'json_object',
            'local_runtime_binding':{'binding_digest':'e'*64,'local_model_url':'http://127.0.0.1:8772'}}
        # The presented table follows captured pin order, not source_refs order;
        # the first unselected pin must not become model source_index zero.
        order={'schema':'lion.source-worker-order/v1','request_id':run['id'],'intent_digest':intent_digest(run),
            'worker_ref':WORKER_REF,'instruction':'Zmień b z 2 na 3','source_refs':['src/a.py','src/b.py'],
            'verification':['Sprawdź składnię i zachowaj pozostały kod']}
        reads=[];dispatches=[]
        class Source:
            def read(self,path):
                reads.append(path)
                return {'text':original[path],'sha256':sha256(original[path].encode()).hexdigest(),'readonly':False}
        raw={'changes':[{'source_index':0,'old_text':'b = 2','new_text':'b = 3'}]}
        def dispatch(operation,args):
            dispatches.append(operation)
            self.assertEqual(operation,'runtime.model.invoke')
            self.assertEqual(args['_expected_runtime_binding_digest'],'e'*64)
            self.assertEqual(args['instruction_profile'],'SOURCE_WORKER_V2')
            self.assertEqual(args['reasoning_effort'],'medium')
            self.assertEqual(args['max_tokens'],4096)
            self.assertEqual(args['response_format'],'json_object')
            data=prompt_data(args['message'])
            self.assertEqual([(r['source_index'],r['path']) for r in data['files']],[(0,'src/b.py'),(1,'src/a.py')])
            self.assertEqual(data['files'][0]['content'],original['src/b.py'])
            return {'result':{'status':'COMPLETED','provider':'local_model','answer':json.dumps(raw),
                'runtime_model_receipt':{'requested_recipient':'local_model','endpoint':'http://127.0.0.1:8772/v1/chat/completions',
                    'model_inference_observed':True,'request_payload_sha256':digest({'fixture_prompt':args['message']})}}}
        source=Source();generated=invoke_worker(dispatch,source,run,order)
        self.assertEqual(dispatches,['runtime.model.invoke'])
        self.assertEqual(generated['model_output'],raw)
        self.assertEqual(generated['source_binding_projection']['raw_output_digest'],digest(raw))
        self.assertEqual(generated['source_binding_projection']['policy'],POLICY)
        self.assertEqual(generated['source_binding_projection']['authority_effect'],'NONE')
        self.assertEqual(generated['output']['schema'],'lion.source-worker-edits/v1')
        self.assertEqual(generated['output']['order_digest'],digest(order))
        self.assertEqual(generated['output']['changes'][0]['path'],'src/b.py')
        self.assertEqual(generated['output']['changes'][0]['expected_sha256'],pins[1]['sha256'])
        changes=verify_edits(source,run,order,generated['output'])
        self.assertEqual(changes,[{'path':'src/b.py','expected_sha256':pins[1]['sha256'],'content':'b = 3\n'}])
        self.assertEqual(original,{'unused.py':'unused = 0\n','src/b.py':'b = 2\n','src/a.py':'a = 1\n'})
        self.assertNotIn('unused.py',reads)


if __name__=='__main__':unittest.main()
