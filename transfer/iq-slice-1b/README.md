# IQ slice 1b: cloud carrier (not for merge)

Carries the slice 1b plan and the cloud coordinator's briefs to the local sessions (owner, 2026-12-16: "run locally not cloud
take plans from sub-sessions"). This branch is a carrier only and is not merged.

- Plan: `docs/superpowers/plans/2026-12-14-iq-slice-1b.md`, revision 1, written by `mx-architect`. Unapproved. Plan review
  has not run. Its answer keys (1B-1 to 1B-6 from spec section 14 row 1b; SG-1 and SG-2 copied from spec section 10) are
  drafts until the owner approves.
- `brief-plan.md`: the brief the plan was written from.
- `brief-plan-review.md`: the plan-review brief. Not run.
- `brief-task1.md`: the Task 1 writer brief. Not dispatched, and **out of date against the plan**. Before use:
  1. Remove the pre-MCP deny rule and its test. `PreMcpToolCallHookOutput` cannot deny on SDK 1.0.28
     (`copilot/session.py:1065-1074`, `:3947-3954`), so the plan's PD-8 makes the guarantee structural instead.
  2. Take the plan's tightened Task 1 signatures:
     - `before_send` and `before_release` take `root`.
     - `HOLDER_KINDS` has no `"fork"`.
     - Add `Turn` and `Guard`.
     - Add `authorise(db, turn, query, *, now, guard)` and `query_of`.
     - Add `Carried.from_admitted`.
     - Both tables refuse UPDATE and DELETE by trigger.
  3. Use the plan's SEC document rule, `_DOCUMENT` (`run_start/public_sources.py:135`) plus the `..` refusal, in place of
     "length 1..200".

No code was written, no writer was dispatched, and nothing was run beyond `tests/test_repo_rules.py`, which the plan agent ran
with the plan file present (33 passed).

Not verified: the plan's cited lines were read on `a2f974b9` and not executed. Slice 1a has no plan, so the 1a interfaces
that the plan's tasks 6 to 9 await are the spec's contracts.
