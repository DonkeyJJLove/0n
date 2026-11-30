"""Explicit, bounded model overview of an immutable catalog-owned subtree.

The full catalog remains owned by CatalogStore. A reference to that local
owner is provenance, never evidence that a model can retrieve or has read it.
"""
from __future__ import annotations

from copy import deepcopy
import re

from .holomosaic import canonical, sha
from .store import ConflictError

POLICY = 'BRANCH_OVERVIEW_V1'
MAX_BYTES = 2400
MAX_NODES = 4


def _short(value, maximum):
    return str(value or '')[:maximum]


def _coverage(value):
    value = value if isinstance(value, dict) else {}
    # A complete selected catalog subtree does not make a partial source
    # observation complete. Preserve the owner's declarations independently.
    result = {key: deepcopy(value[key]) for key in (
        'status', 'complete', 'content_complete', 'analysis_complete', 'truncated') if key in value}
    result.setdefault('status', 'UNKNOWN')
    result['content_omitted_count'] = len(value.get('content_omitted', []))
    result['digest'] = sha(canonical(value))
    return result


def _order(nodes, root):
    index = {node['id']: node for node in nodes}
    children = {}
    for node in nodes:
        children.setdefault(node.get('parent_id'), []).append(node['id'])
    def key(identity):
        node = index[identity]
        source = node.get('source')
        source = source if isinstance(source, dict) else {}
        return (str(node.get('path') or source.get('path') or ''),
                str(node.get('kind') or ''), str(node.get('name') or ''), identity)
    ordered, seen, queue = [], set(), [root]
    while queue:
        identity = queue.pop(0)
        if identity in seen or identity not in index:
            continue
        seen.add(identity); ordered.append(index[identity])
        queue.extend(sorted(children.get(identity, []), key=key))
    return ordered


def _node(node, selected, text_limit):
    result = {'id': node['id'], 'name': _short(node.get('name'), 48),
              'kind': _short(node.get('kind'), 32),
              'parent_id': node.get('parent_id') if node.get('parent_id') in selected else None}
    role = node.get('semantic', {}).get('role') if isinstance(node.get('semantic'), dict) else None
    if role:
        result['role'] = _short(role, 32)
    if text_limit and node.get('description'):
        result['description'] = _short(node['description'], text_limit)
    return result


def project_catalog_scope(full, owner_coverage=None, max_bytes=MAX_BYTES):
    """Project already captured full membership; never enumerate files or send.

    expected_digest binds the complete unprojected subtree, including omitted
    nodes and edges. Local mission and projection guard fields do not rename
    that subtree. source_digest retains the existing full catalog digest.
    """
    source = full['source']
    if source.get('source') != 'CATALOG' or source.get('projection') != POLICY:
        raise ValueError('CATALOG_OVERVIEW_SCOPE_REQUIRED')
    if type(max_bytes) is not int or not 1200 <= max_bytes <= MAX_BYTES:
        raise ValueError('CATALOG_OVERVIEW_BYTE_BUDGET')
    root = source.get('root_id')
    if not root:
        roots = sorted(node['id'] for node in full['nodes'] if node.get('parent_id') is None)
        if len(roots) != 1:
            raise ValueError('CATALOG_OVERVIEW_ROOT_REQUIRED')
        root = roots[0]
    owner = {'catalog_id': source['id'], 'revision': source['revision'],
             'root_id': root, 'source_digest': full['source_digest']}
    subtree_digest = sha(canonical({**owner, 'nodes': full['nodes'],
        'relations': full['relations'], 'boundary_relations': full['boundary_relations']}))
    for field, expected in (('digest', full['source_digest']), ('expected_digest', subtree_digest)):
        supplied = source.get(field)
        if supplied is not None:
            if not isinstance(supplied, str) or not re.fullmatch('[0-9a-f]{64}', supplied):
                raise ValueError('CATALOG_OVERVIEW_DIGEST_REQUIRED')
            if supplied != expected:
                raise ConflictError('CATALOG_SCOPE_DIGEST_CHANGED: ' + field)
    ordered = _order(full['nodes'], root)
    if not ordered or ordered[0]['id'] != root or len(ordered) != len(full['nodes']):
        raise ValueError('CATALOG_OVERVIEW_MEMBERSHIP_INVALID')
    owner.update(subtree_digest=subtree_digest, node_count=len(full['nodes']),
        internal_relation_count=len(full['relations']), boundary_relation_count=len(full['boundary_relations']),
        owner_coverage=_coverage(owner_coverage), access='LOCAL_OWNER_ONLY', model_access=False,
        qualification='PINNED_CATALOG_SUBTREE_NOT_FULL_SOURCE_READ')
    # Reserve room for the caller to retain the 64-byte full-state guard in its
    # source binding after first preview. Identities are never shortened.
    # Reserve the same envelope at preview and mission binding. The mission ID
    # and digest guard must not change which nodes the model will receive.
    budget_source = {**source, 'kind': 'MISSION', 'mission_id': 'x' * 128,
                     'expected_digest': '0' * 64}
    limit = max_bytes
    for count in range(min(MAX_NODES, len(ordered)), 0, -1):
        selected = {node['id'] for node in ordered[:count]}
        edges = []
        for edge in full['relations']:
            a = edge.get('source', edge.get('source_id')); b = edge.get('target', edge.get('target_id'))
            if isinstance(a, dict): a = a.get('artifact_id') or a.get('node_id')
            if isinstance(b, dict): b = b.get('artifact_id') or b.get('node_id')
            if a in selected and b in selected:
                edges.append({'id': edge.get('id'), 'source': a, 'target': b,
                              'kind': _short(edge.get('kind', edge.get('type')), 32)})
        edges.sort(key=lambda edge: str(edge['id']))
        for edge_limit in (4, 0):
            represented = edges[:edge_limit]
            for text_limit in (64, 0):
                result = {'schema': full['schema'], 'source': deepcopy(source),
                    'source_digest': full['source_digest'],
                    'nodes': [_node(node, selected, text_limit) for node in ordered[:count]],
                    'relations': represented, 'boundary_relations': [],
                    'complete_subtree': False, 'full_scope_complete': True, 'full_scope_ref': owner,
                    'communication_projection': {'policy': POLICY,
                        'selection': 'ROOT_BREADTH_FIRST_PATH_ORDER', 'max_nodes': MAX_NODES,
                        'node_count': count, 'internal_relation_count': len(represented),
                        'omitted_node_count': len(full['nodes']) - count,
                        'omitted_internal_relation_count': len(full['relations']) - len(represented),
                        'omitted_boundary_relation_count': len(full['boundary_relations']),
                        'omitted_fields': ['payload', 'metadata', 'source', 'unrepresented_nodes_and_edges', 'text_tails'],
                        'text_limits': {'name': 48, 'kind': 32, 'role': 32, 'description': text_limit},
                        'source_contents': 'NOT_INCLUDED_IN_OVERVIEW'}}
                budget_result = {**result, 'source': budget_source}
                if len(canonical(budget_result).encode('utf-8')) <= limit:
                    return result
    raise ValueError('CATALOG_OVERVIEW_IDENTITY_BUDGET_EXCEEDED')
