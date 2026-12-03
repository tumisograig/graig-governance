"""Risk tiers: what the agent may do on its own and what needs a human."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from fnmatch import fnmatchcase

from .ledger import Ledger
from .store import Store


class Tier(str, Enum):
    AUTO = "auto"  # run it and log it
    NOTIFY = "notify"  # run it, log it, tell the owner
    APPROVE = "approve"  # wait for a human yes
    BLOCK = "block"  # never

    @property
    def rank(self) -> int:
        return _RANK[self]


_RANK = {Tier.AUTO: 0, Tier.NOTIFY: 1, Tier.APPROVE: 2, Tier.BLOCK: 3}


@dataclass(frozen=True)
class Rule:
    pattern: str  # fnmatch-style, e.g. "payment.*"
    tier: Tier
    reason: str = ""
    id: int | None = None  # set for rules stored in the database
    requires: tuple[str, ...] = ()  # facts that must be believed before the action may run
    subject_key: str = ""  # payload key that names the subject the facts are about


@dataclass(frozen=True)
class Classification:
    tier: Tier
    matched: tuple[Rule, ...]

    @property
    def reason(self) -> str:
        if not self.matched:
            return "no rule matched, so the default applies"
        return "; ".join(r.reason or r.pattern for r in self.matched if r.tier is self.tier)


class Policy:
    """Maps action names to tiers.

    Every matching rule is considered and the strictest one wins, so adding a
    rule can only make an action safer. An action no rule matches gets the
    default tier, APPROVE, so unknown actions fail closed.
    """

    def __init__(
        self,
        store: Store,
        ledger: Ledger,
        rules: Iterable[Rule] = (),
        default: Tier = Tier.APPROVE,
    ) -> None:
        self.store = store
        self.ledger = ledger
        self.base_rules = tuple(rules)
        self.default = default

    def rules(self) -> list[Rule]:
        stored = [
            Rule(r["pattern"], Tier(r["tier"]), r["reason"], r["id"])
            for r in self.store.db.execute("SELECT * FROM rules ORDER BY id")
        ]
        return [*self.base_rules, *stored]

    def classify(self, action: str) -> Classification:
        matched = tuple(r for r in self.rules() if fnmatchcase(action, r.pattern))
        if not matched:
            return Classification(self.default, ())
        return Classification(max((r.tier for r in matched), key=lambda t: t.rank), matched)

    def add_rule(self, pattern: str, tier: Tier, reason: str, actor: str = "owner") -> Rule:
        with self.store.transaction() as db:
            cur = db.execute(
                "INSERT INTO rules (pattern, tier, reason, created_at) VALUES (?, ?, ?, ?)",
                (pattern, tier.value, reason, self.store.now().isoformat()),
            )
            rule = Rule(pattern, tier, reason, cur.lastrowid)
            self.ledger.append(
                actor,
                "policy.rule_added",
                {"rule_id": rule.id, "pattern": pattern, "tier": tier.value, "reason": reason},
            )
        return rule
