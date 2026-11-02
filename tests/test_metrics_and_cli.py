from graig_governance import Tier
from graig_governance.cli import main


def _by_name(gov):
    return {m.name: m for m in gov.metrics()}


def test_empty_system_reports_na_not_fake_passes(gov):
    m = _by_name(gov)
    assert m["evidence_fill_rate"].value is None and m["evidence_fill_rate"].ok is None
    assert m["correction_conversion"].ok is None
    assert m["ledger_intact"].ok is True


def test_metrics_reflect_activity(gov, clock):
    e = gov.provenance.add_evidence("chat", "a")
    gov.provenance.assert_belief("x", "y", "z", [e.id])
    gov.corrections.submit("ask first", "social.post*", Tier.APPROVE)
    gov.corrections.submit("mumble", "a.*", Tier.BLOCK, confidence=0.1)
    d = gov.propose("payment.send")
    clock.advance(hours=2)
    gov.approvals.approve(d.approval_id, by="owner")
    gov.propose("read.inbox")

    m = _by_name(gov)
    assert m["evidence_fill_rate"].value == 1.0 and m["evidence_fill_rate"].ok
    assert m["belief_conflicts"].value == 0
    assert m["correction_conversion"].value == 0.5 and m["correction_conversion"].ok
    assert m["approval_age_p95_hours"].value == 2.0 and m["approval_age_p95_hours"].ok
    assert m["notify_share"].value == 0.0


def test_fill_rate_counts_beliefs_not_links(gov):
    e1 = gov.provenance.add_evidence("chat", "a")
    e2 = gov.provenance.add_evidence("chat", "b")
    gov.provenance.assert_belief("x", "y", "z", [e1.id, e2.id])
    gov.store.db.execute(
        "INSERT INTO beliefs (subject, predicate, value, status, created_at)"
        " VALUES ('legacy', 'fact', 'v', 'active', '2026-01-01')"
    )
    assert _by_name(gov)["evidence_fill_rate"].value == 0.5


def test_demo_runs_and_every_metric_passes(capsys):
    assert main(["demo"]) == 0
    out = capsys.readouterr().out
    assert "FAIL" not in out
    assert "ledger_intact" in out


def test_cli_against_a_file(tmp_path, capsys):
    db = str(tmp_path / "g.db")
    assert main(["--db", db, "verify"]) == 0
    assert "ok: 0 entries" in capsys.readouterr().out
    assert main(["--db", db, "sweep"]) == 0
    assert main(["--db", db, "metrics"]) == 0
    assert "evidence_fill_rate" in capsys.readouterr().out
