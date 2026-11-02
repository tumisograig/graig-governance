import pytest

from graig_governance import MissingEvidence


def test_belief_without_evidence_is_refused(gov):
    with pytest.raises(MissingEvidence):
        gov.provenance.assert_belief("owner", "city", "Johannesburg", [])


def test_belief_with_unknown_evidence_is_refused(gov):
    with pytest.raises(MissingEvidence, match="do not exist"):
        gov.provenance.assert_belief("owner", "city", "Johannesburg", [999])
    assert gov.provenance.current("owner", "city") is None


def test_why_returns_the_supporting_evidence(gov):
    e = gov.provenance.add_evidence("chat", "I live in Joburg", 0.9)
    b = gov.provenance.assert_belief("owner", "city", "Johannesburg", [e.id])
    assert [x.content for x in gov.provenance.why(b.id)] == ["I live in Joburg"]


def test_new_value_supersedes_instead_of_conflicting(gov):
    e1 = gov.provenance.add_evidence("chat", "office in Pretoria")
    e2 = gov.provenance.add_evidence("lease", "office moved to Centurion")
    old = gov.provenance.assert_belief("company", "office", "Pretoria", [e1.id])
    new = gov.provenance.assert_belief("company", "office", "Centurion", [e2.id])
    assert gov.provenance.get(old.id).status == "superseded"
    assert gov.provenance.get(old.id).superseded_by == new.id
    assert gov.provenance.current("company", "office").value == "Centurion"
    assert gov.provenance.conflicts() == []


def test_same_value_reinforces_existing_belief(gov):
    e1 = gov.provenance.add_evidence("chat", "a")
    e2 = gov.provenance.add_evidence("email", "b")
    b1 = gov.provenance.assert_belief("x", "y", "z", [e1.id])
    b2 = gov.provenance.assert_belief("x", "y", "z", [e2.id])
    assert b1.id == b2.id
    assert b2.evidence_ids == (e1.id, e2.id)


def test_conflicts_are_found_in_data_written_around_the_api(gov):
    db = gov.store.db
    for value in ("Pretoria", "Durban"):
        db.execute(
            "INSERT INTO beliefs (subject, predicate, value, status, created_at)"
            " VALUES ('company', 'office', ?, 'active', '2026-01-01')",
            (value,),
        )
    [c] = gov.provenance.conflicts()
    assert (c.subject, c.predicate, set(c.values)) == ("company", "office", {"Pretoria", "Durban"})


def test_retract(gov):
    e = gov.provenance.add_evidence("chat", "a")
    b = gov.provenance.assert_belief("x", "y", "z", [e.id])
    gov.provenance.retract(b.id, "it was a joke")
    assert gov.provenance.current("x", "y") is None


def test_confidence_must_be_a_probability(gov):
    with pytest.raises(ValueError):
        gov.provenance.add_evidence("chat", "a", confidence=1.5)
