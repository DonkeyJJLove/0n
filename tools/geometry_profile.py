"""Construct and verify the proposed 14-face reference polyhedron; stdlib only."""
from itertools import permutations, product
from collections import Counter
from pathlib import Path
import json
import math


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def build():
    vertices = sorted({p for a, b in product((-1, 1), repeat=2) for p in permutations((0, a, 2*b))})
    names = ['identity', 'contract', 'boundary', 'provenance', 'lifecycle', 'observability']
    planes = [(name, tuple(sign if axis == j else 0 for j in range(3)), 2)
              for name, (axis, sign) in zip(names, product(range(3), (1, -1)))]
    hexes = [('input', (-1, -1, -1)), ('output', (1, 1, 1)),
             ('context', (-1, -1, 1)), ('knowledge', (1, 1, -1)),
             ('cognition', (-1, 1, -1)), ('composition', (1, -1, 1)),
             ('routing', (-1, 1, 1)), ('evolution', (1, -1, -1))]
    planes.extend((name, normal, 3) for name, normal in hexes)
    faces = []
    incidence = Counter()
    for name, normal, offset in planes:
        indexes = [i for i, v in enumerate(vertices) if dot(v, normal) == offset]
        center = tuple(sum(vertices[i][j] for i in indexes) / len(indexes) for j in range(3))
        u = tuple(vertices[indexes[0]][j] - center[j] for j in range(3))
        u_len = math.sqrt(dot(u, u))
        u = tuple(x / u_len for x in u)
        n_len = math.sqrt(dot(normal, normal))
        n = tuple(x / n_len for x in normal)
        v = cross(n, u)
        indexes.sort(key=lambda i: math.atan2(dot(tuple(vertices[i][j]-center[j] for j in range(3)), v),
                                             dot(tuple(vertices[i][j]-center[j] for j in range(3)), u)))
        for i, j in zip(indexes, indexes[1:] + indexes[:1]):
            incidence[tuple(sorted((i, j)))] += 1
        faces.append(dict(face_id=name, shape='square' if len(indexes)==4 else 'hexagon',
                          normal=list(normal), offset=offset, vertices=indexes, centroid=list(center)))
    assert len(vertices) == 24 and len(faces) == 14
    assert Counter(len(f['vertices']) for f in faces) == {4: 6, 6: 8}
    assert len(incidence) == 36 and set(incidence.values()) == {2}
    assert all(sum((vertices[i][k]-vertices[j][k])**2 for k in range(3)) == 2 for i, j in incidence)
    assert all(dot(point, normal) <= offset for point in vertices for _, normal, offset in planes)
    assert len(vertices) - len(incidence) + len(faces) == 2
    adjacency = {}
    for f in faces:
        adjacency[f['face_id']] = [g['face_id'] for g in faces if g != f and len(set(f['vertices']) & set(g['vertices'])) == 2]
        assert len(adjacency[f['face_id']]) == len(f['vertices'])
    return dict(schema='lion.polyhedral.geometry.candidate.v1', profile='truncated-octahedron-14',
                status='REFERENCE_PROJECTION_NOT_SEMANTIC_AUTHORITY', units='arbitrary display units',
                vertices=vertices, edges=sorted(incidence), faces=faces, adjacency=adjacency,
                verification=dict(vertex_count=24, edge_count=36, face_count=14, euler_characteristic=2,
                                  every_edge_has_two_faces=True, squared_edge_length=2,
                                  all_vertices_satisfy_halfspaces=True))


if __name__ == '__main__':
    root = Path(__file__).resolve().parents[1]
    profile = build()
    (root / 'specs').mkdir(exist_ok=True)
    (root / 'specs' / 'geometry_profile.json').write_text(json.dumps(profile, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(profile['verification'], indent=2))
