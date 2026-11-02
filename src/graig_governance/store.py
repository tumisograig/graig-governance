"""SQLite storage shared by every component."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

Clock = Callable[[], datetime]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (
    seq       INTEGER PRIMARY KEY,
    ts        TEXT NOT NULL,
    actor     TEXT NOT NULL,
    kind      TEXT NOT NULL,
    payload   TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash      TEXT NOT NULL
);

-- The ledger is append-only at the database level too, not just by convention.
CREATE TRIGGER IF NOT EXISTS ledger_no_update BEFORE UPDATE ON ledger
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
CREATE TRIGGER IF NOT EXISTS ledger_no_delete BEFORE DELETE ON ledger
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;

CREATE TABLE IF NOT EXISTS rules (
    id         INTEGER PRIMARY KEY,
    pattern    TEXT NOT NULL,
    tier       TEXT NOT NULL,
    reason     TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id         INTEGER PRIMARY KEY,
    action     TEXT NOT NULL,
    payload    TEXT NOT NULL,
    actor      TEXT NOT NULL,
    status     TEXT NOT NULL,            -- pending | approved | rejected | expired
    created_at TEXT NOT NULL,
    escalate_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    escalated  INTEGER NOT NULL DEFAULT 0,
    decided_at TEXT,
    decided_by TEXT
);

CREATE TABLE IF NOT EXISTS evidence (
    id         INTEGER PRIMARY KEY,
    source     TEXT NOT NULL,
    content    TEXT NOT NULL,
    confidence REAL NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS beliefs (
    id            INTEGER PRIMARY KEY,
    subject       TEXT NOT NULL,
    predicate     TEXT NOT NULL,
    value         TEXT NOT NULL,
    status        TEXT NOT NULL,         -- active | superseded | retracted
    superseded_by INTEGER REFERENCES beliefs(id),
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS belief_evidence (
    belief_id   INTEGER NOT NULL REFERENCES beliefs(id),
    evidence_id INTEGER NOT NULL REFERENCES evidence(id),
    PRIMARY KEY (belief_id, evidence_id)
);

CREATE TABLE IF NOT EXISTS corrections (
    id         INTEGER PRIMARY KEY,
    text       TEXT NOT NULL,
    source     TEXT NOT NULL,
    confidence REAL NOT NULL,
    pattern    TEXT NOT NULL,
    tier       TEXT NOT NULL,
    status     TEXT NOT NULL,            -- rule | held | rejected
    hold_reason TEXT,
    rule_id    INTEGER REFERENCES rules(id),
    created_at TEXT NOT NULL
);
"""


class Store:
    """One SQLite connection plus the clock every component reads time from."""

    def __init__(self, path: str | Path = ":memory:", clock: Clock = utcnow) -> None:
        # Autocommit mode: transactions are opened explicitly by transaction().
        self.db = sqlite3.connect(str(path), isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.clock = clock
        self._depth = 0

    def now(self) -> datetime:
        return self.clock()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run a block atomically. Nested calls join the outer transaction."""
        if self._depth:
            self._depth += 1
            try:
                yield self.db
            finally:
                self._depth -= 1
            return
        self.db.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield self.db
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        else:
            self.db.execute("COMMIT")
        finally:
            self._depth = 0

    def close(self) -> None:
        self.db.close()
