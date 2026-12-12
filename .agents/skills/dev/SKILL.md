---
name: credit-os2-dev
description: Coordinate an approved Credit OS2 development request from outcome through verified PR and owner-authorized merge.
---

Apply the Credit OS2 development coordinator rules in AGENTS.md and the linked specification.
Treat the user's request as the outcome to establish. Obtain approval of the specific spec and
plan before dispatching writers. In a Codex chat, launch every Codex worker through
`tools/dev_dispatch.py` (with `--service-tier` where the route has a tier); native agents are for
Claude roles only. Apply this to the next assignment in ongoing runs. Use separate worker sessions
only with explicit owner approval of that visibility change.

Open or reuse the private coordinator dashboard as a browser tab in the Codex chat’s right
panel for this run. Give the owner the local dashboard link when the panel tool is unavailable.

After the owner approves the spec and plan pair, the planning session starts the coordinator in a new
session whose start prompt gives the approved files' absolute paths and digests and sets `/goal` to the plan's done line:
every slice is a PR that is merge-ready with the PR manager, or a global change handed to the owner as a printed diff, and each slice's answer key passes. If `/goal` cannot run from a start prompt, print the exact
line for the owner to type and say so. The planning session archives itself only after it has seen
the coordinator's first ledger record; otherwise it says so and stops working.

The coordinator ([launch and contract](../../../docs/superpowers/specs/2026-11-27-dev-coordinator.md#coordinator-launch-and-contract)) is the only session that talks to the owner;
sub-sessions report to it and ask nothing. It rules on sub-session issues within the rulings, each
with a decision ID. Its updates rank decisions by impact, then give plan and task progress in
percent counted from the ledger, never estimated. It grills the owner only for a decision that is
hard to reverse or unclear, hands each ready PR to the PR manager with candidate SHA, base SHA and
cleanup manifest and never merges, and archives a sub-session once its report is read and its ledger
lines are recorded.
