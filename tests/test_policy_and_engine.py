from graig_governance import Tier


def test_each_tier_produces_the_right_decision(gov):
    assert gov.propose("read.inbox").allowed
    notify = gov.propose("social.post_carousel")
    assert notify.allowed and notify.tier is Tier.NOTIFY
    blocked = gov.propose("secrets.export")
    assert not blocked.allowed and blocked.tier is Tier.BLOCK
    pending = gov.propose("payment.send", {"amount_zar": 100})
    assert not pending.allowed and pending.approval_id is not None


def test_unknown_actions_fail_closed(gov):
    d = gov.propose("shell.exec", {"cmd": "rm -rf /"})
    assert d.tier is Tier.APPROVE
    assert not d.allowed
    assert "default" in d.reason


def test_strictest_matching_rule_wins(gov):
    gov.policy.add_rule("read.secrets*", Tier.BLOCK, "even reading these is off limits")
    assert gov.propose("read.inbox").allowed
    assert gov.propose("read.secrets_vault").tier is Tier.BLOCK


def test_every_decision_is_on_the_ledger(gov):
    gov.propose("read.inbox")
    gov.propose("secrets.export")
    gov.propose("payment.send")
    kinds = [e.kind for e in gov.ledger.entries()]
    assert kinds == ["action.allowed", "action.blocked", "approval.requested"]
    assert gov.ledger.verify().ok


def test_resume_allows_only_after_approval(gov):
    d = gov.propose("payment.send")
    assert not gov.resume(d.approval_id).allowed
    gov.approvals.approve(d.approval_id, by="owner")
    assert gov.resume(d.approval_id).allowed


def test_rules_persist_in_the_database(tmp_path, clock):
    from graig_governance import Governor

    path = tmp_path / "gov.db"
    g = Governor(path, clock=clock)
    g.policy.add_rule("deploy.*", Tier.BLOCK, "freeze")
    g.close()
    g = Governor(path, clock=clock)
    assert g.propose("deploy.prod").tier is Tier.BLOCK
    assert g.ledger.verify().ok
    g.close()
