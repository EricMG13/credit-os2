# P13-research sweep: quality

Section `P13-research` (`src/deploy_workflow/research/`), quality kind of the owner-authorised swarm loop sweep (owner, 2 Dec 2026). Base `930f567`; the quality kind starts at `f1ae2255a`. Stop state: **Blocked (round cap)**. Round 4 found new valid rows; its Medium rows are fixed and its Low rows stay open.

The size cap is 1,200 changed lines per kind, raised from 800 (owner ruling, 2026-12-03, relayed by the sweep coordinator). Quality changes total 1,060 lines, counting only the quality commits: 613 in rounds 1–3 plus 447 in round 4.

## Fixes

| row | severity | commit | change |
|---|---|---|---|
| P13-Q02 | Medium | c5b096bfd | `peers.whole_figure`: the cut-before check reads a bounded 8-character look-behind window, which removes the quadratic scan |
| P13-Q05 | Medium | b34d97069 | `write_locked_brief` writes atomically (temp file, fsync, replace, cleanup), so an interrupted lock can no longer leave a torn `brief.json` |
| P13-Q06 | Medium | 78020068f | CP-DR review reports a peer name that appears twice in TDR.4 |
| P13-Q07 | Medium | 3a93e81be | Tests for the brief lock hash checks |
| P13-Q08 | Medium | 841cd50f2 | Tests for `contracts.refuse_reserved` |
| P13-Q10 | High | 50d8b2e38 | Tests for the cutoff and as-of rules |
| P13-Q11 (Q13 duplicate) | High | 12f4515e1 | Tests for the peer basis review and readers |
| P13-Q12 | High | ce46aa77f | Tests for the peer amount cell and located figure |
| P13-Q14 | High | 457ef92af | Tests for the web fetch guards |
| P13-Q23 | Medium | aac01a752 | Every `check_anchors` refusal pinned by name |
| P13-Q24 | Medium | 0f047496c, 1c4317573 | Tests pinning the dossier renderer's guards and layout; review fix round 1 stopped the test pinning the Q16 limitation drop |
| P13-Q25 | Medium | 778fa524b | Tables view tests: units, gap vs not-applicable, limitations, peer-pack refusal |
| P13-Q26 | Medium | 0f1f0f652 | Every `research_issues` refusal tested |

## Open (Low, not fixed)

- P13-Q01: whitespace-only tailored question text is accepted.
- P13-Q03: a RecursionError escapes three readers.
- P13-Q04: a malformed search key is reported as "not set".
- P13-Q09: the brief bounds have no test.
- P13-Q15: the weblookup URL cap and on-cutoff dating have no test.
- P13-Q16: the dossier drops the none_found contrary limitation.
- P13-Q17: the evidence reader accepts rows its consumer cannot build.
- P13-Q19: a PDF lone surrogate crashes the worker.
- P13-Q20: `plan._H2_OPEN_RE` is quadratic.
- P13-Q22: a not_found answer's contrary entry is counted but not shown.
- P13-Q27: the pdf_extract limits have no test.

Deferred, cross-section: P13-Q18, the table-cell rule in `deploy_vii/table_markdown.py`.

Three further valid Low rows from round 4 were not registered because the register reached its 40-row cap: websearch key redaction, websearch bounds and the web handoff quote check (W9/W17) have no tests.

## Pre-merge checklist (unchecked)

- [ ] The section tests and importer tests pass on the combined candidate against current `main`
- [ ] The new `tests/test_sweep_p13_*.py` files pass, and each still kills its mutants (spot-check from the probes)
- [ ] Brief lock: `brief.json` bytes are unchanged against base, and an interrupted write leaves no file
- [ ] `tools/quality_gate.py --checks code` is clean for the quality commits
- [ ] Ledger lines are written into VERIFICATION.md at merge

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update` and the pre-merge `mx-architect` review were not run (the skills are absent in the cloud). The weekly full suite and the slow, live and browser tests were not run. The `q2tstr-*` probes run a fixed set of 12 test files and do not include the new tests, so mutant kills were checked by reviewers on copies of the source. The GitHub reuse search does not apply, since no new module was added.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnCD3hQG6bXsBb3x9to
