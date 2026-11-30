"""Pure subject-reference normalization, without registering an observation."""


def canonical_reference(model, reference):
    if isinstance(reference, str):
        resolve = getattr(model, '_resolve_ref', None)
        if not callable(resolve):
            raise ValueError('DEVELOPMENT_REFERENCE_RESOLVER_REQUIRED')
        reference = resolve(reference)
    if (type(reference) is not dict or not isinstance(reference.get('kind'), str)
            or not reference['kind'] or not isinstance(reference.get('id'), str)
            or not reference['id']):
        raise ValueError('DEVELOPMENT_REFERENCE_REQUIRED')
    return dict(reference)


def reference_identity(model, reference):
    value = canonical_reference(model, reference)
    return tuple(value.get(key) for key in ('kind', 'id', 'project_id', 'snapshot_id'))
