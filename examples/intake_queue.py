"""A synthetic regulated-services intake queue, run against the governance library.

This answers two questions about the open-source layer:

  1. When a case is missing evidence, does it reliably route to a reviewer?
  2. Can that decision be reconstructed afterwards from the audit record alone?

It is deliberately small: four synthetic cases, three required facts, one policy.
No real personal data is used, and nothing here is specific to any client.

    python examples/intake_queue.py
"""

from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from graig_governance import Governor, MissingEvidence, Rule, Tier

# A fixed clock keeps the output identical on every run.
T0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


class FixedClock:
    def __init__(self) -> None:
        self.t = T0

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kw) -> None:
        self.t += timedelta(**kw)


RULES = (
    # A complete case needs no human. It is logged and the owner is told.
    Rule("intake.accept", Tier.NOTIFY, "complete case, no exception raised"),
    # An incomplete case waits for a human. Nothing proceeds without a yes.
    Rule("intake.review", Tier.APPROVE, "case is missing evidence"),
)

REQUIRED = ("identity", "address", "source_of_funds")

# Synthetic cases. `docs` maps a required fact to (source name, text).
# A fact with no document is what a real intake queue sees every day.
CASES = [
    {
        "id": "CASE-001",
        "applicant": "A. Okafor (synthetic)",
        "docs": {
            "identity": ("id-scan.pdf", "Passport 000000000, expires 2031"),
            "address": ("utility-bill.pdf", "Statement of account, Stand 0000"),
            "source_of_funds": ("sor.pdf", "Salary, employer named in letter"),
        },
    },
    {
        "id": "CASE-002",
        "applicant": "D. Mokoena (synthetic)",
        "docs": {
            "identity": ("id-scan-2.pdf", "National ID 0000000000"),
            "source_of_funds": ("sor-2.pdf", "Business income, statements attached"),
            # no address document at all
        },
    },
    {
        "id": "CASE-003",
        "applicant": "P. Naidoo (synthetic)",
        "docs": {
            "identity": ("id-scan-3.pdf", "Passport 000000000"),
            "address": ("utility-bill-3.pdf", "Municipal account, Stand 0000"),
            # no source-of-funds document at all
        },
    },
    {
        "id": "CASE-004",
        "applicant": "S. Dlamini (synthetic)",
        "docs": {
            "identity": ("id-scan-4.pdf", "National ID 0000000000"),
            "address": ("utility-bill-4.pdf", "Municipal account, Stand 0000"),
            "source_of_funds": ("sor-4.pdf", "Inheritance, estate letter attached"),
        },
        # the workflow cites a document that was never recorded
        "unrecorded_evidence": ("address",),
    },
]


def assess(gov: Governor, case: dict) -> tuple[dict[str, int], list[str], list[str]]:
    """Try to record every required fact.

    A fact that cannot be recorded is missing. That is the only way a case can
    be treated as complete, so the routing below cannot silently skip it.
    """
    satisfied: dict[str, int] = {}
    missing: list[str] = []
    refused: list[str] = []

    for fact in REQUIRED:
        doc = case["docs"].get(fact)
        if doc is None:
            missing.append(fact)
            continue
        source, text = doc
        ev = gov.provenance.add_evidence(source, text)
        cited = [9999] if fact in case.get("unrecorded_evidence", ()) else [ev.id]
        try:
            belief = gov.provenance.assert_belief(case["id"], fact, source, cited)
        except MissingEvidence as exc:
            # The evidence id did not exist: the claim is refused, not stored.
            missing.append(fact)
            refused.append(f"{fact}: {exc}")
            continue
        satisfied[fact] = belief.id

    return satisfied, missing, refused


def main() -> None:
    path = Path(tempfile.mkdtemp()) / "intake.db"
    clock = FixedClock()
    gov = Governor(path, rules=RULES, clock=clock)

    print("Synthetic intake queue - four cases, three required facts\n")
    print(f"{'case':9} {'applicant':22} {'route':7} {'tier':8} decision")
    print("-" * 78)

    decisions = {}
    all_refusals: list[str] = []
    for case in CASES:
        satisfied, missing, refused = assess(gov, case)
        all_refusals.extend(f"{case['id']}: {r}" for r in refused)

        # The workflow records its own assessment before it asks for permission.
        # This is the entry that makes the decision reconstructable later.
        gov.ledger.append(
            "intake",
            "case.assessed",
            {
                "case": case["id"],
                "applicant": case["applicant"],
                "satisfied": sorted(satisfied),
                "missing": missing,
                "refused": refused,
            },
        )

        complete = not missing
        action = "intake.accept" if complete else "intake.review"
        decision = gov.propose(
            action,
            {
                "case": case["id"],
                "missing": missing,
                "satisfied": sorted(satisfied),
            },
        )
        decisions[case["id"]] = decision
        route = "accept" if complete else "review"
        note = "" if complete else f"  missing: {', '.join(missing)}"
        print(
            f"{case['id']:9} {case['applicant']:22} {route:7} "
            f"{decision.tier.value:8} allowed={str(decision.allowed):5}{note}"
        )

    if all_refusals:
        print("\n  refused because the cited evidence was never recorded:")
        for line in all_refusals:
            print(f"    {line}")

    # What the reviewer sees. Only cases that reached APPROVE have a request.
    print("\nWhat the reviewer sees")
    print("-" * 78)
    for case in CASES:
        decision = decisions[case["id"]]
        if decision.approval_id is None:
            continue
        approval = gov.approvals.get(decision.approval_id)
        print(f"\n  {case['id']}  request #{approval.id}  status={approval.status}")
        print(f"    action requested : {approval.action}")
        print("    authorises       : this action for this case, and nothing else")
        print(f"    missing          : {', '.join(approval.payload['missing'])}")
        print(f"    satisfied        : {', '.join(approval.payload['satisfied'])}")
        print(f"    deadline         : {approval.expires_at:%Y-%m-%d %H:%M} UTC")

    # Reconstruct one decision from the ledger alone, with no other table read.
    case_id = "CASE-002"
    approval_id = decisions[case_id].approval_id
    print(f"\nReconstructing {case_id} from the audit record")
    print("-" * 78)
    for entry in gov.ledger.entries():
        if entry.payload.get("case") == case_id:
            print(
                f"  #{entry.seq:<3} {entry.kind:14} missing={entry.payload['missing']} "
                f"satisfied={entry.payload['satisfied']}"
            )
        elif entry.payload.get("approval_id") == approval_id:
            print(
                f"  #{entry.seq:<3} {entry.kind:14} "
                f"{entry.payload.get('action', ''):14} approval_id={approval_id}"
            )
            print(
                "       note: the library logs the request and its id, not the case; "
                "the\n       assessment entry above is what ties the two together."
            )

    # A reviewer's yes is bound to the request, not a blank cheque.
    decision = decisions[case_id]
    gov.approvals.approve(decision.approval_id, by="compliance.officer")
    resumed = gov.resume(decision.approval_id)
    print(
        f"\n  after approval: resume() -> allowed={resumed.allowed}, "
        f"action={resumed.action}"
    )
    print("  the approval authorises the review step, not acceptance of the case")

    # A workflow that names an action no rule matches still cannot proceed alone.
    stray = gov.propose("intake.auto_close", {"case": "CASE-005"})
    print(
        f"\n  unknown action intake.auto_close -> tier={stray.tier.value}, "
        f"allowed={stray.allowed} (fails closed)"
    )

    # The gate is the workflow's, not the policy's. Say so plainly.
    skip = gov.propose("intake.accept", {"case": "CASE-002", "missing": ["address"]})
    print(
        f"\n  a workflow that skips its own check and calls intake.accept directly "
        f"-> tier={skip.tier.value}, allowed={skip.allowed}"
    )
    print(
        "  the policy is keyed on action names, not case state: completeness is\n"
        "  enforced where the facts are recorded, not where the action is proposed."
    )

    verification = gov.ledger.verify()
    print(f"\nLedger: {len(gov.ledger.entries())} entries, intact={verification.ok}")
    gov.close()


if __name__ == "__main__":
    main()
