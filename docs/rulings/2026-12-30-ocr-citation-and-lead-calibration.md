# Ruling: OCR citation calibration, CP-1A coverage period, Lead table backing, and Cycle 2 Mac offline host runs

**Status:** ruled by the owner 2026-12-30 (Cycle 1 real-PDF review: `air-canada`, `allwyn-ag`, `altice-france`, `tdg`). **By:** owner.

## 1. P0 — OCR citation scope, inventory exemption, and line diagnostics
- **No-text-layer pages remain strictly gated:** PDF pages with `OCR_MARK` always require `; read by OCR` when cited.
- **OCR-added image pages use a fail-closed token filter:** PDF pages with `OCR_ADDED_MARK` require `; read by OCR` when OCR-added text introduces any new numeric/quantitative token absent as an exact whole token from native text (with exception only for `O1–O4`/`QO1–QO4` + `20xx` cover quarter typos when native holds adjacent `Q<n> 20xx`, plus `< 3` stray single digits without unit cues). Malformed `[OCR_ADDED_MARK` without `]` fails closed. `src/deploy_workflow/financial_workflow.py` (`_ocr_pages`, lines 1320–1332) intentionally remains strict (`startswith((OCR_MARK, OCR_ADDED_MARK))`).
- **Physical line diagnostics:** `_ocr_citation_issues` reports 1-indexed physical line numbers and bounded citation snippets (`<= 60` chars, no raw backticks/newlines); `prior_issues` matching stays backward-compatible by canonical prefix.
- **Whole-document corpus-inventory sweep exemption:** Table citations of a full-document sweep (`pages 1–N` where `N == total_pdf_pages >= 3`) in `## Findings` search-log/coverage inventory rows (direct `###` search-log/coverage sections or `CP-DR` `### Analytical appendix...` -> `#### Search and disconfirmation record`; `S00` with `search corpus` or `Supplied issuer documents`, with no financial claims) are exempt from `; read by OCR`. Citations inside `## Sources`, `## Calculations`, reader findings (`READER_HEADINGS`), `### Source coverage and period fit`, arbitrary header phrases, `Basis:` lines, or partial/single-page ranges are never exempt.

## 2. P1 — `CP-1A` Coverage data one-period rule
- `CP-1A` writes all four Coverage data fields (`sponsor`, `ownership type`, `segment count`, `largest segment's share of revenue`) under one current assessment `Period`, noting annual-only segment fiscal periods in the `Basis` column (prioritizing single-period consistency over splitting interim ownership and FY segment share across separate period rows).

## 3. P2 — Structured table backing for `Lead:` figures
- A quantitative figure in a `Lead:` line may match either a figure stated in the paragraph immediately below OR a figure held in a Markdown table row (outside fences, reader passages, gap registers, `Forecast inputs`, and excluded H2/H3 sections `Sources`, `Request`, `Gaps`, `Next module`), including tables under `## Calculations`.
- Table-backed `Lead:` figures are checked per isolated table block with exact value/scale/per-table-currency fidelity (no rounding bypass), bare-number currency checks, notes-only refusal, and scaled or rounding-equivalent `Decimal` non-contradiction against any figure in the paragraph below (conflicting sign, explicit currency, unit family, or dropped scale is refused). Numeric paragraphs still require a figure in their `Lead:`, and `### Analytical appendix` remains checked.

## 4. Cycle 2 Mac host offline execution exception
- Amends [nothing heavy runs locally](2026-12-15-nothing-heavy-runs-locally.md) for Cycle 1–2 offline real-PDF issuer verification only: `<= 1` launcher + `<= 4` `codex exec` clients + D1119 PDF audit (`--tier ultrafast`, `$0` API spend). Automated tests, CI gates, builds, dev servers, and browser proofs continue to run only in cloud/CI or a Codespace.
