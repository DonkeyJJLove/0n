"""Append-only by API; hash-chain integrity, not a signature or durable store."""
from pathlib import Path
import json
from .model import Invalid, canonical, digest

GENESIS = "0" * 64


class EvidenceArchive:
    """Single-process JSONL archive. No locking/fsync/distributed consensus.

    An external trusted expected_head is required to detect truncation or a full
    rewritten chain. An unanchored chain only detects inconsistent local records.
    """
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def _records(self) -> list[dict]:
        if not self.path.exists():
            return []
        try:
            return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines()]
        except (ValueError, UnicodeError) as exc:
            raise Invalid("malformed evidence archive") from exc

    def verify(self, expected_head: str | None = None) -> dict:
        previous = GENESIS
        records = self._records()
        for i, record in enumerate(records):
            if not isinstance(record, dict) or set(record) != {"index", "previous", "payload", "record_sha256"}:
                raise Invalid("invalid evidence record")
            content = {k: record[k] for k in ("index", "previous", "payload")}
            if record["index"] != i or record["previous"] != previous or digest(content) != record["record_sha256"]:
                raise Invalid("evidence chain mismatch")
            previous = record["record_sha256"]
        if expected_head is not None and previous != expected_head:
            raise Invalid("externally anchored head mismatch")
        return dict(records=len(records), head=previous, externally_anchored=expected_head is not None,
                    authenticity="not established", durability="no fsync guarantee")

    def append(self, payload: dict) -> dict:
        state = self.verify()
        content = dict(index=state["records"], previous=state["head"], payload=payload)
        record = dict(**content, record_sha256=digest(content))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(canonical(record) + "\n")
        self.verify(record["record_sha256"])
        return record
