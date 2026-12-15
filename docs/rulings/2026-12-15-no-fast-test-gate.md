# No fast-test gate before merge (owner, 2026-12-15)

**Status:** ruled by the owner 2026-12-15: "remove all fast test requirements".
**By:** owner.

The owner removed every fast-test requirement: "remove all fast test requirements".

- A PR no longer needs a fast-test run on its head SHA before it merges, and its body records none.
- It merges on its checks and its review verdicts only.
- This replaces the merge condition in [fast tests outside CI](2026-12-15-fast-tests-outside-ci.md); the `fast-tests.yml` workflow and `tools/fast_tests.sh` stay available for on-demand use.
- Reason: runners were saturated and Codespaces were billing-blocked, so the gate stalled every merge.
