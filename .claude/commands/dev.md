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

For an external writer (Codex, agy, or a delegated xloop build), run
`python3 tools/dev_done_gate.py arm --external` before launch, and run
`python3 tools/dev_done_gate.py check` with the same `--run` and `--attempt` after it returns.

As task reviewer, accept the attempt only with a `passed` result whose base,
`candidate_tree`, manifest digest and test lists match the brief and the candidate.
For example, reject an attempt with no result file or any status other than `passed`,
even when the dispatcher outcome and ledger state would let `accept_run` accept it.
