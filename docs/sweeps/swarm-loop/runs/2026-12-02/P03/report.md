# P03-owners-cp2 swarm loop report

Section `P03-owners-cp2`. Base `930f567249b07567f03f48ef0c69762736ffe98c`. Branch `claude/swarm-p03`.
Start (UTC): 2026-12-02T20:36:57Z. Wall-clock limit: 2026-12-03T04:36:57Z.
Controller runs as a section controller (plans and dispatches; writes no product code).

## Baseline (untouched base)

Environment: cloud container, root user; `uv 0.12.5`; `uv sync --locked --group dev --extra work-pc`; `npm --prefix web ci`.

| Command | Exit | Result |
|---|---|---|
| `timeout 300 uv run pytest -q -p no:cacheprovider -m "not live and not browser and not slow" tests/test_cp4c_page_unit.py tests/test_owner_display_precision.py tests/test_cpos_launch.py tests/test_downside_follows_forward_model.py` | 0 | 1287 passed, 1 skipped (`test_cpos_launch.py:4462`, historical verification needs `CPOS_RETAINED_DIRECT_RUN`), 226 s |
| `uv run python tools/quality_gate.py --checks code --base 930f567249b07567f03f48ef0c69762736ffe98c` | 0 | 0 findings, 0 changed files |

Baseline reds: none. The one skip is an environment-gated historical check, not a red.
Note: the section suite takes about 226 s of its 300 s budget on this container.

## Quality kind

KIND_START `c29e98143` (after baseline). Answer key: `features.csv` (33 rows + appended corrections F22-C1, F25-C1, F22-C2), `tests.csv` (297 rows), commit `5bdbd9483`. Every entry point in the brief maps to a feature (F01-F32) or the written exclusion E01.

Stop state: **Blocked (round cap)**. Round 4 still returned 8 new valid findings. The contract at the cap fixes validated High and Medium only; no row was High or Medium, so no product code changed in this kind.

| Round | Lenses | Valid | New | Invalid | Cross-section |
|---|---|---|---|---|---|
| 1 | Execute, Inventory, Journeys, Hostile input | 2 | 2 | 5 | 0 |
| 2 | Data and ordering, Operations, Test strength | 2 | 2 | 4 | 1 |
| 3 | Execute, Inventory, Journeys, Hostile input | 2 | 2 | 2 | 1 |
| 4 | Data and ordering, Operations, Test strength | 8 | 8 | 2 | 0 |

Totals: valid 14, new 14, fixed 0. Rows 31 (P03-Q-001..031). Open after the kind: 14, all Low or Info, all on the retired OwnerWorkflow path except the page_unit and blank rows (whose checking functions are also reached only by the retired chain per the round-2 validator's call-graph walk): P03-Q-005, 006, 014, 015, 017, 020, 022, 024, 025, 026, 027, 028, 029, 031.
Cross-section (not fixed here): P03-Q-009 research (`research/brief.py:84` non-atomic `write_locked_brief`); P03-Q-019 prompts (`prompts/fence.py:72` `_DETECTION_FOLDS` misses « and ⪡).
Decisions: none raised as needs-decision. Context for the owner: every quality row on cp2a, cp2d, cp2e, cpl10, cpdr, cp0_attachments and valuation_basis sits on the retired chain whose removal is the pending Stage-c decision (`docs/rulings/2026-11-15-journal-chain-retired.md`).
Answer-key corrections appended (F22 and F25 left as written): F22-C1 (FX shock not netted by the hedge ratio), F25-C1 (F25 topics stale for the Python owner), F22-C2 (oracle for the FX share term).
Gates: no product change in this kind, so no fix gates ran; baseline gates above stand.
Evidence gaps: no finder built a real `Execution` store for cp2a/cp2d/cp2e/cpl10/cpdr submits (probes patch internals); G3/G4 flips judged by reading; the cpdr.py:501 resume sibling of P03-Q-022 read only.
Ledger lines: none (no fix).
Plain summary: four rounds and seven lenses found 14 valid issues, all Low or Info. The Low rows are missing tests on CP-2A/2D/2E/L10 arithmetic, a pending-step resume guard missing in CP-2E, a cubic regex in page_unit and non-ASCII digits in a CP-2A pattern; Info rows are number-format and name-check inconsistencies. The loop hit the round cap, so under the contract none were fixed.
