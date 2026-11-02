"""The audit's daily dashboard, computed from live data instead of by hand."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .engine import Governor


@dataclass(frozen=True)
class Metric:
    name: str
    value: float | int | bool | None
    target: str
    check: Callable[[float | int | bool], bool] | None = None
    audit_baseline: str = ""

    @property
    def ok(self) -> bool | None:
        if self.value is None or self.check is None:
            return None
        return self.check(self.value)


def compute(gov: Governor) -> list[Metric]:
    db = gov.store.db

    active, with_evidence = db.execute(
        "SELECT count(DISTINCT b.id), count(DISTINCT be.belief_id) FROM beliefs b"
        " LEFT JOIN belief_evidence be ON be.belief_id = b.id WHERE b.status = 'active'"
    ).fetchone()
    fill = with_evidence / active if active else None

    total_corrections, to_rules = db.execute(
        "SELECT count(*), coalesce(sum(status = 'rule'), 0) FROM corrections"
    ).fetchone()
    conversion = to_rules / total_corrections if total_corrections else None

    p95 = gov.approvals.age_p95()
    p95_hours = round(p95.total_seconds() / 3600, 2) if p95 is not None else None

    allowed = gov.ledger.entries("action.allowed")
    notify_share = (
        sum(e.payload.get("tier") == "notify" for e in allowed) / len(allowed) if allowed else None
    )

    return [
        Metric("evidence_fill_rate", _round(fill), ">= 0.90", lambda v: v >= 0.90, "0.002"),
        Metric("belief_conflicts", len(gov.provenance.conflicts()), "= 0", lambda v: v == 0, "328"),
        Metric("correction_conversion", _round(conversion), ">= 0.50", lambda v: v >= 0.50, "0.00"),
        Metric("approval_age_p95_hours", p95_hours, "< 24", lambda v: v < 24, "290 (12.1 days)"),
        Metric("notify_share", _round(notify_share), "watch", None, "0.51"),
        Metric("ledger_intact", gov.ledger.verify().ok, "true", bool, "true (829 rows)"),
    ]


def _round(x: float | None) -> float | None:
    return round(x, 3) if x is not None else None


def render(metrics: list[Metric]) -> str:
    rows = [("metric", "value", "target", "status", "audit baseline")]
    for m in metrics:
        status = {True: "PASS", False: "FAIL", None: "-"}[m.ok]
        rows.append((m.name, "n/a" if m.value is None else str(m.value), m.target, status, m.audit_baseline))
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    lines = ["  ".join(cell.ljust(w) for cell, w in zip(r, widths)).rstrip() for r in rows]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)
