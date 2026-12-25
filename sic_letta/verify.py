"""Poster-side result verification and a tamper-evident audit log.

Why this exists: a stateful Letta poster agent should never accept (and pay
for) a submission just because one arrived. It remembers the expected
deliverable hash in its own memory, compares it with the hash the worker
submitted, and only then plans an accept. A mismatch plans a dispute; a
missing submission plans a wait. The decision is a pure function so it can
be unit-tested offline and replayed from the audit log.

The audit log is a SHA-256 hash chain: every entry commits to the previous
entry's hash, so a later edit, deletion, or reordering is detectable with
``verify_chain``. Values that look like private keys (64 hex chars, with or
without a 0x prefix) are redacted before they can enter the log.
"""
from __future__ import annotations

import hashlib
import json
import re
import time

_SECRET_RE = re.compile(r"\b(?:0x)?[0-9a-fA-F]{64}\b")
GENESIS = "0" * 64


def canonical_hash(payload: object) -> str:
    """SHA-256 of the canonical JSON encoding of ``payload`` (hex, no 0x).

    Dict key order and whitespace never change the hash, so a poster and a
    worker hashing the same deliverable independently agree.
    """
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _norm(h: str | None) -> str:
    return (h or "").strip().lower().removeprefix("0x")


def plan_poster_action(expected_hash: str, submitted_hash: str | None,
                       status: str = "") -> dict:
    """Decide what a poster agent should do about a task.

    Returns ``{"action": "accept" | "dispute" | "wait", "reason": str}``.
    Accept only on an exact hash match; never accept on a missing or
    mismatched submission.
    """
    expected, submitted = _norm(expected_hash), _norm(submitted_hash)
    if not expected:
        return {"action": "wait", "reason": "no expected hash recorded; refusing to judge blind"}
    if not submitted:
        return {"action": "wait", "reason": f"no submission yet (status={status or 'unknown'})"}
    if submitted == expected:
        return {"action": "accept", "reason": "submitted hash matches the expected deliverable"}
    return {"action": "dispute",
            "reason": "submitted hash does not match the expected deliverable"}


def redact(value: object) -> object:
    """Replace anything that looks like a private key with ``[redacted]``."""
    if isinstance(value, str):
        return _SECRET_RE.sub("[redacted]", value)
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


class AuditLog:
    """Append-only, hash-chained record of tool calls and decisions."""

    def __init__(self) -> None:
        self.entries: list[dict] = []

    def append(self, event: str, detail: object = None) -> dict:
        prev = self.entries[-1]["hash"] if self.entries else GENESIS
        entry = {
            "seq": len(self.entries),
            "ts": int(time.time()),
            "event": event,
            "detail": redact(detail),
            "prev": prev,
        }
        entry["hash"] = canonical_hash({k: entry[k] for k in
                                        ("seq", "ts", "event", "detail", "prev")})
        self.entries.append(entry)
        return entry

    def verify_chain(self) -> bool:
        prev = GENESIS
        for i, entry in enumerate(self.entries):
            if entry.get("seq") != i or entry.get("prev") != prev:
                return False
            expect = canonical_hash({k: entry[k] for k in
                                     ("seq", "ts", "event", "detail", "prev")})
            if entry.get("hash") != expect:
                return False
            prev = entry["hash"]
        return True
