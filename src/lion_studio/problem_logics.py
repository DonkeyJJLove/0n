"""Registered semantic process logics; selection never grants execution rights."""
from copy import deepcopy
from .store import digest
from .problem_kernel import POLICY

TIGER = {'id':'TIGER','name':'Tiger','label':'Tiger','version':1,
    'policy':POLICY,'available':True,
    'description':'Rozpoznanie, plan, konstrukcja i sprawdzenie rezultatu w adaptacyjnej pętli.'}


def catalog():
    return {'schema':'lion.problem-logics/v1','default':'TIGER',
        'logics':[deepcopy(TIGER)],'qualification':'REGISTERED_IMPLEMENTATIONS_ONLY;NOT_EXECUTION_AUTHORITY'}


def bind(identifier='TIGER'):
    if type(identifier) is not str or identifier!='TIGER':
        raise ValueError('PROBLEM_SEMANTIC_LOGIC_UNAVAILABLE')
    value=deepcopy(TIGER)
    return {'id':identifier,'version':value['version'],'policy':value['policy'],
        'definition_digest':digest(value),'authority_effect':'NONE'}
