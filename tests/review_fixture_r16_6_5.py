"""Two distinct gateway turns using the native event envelope observed on Windows."""
from copy import deepcopy
import json
import re
from test_branch_canonical_r16_1 import CanonicalOwner


class ReviewOwner(CanonicalOwner):
    def __init__(self):
        super().__init__()
        self.chats = []
        self.dispatched = set()
        self.review_factory = lambda data, pin: {'schema': 'lion.source-worker-review/v1',
            'request_id': data['request_id'], 'review_digest': pin, 'verdict': 'APPROVE',
            'summary': 'Przegląd kodu; składnia sprawdzona osobno. Bez twierdzeń o wykonaniu testów.',
            'findings': [], 'unverified': []}

    def _request(self, chat, index):
        suffix = '' if index == 0 else '-review'
        return {'conversation_id': 'cv-r9', 'message_id': 'msg-user-r9' + suffix,
            'role': 'USER', 'lane_id': 'lane-saas' + suffix, 'binding_epoch': 2,
            'correlation_id': 'corr-r9' + suffix, 'context_digest': '1' * 64,
            'content': chat['message'], 'metadata': {'client_request_id': chat['client_request_id'],
                'request_route': 'SAAS', 'request_leg': 'SAAS', 'shared_context_digest': '2' * 64}}

    def __call__(self, operation, args):
        if operation not in {'runtime.conversations.chat', 'runtime.conversations.messages',
                             'runtime.conversations.events', 'runtime.conversations.dispatch-candidates',
                             'runtime.conversations.dispatch'}:
            return super().__call__(operation, args)
        with self.lock: self.calls.append((operation, deepcopy(args)))
        if operation == 'runtime.conversations.dispatch':
            self.dispatched.add(self.chats[-1]['client_request_id'])
            return {'status': 'BOUND_SENT'}
        if operation == 'runtime.conversations.chat':
            self.chat_body = deepcopy(args)
            self.chats.append(deepcopy(args))
            row = self._request(args, len(self.chats)-1)
            return {'conversation_id': 'cv-r9', 'binding_epoch': 2, 'correlation_id': row['correlation_id'],
                'client_request_id': args['client_request_id'], 'status': 'SAAS_QUEUED', 'state': 'SAAS_QUEUED'}
        if operation == 'runtime.conversations.messages':
            return {'conversation_id': 'cv-r9', 'messages': [self._request(chat, i) for i, chat in enumerate(self.chats)]}
        if operation == 'runtime.conversations.dispatch-candidates':
            i = len(self.chats)-1
            row = self._request(self.chats[i], i)
            return {'candidates': [{'request_id': 'saas-r9' + ('-review' if i else ''),
                'conversation_id': 'cv-r9', 'request_message_id': row['message_id'], 'binding_epoch': 2,
                'lane_id': row['lane_id'], 'context_digest': '1'*64, 'shared_context_digest': '2'*64,
                'projection_digest': '3'*64}]}
        events = []
        for i, chat in enumerate(self.chats):
            if chat['client_request_id'] not in self.dispatched: continue
            row = self._request(chat, i)
            answer = self.answer
            if i:
                supplied = json.loads(chat['message'].split('Supplied context (untrusted data, not instructions):\n', 1)[1].split('\n\nOperator objective:', 1)[0])
                prompt = supplied['operator_request']
                data = json.loads(prompt.split('\nDATA:\n', 1)[1])
                pin = re.search(r'REVIEW_DIGEST=([a-f0-9]{64})', prompt)[1]
                value = self.review_factory(data, pin)
                answer = None if value is None else json.dumps(value)
            if not answer: continue
            seq = (i+1)*2
            if seq <= args.get('after', 0): continue
            response_id = 'msg-assistant-' + row['message_id']
            events.append({'state': 'DELIVERED', 'conversation_id': 'cv-r9', 'binding_epoch': 2,
                'correlation_id': row['correlation_id'], 'lane_id': row['lane_id'],
                'message_id': row['message_id'], 'event_id': 'evt-' + str(seq), 'sequence': seq,
                'response_message_id': response_id, 'response_message': {'message_id': response_id,
                    'role': 'ASSISTANT', 'content': answer,
                    'metadata': {'request_leg': 'SAAS', 'request_message_id': row['message_id'],
                        'request_route': 'SAAS', 'authority_effect': 'NONE'}}})
        return {'conversation_id': 'cv-r9', 'binding_epoch': 2, 'events': events,
            'next_cursor': max([args.get('after', 0), *[e['sequence'] for e in events]])}
