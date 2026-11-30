"""Measure a llama.cpp chat before inference; never guess tokens from characters."""

ADAPTIVE_POLICY = 'ADAPTIVE_REASONING_OUTPUT_FLOOR_V1'
ADAPTIVE_MEDIUM_MIN_OUTPUT = 2048


class LocalContextCapacityError(ValueError):
    """Measured pre-inference refusal with a machine-readable audit receipt."""
    def __init__(self, receipt):
        self.local_capacity = dict(receipt)
        super().__init__('RUNTIME_LOCAL_CONTEXT_EXHAUSTED: input='+str(receipt['input_tokens'])+
            ' context='+str(receipt['context_tokens'])+'; potrzeba co najmniej '+
            str(receipt['minimum_output_tokens'])+' tokenów odpowiedzi i '+str(receipt['reserve_tokens'])+' rezerwy')


def adaptive_capacity_budget(listing,model,messages,requested,request,*,response_format=None,minimum_output=512):
    """Select an explicitly requested effort policy before one inference.

    This budget heuristic does not attest reasoning or answer quality. Both
    measurements use the same configured endpoint, messages and format; it
    never changes the input, model context, token request or provider settings.
    The caller performs the sole generation with the returned effort/budget.
    """
    try:
        medium_tokens, medium = capacity_budget(listing,model,messages,requested,request,
            reasoning_effort='medium',response_format=response_format,minimum_output=minimum_output)
    except ValueError as exc:
        # A medium chat template can exhaust the configured context while
        # the low template still fits. Other observation errors are not a
        # reason to guess capacity or continue with an unmeasured provider.
        if not str(exc).startswith('RUNTIME_LOCAL_CONTEXT_EXHAUSTED:'):
            raise
        medium_tokens = None
        medium = {'status':'CONTEXT_EXHAUSTED','reason':str(exc),
            'qualification':'MEASURED_TEMPLATE_REJECTED_BEFORE_GENERATION;NO_INPUT_TRUNCATION'}
    use_medium = (requested>=ADAPTIVE_MEDIUM_MIN_OUTPUT and medium.get('status')=='MEASURED'
        and medium_tokens>=ADAPTIVE_MEDIUM_MIN_OUTPUT)
    if use_medium:
        tokens, capacity, effort = medium_tokens, dict(medium), 'medium'
    else:
        tokens, capacity = capacity_budget(listing,model,messages,requested,request,
            reasoning_effort='low',response_format=response_format,minimum_output=minimum_output)
        capacity = dict(capacity)
        effort = 'low'
    capacity.update(requested_reasoning_effort='adaptive',effective_reasoning_effort=effort,
        reasoning_effort_policy=ADAPTIVE_POLICY,
        reasoning_effort_policy_threshold_tokens=ADAPTIVE_MEDIUM_MIN_OUTPUT,
        initial_medium_measurement=dict(medium),
        reasoning_effort_policy_qualification='EXPLICIT_CAPACITY_HEURISTIC;NOT_REASONING_OR_ANSWER_QUALITY_PROOF;ONE_GENERATION_ONLY')
    return tokens, capacity, effort

def capacity_budget(listing,model,messages,requested,request,*,reasoning_effort=None,response_format=None,minimum_output=512):
    rows=[r for r in listing.get('data',[]) if isinstance(r,dict) and r.get('id')==model]
    if len(rows)!=1 or rows[0].get('owned_by')!='llamacpp':
        return requested,{'status':'NOT_OBSERVED','qualification':'PROVIDER_DOES_NOT_DECLARE_LLAMA_CPP'}
    meta=rows[0].get('meta');context=meta.get('n_ctx') if isinstance(meta,dict) else None
    if type(context) is not int or not 512<=context<=1048576:
        raise ValueError('RUNTIME_LOCAL_CAPACITY_UNAVAILABLE: llama.cpp nie podaje aktywnego n_ctx')
    template={'model':model,'messages':messages,'add_generation_prompt':True}
    if reasoning_effort is not None:template['reasoning_effort']=reasoning_effort
    if response_format is not None:template['response_format']=response_format if isinstance(response_format,dict) else {'type':response_format}
    rendered=request('local_model','/apply-template',template)
    prompt=rendered.get('prompt') if isinstance(rendered,dict) else None
    if not isinstance(prompt,str) or len(prompt.encode())>256*1024:
        raise ValueError('RUNTIME_LOCAL_CAPACITY_UNAVAILABLE: nieprawidłowy chat template')
    value=request('local_model','/tokenize',{'content':prompt,'add_special':False,'parse_special':True})
    tokens=value.get('tokens') if isinstance(value,dict) else None
    if not isinstance(tokens,list) or len(tokens)>1048576 or any(type(t) is not int or t<0 for t in tokens):
        raise ValueError('RUNTIME_LOCAL_CAPACITY_UNAVAILABLE: nieprawidłowy wynik tokenizacji')
    if type(minimum_output) is not int or not 16<=minimum_output<=4096:
        raise ValueError('RUNTIME_LOCAL_OUTPUT_FLOOR')
    available=context-len(tokens)-64
    if available<min(minimum_output,requested):
        raise LocalContextCapacityError({'status':'CONTEXT_EXHAUSTED','input_tokens':len(tokens),
            'context_tokens':context,'requested_output_tokens':requested,
            'available_output_tokens':max(0,available),'minimum_output_tokens':min(minimum_output,requested),
            'reserve_tokens':64,'inference_count':0,
            'qualification':'EXACT_ENDPOINT_TEMPLATE_TOKENIZER;PRE_INFERENCE_REFUSAL'})
    effective=min(requested,available)
    return effective,{'status':'MEASURED','input_tokens':len(tokens),'context_tokens':context,
        'requested_output_tokens':requested,'effective_output_tokens':effective,'reserve_tokens':64,
        'qualification':'SAME_ENDPOINT_CHAT_TEMPLATE_AND_TOKENIZER;NO_GENERATION_OR_INPUT_TRUNCATION'}
