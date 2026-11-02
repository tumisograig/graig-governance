import pytest

from graig_governance import Tier


def test_clear_tightening_correction_becomes_a_rule_immediately(gov):
    assert gov.propose("social.post_story").tier is Tier.NOTIFY
    c = gov.corrections.submit("Ask me before posting", "social.post*", Tier.APPROVE)
    assert c.status == "rule" and c.rule_id is not None
    assert gov.propose("social.post_story").tier is Tier.APPROVE


def test_low_confidence_input_is_held_not_dropped(gov):
    c = gov.corrections.submit(
        "dont email clients sunday", "email.client*", Tier.BLOCK, source="voice", confidence=0.4
    )
    assert c.status == "held"
    assert "confidence" in c.hold_reason
    assert gov.propose("email.client_followup").tier is Tier.APPROVE  # default, not BLOCK yet
    assert [h.id for h in gov.corrections.held()] == [c.id]

    gov.corrections.confirm(c.id, by="owner")
    assert gov.corrections.get(c.id).status == "rule"
    assert gov.propose("email.client_followup").tier is Tier.BLOCK


def test_loosening_policy_always_needs_a_human(gov):
    c = gov.corrections.submit("You can pay small invoices", "payment.*", Tier.AUTO)
    assert c.status == "held"
    assert "loosen" in c.hold_reason


def test_rejected_correction_never_becomes_a_rule(gov):
    c = gov.corrections.submit("garbled", "x.*", Tier.BLOCK, confidence=0.2)
    gov.corrections.reject(c.id, by="owner")
    assert gov.corrections.get(c.id).status == "rejected"
    with pytest.raises(ValueError):
        gov.corrections.confirm(c.id, by="owner")
    assert gov.policy.classify("x.thing").matched == ()


def test_every_step_is_on_the_ledger(gov):
    c = gov.corrections.submit("Ask before posting", "social.post*", Tier.APPROVE)
    kinds = [e.kind for e in gov.ledger.entries()]
    assert kinds == ["correction.received", "policy.rule_added"]
    assert gov.ledger.entries("policy.rule_added")[0].payload["rule_id"] == c.rule_id
