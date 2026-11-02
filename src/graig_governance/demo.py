"""A scripted run that walks through each failure the audit found and its fix."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .engine import Governor
from .metrics import render
from .policy import Rule, Tier

RULES = (
    Rule("read.*", Tier.AUTO, "reading has no side effects"),
    Rule("social.post*", Tier.NOTIFY, "public, but reversible"),
    Rule("payment.*", Tier.APPROVE, "moves money"),
    Rule("secrets.export*", Tier.BLOCK, "credentials never leave the machine"),
)


class _Clock:
    def __init__(self) -> None:
        self.t = datetime(2026, 11, 2, 8, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.t

    def advance(self, **kwargs: float) -> None:
        self.t += timedelta(**kwargs)


def run() -> str:
    clock = _Clock()
    gov = Governor(rules=RULES, clock=clock)
    out: list[str] = []

    def say(line: str) -> None:
        out.append(line)

    say("1. Risk tiers")
    for action in ("read.calendar", "social.post_carousel", "payment.send", "secrets.export_env"):
        d = gov.propose(action, {"demo": True})
        say(f"   {action:<22} -> {d.tier.value:<7} allowed={d.allowed}  ({d.reason})")
    d = gov.propose("shell.rm_rf")
    say(f"   {'shell.rm_rf':<22} -> {d.tier.value:<7} allowed={d.allowed}  ({d.reason})")

    say("\n2. Approvals escalate, then expire closed")
    stale = gov.approvals.pending()[0]
    clock.advance(hours=7)
    say(f"   after  7h: escalated {gov.approvals.sweep().escalated}")
    clock.advance(hours=6)
    say(f"   after 13h: expired   {gov.approvals.sweep().expired}")
    say(f"   resume({stale.id}) -> allowed={gov.resume(stale.id).allowed}")
    fresh = gov.propose("payment.send", {"amount_zar": 450})
    clock.advance(minutes=20)
    gov.approvals.approve(fresh.approval_id, by="owner")
    say(f"   new request approved in 20 min -> allowed={gov.resume(fresh.approval_id).allowed}")

    say("\n3. Beliefs need evidence; new values supersede old ones")
    note = gov.provenance.add_evidence("chat", "I moved the cafe to Kwamhlanga", 1.0)
    b1 = gov.provenance.assert_belief("cafe", "location", "Kwamhlanga", [note.id])
    note2 = gov.provenance.add_evidence("invoice", "Lease signed for Siyabuswa premises", 1.0)
    b2 = gov.provenance.assert_belief("cafe", "location", "Siyabuswa", [note2.id])
    say(f"   belief {b1.id} is now {gov.provenance.get(b1.id).status}, replaced by {b2.id}")
    say(f"   why({b2.id}) -> {[e.content for e in gov.provenance.why(b2.id)]}")
    try:
        gov.provenance.assert_belief("owner", "mood", "tired", [])
    except ValueError as exc:
        say(f"   no evidence -> refused: {exc}")

    say("\n4. Corrections become rules, gated on input confidence")
    c1 = gov.corrections.submit(
        "Always ask me before posting", "social.post*", Tier.APPROVE, "chat", 1.0
    )
    say(f"   typed, clear        -> {c1.status} (rule {c1.rule_id})")
    c2 = gov.corrections.submit(
        "never email clients on sunday", "email.client*", Tier.BLOCK, "voice", 0.41
    )
    say(f"   voice note @0.41    -> {c2.status}: {c2.hold_reason}")
    gov.corrections.confirm(c2.id, by="owner")
    say(f"   owner confirms      -> {gov.corrections.get(c2.id).status}")
    d = gov.propose("social.post_carousel")
    say(f"   social.post_carousel is now {d.tier.value}")

    say(f"\n5. Ledger: {gov.ledger.verify().entries} entries, intact={gov.ledger.verify().ok}")
    say("\nMetrics\n" + render(gov.metrics()))
    gov.close()
    return "\n".join(out)
