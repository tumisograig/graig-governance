"""Approval requests that cannot go stale.

The audit found a security approval left pending for 12 days because nothing
escalated or expired it. Here every request has a deadline. Partway through
it is escalated, and at the deadline it expires. Expiry fails closed: the
action does not run.
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .ledger import Ledger
from .store import Store


class ApprovalClosed(RuntimeError):
    """Raised when deciding on a request that is no longer pending."""


@dataclass(frozen=True)
class Approval:
    id: int
    action: str
    payload: dict[str, Any]
    actor: str
    status: str
    created_at: datetime
    escalate_at: datetime
    expires_at: datetime
    escalated: bool
    decided_at: datetime | None
    decided_by: str | None

    @classmethod
    def _from_row(cls, r: sqlite3.Row) -> Approval:
        return cls(
            id=r["id"],
            action=r["action"],
            payload=json.loads(r["payload"]),
            actor=r["actor"],
            status=r["status"],
            created_at=datetime.fromisoformat(r["created_at"]),
            escalate_at=datetime.fromisoformat(r["escalate_at"]),
            expires_at=datetime.fromisoformat(r["expires_at"]),
            escalated=bool(r["escalated"]),
            decided_at=datetime.fromisoformat(r["decided_at"]) if r["decided_at"] else None,
            decided_by=r["decided_by"],
        )


@dataclass(frozen=True)
class Sweep:
    escalated: tuple[int, ...]
    expired: tuple[int, ...]


class Approvals:
    def __init__(
        self,
        store: Store,
        ledger: Ledger,
        ttl: timedelta = timedelta(hours=12),
        escalate_after: float = 0.5,
    ) -> None:
        if not 0 < escalate_after < 1:
            raise ValueError("escalate_after must be between 0 and 1")
        self.store = store
        self.ledger = ledger
        self.ttl = ttl
        self.escalate_after = escalate_after

    def request(
        self,
        action: str,
        payload: dict[str, Any] | None = None,
        actor: str = "agent",
        ttl: timedelta | None = None,
    ) -> Approval:
        ttl = ttl or self.ttl
        now = self.store.now()
        with self.store.transaction() as db:
            cur = db.execute(
                "INSERT INTO approvals (action, payload, actor, status, created_at, escalate_at,"
                " expires_at) VALUES (?, ?, ?, 'pending', ?, ?, ?)",
                (
                    action,
                    json.dumps(payload or {}, sort_keys=True, default=str),
                    actor,
                    now.isoformat(),
                    (now + ttl * self.escalate_after).isoformat(),
                    (now + ttl).isoformat(),
                ),
            )
            approval_id = cur.lastrowid
            self.ledger.append(
                actor,
                "approval.requested",
                {
                    "approval_id": approval_id,
                    "action": action,
                    "payload": payload or {},
                    "expires_at": now + ttl,
                },
            )
        return self.get(approval_id)

    def get(self, approval_id: int) -> Approval:
        row = self.store.db.execute(
            "SELECT * FROM approvals WHERE id = ?", (approval_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"no approval with id {approval_id}")
        return Approval._from_row(row)

    def pending(self) -> list[Approval]:
        rows = self.store.db.execute("SELECT * FROM approvals WHERE status = 'pending' ORDER BY id")
        return [Approval._from_row(r) for r in rows]

    def approve(self, approval_id: int, by: str) -> Approval:
        return self._decide(approval_id, "approved", by)

    def reject(self, approval_id: int, by: str) -> Approval:
        return self._decide(approval_id, "rejected", by)

    def _decide(self, approval_id: int, status: str, by: str) -> Approval:
        # Expire anything past its deadline first, so a late "yes" cannot
        # revive a request that already failed closed.
        self.sweep()
        with self.store.transaction() as db:
            current = self.get(approval_id)
            if current.status != "pending":
                raise ApprovalClosed(f"approval {approval_id} is already {current.status}")
            db.execute(
                "UPDATE approvals SET status = ?, decided_at = ?, decided_by = ? WHERE id = ?",
                (status, self.store.now().isoformat(), by, approval_id),
            )
            self.ledger.append(
                by, f"approval.{status}", {"approval_id": approval_id, "action": current.action}
            )
        return self.get(approval_id)

    def sweep(self) -> Sweep:
        """Escalate and expire overdue requests. Run it on a timer."""
        now = self.store.now()
        escalated: list[int] = []
        expired: list[int] = []
        with self.store.transaction() as db:
            for a in self.pending():
                if now >= a.expires_at:
                    db.execute(
                        "UPDATE approvals SET status = 'expired', decided_at = ?,"
                        " decided_by = 'system:expiry' WHERE id = ?",
                        (now.isoformat(), a.id),
                    )
                    self.ledger.append(
                        "system", "approval.expired", {"approval_id": a.id, "action": a.action}
                    )
                    expired.append(a.id)
                elif now >= a.escalate_at and not a.escalated:
                    db.execute("UPDATE approvals SET escalated = 1 WHERE id = ?", (a.id,))
                    self.ledger.append(
                        "system", "approval.escalated", {"approval_id": a.id, "action": a.action}
                    )
                    escalated.append(a.id)
        return Sweep(tuple(escalated), tuple(expired))

    def age_p95(self) -> timedelta | None:
        """95th-percentile time from request to decision (or to now, if still open)."""
        now = self.store.now()
        ages = sorted(
            (a.decided_at or now) - a.created_at
            for a in map(Approval._from_row, self.store.db.execute("SELECT * FROM approvals"))
        )
        if not ages:
            return None
        return ages[math.ceil(0.95 * len(ages)) - 1]
