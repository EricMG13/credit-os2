# P13-research sweep: refactoring

Section `P13-research` (`src/deploy_workflow/research/`), refactoring kind of the owner-authorised swarm loop sweep (owner, 2 Dec 2026). Base `930f567`; refactoring started from `92367f157` (after the quality fixes). Behaviour is unchanged. Each change was checked by a differential run against base, or by identical-bytes checks.

## Changes

| row | commit | change |
|---|---|---|
| P13-R01 | b10c45799 | One identifier limit: `peers.IDENTIFIER_MAX = 160`, imported by `review` and `steps` |
| P13-R03 | 6e1838318 | One atomic bytes writer, `contracts.write_bytes_atomic`, used by `brief.write_locked_brief` and `plan._write_json_atomic`; brief and plan bytes and mode match base |
| P13-R09 | 6a5ae8f59 | Public names for imports between research modules (`tables.Table/fact/text/unsettled`, `review.language_issues`) |
| P13-R04 | 5dd3d1f41 | Remove dead evidence readers (`read_fetches`, `read_manifest_sha` and helpers) |
| P13-R05 | 7dd1b2f5e | Remove `AcceptedItem.evidence_item` |
| P13-R06 | 4710b7adc | Remove `FetchOutcome` alias |
| P13-R07 | 67e247196 | Remove dead `tdr6_pages` |
| P13-R19 | fefc0fb1f | Remove `_DepthTracker` alias |
| P13-R18 | 819b99e67 | `pdf_extract._write_error` loses its dead `code` parameter; the parent now accepts only `pdf_unreadable` from the worker's file (fails closed) |
| P13-R17 | 9345bcf1e | Intake table-cell check uses the fence opener rule that `peers._unsafe` uses, so lookalike delimiters are refused before any fetch |
| P13-R11 | 8061c3cb0, 0d9098e00 | Intake assessors brought within the complexity limits (`_Window`, `_body_text`); refusal order, reasons and records match base byte for byte. Because R11 edited the body of the public `intake()`, the changed-lines gate reported that function's existing PLR0913 (9 > 5). `tests/test_final_audit_tools.py::test_cumulative_audit_helpers_pass_the_default_quality_gate` then failed. 0d9098e00 adds `# noqa: PLR0913` at `intake.py:434` with a reason. The 9-parameter signature is unchanged from base `930f567`, and other code calls it, so shrinking it is out of scope. Ruff output with and without the noqa differs only by PLR0913, so it hides no other finding. |

Guard tests: `tests/test_sweep_p13_refactor_shared.py`, `tests/test_sweep_p13_dead_code.py`, `tests/test_sweep_p13_intake_refactor.py`.

## Not fixed here

- P13-R10 (deferred, cross-section): `plan.py` imports private `prose_checks._physical_lines` and `_strip_comments`.
- P13-R16 and P13-R20 (needs-decision): see the report.

## Pre-merge checklist (unchecked)

- [ ] Section tests and importer tests pass on the combined candidate against current `main`
- [ ] `tools/quality_gate.py --checks code` reports 0 findings (the `intake()` PLR0913 is suppressed with a reason, see P13-R11)
- [ ] `lint-imports` keeps all contracts
- [ ] The R11 differential (base vs candidate intake outputs) is still identical after reconciliation
- [ ] The R18 worker-code narrowing is accepted by the owner of the PDF sandbox ruling
- [ ] Ledger lines are written into VERIFICATION.md at merge

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update` and the pre-merge `mx-architect` review were not run (skills absent in the cloud); the weekly full suite, slow, live and browser tests; Windows-only PDF paths; the GitHub reuse search (`gh search` not used for a refactor with no new module).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnCD3hQG6bXsBb3x9to
