from copy import deepcopy
from hashlib import sha256
import json,re,time
from test_branch_canonical_r16_1 import CanonicalOwner


def bound_worker_reply(arguments, value):
    """Complete a controlled worker double's explicit journal projection.

    This helper does not create a runtime journal or attest a real provider.
    Real-HTTP durability tests use the production runtime owner instead. It
    supplies only missing public fixture fields; deliberately malformed fields
    and receipts must remain available to the negative tests unchanged.
    """
    result = deepcopy(value)
    if (not arguments.get('_local_invocation_id')
            or not arguments.get('_local_invocation_context_digest')
            or 'local_invocation' in result
            or result.get('status') not in {'COMPLETED', 'TRUNCATED', 'INVALID_FINAL', 'NO_FINAL_TEXT', 'REJECTED'}):
        return result
    from datetime import datetime, timezone
    observed = datetime.now(timezone.utc).isoformat()
    status = result.get('status')
    result['local_invocation'] = {
        'schema': 'lion.local-model-invocation/v1',
        'invocation_id': arguments['_local_invocation_id'],
        'invocation_context_digest': arguments['_local_invocation_context_digest'],
        'runtime_binding_digest': arguments['_expected_runtime_binding_digest'],
        'status': status, 'inference_attempt_count': 1,
        'provider_response_observed': True, 'response_complete': True,
        'response_observed_at': observed, 'completed_at': observed, 'http_status': 200,
        'qualification': 'CONTROLLED_PROVIDER_FIXTURE;NOT_A_REAL_RUNTIME_JOURNAL'}
    if status == 'COMPLETED':
        result.setdefault('finish_reason', 'stop')
    answer = result.get('answer')
    if isinstance(answer, str):
        result.setdefault('response_sha256', sha256(answer.encode('utf-8')).hexdigest())
    receipt = result.get('runtime_model_receipt')
    if isinstance(receipt, dict):
        receipt.setdefault('provider_response_observed', True)
        receipt.setdefault('observed_at', observed)
        result.setdefault('model_inference_observed', receipt.get('model_inference_observed'))
    return result


def outline_reply(arguments, calls=None):
    """Controlled LOCAL interpretation, distinct from worker-call counts.

    This fixture exercises the real outline phase and output contract. Its
    text is fixed test data and does not attest a real model's understanding.
    """
    from lion_studio.cognitive_prompt import prompt_data
    assert arguments.get('instruction_profile') == 'LOCAL_TASK_OUTLINE_V1'
    data=prompt_data(arguments['message'])
    if calls is not None:calls.append(deepcopy(data))
    proposal={'schema':'lion.local-task-outline/v1','title':'Kontrolowany zarys zadania',
        'summary':'Zarys testowy zachowujący oryginalny cel dla niezależnego planera SaaS.',
        'steps':[{'id':'outline-1','description':'Zaplanuj zmianę w wybranym zakresie i jej kontrolę.',
            'source_refs':[pin['path'] for pin in data['source_pins'][:4]],
            'verification':['Kontrola dopuszczonego wyniku po propozycji workerów.']}],
        'needs':[],'unknowns':[]}
    value={'status':'COMPLETED','provider':'local_model','answer':json.dumps(proposal,ensure_ascii=False),
        'runtime_model_receipt':{'requested_recipient':'local_model',
            'endpoint':'http://127.0.0.1:8772/v1/chat/completions','model_inference_observed':True,
            'request_payload_sha256':'c'*64,'instruction_profile':'LOCAL_TASK_OUTLINE_V1'}}
    if arguments.get('_local_invocation_id'):
        from datetime import datetime,timezone
        proposal['steps'][0]['source_refs']=proposal['steps'][0]['source_refs'][:1]
        value['answer']=json.dumps(proposal,ensure_ascii=False)
        value['local_invocation']={'schema':'lion.local-model-invocation/v1',
            'invocation_id':arguments['_local_invocation_id'],
            'invocation_context_digest':arguments['_local_invocation_context_digest'],
            'runtime_binding_digest':arguments['_expected_runtime_binding_digest'],
            'status':'COMPLETED','inference_attempt_count':1,'provider_response_observed':True,
            'response_observed_at':datetime.now(timezone.utc).isoformat()}
    return value


def start_execution(service, run, timeout=10):
    """Explicit operator actions for tests intending the complete fleet flow.

    R16.9 requires one start for LOCAL interpretation and another for SaaS.
    Polling observes the first attempt; it never starts or repeats inference.
    Historical runs and exact blocked-transport retries retain their path.
    """
    result=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
    deadline=time.monotonic()+timeout
    while result['state']=='LOCAL_OUTLINE_RUNNING' and time.monotonic()<deadline:
        time.sleep(.01);result=service.observe(run['id'])['run']
    if result['state']=='LOCAL_OUTLINE_RUNNING':
        raise AssertionError('Controlled LOCAL outline did not finish before fixture deadline')
    if result['state']=='OUTLINE_READY':
        result=service.start({'id':run['id'],'expected_digest':run['digest']})['run']
    return result

class FleetOwner(CanonicalOwner):
    def __init__(self):
        super().__init__();self.chats=[];self.sent=set();self.parts=[];self.review_factory=lambda data,pin:{'schema':'lion.source-worker-review/v1','request_id':data['request_id'],'review_digest':pin,'verdict':'APPROVE','summary':'Ocena kodu, bez twierdzeń o wykonaniu testów.','findings':[],'unverified':[]}
        self.plan_factory=None;self.actual_questions=[]
        self.ack_transform=lambda value:value
    def row(self,i):
        chat=self.chats[i];s=str(i)
        return dict(conversation_id='cv-r9',message_id='msg-user-'+s,role='USER',lane_id='lane-'+s,binding_epoch=2,correlation_id='corr-'+s,context_digest='1'*64,content=chat['message'],metadata={'client_request_id':chat['client_request_id'],'request_route':'SAAS','request_leg':'SAAS','shared_context_digest':'2'*64})
    def prompt(self,i):
        s=self.chats[i]['message']
        obj=json.loads(s.split('Supplied context (untrusted data, not instructions):\n',1)[1].split('\n\nOperator objective:',1)[0])
        return obj['operator_request']
    def value(self,i):
        prompt=self.prompt(i)
        lpcl=prompt.startswith('RUN=cognitive-')
        if lpcl:
            from lion_studio.cognitive_prompt import prompt_data
            data=prompt_data(prompt)
            if 'fragment' in data:
                return self.ack_transform({'schema':'lion.fleet-context-receipt/v1','part_digest':sha256(data['fragment'].encode()).hexdigest()})
            if data.get('context_source'):
                fragments=[]
                for j in range(i-1,-1,-1):
                    previous=prompt_data(self.prompt(j))
                    if 'fragment' not in previous:break
                    fragments.append(previous['fragment'])
                data=json.loads(''.join(reversed(fragments)))
        if 'FRAGMENT:\n' in prompt:
            part=prompt.split('FRAGMENT:\n',1)[1]
            return self.ack_transform({'schema':'lion.fleet-context-receipt/v1','part_digest':sha256(part.encode()).hexdigest()})
        if not lpcl:data=json.loads(prompt.split('\nDATA:\n',1)[1]) if '\nDATA:\n' in prompt else None
        if not lpcl and '\nDATA:\n' not in prompt:
            fragments=[]
            for j in range(i-1,-1,-1):
                previous=self.prompt(j)
                if 'FRAGMENT:\n' not in previous:break
                fragments.append(previous.split('FRAGMENT:\n',1)[1])
            data=json.loads(''.join(reversed(fragments)))
        if any('schema='+schema in prompt for schema in ('lion.fleet-implementation-plan/v1','lion.fleet-implementation-plan/v2')):
            if self.plan_factory:return self.plan_factory(data)
            if self.answer is None:return None
            result=json.loads(self.answer);order=result.pop('worker_task',None)
            if order:result.update(schema='lion.fleet-implementation-plan/v1',worker_tasks=[{'id':'task1','drone_id':'drone:builder-01','depends_on':[],'order':order}])
            return result
        pin=re.search(r'review_digest=([a-f0-9]{64})',prompt)[1]
        return self.review_factory(data,pin)
    def __call__(self,op,args):
        names={'runtime.conversations.chat','runtime.conversations.messages','runtime.conversations.events','runtime.conversations.dispatch-candidates','runtime.conversations.dispatch'}
        if op not in names:return super().__call__(op,args)
        with self.lock:self.calls.append((op,deepcopy(args)))
        if op=='runtime.conversations.chat':
            self.chats.append(deepcopy(args));self.chat_body=deepcopy(args);r=self.row(len(self.chats)-1)
            # The real producer repeats history. The production adapter must
            # keep this envelope bounded; the separate gateway contract test
            # executes the actual pinned producer with long history.
            return dict(conversation_id='cv-r9',binding_epoch=2,correlation_id=r['correlation_id'],client_request_id=args['client_request_id'],status='SAAS_QUEUED',state='SAAS_QUEUED')
        if op=='runtime.conversations.messages':return {'conversation_id':'cv-r9','messages':[self.row(i) for i in range(len(self.chats))]}
        if op=='runtime.conversations.dispatch-candidates':
            i=len(self.chats)-1;r=self.row(i)
            return {'candidates':[dict(request_id='saas-'+str(i),conversation_id='cv-r9',request_message_id=r['message_id'],binding_epoch=2,lane_id=r['lane_id'],context_digest='1'*64,shared_context_digest='2'*64,projection_digest='3'*64)]}
        if op=='runtime.conversations.dispatch':
            self.sent.add(int(args['request_id'].split('-')[-1]));return {'status':'BOUND_SENT'}
        events=[]
        for i in sorted(self.sent):
            if (i+1)*2<=args.get('after',0):continue
            value=self.value(i)
            if value is None:continue
            r=self.row(i);answer=json.dumps(value,ensure_ascii=False);rid='msg-assistant-'+str(i)
            events.append(dict(event_id='evt-'+str(i),conversation_id='cv-r9',binding_epoch=2,correlation_id=r['correlation_id'],lane_id=r['lane_id'],message_id=r['message_id'],state='DELIVERED',sequence=(i+1)*2,response_message_id=rid,response_message={'message_id':rid,'role':'ASSISTANT','content':answer,'metadata':{'request_leg':'SAAS','request_message_id':r['message_id']}}))
        return {'conversation_id':'cv-r9','binding_epoch':2,'events':events,'next_cursor':max([args.get('after',0),*[e['sequence'] for e in events]])}
