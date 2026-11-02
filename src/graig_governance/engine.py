"""The single entry point an agent calls before every action."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from .approvals import Approvals
from .corrections import Corrections
from .ledger import Ledger
from .metrics import Metric, compute
from .policy import Policy, Rule, Tier
from .provenance import Provenance
from .store import Clock, Store, utcnow


@dataclass(frozen=True)
class Decision:
    action: str
    tier: Tier
    allowed: bool  # True means the caller may run the action now
    reason: str
    approval_id: int | None = None


class Governor:
    """Decides whether an action may run and records every decision.

    The governor does not execute anything itself. It answers "may I?" and
    keeps the receipts; the agent runs the action only when allowed is True.
    """

    def __init__(
        self,
        path: str | Path = ":memory:",
        rules: Iterable[Rule] = (),
        clock: Clock = utcnow,
        approval_ttl: timedelta = timedelta(hours=12),
        min_correction_confidence: float = 0.8,
    ) -> None:
        self.store = Store(path, clock)
        self.ledger = Ledger(self.store)
        self.policy = Policy(self.store, self.ledger, rules)
        self.approvals = Approvals(self.store, self.ledger, ttl=approval_ttl)
        self.provenance = Provenance(self.store, self.ledger)
        self.corrections = Corrections(
            self.store, self.ledger, self.policy, min_correction_confidence
        )

    def propose(
        self, action: str, payload: dict[str, Any] | None = None, actor: str = "agent"
    ) -> Decision:
        verdict = self.policy.classify(action)
        tier, reason = verdict.tier, verdict.reason
        if tier is Tier.BLOCK:
            self.ledger.append(
                actor, "action.blocked", {"action": action, "payload": payload, "reason": reason}
            )
            return Decision(action, tier, False, reason)
        if tier is Tier.APPROVE:
            approval = self.approvals.request(action, payload, actor)
            return Decision(action, tier, False, reason, approval.id)
        self.ledger.append(
            actor,
            "action.allowed",
            {"action": action, "tier": tier.value, "payload": payload, "reason": reason},
        )
        return Decision(action, tier, True, reason)

    def resume(self, approval_id: int) -> Decision:
        """Check a pending action again after a human has (or has not) decided."""
        self.approvals.sweep()
        a = self.approvals.get(approval_id)
        allowed = a.status == "approved"
        return Decision(a.action, Tier.APPROVE, allowed, f"approval {a.status}", approval_id)

    def metrics(self) -> list[Metric]:
        return compute(self)

    def close(self) -> None:
        self.store.close()
