# Offline Multi-Issuer Testing & Improvement Sweep Contract

## 1. Purpose & Constraints
Run repeatable, `$0` offline evaluations of CP-OS host-mode runs (`cpos_launch --config host` + `tools/host_codex_driver.py`) via `tools/offline_issuer_loop.py`.
- **Zero provider spend & default tier:** Never pass `--live`; strip `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `CODEX_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `DEEPSEEK_API_KEY`, `TAVILY_API_KEY`, `OPENROUTER_API_KEY`, `CREDIT_OS_SEARCH_API_KEY`, `OPENFIGI_API_KEY`. Always default to `--tier default` (pass explicitly to `host_codex_driver.py` so no `ultrafast`/`fast` speed tier is used).
- **Mac ruling (`docs/rulings/2026-12-15-nothing-heavy-runs-locally.md`):** Run only edits, `--dry-run`, and lightweight scoring/git locally; run pytest, ruff, mypy, `quality_gate.py`, and heavy driver/OCR runs in Codex Cloud, Codespaces, or GitHub Actions CI.
- **Non-mutation & hygiene:** Refuse existing outputs/symlinks (exit `2`); never mutate predecessor repos, `docs/reuse/selected-methods/`, or historical runs; never commit filings.

## 2. PDF & OCR Policy
- **Extractor:** `pypdfium2` primary (`uv sync --extra work-pc`), `pypdf` fallback; `scorecard.json` records `pdf_backend`. Tesseract is fallback-only (`OCR text: the page has no text layer`).
- **D1119 (`--second-reading auto|on|off`):** Filters dot-leader noise (`0.0.0.0`, `000`), checks `pack.json` so fallback-OCR pages count under `fallback_ocr_pages` instead of `parser_empty_unrecovered_with_ocr_figures`, and surfaces `not_read` and `not_checked`.

## 3. Multi-Issuer Benchmark Matrix
| Slot | Pathway | Archetype | Primary Stress Target |
|---|---|---|---|
| `A` | `earnings_update` | Text-heavy quarterly | Prose voice, basis lines, table hygiene |
| `B` | `covenant_refinancing` | BDC / covenant pack | Legal/covenant extraction, S2 upstream checks |
| `C` | `credit_snapshot` | All-PDF + slide, non-USD | PDF/OCR fidelity, FX/unit labels, D1119 |
| `D` | `deep_credit_assessment` | Full 21-module pack | `CP-2G` S6 exactness, parallel budget, compactions |

## 4. Code vs Instruction & Rule Calibration Triage
Classify every top defect cluster and blind-spot signal along two axes before edits:
1. **Fix class:** `code` (parser/PDF/OCR/adapter bug), `instruction` (prompt/method wording), `check-or-rule` (checker/gate logic), `both`, or `park-stochastic`.
2. **Rule calibration verdict:** `correct` (keep strict; improve guidance/diagnostics), `too_harsh` (brittle/contradictory rule, e.g. Lead figure-match vs 15-word cap), `wrong` (false positive or miscounted metric), or `too_loose` (blind spot: `S3_not_checked`, `S5_not_supplied_with_input`, unread D1119 pages).
Document cluster + count, fix class + calibration verdict, expected gain, precision-recall tradeoff & drawbacks, and before/after `scorecard.json` proof. **Any loosening of a gate or checker rule requires an owner ruling (`docs/rulings/`) before landing.**

## 5. Regression Guard & Stopping Criteria
`score` exits `1` on: (1) incomplete run or completion drop; (2) `S2_missing_upstreams` > baseline (or `> 0`); (3) `CP-2G` `S6_mismatch_count != 0` or `(S6_testable or S6_expected_cells > 0) and not S6_complete`; (4) `delivery_unplaced > 0` or `read_errors_count > 0`; (5) `second_reading.parser_empty_unrecovered_with_ocr_figures > 0` or `status == "missing"`.
Stop when hard regressions equal `0`, target clusters/`too_loose` gaps are resolved or disposed, and CI gates pass (`quality_gate.py`, `pytest`, `bandit` baseline clean).
