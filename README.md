# GRAIG Governance Engine

[![ci](https://github.com/tumisograig/graig-governance/actions/workflows/ci.yml/badge.svg)](https://github.com/tumisograig/graig-governance/actions/workflows/ci.yml)

A small, dependency-free Python library that sits between an autonomous LLM agent and the actions it takes. Before every action the agent asks the engine *"may I?"*. The engine answers from a risk-tier policy and records every decision in a tamper-evident ledger.

It's a clean, open-source reimplementation of the governance layer from **GRAIG**, my private agent platform. I built it to fix the failures I documented in a public self-audit: **[ai-agent-governance-audit](https://github.com/tumisograig/ai-agent-governance-audit)**.

```
pip install -e ".[dev]"
graig-gov demo      # scripted walkthrough of every feature, in memory
pytest -q           # 37 tests
```

Release **v0.1.0**. If you are evaluating this rather than using it, [VERIFICATION.md](VERIFICATION.md)
maps every claim below to the test that backs it, names what is *not* claimed, and gives the
pinned commit to test.

## What the audit found, and what this does about it

| Audit finding | Fix in this library | Where |
|---|---|---|
| Only 0.2% of beliefs had evidence attached. The system logged *that* it reasoned, not *what on*. | A belief can't be stored without at least one existing piece of evidence. `why(belief)` returns it. | `provenance.py` |
| 328 facts had conflicting active values. | A new value for the same fact *supersedes* the old one, and the old one keeps a link to its replacement. | `provenance.py` |
| No user correction ever became a rule. Root cause: proposals came from low-confidence voice transcripts. | Corrections are gated on input confidence. Clear ones that tighten policy become rules immediately. Unclear ones, and anything that would loosen policy, wait for a one-tap confirmation. None are dropped. | `corrections.py` |
| A security approval sat pending for 12 days, because nothing escalated or expired it. | Every request has a deadline (12 h by default). It escalates halfway, then expires *closed*, so the action doesn't run. A late "yes" can't revive it. | `approvals.py` |
| 51% of actions ran in the "act, then notify" tier. | Tracked as `notify_share`, so tier creep shows up on the dashboard. | `metrics.py` |
| The hash chain was intact. That part worked. | Kept and hardened: SQLite triggers reject `UPDATE`/`DELETE` on the ledger, and `verify()` names the first bad row. | `ledger.py` |

## How it fits into an agent

```python
from graig_governance import Governor, Rule, Tier

gov = Governor("governance.db", rules=[
    Rule("read.*",          Tier.AUTO,    "no side effects"),
    Rule("social.post*",    Tier.NOTIFY,  "public but reversible"),
    Rule("payment.*",       Tier.APPROVE, "moves money"),
    Rule("secrets.export*", Tier.BLOCK,   "credentials never leave the machine"),
])

decision = gov.propose("payment.send", {"to": "supplier", "amount_zar": 450})
if decision.allowed:
    run_it()
else:
    notify_owner(decision.approval_id)    # later: gov.resume(approval_id)
```

The governor doesn't execute anything. It decides and keeps the receipts, and the agent runs the action only when `allowed` is `True`.

## Design decisions

- **Fail closed.** An action no rule matches gets `APPROVE`, not `AUTO`. An expired approval means *no*.
- **The strictest matching rule wins.** Adding a rule can only make an action safer. Loosening policy is a deliberate human act.
- **Confidence is about the input, not the model.** A typed message is 1.0. A voice note uses its transcription score. That gate addresses the audit's root cause directly.
- **No dependencies.** Standard library and SQLite only, so it can be dropped into any agent stack.

## Dashboard

`graig-gov metrics --db governance.db` prints the audit's dashboard from live data:

```
metric                  value  target   status  audit baseline
----------------------  -----  -------  ------  ---------------
evidence_fill_rate      1.0    >= 0.90  PASS    0.002
belief_conflicts        0      = 0      PASS    328
correction_conversion   1.0    >= 0.50  PASS    0.00
approval_age_p95_hours  13.0   < 24     PASS    290 (12.1 days)
notify_share            0.5    watch    -       0.51
ledger_intact           True   true     PASS    true (829 rows)
```

> **Honest note:** these values come from `graig-gov demo`, a scripted scenario. They show the mechanisms work, not that a production system now meets the targets. The next milestone is wiring this into a live agent and publishing real numbers against the audit baseline.

## Known limits

- **Truncating the tail of the ledger leaves a valid, shorter chain.** To catch it, store `ledger.head()` somewhere outside the database (a test covers this).
- **One `Governor` per thread.** The SQLite connection isn't shared across threads; a single instance raises `sqlite3.ProgrammingError` if called from another. Separate processes serialise on the database file, but there is no load testing beyond short appends.
- **SQLite with a single writer.** That's fine for one agent. It's not built for a fleet.
- **It's a policy layer, not a sandbox.** It can't stop an agent that ignores `allowed=False`.

## Roadmap

1. Wire it into a live GRAIG-architecture agent, and publish before/after metrics against the audit baseline.
2. Add an LLM-judged evaluation set for corrections: does a correction produce the rule the owner meant?
3. Add a prompt-injection test suite, checking that injected instructions can't loosen policy or approve themselves.
4. Add a privacy gate that scrubs keys, card numbers and personal data before any model call (POPIA s19).

## License

MIT — see [LICENSE](LICENSE).

MIT covers everything in this repository: the policy, approvals, ledger, provenance, corrections
and metrics modules, the `Governor` engine, the CLI and demo, and the tests.

It does not cover the proprietary gateway around the library (MCP server and HTTP API), document
retrieval and RAG Studio, the pre-model privacy gate on the roadmap, or client-specific workflow
configuration. MIT covers the code; it does not grant rights to the sonofgraig name or marks.
[VERIFICATION.md](VERIFICATION.md#license-boundary) has the full boundary.
