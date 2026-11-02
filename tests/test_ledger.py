import sqlite3

import pytest

from graig_governance.ledger import GENESIS


def test_chain_links_each_entry_to_the_previous(gov):
    a = gov.ledger.append("agent", "x", {"n": 1})
    b = gov.ledger.append("agent", "y", {"n": 2})
    rows = gov.store.db.execute("SELECT prev_hash, hash FROM ledger ORDER BY seq").fetchall()
    assert rows[0]["prev_hash"] == GENESIS
    assert rows[1]["prev_hash"] == a.hash
    assert gov.ledger.head() == b.hash
    assert gov.ledger.verify().ok


def test_empty_ledger_verifies(gov):
    v = gov.ledger.verify()
    assert v.ok and v.entries == 0 and v.head == GENESIS


def test_database_refuses_updates_and_deletes(gov):
    gov.ledger.append("agent", "x")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        gov.store.db.execute("UPDATE ledger SET actor = 'mallory'")
    with pytest.raises(sqlite3.DatabaseError, match="append-only"):
        gov.store.db.execute("DELETE FROM ledger")


def _tamper(gov, sql, args=()):
    db = gov.store.db
    db.execute("DROP TRIGGER ledger_no_update")
    db.execute("DROP TRIGGER ledger_no_delete")
    db.execute(sql, args)


def test_verify_finds_the_first_edited_row(gov):
    for i in range(5):
        gov.ledger.append("agent", "step", {"i": i})
    _tamper(gov, "UPDATE ledger SET payload = '{\"i\":99}' WHERE seq = 3")
    v = gov.ledger.verify()
    assert not v.ok
    assert v.first_bad_seq == 3


def test_verify_detects_a_deleted_middle_row(gov):
    for i in range(5):
        gov.ledger.append("agent", "step", {"i": i})
    _tamper(gov, "DELETE FROM ledger WHERE seq = 2")
    v = gov.ledger.verify()
    assert not v.ok
    assert v.first_bad_seq == 3


def test_truncating_the_tail_is_caught_by_comparing_heads(gov):
    for i in range(3):
        gov.ledger.append("agent", "step", {"i": i})
    anchored = gov.ledger.head()
    _tamper(gov, "DELETE FROM ledger WHERE seq = 3")
    assert gov.ledger.verify().ok  # a shorter chain is still a valid chain...
    assert gov.ledger.head() != anchored  # ...which is why the head is anchored elsewhere


def test_entries_filter_by_kind(gov):
    gov.ledger.append("agent", "a")
    gov.ledger.append("agent", "b", {"k": "v"})
    assert [e.payload for e in gov.ledger.entries("b")] == [{"k": "v"}]
