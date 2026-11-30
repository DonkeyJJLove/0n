"""Known checker configuration refusals; never behavioral evidence."""
from .store import digest


class CheckConfigurationError(ValueError):
    def __init__(self,code,details):
        super().__init__(code)
        self.details=details


def recovery_progress(state,operation,result):
    """One diagnostic control recovery per candidate/plan/provider basis.

    Ordinary stall and global budgets still bound subsequent refusals. A new
    spelling of an invalid configuration cannot mint another recovery.
    """
    from .problem_generation import enabled
    if (not enabled(state) or operation.get('capability')!='source.check'
            or result.get('configuration_error') is not True):return False
    args=operation['arguments'];key=args['artifact_id'];artifact=state['artifacts'].get(key)
    if artifact is None:return False
    signature=digest([artifact,(state.get('goal_agenda') or {}).get('plan_digest'),
        state['source_pins'],args.get('behavior_provider')])
    seen=state.setdefault('checker_configuration_recovery',[])
    if signature in seen:return False
    seen.append(signature);state['stalls']=0
    return True
