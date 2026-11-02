"""Turning "don't do that" into policy.

The audit found that no correction ever became a rule. The root cause was
upstream: proposals were generated from low-confidence voice transcripts, so
they were noisy and nobody approved them. This module gates on input
confidence. Clear corrections that tighten policy become rules immediately.
Unclear ones, and any correction that would loosen policy, are held for a
one-tap human confirmation. Nothing is silently dropped.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from .ledger import Ledger
from .policy import Policy, Tier
from .store import Store


@dataclass(frozen=True)
class Correction:
    id: int
    text: str
    source: str
    confidence: float
    pattern: str
    tier: Tier
    status: str  # rule | held | rejected
    hold_reason: str | None
    rule_id: int | None

    @classmethod
    def _from_row(cls, r: sqlite3.Row) -> Correction:
        return cls(
            r["id"],
            r["text"],
            r["source"],
            r["confidence"],
            r["pattern"],
            Tier(r["tier"]),
            r["status"],
            r["hold_reason"],
            r["rule_id"],
        )


class Corrections:
    def __init__(
        self, store: Store, ledger: Ledger, policy: Policy, min_confidence: float = 0.8
    ) -> None:
        self.store = store
        self.ledger = ledger
        self.policy = policy
        self.min_confidence = min_confidence

    def submit(
        self,
        text: str,
        pattern: str,
        tier: Tier,
        source: str = "chat",
        confidence: float = 1.0,
        actor: str = "owner",
    ) -> Correction:
        """Record a correction such as "always ask before posting" (social.post*, APPROVE).

        `confidence` is how sure we are the input says what we think it says:
        1.0 for typed text, the transcription score for a voice note.
        """
        hold_reason = None
        if confidence < self.min_confidence:
            hold_reason = f"input confidence {confidence:.2f} is below {self.min_confidence:.2f}"
        elif tier.rank < self.policy.classify(pattern).tier.rank:
            hold_reason = "it would loosen policy, which always needs a human"

        with self.store.transaction() as db:
            cur = db.execute(
                "INSERT INTO corrections (text, source, confidence, pattern, tier, status,"
                " hold_reason, created_at) VALUES (?, ?, ?, ?, ?, 'held', ?, ?)",
                (text, source, confidence, pattern, tier.value, hold_reason, self.store.now().isoformat()),
            )
            correction_id = cur.lastrowid
            self.ledger.append(
                actor,
                "correction.received",
                {"correction_id": correction_id, "pattern": pattern, "tier": tier.value,
                 "confidence": confidence, "held": hold_reason},
            )
            if hold_reason is None:
                self._promote(correction_id, actor)
        return self.get(correction_id)

    def confirm(self, correction_id: int, by: str) -> Correction:
        with self.store.transaction():
            if self.get(correction_id).status != "held":
                raise ValueError(f"correction {correction_id} is not waiting for confirmation")
            self._promote(correction_id, by)
        return self.get(correction_id)

    def reject(self, correction_id: int, by: str) -> Correction:
        with self.store.transaction() as db:
            if self.get(correction_id).status != "held":
                raise ValueError(f"correction {correction_id} is not waiting for confirmation")
            db.execute("UPDATE corrections SET status = 'rejected' WHERE id = ?", (correction_id,))
            self.ledger.append(by, "correction.rejected", {"correction_id": correction_id})
        return self.get(correction_id)

    def get(self, correction_id: int) -> Correction:
        row = self.store.db.execute(
            "SELECT * FROM corrections WHERE id = ?", (correction_id,)
        ).fetchone()
        if row is None:
            raise KeyError(f"no correction with id {correction_id}")
        return Correction._from_row(row)

    def held(self) -> list[Correction]:
        rows = self.store.db.execute("SELECT * FROM corrections WHERE status = 'held' ORDER BY id")
        return [Correction._from_row(r) for r in rows]

    def _promote(self, correction_id: int, actor: str) -> None:
        c = self.get(correction_id)
        rule = self.policy.add_rule(c.pattern, c.tier, f"correction #{c.id}: {c.text}", actor)
        self.store.db.execute(
            "UPDATE corrections SET status = 'rule', rule_id = ? WHERE id = ?", (rule.id, c.id)
        )
