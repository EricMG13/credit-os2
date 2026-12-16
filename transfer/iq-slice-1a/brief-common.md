# Standing text for every IQ slice 1a task brief and task review

Repository: /home/user/credit-os2, branch `claude/nice-bell-umjuml` (cloud session; tests run here, never on the owner's Mac).
Plan: `docs/superpowers/plans/2026-12-14-iq-slice-1a.md`. Spec: `docs/superpowers/specs/2026-12-14-iq.md` revision 9.

- No stub or fake value stands in for real behaviour. The slice 0 seam files (`iq/store.py`, `iq/inputs.py`,
  `react_frontend/iq.py` while slice 0 is not on main) are real, minimal implementations of slice 0's plan names, each
  docstring starting "Awaits slice 0:"; they are not stubs.
- No catch-all hides a failure unless it is documented and logged.
- The answer key (spec section 9 table 1a-1 to 1a-19, section 11 hold table, section 10 label table) and the test
  assertions the plan gives for it are not edited and not weakened by the implementer.
- A code fix starts with a test that fails for the reported cause.
- No provider call and no paid run: tests use the scripted runtime only. Provider keys only from the environment; none
  in any file. No real issuer, person or desk name.
- Targeted tests only, each run under `timeout 300`. Then `uv run python tools/quality_gate.py` and
  `uv run python tools/quality_gate.py --checks security`. No `assert` in `src/` or `react_frontend/`.
- Do not commit, push or open a PR: the coordinator does. Do not edit `VERIFICATION.md`, rulings, the plan or the spec.
- Every report ends with a `Not verified:` line. A builder's claim is not evidence: list each command you ran with its
  exit code.
