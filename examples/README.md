# Examples

## intake_queue.py

A synthetic regulated-services intake queue: four cases, three required facts per
case, one policy. It exists to answer two questions about the library rather than
to demonstrate features.

```bash
python examples/intake_queue.py
```

What it shows:

- **Missing evidence routes to a reviewer.** A fact cannot be recorded without an
  existing evidence id, so a case with a gap cannot be treated as complete. It
  falls to `intake.review`, which is an `APPROVE` tier. A workflow that names an
  action no rule matches also fails closed to `APPROVE`, so the routing does not
  depend on the workflow getting every branch right.
- **The reviewer sees the case, not just a request.** The pending request carries
  the case id, the missing facts, the satisfied facts and a deadline. Approving it
  authorises that action for that case; `resume()` cannot turn it into acceptance.
- **The decision is reconstructable from the ledger** — provided the workflow logs
  its own assessment. The library's `approval.requested` entry records the action
  and the approval id, not the payload, so the case is not in the chain by default.
  The example writes a `case.assessed` entry before asking for permission, and that
  is what makes the record self-contained.

That last point is a real limit, not a demonstration trick. Any integration should
log its own decision input, because the library only records that a decision was
requested.

## Where the completeness gate sits

Also stated plainly: the policy is keyed on action names, not on case state. A
workflow that skipped its own completeness check and called `intake.accept`
directly would be allowed, because `intake.accept` is a `NOTIFY` tier. What the
library guarantees is that a fact cannot be *recorded* without evidence, so the
check has a reliable input. It does not guarantee that every workflow consults it.

Moving that test into the policy decision is a small change and a fair thing to
argue about. Today it belongs to the caller.

All data is synthetic. The fixed clock makes the output identical on every run.
