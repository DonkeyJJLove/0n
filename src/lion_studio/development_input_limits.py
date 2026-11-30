"""Versioned character ceilings; provider token admission remains independent."""
from copy import deepcopy

LEGACY_LOCAL_PROMPT_CHARACTERS = 12000
LOCAL_MODEL_TRANSPORT_CHARACTERS = 30000
OUTLINE_INPUT_POLICY = 'LOCAL_OUTLINE_30000_CHARACTERS_V1'
_CONTRACT = {
    'policy': OUTLINE_INPUT_POLICY,
    'prompt_characters': 30000,
    'transport_characters': LOCAL_MODEL_TRANSPORT_CHARACTERS,
    'includes': 'COMPLETE_LPCL_PROMPT',
    'provider_tokens': 'RUNTIME_CHAT_TEMPLATE_AND_TOKENIZER_BEFORE_DISPATCH',
    'input_truncation': False,
}


def outline_input_contract():
    return deepcopy(_CONTRACT)


def outline_character_limit(run):
    value = run.get('outline_input_contract')
    if value is None:
        return LEGACY_LOCAL_PROMPT_CHARACTERS
    if type(value) is not dict or value != _CONTRACT:
        raise ValueError('LOCAL_OUTLINE_INPUT_CONTRACT_CHANGED')
    return value['prompt_characters']
