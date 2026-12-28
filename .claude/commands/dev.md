---
description: Start or continue the approved Credit OS2 development loop
argument-hint: <desired outcome>
---

Apply the Credit OS2 development coordinator rules in AGENTS.md and the linked specification.
Treat the argument as the requested outcome. Establish the scope and obtain approval of the
specific spec and plan before dispatching writers.

The current Claude session ID is `${CLAUDE_SESSION_ID}`. For an approved native Claude
assignment, reserve the attempt and bind that attempt to this session and the exact Claude
agent type before launch, as described in the linked coordinator specification. Keep the worker in this Claude session.
For a native Claude builder, run `python3 tools/dev_done_gate.py arm` next to the bind
immediately before launching the builder, passing this session ID with `--session` and the exact
`--agent-type`. Launch no other `mx-scaffold` or `mx-feature` agent in that session while its
manifest is unfinished.

For an external writer (Codex or agy), run
`python3 tools/dev_done_gate.py arm --external` before launch, and run
`python3 tools/dev_done_gate.py check` with the same `--run` and `--attempt` after it returns.

As task reviewer, accept the attempt only with a `passed` result whose base,
`candidate_tree`, manifest digest and test lists match the brief and the candidate.
For example, reject an attempt with no result file or any status other than `passed`,
even when the dispatcher outcome and ledger state would let `accept_run` accept it.

After the owner approves the spec and plan pair, the planning session starts the coordinator in a new
session whose start prompt gives the approved files' absolute paths and digests and sets `/goal` to the plan's done line:
every slice is a PR that is merge-ready with the PR manager, or a global change handed to the owner as a printed diff, and each slice's answer key passes. If `/goal` cannot run from a start prompt, print the exact
line for the owner to type and say so. The planning session archives itself only after it has seen
the coordinator's first ledger record; otherwise it says so and stops working.

The coordinator ([launch and contract](../../docs/superpowers/specs/2026-11-27-dev-coordinator.md#coordinator-launch-and-contract)) is the only session that talks to the owner;
sub-sessions report to it and ask nothing. It rules on sub-session issues within the rulings, each
with a decision ID. Its updates rank decisions by impact, then give plan and task progress in
percent counted from the ledger, never estimated. It grills the owner only for a decision that is
hard to reverse or unclear, hands each ready PR to the PR manager with candidate SHA, base SHA and
cleanup manifest and never merges, and archives a sub-session once its report is read and its ledger
lines are recorded.
