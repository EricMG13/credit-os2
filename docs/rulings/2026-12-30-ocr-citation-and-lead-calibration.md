# Ruling: OCR citation calibration, CP-1A coverage period, Lead table backing, and Cycle 2 Mac offline host runs

**Status:** ruled by the owner 2026-12-30 (Cycle 1 real-PDF review: `air-canada`, `allwyn-ag`, `altice-france`, `tdg`).
**By:** owner.

## 1. P0 — OCR citation scope, inventory exemption, and line diagnostics

- **No-text-layer pages remain strictly gated:** PDF pages whose extraction note carries `OCR_MARK` (`OCR text: the page has no text layer`) always require `; read by OCR` when cited (preserving 100% gating on scanned slides such as Air Canada `deck0.pdf` page 3).
- **OCR-added image pages require a new quantitative/financial figure:** PDF pages whose extraction note carries `OCR_ADDED_MARK` (`OCR text added after the page's own text`) require `; read by OCR` only when the OCR-added text introduces a quantitative or financial figure absent as a whole normalized numeric token from the page's native text layer (eliminating decorative cover, divider, and HQ logo false positives while preserving `CHART_OCR` and real chart/table pages). Malformed `[OCR_ADDED_MARK` markers without a closing `]` fail closed (always gated).
- **Deliberate divergence from `financial_workflow.py`:** `src/deploy_workflow/financial_workflow.py` (`_ocr_pages`, lines 1320–1332) intentionally remains strict (`startswith((OCR_MARK, OCR_ADDED_MARK))`) for statement-composition arithmetic checks.
- **Physical line diagnostics:** `_ocr_citation_issues` reports 1-indexed physical line numbers and bounded citation snippets (`<= 60` characters, without raw backticks or newlines) so module repair turns locate the unmarked citation directly; `prior_issues` matching remains backward-compatible by canonical prefix.
- **Whole-document corpus-inventory sweep exemption:** Table citations of a full-document sweep (`pages 1–N` where `N == total_pdf_pages >= 3`) in explicit search-corpus or search-log inventory rows are exempt from `; read by OCR`. Citations inside `## Sources`, reader findings (`READER_HEADINGS`), `### Source coverage and period fit`, `Basis:` lines, or partial/single-page ranges are never exempt.

## 2. P1 — `CP-1A` Coverage data one-period rule

- `CP-1A` writes all four Coverage data fields (`sponsor`, `ownership type`, `segment count`, `largest segment's share of revenue`) under one current assessment `Period`.
- When segment revenue share is available on an annual basis only while ownership disclosures are interim, `CP-1A` notes the segment's source fiscal period in the `Basis` column rather than splitting the four fields across separate period rows.
- **Tradeoff:** prioritizes single-period consistency across the four `CP-1A` coverage fields over separate period rows for interim ownership vs. full-year segment share.

## 3. P2 — Structured table and calculation backing for `Lead:` figures

- A quantitative figure in a `Lead:` line may match either a figure stated in the paragraph immediately below OR a figure held in a structured Markdown table (outside reader passages and excluded H2 sections `Sources`, `Request`, `Gaps`, `Next module`) or under `## Calculations`.
- Table/calculation-backed `Lead:` figures remain subject to full fidelity checking, bare-number currency checks, notes-only refusal, and scaled `Decimal` non-contradiction against any figure of the same scaled magnitude in the paragraph below (conflicting sign, explicit currency, or unit family is refused).
- Numeric paragraphs still require a stated figure in their `Lead:`, and `### Analytical appendix` remains checked (no exemption for demoted `####` reader sections).

## 4. Cycle 2 Mac host offline execution exception

- Amends [nothing heavy runs locally](2026-12-15-nothing-heavy-runs-locally.md) for Cycle 1–2 offline real-PDF issuer verification only: the owner approved running Cycle 2 offline verification on the owner's Mac using at most `1` launcher process and `<= 4` `codex exec` clients plus the D1119 PDF audit (`--tier ultrafast`, `$0` provider API spend).
- Automated tests, CI gates (`pytest`, `ruff`, `mypy`, `bandit`, `quality_gate.py`), builds, dev servers, and browser proofs continue to run only in cloud/CI or a Codespace.
