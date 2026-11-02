"""Beliefs the agent holds, each tied to the evidence it came from.

The audit's headline finding was that GRAIG logged *that* it reasoned but not
*what on*: 0.2% of beliefs had evidence attached. Here a belief cannot be
stored without evidence. A new value for the same fact supersedes the old one
instead of sitting beside it as a silent conflict.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .ledger import Ledger
from .store import Store


class MissingEvidence(ValueError):
    """Raised when a belief is asserted without evidence that exists."""


@dataclass(frozen=True)
class Evidence:
    id: int
    source: str
    content: str
    confidence: float


@dataclass(frozen=True)
class Belief:
    id: int
    subject: str
    predicate: str
    value: str
    status: str
    superseded_by: int | None
    evidence_ids: tuple[int, ...]


@dataclass(frozen=True)
class Conflict:
    subject: str
    predicate: str
    values: tuple[str, ...]


class Provenance:
    def __init__(self, store: Store, ledger: Ledger) -> None:
        self.store = store
        self.ledger = ledger

    def add_evidence(self, source: str, content: str, confidence: float = 1.0) -> Evidence:
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        with self.store.transaction() as db:
            cur = db.execute(
                "INSERT INTO evidence (source, content, confidence, created_at) VALUES (?, ?, ?, ?)",
                (source, content, confidence, self.store.now().isoformat()),
            )
        return Evidence(cur.lastrowid, source, content, confidence)

    def assert_belief(
        self,
        subject: str,
        predicate: str,
        value: str,
        evidence: Iterable[int],
        actor: str = "agent",
    ) -> Belief:
        evidence_ids = sorted(set(evidence))
        if not evidence_ids:
            raise MissingEvidence(f"belief {subject}.{predicate} needs at least one evidence id")
        with self.store.transaction() as db:
            marks = ",".join("?" * len(evidence_ids))
            found = {
                r["id"]
                for r in db.execute(f"SELECT id FROM evidence WHERE id IN ({marks})", evidence_ids)
            }
            if missing := [i for i in evidence_ids if i not in found]:
                raise MissingEvidence(f"evidence ids do not exist: {missing}")

            current = self.current(subject, predicate)
            if current and current.value == value:
                # Same fact seen again: strengthen it rather than duplicate it.
                self._link(current.id, evidence_ids)
                self.ledger.append(
                    actor, "belief.reinforced", {"belief_id": current.id, "evidence": evidence_ids}
                )
                return self.get(current.id)

            cur = db.execute(
                "INSERT INTO beliefs (subject, predicate, value, status, created_at)"
                " VALUES (?, ?, ?, 'active', ?)",
                (subject, predicate, value, self.store.now().isoformat()),
            )
            belief_id = cur.lastrowid
            self._link(belief_id, evidence_ids)
            if current:
                db.execute(
                    "UPDATE beliefs SET status = 'superseded', superseded_by = ? WHERE id = ?",
                    (belief_id, current.id),
                )
            self.ledger.append(
                actor,
                "belief.asserted",
                {
                    "belief_id": belief_id,
                    "fact": f"{subject}.{predicate}",
                    "value": value,
                    "evidence": evidence_ids,
                    "supersedes": current.id if current else None,
                },
            )
        return self.get(belief_id)

    def retract(self, belief_id: int, reason: str, actor: str = "owner") -> Belief:
        with self.store.transaction() as db:
            db.execute("UPDATE beliefs SET status = 'retracted' WHERE id = ?", (belief_id,))
            self.ledger.append(actor, "belief.retracted", {"belief_id": belief_id, "reason": reason})
        return self.get(belief_id)

    def get(self, belief_id: int) -> Belief:
        row = self.store.db.execute("SELECT * FROM beliefs WHERE id = ?", (belief_id,)).fetchone()
        if row is None:
            raise KeyError(f"no belief with id {belief_id}")
        ids = tuple(
            r["evidence_id"]
            for r in self.store.db.execute(
                "SELECT evidence_id FROM belief_evidence WHERE belief_id = ? ORDER BY evidence_id",
                (belief_id,),
            )
        )
        return Belief(
            row["id"],
            row["subject"],
            row["predicate"],
            row["value"],
            row["status"],
            row["superseded_by"],
            ids,
        )

    def current(self, subject: str, predicate: str) -> Belief | None:
        row = self.store.db.execute(
            "SELECT id FROM beliefs WHERE subject = ? AND predicate = ? AND status = 'active'"
            " ORDER BY id DESC LIMIT 1",
            (subject, predicate),
        ).fetchone()
        return self.get(row["id"]) if row else None

    def why(self, belief_id: int) -> list[Evidence]:
        """The evidence behind a belief: the answer to "how do you know that?"."""
        rows = self.store.db.execute(
            "SELECT e.* FROM evidence e JOIN belief_evidence be ON be.evidence_id = e.id"
            " WHERE be.belief_id = ? ORDER BY e.id",
            (belief_id,),
        )
        return [Evidence(r["id"], r["source"], r["content"], r["confidence"]) for r in rows]

    def conflicts(self) -> list[Conflict]:
        """Facts with more than one active value.

        assert_belief() never creates these. They show up when data is
        imported or written around this API, which is what the metric is for.
        """
        rows = self.store.db.execute(
            "SELECT subject, predicate, group_concat(value, char(31)) AS vals FROM beliefs"
            " WHERE status = 'active' GROUP BY subject, predicate HAVING count(*) > 1"
        )
        return [Conflict(r["subject"], r["predicate"], tuple(r["vals"].split("\x1f"))) for r in rows]

    def _link(self, belief_id: int, evidence_ids: list[int]) -> None:
        self.store.db.executemany(
            "INSERT OR IGNORE INTO belief_evidence (belief_id, evidence_id) VALUES (?, ?)",
            [(belief_id, e) for e in evidence_ids],
        )
