# Verifying graig-governance

This file exists so an evaluator does not have to take a reported test count on trust.
Everything below reproduces from a clean clone.

## Pinned release

| | |
|---|---|
| Release | **v0.1.0** (tag `v0.1.0`) |
| Library code | `5cf18fdbd3032142ba30eec82c370c43f11b5d43` |
| License | MIT (see [License boundary](#license-boundary)) |
| Python | 3.11 or newer (CI runs 3.11, 3.12, 3.13) |
| Runtime dependencies | none — standard library and `sqlite3` only |
| Dev dependencies | `pytest` |

The tag adds this file and the changelog on top of that commit. No library code changed between
`5cf18fd` and the tag, so the test results below apply to both.

## Reproduce

```bash
git clone https://github.com/tumisograig/graig-governance.git
cd graig-governance
git checkout v0.1.0

python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -q
.venv/bin/graig-gov demo
```

Expected:

```
37 passed in 0.18s
```

and a demo that prints `Ledger: 18 entries, intact=True` followed by the six-metric dashboard
(five `PASS`, one `watch`).

The demo runs entirely in memory. It writes no files and needs no network access after install.

## Checks requested by Bridgelytic Capital

Each row names the implementation and the test that exercises it, so a reviewer can run one
test at a time rather than trusting the aggregate.

| Check | Implementation | Test |
|---|---|---|
| Unmatched actions fail closed | `policy.py` — no matching rule yields `APPROVE`, never `AUTO` | `test_unknown_actions_fail_closed` |
| Overlapping rules: strictest wins | `policy.py` — `BLOCK > APPROVE > NOTIFY > AUTO` | `test_strictest_matching_rule_wins` |
| Approval replay after expiration | `approvals.py` — `sweep()` expires closed; `resume()` returns `allowed=False` | `test_late_approval_cannot_revive_an_expired_request` |
| Double decision on one request | `approvals.py` — a request leaves `pending` exactly once | `test_cannot_decide_twice` |
| Ledger edit detection | `ledger.py` — triggers reject `UPDATE`/`DELETE`; `verify()` recomputes the chain and names the first bad row | `test_database_refuses_updates_and_deletes`, `test_verify_finds_the_first_edited_row`, `test_verify_detects_a_deleted_middle_row` |
| Tail truncation vs an external anchor | `ledger.py` — a shorter chain is still valid, so `head()` must be anchored outside the database | `test_truncating_the_tail_is_caught_by_comparing_heads` |
| Missing evidence is refused | `provenance.py` — `assert_belief()` requires at least one existing evidence id | `test_belief_without_evidence_is_refused`, `test_belief_with_unknown_evidence_is_refused` |
| Conflicting provenance | `provenance.py` — a new value supersedes and links to its predecessor | `test_new_value_supersedes_instead_of_conflicting`, `test_conflicts_are_found_in_data_written_around_the_api` |

Run a single check with, for example:

```bash
.venv/bin/python -m pytest -q tests/test_approvals.py::test_late_approval_cannot_revive_an_expired_request -v
```

## Independent probe

Run on 28 November 2026 against a clean clone of `v0.1.0`, Python 3.14.8, using only the public
API (not the test suite's fixtures). Each line was observed, not asserted from the docs.

```
PASS   unmatched action fails closed           approve, allowed=False
PASS   overlapping rules: strictest wins       block, allowed=False
PASS   late approval cannot revive             status=expired, resume.allowed=False
PASS   approve after expiry is refused         ApprovalClosed: approval 1 is already expired
LIMIT  shared Governor across threads          8/8 raised ProgrammingError
PASS   edited row is located                   ok=False, first_bad_seq=3
PASS   tail truncation vs external anchor      truncated chain verifies=True, head moved=True
PASS   belief without evidence refused         MissingEvidence
PASS   new value supersedes, keeps lineage     current=2, 1.superseded_by=2
```

## What is not claimed

These are the boundaries an evaluator should test against, stated here rather than discovered
in a call.

- **One `Governor` per thread.** The SQLite connection is not shared across threads; a single
  instance raises `sqlite3.ProgrammingError` if called from another thread. Create one instance
  per thread or per process.
- **Separate processes serialise, up to SQLite's busy timeout.** Two processes appending 200
  entries each to one database file produced 400 entries and a valid chain in testing. There is
  no load testing beyond that, and no claim of fleet-scale throughput.
- **Tail truncation is not self-detecting.** A shortened chain still verifies. Catching it
  requires storing `ledger.head()` outside the database — the pattern is covered by a test, but
  the anchoring itself is the caller's responsibility.
- **It is a policy layer, not a sandbox.** It cannot stop an agent that ignores `allowed=False`.
- **No live deployment is claimed.** The dashboard numbers come from `graig-gov demo`, a scripted
  scenario. They show the mechanisms work, not that a production system meets the targets.
- **No evaluation against real client data.** None has been run, and none is offered.

## License boundary

MIT covers everything in this repository:

- `policy.py`, `approvals.py`, `ledger.py`, `provenance.py`, `corrections.py`, `metrics.py`
- the `Governor` engine and the `graig-gov` CLI and demo
- the test suite and CI configuration

Not in this repository, and not licensed by it:

- the gateway around the library (MCP server and OpenAI-compatible HTTP API)
- document retrieval and RAG Studio
- the pre-model privacy gate (roadmap item 4, POPIA s19)
- workflow-specific configuration built for a client

MIT covers the code. It does not grant rights to the sonofgraig name or marks.

## Reporting a finding

Open an issue on the repository, or reply to the thread that sent you this file. Reproducible
findings are welcome, including ones that contradict the claims above — those are the useful
ones.
