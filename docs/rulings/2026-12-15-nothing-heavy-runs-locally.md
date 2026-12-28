# Ruling: tests, CI and heavy processes never run on the owner's Mac

**Status:** ruled by the owner 2026-12-15: "all tests, CI and heavy processes go to cloud sub-session or code space never run locally."
**By:** owner.

- Tests (targeted ones included), CI-style gates (lint, format, types, security, the quality gate, sweeps), builds, dev servers, browser proofs and every other heavy process run in a cloud sub-session or a GitHub Codespace (`gh codespace ssh`), never on the owner's Mac. Reading, editing, git, `gh` and git commit hooks run there.
- If no cloud route can run one, it is reported as not run and the owner is asked. It does not fall back to the Mac.
- Inside a cloud session or Codespace they run as usual.
- This replaces every "locally" allowance for them, including "locally or in a cloud worker" in [fast tests outside CI](2026-12-15-fast-tests-outside-ci.md) and any step elsewhere that says to run them locally.
- Exception, 2026-12-16 (D1177, [host mode parallel](2026-12-16-host-mode-parallel.md)): the three live Codex CLI host runs of that ruling's plan and its two-call smoke test may run on the owner's Mac, as one launcher process and at most 4 `codex exec` clients; a spare run needs the owner's word first. Nothing else here changes.
