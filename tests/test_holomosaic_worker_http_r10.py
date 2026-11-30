from pathlib import Path
import json
import time
from test_holomosaic_http_r10 import HolomosaicHTTPTests
from test_studio_communication_worker_r9 import running,TOKEN,worker
from lion_studio.communication_workers import SCHEMA

class HolomosaicWorkerHTTPTests(HolomosaicHTTPTests):
 def test_registered_deterministic_worker_is_in_same_artifact_graph(self):
  root=Path(self.tmp.name);token=root/'worker-token';token.write_text(TOKEN)
  with running(root/'worker.sqlite3') as (origin,_):
   (root/'communication-workers.json').write_text(json.dumps({'schema':SCHEMA,'workers':[{'worker_ref':'worker.json.local','origin':origin,'contract_ref':SCHEMA,'capabilities':list(worker.CAPABILITIES),'token_file':str(token),'timeout_seconds':10}]}))
   cv=self.api('conversation',{'name':'worker'});p=self.api('plan',{'request_id':'hm-worker-http','conversation_id':cv['id'],'message':'Digest artifact','route':'WORKER','worker':{'worker_ref':'worker.json.local','capability':'json.digest','arguments':{'value':{'artifact':1}}}})
   self.api('execute',{'request_id':p['id'],'identity_digest':p['identity_digest']})
   end=time.monotonic()+15
   while time.monotonic()<end:
    r=self.api('exchange?id='+p['id'])
    if r['state'] in ('DELIVERED','FAILED'):break
    time.sleep(.05)
   self.assertEqual(r['state'],'DELIVERED',r.get('error'));self.assertEqual(r['proof']['response_transport'],'DETERMINISTIC_WORKER_PROTOCOL');self.assertIn('worker_receipt',r['proof']['provider_result'])
