from graig_governance import Rule, Tier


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


INTAKE_RULES = (
    Rule(
        "intake.accept",
        Tier.NOTIFY,
        "complete case",
        requires=("identity", "address"),
        subject_key="case",
    ),
    Rule(
        "intake.release",
        Tier.APPROVE,
        "needs a reviewer",
        requires=("identity",),
        subject_key="case",
    ),
)


def _believe(gov, case, *facts):
    for fact in facts:
        ev = gov.provenance.add_evidence("doc.pdf", f"{fact} document")
        gov.provenance.assert_belief(case, fact, "yes", [ev.id])


def test_acceptance_is_refused_when_a_required_fact_is_missing(clock):
    from graig_governance import Governor

    gov = Governor(rules=INTAKE_RULES, clock=clock)
    _believe(gov, "CASE-1", "identity")
    d = gov.propose("intake.accept", {"case": "CASE-1"})
    assert d.tier is Tier.BLOCK and not d.allowed
    assert "address" in d.reason
    blocked = gov.ledger.entries("action.blocked")
    assert blocked and blocked[0].payload["reason"] == d.reason
    gov.close()


def test_acceptance_is_allowed_once_every_fact_is_believed(clock):
    from graig_governance import Governor

    gov = Governor(rules=INTAKE_RULES, clock=clock)
    _believe(gov, "CASE-1", "identity", "address")
    assert gov.propose("intake.accept", {"case": "CASE-1"}).allowed
    gov.close()


def test_a_retracted_fact_no_longer_satisfies_the_check(clock):
    from graig_governance import Governor

    gov = Governor(rules=INTAKE_RULES, clock=clock)
    _believe(gov, "CASE-1", "identity", "address")
    address = gov.provenance.current("CASE-1", "address")
    gov.provenance.retract(address.id, reason="document withdrawn")
    assert not gov.propose("intake.accept", {"case": "CASE-1"}).allowed
    gov.close()


def test_a_missing_subject_fails_closed(clock):
    from graig_governance import Governor

    gov = Governor(rules=INTAKE_RULES, clock=clock)
    d = gov.propose("intake.accept", {"who": "CASE-1"})
    assert d.tier is Tier.BLOCK and "'case'" in d.reason
    gov.close()


def test_an_approved_request_is_rechecked_on_resume(clock):
    from graig_governance import Governor

    gov = Governor(rules=INTAKE_RULES, clock=clock)
    _believe(gov, "CASE-1", "identity")
    d = gov.propose("intake.release", {"case": "CASE-1"})
    assert d.approval_id is not None
    gov.provenance.retract(gov.provenance.current("CASE-1", "identity").id, reason="withdrawn")
    gov.approvals.approve(d.approval_id, by="reviewer")
    resumed = gov.resume(d.approval_id)
    assert not resumed.allowed and "identity" in resumed.reason
    gov.close()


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
