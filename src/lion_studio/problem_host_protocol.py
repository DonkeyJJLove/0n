"""Facts about supplied owners, never completed work or acceptance evidence."""


def view(state):
    return {'source.worker':'merges file patches into source_artifact_id',
        'problem.finish':'candidate tests -> independent full-goal review (last_review) -> allowed source writes+readback',
        'review_provider':state.get('review_provider','AUTO'),
        'publish_sources':state.get('publish_sources',False),
        'scope':'FUTURE_HOST_PROTOCOL;NOT_COMPLETED;OTHER_REQUESTED_PRODUCTS_REMAIN'}
