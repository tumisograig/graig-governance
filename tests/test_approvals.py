from datetime import timedelta

import pytest

from graig_governance import ApprovalClosed


def test_request_escalates_halfway_then_expires(gov, clock):
    a = gov.approvals.request("payment.send")
    clock.advance(hours=5)
    assert gov.approvals.sweep().escalated == ()
    clock.advance(hours=1)
    assert gov.approvals.sweep().escalated == (a.id,)
    assert gov.approvals.sweep().escalated == ()  # only once
    clock.advance(hours=6)
    assert gov.approvals.sweep().expired == (a.id,)
    expired = gov.approvals.get(a.id)
    assert expired.status == "expired"
    assert expired.decided_by == "system:expiry"


def test_late_approval_cannot_revive_an_expired_request(gov, clock):
    a = gov.approvals.request("payment.send")
    clock.advance(hours=13)  # nobody ran sweep() in between
    with pytest.raises(ApprovalClosed, match="expired"):
        gov.approvals.approve(a.id, by="owner")


def test_approval_request_records_its_payload_on_the_ledger(gov):
    gov.approvals.request("payment.send", {"amount_zar": 450, "to": "supplier"})
    entry = gov.ledger.entries("approval.requested")[0]
    assert entry.payload["payload"] == {"amount_zar": 450, "to": "supplier"}
    assert gov.ledger.verify().ok


def test_cannot_decide_twice(gov):
    a = gov.approvals.request("payment.send")
    gov.approvals.reject(a.id, by="owner")
    with pytest.raises(ApprovalClosed):
        gov.approvals.approve(a.id, by="owner")


def test_per_request_ttl(gov, clock):
    a = gov.approvals.request("payment.send", ttl=timedelta(minutes=30))
    clock.advance(minutes=31)
    assert gov.approvals.sweep().expired == (a.id,)


def test_age_p95_counts_open_requests_up_to_now(gov, clock):
    assert gov.approvals.age_p95() is None
    quick = gov.approvals.request("payment.a")
    gov.approvals.request("payment.b")  # left open
    clock.advance(hours=1)
    gov.approvals.approve(quick.id, by="owner")
    clock.advance(hours=2)
    assert gov.approvals.age_p95() == timedelta(hours=3)


def test_escalate_after_must_be_a_fraction(gov):
    from graig_governance.approvals import Approvals

    with pytest.raises(ValueError):
        Approvals(gov.store, gov.ledger, escalate_after=1.5)
