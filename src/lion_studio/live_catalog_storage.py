"""Immutable catalog checkpoints with shared record shards and exact JSON readback."""
from __future__ import annotations

import hashlib
import json
import zlib
from collections import defaultdict

from .store import IntegrityError, canonical

PREFIX = b"LGC1\0"
COLLECTIONS = ("nodes", "relations")
FACTORED = ("observed_at", "snapshot_digest")


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _normalize(rows, source_key):
    """Factor repeated observation fields only when present and exactly equal.

    Each record carries a two-bit presence mask. Non-uniform and absent fields
    keep their original representation, including explicit nulls.
    """
    shared = {}
    groups = defaultdict(list)
    order = bytearray()
    for row in rows:
        mask = 0
        source = row.get(source_key)
        if isinstance(source, dict):
            source = dict(source)
            for bit, field in enumerate(FACTORED):
                if field in source and isinstance(source[field], str):
                    exemplar = shared.setdefault(field, source[field])
                    if source[field] == exemplar:
                        del source[field]
                        mask |= 1 << bit
            row = {**row, source_key: source}
        bucket = hashlib.sha256(row["id"].encode("utf-8")).digest()[0]
        groups[bucket].append([mask, row])
        order.append(bucket)
    return shared, groups, bytes(order)


def prepare(document):
    """Compute object hashes without holding the SQLite writer lock."""
    objects = {}
    def address(raw):
        sha = _hash(raw)
        objects[sha] = raw
        return sha
    descriptor = {"header": {k: v for k, v in document.items() if k not in COLLECTIONS}, "collections": {}}
    for collection, source in zip(COLLECTIONS, ("source", "source_ref")):
        shared, groups, order = _normalize(document[collection], source)
        descriptor["collections"][collection] = {
            "shared": shared,
            "buckets": {str(k): address(canonical(rows).encode("utf-8")) for k, rows in groups.items()},
            "order": address(order),
        }
    return PREFIX + zlib.compress(canonical(descriptor).encode("utf-8"), 3), objects


def store_objects(db, objects):
    # Fixed shard count keeps the variable list below SQLite's conservative default.
    ids = list(objects)
    for offset in range(0, len(ids), 500):
        batch = ids[offset:offset+500]
        marks = ",".join("?" for _ in batch)
        exists = {r[0] for r in db.execute(f"SELECT sha256 FROM live_catalog_objects WHERE sha256 IN ({marks})", batch)}
        db.executemany("INSERT INTO live_catalog_objects(sha256,payload) VALUES(?,?)",
                       ((sha, zlib.compress(objects[sha], 3)) for sha in batch if sha not in exists))


def decode(db, payload):
    def read(sha):
        row = db.execute("SELECT payload FROM live_catalog_objects WHERE sha256=?", (sha,)).fetchone()
        if row is None:
            raise IntegrityError("Brak współdzielonego obiektu katalogu.")
        raw = zlib.decompress(row[0])
        if _hash(raw) != sha:
            raise IntegrityError("Niezgodny digest współdzielonego obiektu katalogu.")
        return raw
    try:
        descriptor = json.loads(zlib.decompress(payload[len(PREFIX):]))
        result = descriptor["header"]
        for collection, source_key in zip(COLLECTIONS, ("source", "source_ref")):
            item = descriptor["collections"][collection]
            buckets = {}
            for key, sha in item["buckets"].items():
                bucket = json.loads(read(sha))
                for mask, record in bucket:
                    for idx, field in enumerate(FACTORED):
                        if mask & (1 << idx):
                            record[source_key][field] = item["shared"][field]
                buckets[int(key)] = iter(bucket)
            result[collection] = [next(buckets[k])[1] for k in read(item["order"])]
        return result
    except (ValueError, KeyError, TypeError, IndexError, StopIteration, zlib.error) as error:
        raise IntegrityError("Nie można odtworzyć checkpointu katalogu.") from error
