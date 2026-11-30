# Final audit sweep baseline · 30 November 2026

The clean starting revision and GitHub main both resolved to `7ec20130b432394e216e0f86f97cf44c09cf5da9`. Only the sweep bundle changed after the application revision `39dbf7832`. Comparison uses the full starting revision, even if a remote tracking reference advances.

| Baseline item | Observed result and scope |
|---|---|
| Protected collateral | All 160 files in the selected-methods archive matched their SHA-256 manifest. All five import direction contracts passed without ignored imports. The Windows launch and library-update shims are documented and still exercised. |
| Changed-code gate | Exit 0 on the exact base with zero changed files, plus a separate import contract check. |
| Fast Python tests | 14,417 selected in the retained, sharded baseline. 14,410 passed, five failed under macOS's long default temporary directory and two were skipped. Codex reran all five successfully with `TMPDIR=/tmp` and passed 19 repository-rule tests. |
| Frontend tools | Lint, formatting, typecheck, Knip, Fallow 3.8.1, duplication, build, 84 script tests, production dependency audit and file gates all passed in the retained run. Repo-wide duplication was 2.96% in web and 1.42% in the measured Python paths. |
| Vitest | Retained coverage run discovered 695 files and 10,633 tests. Four hit the existing test timeout under load. Codex reran the four individually selected cases successfully. |
| Browser | Chrome 158.0.8127.88 and Edge 158.0.4370.45 completed the offline synthetic Northbridge journey on a clean build of the exact base. Coverage loaded a one-issuer dashboard. The browser manifests report zero non-loopback page requests. |
| Secret scan | Directory mode reported no findings but skipped nine tracked TS/TSX files. Codex scanned all 21,099 bytes of those files in an independent supplemental diagnostic and found no match. The standard gate gap entered the register as REF-001. |
| Source graph | GitNexus indexed 74,399 nodes and 150,128 edges for this exact base. It skipped nine large documentation patches. Graph coverage was supplemented with tracked source and caller inspection. |
| External release | Work-PC update pack publication for this base failed due to a patch over GitHub's 100 MB limit. The contract excludes Work-PC release rehearsal and live provider execution. |

The baseline logs, exact browser records and retained worktree manifests remain in the private scratch area. Earlier load-sensitive runtimes are reference figures. Stage 3 uses fresh paired measurements on the sealed Stage 2 tree.
