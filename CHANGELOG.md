# Changelog

## v0.1.1 — unreleased

- **Required facts are checked in the policy decision.** A `Rule` can name the facts that must
  be believed before its action runs (`requires=`, with `subject_key=` naming the payload key
  that holds the case). If any is missing or retracted, `propose()` refuses with `BLOCK`, whoever
  the caller is. `resume()` rechecks the facts, so an approved request cannot skip the check.
  Rules added through `add_rule()` (corrections) carry no requirements.
- **`approval.requested` records the request payload**, so the ledger entry alone shows what was
  asked, as `action.allowed` and `action.blocked` already did. Entries are append-only, so a
  payload that holds personal data stays on the ledger; keep personal data out of payloads.

## v0.1.0 — 2026-11-02

First public release. A dependency-free governance layer between an autonomous agent and the
actions it takes.

- **Risk tiers** (`policy.py`): `AUTO`, `NOTIFY`, `APPROVE`, `BLOCK`. An action no rule matches
  fails closed to `APPROVE`. When rules overlap, the strictest wins.
- **Expiring approvals** (`approvals.py`): every request carries a deadline (12 h by default),
  escalates at the midpoint, and expires closed. A late approval cannot revive it, and a request
  cannot be decided twice.
- **Tamper-evident ledger** (`ledger.py`): append-only, hash-chained SQLite log. Triggers reject
  `UPDATE` and `DELETE`; `verify()` recomputes the chain and names the first bad row.
- **Evidence-backed provenance** (`provenance.py`): a belief cannot be stored without existing
  evidence, and a new value supersedes the old one while keeping the lineage.
- **Confidence-gated corrections** (`corrections.py`): clear corrections that tighten policy
  become rules immediately; unclear ones, and anything that loosens policy, wait for a human.
- **Metrics** (`metrics.py`): the audit dashboard — evidence fill rate, belief conflicts,
  correction conversion, approval age p95, notify share, ledger integrity.
- **CLI** (`graig-gov demo`, `graig-gov metrics`).
- 37 tests, green in CI on Python 3.11, 3.12 and 3.13.

Known limits and the license boundary are in [VERIFICATION.md](VERIFICATION.md).

## Unreleased

- Provenance stores a SHA-256 fingerprint of a belief's subject and value instead of the text,
  and `forget()` retracts a belief and erases what only it used (POPIA s24, GDPR art. 17). Held
  back from v0.1.0 so the tagged release matches the published claims.
