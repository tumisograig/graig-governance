"""Append-only, hash-chained log of everything the agent decided or did.

Each entry stores the hash of the entry before it, so changing or deleting
any row breaks the chain from that point on. verify() walks the chain and
reports the first row that does not check out.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from .store import Store

GENESIS = "0" * 64


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _digest(seq: int, ts: str, actor: str, kind: str, payload: str, prev_hash: str) -> str:
    body = json.dumps([seq, ts, actor, kind, payload, prev_hash], separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


@dataclass(frozen=True)
class Entry:
    seq: int
    ts: str
    actor: str
    kind: str
    payload: dict[str, Any]
    hash: str


@dataclass(frozen=True)
class Verification:
    ok: bool
    entries: int
    first_bad_seq: int | None = None
    head: str = GENESIS


class Ledger:
    def __init__(self, store: Store) -> None:
        self.store = store

    def append(self, actor: str, kind: str, payload: dict[str, Any] | None = None) -> Entry:
        body = _canonical(payload or {})
        with self.store.transaction() as db:
            last = db.execute("SELECT seq, hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
            seq = last["seq"] + 1 if last else 1
            prev = last["hash"] if last else GENESIS
            ts = self.store.now().isoformat()
            digest = _digest(seq, ts, actor, kind, body, prev)
            db.execute(
                "INSERT INTO ledger (seq, ts, actor, kind, payload, prev_hash, hash)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (seq, ts, actor, kind, body, prev, digest),
            )
        return Entry(seq, ts, actor, kind, json.loads(body), digest)

    def entries(self, kind: str | None = None) -> list[Entry]:
        sql = "SELECT * FROM ledger"
        args: tuple[str, ...] = ()
        if kind is not None:
            sql += " WHERE kind = ?"
            args = (kind,)
        rows = self.store.db.execute(sql + " ORDER BY seq", args)
        return [
            Entry(r["seq"], r["ts"], r["actor"], r["kind"], json.loads(r["payload"]), r["hash"])
            for r in rows
        ]

    def verify(self) -> Verification:
        """Recompute every hash. Catches edits, deletions and reordering.

        Removing entries from the *end* leaves a valid shorter chain; to catch
        that, record head() somewhere outside this database and compare.
        """
        prev = GENESIS
        count = 0
        for row in self.store.db.execute("SELECT * FROM ledger ORDER BY seq"):
            count += 1
            expected = _digest(
                row["seq"], row["ts"], row["actor"], row["kind"], row["payload"], prev
            )
            if row["seq"] != count or row["prev_hash"] != prev or row["hash"] != expected:
                return Verification(False, count, row["seq"], prev)
            prev = row["hash"]
        return Verification(True, count, None, prev)

    def head(self) -> str:
        row = self.store.db.execute("SELECT hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
        return row["hash"] if row else GENESIS
