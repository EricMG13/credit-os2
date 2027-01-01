# Ruling: Slice 7 — Whole-document search-scope sweep exemption and S6 Post-interest FCF calibration

**Status:** ruled by the owner 2027-01-01 (`"approved"` on Decision #1 + Decision #3a; Decision #2 D780 and Decision #3b INEOS S2 deferred/parked). Amends [OCR citation calibration](2026-12-30-ocr-citation-and-lead-calibration.md) §1. **By:** owner.

## 1. Whole-document search-scope and source-inventory sweep exemption (Decision #1)
- Extends the whole-document sweep (`pages 1–N`, where `N == total_pdf_pages >= 3`) exemption from `; read by OCR` beyond the original narrow `S00` / `Supplied issuer documents` rows to dedicated non-financial search-scope and source-inventory tables under `## Findings` across all modules (`CP-0`, `CP-1B`, `CP-1C`, `CP-1D`, `CP-2`, `CP-2D`, `CP-DR`, `CP-NEWS`).
- **Exempt contexts (when `headings[2] == "findings"`, `len(cells) >= 2`, `first == 1`, `page_end == total_pdf_pages >= 3`, no cell contains `Basis:`, and no cell matches `_INVENTORY_FINANCIAL_RE`):**
  - Direct `###` search-scope/coverage tables (`_INVENTORY_H3_CF`: `Search log`, `Search coverage`, `Source coverage and gaps`, `Evidence search log`, with no `####`/`#####`/`######` heading) where the first cell is `S00` with `search corpus` in cell 2, or matches `_INVENTORY_LABELS_CF` (`Supplied issuer documents`, `Supplied issuer documents and prior analyses`, `Supplied issuer reports`, `Discovery scope`, `Search scope`, `Search record`, `Scope`).
  - `### Analytical appendix...` -> `#### ...` tables (with no `#####`/`######` heading) where normalized `h4` (`re.sub(r"[\s\-\u2013\u2014]+", " ", h4).strip()`) is in `_INVENTORY_H4_SEARCH_CF` (`search and disconfirmation record`, `search record`, `evidence search record`, `search and source coverage`, `evidence search and scope ledger`, `search record and source reconciliation`, `evidence coverage and data gate`) or `_INVENTORY_H4_SOURCE_REG_CF` (`t2 effective source register`, `t4.1 source register`), or `h4_norm == "t6 evidence trace"` with `cells[0].strip().casefold() == "search record"`.
- **100% strictly gated (never exempt):**
  - `## Sources`, `## Calculations`, `## Gaps`, and all reader headings (`Bottom line`, `Key findings`, `Contrary evidence and what would change the view`, `Limitations`, etc.).
  - `### Source coverage and period fit`, `#### Evidence register`, `#### Search log` under `### Analytical appendix`, and any non-`Search record` row under `#### T6 Evidence trace` (such as `E15`).
  - Any `Basis:` line or table cell containing `Basis:`.
  - Any single-page or partial-range citation (`first != 1`, `page_end != page_count`, or `page_count < 3`).
  - Any row matching `_INVENTORY_FINANCIAL_RE` (currency symbols/ISO codes, `%`, units, scales, thousands commas, or decimals).
- **Cycle 5–6 empirical basis:** `27` Cycle 5 + `31` Cycle 6 `ocr_citation` rejections included `22` pure `1–N` full-document search-scope false positives across `ws-audiology`, `ahlstrom-oyj`, `del-monte-pacific-limited`, and `nomad-foods-limited`.

## 2. S6 `Post-interest FCF` / interest-modifier classification (Decision #3a)
- In `tools/qa_signature_scan.py`, `"fcf"` precedes `"interest"` in `_AMOUNT_LABELS`, `_NON_LEVERED_FCF` excludes pre-interest / before-interest / ex-interest / unlevered FCF from `"fcf"`, and `_NON_INTEREST_AMOUNT` excludes post-/pre-/ex-/non-interest and after-/before-interest compound labels from `"interest"`, clearing the Cycle 6 `del-monte-pacific-limited` `CP-2G` `Post-interest FCF (USD m)` false-positive S6 mismatch (`6 -> 0`) while keeping `"Interest (USD m)"`, `"Cash interest"`, `"Interest paid"`, `"Interest expense"`, `"Net interest"`, and `"EBITDA / Cash Interest"` strictly checked.
