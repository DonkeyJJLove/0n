"""Read the gateway event contract without inventing delivery or provider identity."""


def delivered_response(event, request, conversation_id):
    if not isinstance(event, dict) or event.get('state') != 'DELIVERED':
        return None
    if (event.get('correlation_id') != request['correlation_id']
            or event.get('lane_id') != request['lane_id']):
        return None
    if (event.get('conversation_id', conversation_id) != conversation_id
            or event.get('binding_epoch', request['binding_epoch']) != request['binding_epoch']):
        return None
    response = event.get('response_message')
    if not isinstance(response, dict):
        return None
    metadata = response.get('metadata') or {}
    if not isinstance(metadata, dict):
        raise ValueError('COMMUNICATION_DELIVERY_CONTRACT_MISMATCH')
    # Native gateway: event.message_id names the USER request; the provider
    # and request alias live in response_message.metadata. Older adapters put
    # them on the event. Agreeing duplicates are legal, contradictory ones not.
    ids = [container[key] for container, key in (
        (event, 'request_message_id'), (event, 'message_id'),
        (metadata, 'request_message_id')) if key in container]
    providers = [container[key] for container, key in (
        (event, 'provider'), (metadata, 'request_leg')) if key in container]
    if not ids or not providers:
        raise ValueError('COMMUNICATION_DELIVERY_CONTRACT_MISMATCH')
    if any(value != ids[0] for value in ids) or any(value != providers[0] for value in providers):
        raise ValueError('COMMUNICATION_DELIVERY_CONTRACT_MISMATCH')
    if ids[0] != request['message_id'] or providers[0] != 'SAAS':
        return None
    for key, expected in (('conversation_id', conversation_id), ('binding_epoch', request['binding_epoch']),
                          ('correlation_id', request['correlation_id']), ('lane_id', request['lane_id'])):
        if key in response and response[key] != expected:
            raise ValueError('COMMUNICATION_DELIVERY_CONTRACT_MISMATCH')
    if (response.get('message_id') != event.get('response_message_id')
            or not response.get('message_id') or not event.get('event_id')
            or response.get('role') != 'ASSISTANT'
            or not isinstance(response.get('content'), str) or not response['content'].strip()):
        raise ValueError('COMMUNICATION_DELIVERY_CONTRACT_MISMATCH')
    return response
