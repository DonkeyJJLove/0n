"""Bounded feedback projection; full reviews remain in candidate_history."""
from .store import digest

def legacy_feedback(review,behavior,package_digest):
    full={'review':review,'behavior':behavior,'review_package_digest':package_digest}
    findings=[*behavior.get('findings',[]),*review['findings'],*review['unverified']]
    selected=[];remaining=650
    for item in findings:
        text=str(item)
        if remaining<=0:break
        part=text[:min(240,remaining)];selected.append(part);remaining-=len(part)
    return {'policy':'FINITE_REVIEW_REPAIR_V1','candidate_round':2,'round_limit':2,
        'previous_review_digest':package_digest,'feedback_digest':digest(full),
        'findings':selected,'projection':'BOUNDED_EXCERPTS; COMPLETE_REVIEW_ARCHIVED',
        'omitted_characters':max(0,sum(len(str(s)) for s in findings)-sum(len(s) for s in selected))}


def feedback(review,behavior,package_digest,*,policy='FINITE_REVIEW_REPAIR_V1',candidate_changes=None):
    if policy=='FINITE_REVIEW_REPAIR_V1':return legacy_feedback(review,behavior,package_digest)
    from copy import deepcopy
    full={'review':review,'behavior':behavior,'review_package_digest':package_digest}
    return {'policy':policy,'candidate_round':2,'round_limit':2,'previous_review_digest':package_digest,
        'candidate_digest':digest(candidate_changes),'feedback_digest':digest(full),
        'review':deepcopy(review),'behavior':deepcopy(behavior),
        'projection':'COMPLETE_ACTIONABLE_FINDINGS_AND_FAILED_CASES;SUMMARY_MAY_BE_OMITTED_WITH_EXPLICIT_RECEIPT'}


def worker_feedback(value):
    """No string slicing: preserve every actionable finding and failed case."""
    if value.get('policy')!='FINITE_REVIEW_REPAIR_V2':return value
    from copy import deepcopy
    review=value['review'];behavior=value['behavior']
    cases=behavior.get('cases',[])
    # Stub exception payloads test propagation; they are never source-code
    # requirements. Keep the raw observations in the digest-bound archive.
    fixture_values={e[k] for c in cases for e in [c.get('expected',{}).get('exception')]
        if isinstance(e,dict) for k in ('code','message') if isinstance(e.get(k),str) and e[k]}
    def prose(text):
        if isinstance(text,str):
            for literal in sorted(fixture_values,key=lambda s:(-len(s),s)):
                text=text.replace(literal,'[TEST_ONLY_EXCEPTION_VALUE]')
        return text
    def exception_view(exception,expected=None,*,observed=False):
        if not isinstance(exception,dict):return deepcopy(exception)
        result={k:deepcopy(exception[k]) for k in ('type','same_instance') if k in exception}
        if 'code' in exception:
            code=exception['code']
            result['exit_code_class']='NONE_OR_ZERO' if code is None or code==0 else 'OTHER'
            if observed and isinstance(expected,dict) and 'code' in expected:
                result['same_exit_code_value']=code==expected['code']
        # Unexpected code errors remain actionable (e.g. NameError: outcome).
        # Messages of the expected stub exception are deliberately symbolic.
        if observed and isinstance(exception.get('message'),str):
            if not isinstance(expected,dict) or exception.get('type')!=expected.get('type'):
                result['message']=prose(exception['message'])
            elif 'message' in expected:
                result['same_message_value']=exception['message']==expected['message']
        return result
    # Passed cases and duplicate prose are not needed to locate remaining defects.
    def counterexample(c):
        expected=c.get('expected',{});observed=c.get('observed',{});violations=c.get('violations',[])
        # Keep complete counterexamples for failed assertions. Successful
        # assertions are already preserved in the archived evidence, not repeated.
        text=' '.join(violations);e={};o={}
        keys=[]
        if 'outcome' in text:keys.append('outcome')
        if 'exception' in text or 'exit object' in text:keys.append('exception')
        if 'argv' in text:keys.append('argv')
        if 'duration' in text:keys.append('duration')
        for key in keys:
            if key=='exception':
                e[key]=exception_view(expected.get(key));o[key]=exception_view(observed.get(key),expected.get(key),observed=True)
            else:e[key]=deepcopy(expected.get(key));o[key]=deepcopy(observed.get(key))
        if 'print' in text or 'newline' in text:o['stdout']=prose(observed.get('stdout'));o['lines']=observed.get('lines')
        if 'clock' in text:o['clock_reads']=deepcopy(observed.get('clock_reads'))
        return {'case':c['case'],'line':c.get('line'),'violations':[prose(v) for v in violations],'expected':e,'observed':o}
    return {'policy':value['policy'],'feedback_digest':value['feedback_digest'],
        'candidate_digest':value['candidate_digest'],
        'basis':'DATA.files IS THE REJECTED CANDIDATE; RETURN EDITS AGAINST THOSE EXACT BYTES',
        'exception_contract':'PROPAGATE_SAME_CAUGHT_OBJECT_WITH_BARE_RAISE; STUB_VALUES_ARE_NOT_SOURCE',
        'findings':[prose(v) for v in review['findings']],
        'failed_checks':[] if cases else [prose(v) for v in behavior.get('findings',[])],
        'counterexamples':[counterexample(c) for c in cases if c['status']!='PASS'],
        'regression_contract':[{'case':c['case'],'previous_status':c['status'],'expected':{'outcome':c.get('expected',{}).get('outcome'),
            'exception':exception_view(c.get('expected',{}).get('exception'))}} for c in cases],
        'unverified':[prose(v) for v in review['unverified']],
        'summary':prose(review['summary']),
        'omissions':{'passed_cases':sum(c['status']=='PASS' for c in cases),
            'duplicate_case_findings_digest':digest(behavior.get('findings',[])) if cases else None,
            'passed_assertions':'OBSERVATIONS_OMITTED; expected outcomes/exceptions retained in regression_contract',
            'test_only_exception_payloads':{'projection':'SYMBOLIC_TYPE_IDENTITY_EXIT_CLASS',
                'digest':digest([c.get('expected',{}).get('exception') for c in cases])},
            'complete_evidence':'candidate_history; bound by feedback_digest'}}
