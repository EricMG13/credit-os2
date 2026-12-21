# Spec: PDF CLI Pathways Defect Fixes & Retest

**Date:** 2026-12-21 (Rev 1). **Base:** `origin/main` `32108622aca06877c3d3b72d2576ceab54af9930`.
**Plan:** [`docs/superpowers/plans/2026-12-21-pdf-cli-pathways-fixes.md`](../plans/2026-12-21-pdf-cli-pathways-fixes.md).
**Status:** draft, awaiting owner approval (with plan and approval card) and plan review before any writer dispatch.

## 1. Outcome

End-to-end CLI testing of all 10 active pathways and 22 analytical modules on a real 5-PDF issuer pack (Air Canada, 250 pages, CAD, `as_of: 2026-10-31`, staged read-only under `~/cos-live/pdf-pathways-cli-20261221/`, generated in `--config host` mode with Gemini Neon) uncovered **7 concrete defects** spanning PDF source-text extraction, host driver bundling, `CP-8` prior discovery, OCR relaunch caching, `CP-1` layer-1 forecast validation, Credit Snapshot register & source scanning, and OCR citation parsing.

This specification fixes all 7 defects across three bounded code PR slices (`S1`, `S2`, `S3`), plus one optional ruling amendment if `D-PDF-01`/`D-PDF-02` are approved, and then retests the fixed PDF pathways end-to-end (`S4`). Nothing here lifts the paid-run pause; no paid provider is called in any slice.

## 2. Verified facts at `32108622a`

| # | Defect & Severity | Evidence & Exact Code Locations |
|---|---|---|
| F1 | **[HIGH]** PDF citation chips resolve `0 / 13,806` excerpts across all 3 published runs (`credit_screening`, `earnings_update`, `deep_credit_assessment`) | `cpos_launch.py:477, 747-826`: `CONVERTED_SUFFIXES` omits `.pdf`, so nothing is written to `<run>/source-text/` for PDFs. `credit_os_chips.py:432-497, 654-733, 928-931`: `available` is empty so `sources_rows()` drops all PDFs (`5,983` `no inventory` chips); `inventory_tables()` requires `"inventory"` in heading (missing `Source register`/`Input sources`) and does not strip Markdown backticks; `Pages.get()` hits `source text file not found` (`89/89` chips in `earnings_update`). |
| F2 | **[HIGH]** `tools/host_codex_driver.py` slices raw binary `.pdf` sources into corrupt 8 KiB fragments | `tools/host_codex_driver.py:490-537`: `_bundle_file()` passes any `Source` over `PAGE_BYTES` (8 KiB) to UTF-8 line splitter `_pages()`, slicing `annual0.pdf` into 1,637 binary `%PDF-1.7` chunks (`annual0.p01.pdf`..`annual0.p1637.pdf`). |
| F3 | **[HIGH]** Completed `--config host` runs break `CP-8` prior discovery with `Stopped: signal_authority_missing` | `cpos.py:815-818, 2537-2538`: `DeliveryRequest` always writes `signal_authority_schema="signal_authority/1"`, so `cpos_history.run_signal_authority()` (`cpos_history.py:270-307, 374-391`) sets `require_sealed=True` and requires `<attempt>.signal_authority.json` + `review["signal_authority_sha256"]` on every delivered module. In `host-session`, `cpos.py:815` only seals `authority_path` for `CP-NEWS` (`if ctx.execution == "host-session" and ctx.module_id == "CP-NEWS"`), omitting every other module (`CP-0`, `CP-1`, `CP-DR`, `CP-L10`, etc.). |
| F4 | **[MEDIUM]** 59× CLI relaunch slowdown (`31.3s` vs `0.53s` native extraction) from uncached OCR on cover/image pages | `model/handoff.py:880-900`, `deploy_vii/preparation.py:498-553`, `cpos_launch.py:768-780`: `_PAGE_TEXT` is in-memory only and PDFs have no persisted run-local page extract, so every host relaunch re-runs `PdfReader` + `pdftoppm` + `tesseract` on 8 cover/image pages across the 5 PDFs (`31.3s` per launch). |
| F5 | **[MEDIUM]** `CP-1` layer-1 `Forecast inputs` not validated at `CP-1` acceptance; negative `tax_wc_pct_revenue` rejected | `cpos_launch.py:3168` skips `CP-1` (`if task.module_id != "CP-2G": return ()`), following `cpos.py:2504` (2026-11-11 non-blocking layer-1 note). `cp2g.py:129, 167` types `tax_wc_pct_revenue` as `FractionDriver` (`0..1`), rejecting negative net tax+WC shares (e.g. Air Canada's `-0.0200` advance ticket inflow) only at final delivery (`Model not published`), despite `cp2g.py:520-522` (`cfo = ebitda - interest - tax_wc`) and `web/src/snapshot/engines/modelEngine.ts` supporting signed `tax_wc`. |
| F6 | **[MEDIUM]** `credit_snapshot.gather` emits noisy sheet-decode warnings on `.pdf` sources and drops registers with heading + `<!-- table-id -->` | (6a) `credit_snapshot.py:3093-3130`: `_market_source()` feeds raw `.pdf` files to `decode_csv_text()`, logging 5 `WARNING` lines per PDF run. (6b) `credit_snapshot.py:724-734` (`_Doc.register`) and `method_scripts_completeness.py:230` (`_scan`) match `_register_start()` without calling `method_scripts._one_start_each()` (`method_scripts.py:290-310`), counting `#### T2D.1 ...` followed by `<!-- table-id: T2D.1 -->` as 2 registers and silently dropping 8+ blocks (`Header`, `Business description`, `Shareholders`, `Transaction summary`, `Near-term events`, `Operating model`, `Monitoring triggers`, `EBITDA bridge`). |
| F7 | **[LOW]** `_ocr_citation_issues` false-positives on parenthetical OCR mentions `(file.pdf, page N; read by OCR)` | `cpos_launch.py:2828-2835`: `_marked_ocr()` splits on `"; "` and requires exact equality with `"read by OCR"`, rejecting `(quarterly0.pdf, page 1; read by OCR)` because `)` stays attached (`"read by OCR)"`), triggering unnecessary Attempt-2 retries while `Basis: file.pdf, page 2 (read by OCR).` must remain flagged (`tests/test_cpos_ocr_citations.py:61`). |

## 3. Architectural contracts by slice

### Slice S1: PDF `source-text/` staging, OCR disk cache, `credit_os_chips`, and `host_codex_driver` (F1, F2, F4)

**Design principle:** Preserve raw `.pdf` pinning in `workflow.json` (`key = "<name>.pdf"`, `sha256 = sha256(raw_pdf_bytes)`) so `CP-0` filenames, analyst citations (`annual0.pdf, page 42`), `CONVERTED_SUFFIXES`, `public_origin.py`, and existing `cpos_launch` tests remain 100% backwards-compatible. Stage extracted UTF-8 JSONL pages as a verified sidecar under `<run>/source-text/<name>` with provenance manifest `<run>/source-text-manifest.json` (kept **outside** `source-text/` so `source-text/` holds only pure JSONL files, preserving `tests/test_qa_pr636_fix1.py:125`).

- **S1-1 (`cpos_launch.py`, `model/handoff.py`):**
  - Add `PDF_MANIFEST_NAME = "source-text-manifest.json"`. Schema: `{"schema_version": "source-text-manifest/1", "files": {"<rel_posix_name>": {"source_sha256": "<64-hex>", "text_sha256": "<64-hex>"}}}`.
  - For every `.pdf` issuer source pinned by `_issuer_files()` when `not cover_only`:
    - Before calling `_pages(key, raw)`, inspect existing `directory / "source-text" / key` and `directory / PDF_MANIFEST_NAME` (refusing symlinks/junctions and checking path confinement inside `directory`).
    - **Cache hit condition:** manifest entry for `key` exists, `source_sha256 == _sha(raw)`, extracted JSONL bytes are regular/readable, `_sha(extract_bytes) == text_sha256`, every non-empty line is valid `{"page": int, "text": str}` with consecutive 1-based page numbers, and no page carries `"OCR failed:"`. On hit: reuse cached `pages` without running `pypdf`/`pdftoppm`/`tesseract`, AND seed `handoff.seed_page_cache(key, raw, pages)` so `_ocr_pages(task)` in `checker()` also hits the in-memory cache with zero OCR work.
    - **Cache miss:** extract via `_pages(key, raw)` as today. Serialize 1-based JSONL (`json.dumps({"page": n, "text": text}) + "\n"`). Stage in `converted[f"source-text/{key}"] = jsonl_bytes`. Record `key` in `source-text-manifest.json` ONLY when `not handoff._transient_ocr_failure(raw, pages, ocr_failed=last_ocr_had_failure())` (so transient OCR failures still retry on relaunch and are never falsely sealed as clean extracts).
  - Write `source-text-manifest.json` atomically via `_put` in `_write_prepared_files()` when any PDF entries exist (merging deterministically by sorted key).
  - Never mutate `CONVERTED_SUFFIXES` (`.htm`, `.html`, `.docx`, `.pptx` stay unchanged; `tests/test_qa_p637_fix1.py:726` and `tests/test_run_start_public_origins.py:181` remain true).

- **S1-2 (`credit_os_chips.py`):**
  - `inventory()` and `sources_rows()` strip surrounding Markdown backticks and whitespace on table cells (`` `annual0.pdf` `` -> `annual0.pdf`, `` `SRC-01` `` -> `SRC-01`).
  - `inventory_tables()` continues recognizing `"inventory"` headings (3+ columns with a `sha256` column) and also recognizes `"source register"` / `"input sources"` tables that carry both a filename column and a `sha256` column (without guessing when `sha256` is absent, leaving `## Sources` fallback authoritative for `T2` tables without `sha256`).
  - `Pages` reads optional `<run>/source-text-manifest.json` (fail-closed on symlink, unreadable, or malformed JSON -> ignored/treated as unverified, never crashing). When `Pages.get(file)` reads `source-text/<file>` with digest `actual_jsonl_sha`:
    - If `manifest["files"].get(file)` exists: verify `entry["text_sha256"] == actual_jsonl_sha`. When equal, `hash_matches_inventory` compares `expected == entry["source_sha256"]` (returning `True` when CP-0 listed the pinned raw PDF sha256!). When `entry["text_sha256"] != actual_jsonl_sha` (tampered extract), `hash_matches_inventory` is `False` (fail-closed!).
    - If `file` is not in the manifest (legacy `.jsonl` extracts and existing `test_credit_os_chips.py` fixtures): preserve exact existing behavior (`actual == expected`).
  - `RunChips.state()` / `current()` includes the state (sha256 / absent) of `source-text-manifest.json` so cached chips invalidate whenever the manifest changes.

- **S1-3 (`tools/host_codex_driver.py`):**
  - In `_bundle_file()`: when `item.label == "Source"` and `data.startswith(b"%PDF")`:
    - Check for a verified run-local PDF extract at `run / "source-text" / item.name` backed by `run / "source-text-manifest.json"` (both read with `_read_regular`, no symlinks, path-confined inside `run`, no `..`, `manifest["files"][item.name]["source_sha256"] == item.digest`, and `sha256(extract_bytes) == manifest["files"][item.name]["text_sha256"]`).
    - **If verified:** bundle the UTF-8 JSONL extract as `folder / f"{item.path.name}.jsonl"`, split into clean 8 KiB UTF-8 `.p01.jsonl`..`.pNN.jsonl` pages by `_pages()` (identical to `.html`/`.docx`/`.pptx` extracts), and never slice raw binary `%PDF` bytes!
    - **If no verified run-local extract exists:** NEVER pass raw binary `%PDF` bytes to `_pages()`. Write the intact PDF bytes to `local` (`local.write_bytes(data)`) and return `[(local, False)]`, so `pdftotext`/`pdfinfo` receive an uncorrupted PDF.
  - Preserve all D668 bundle isolation, pinned-set refusal, and `CONVERTED_SUFFIXES` parity checks.

### Slice S2: Host-mode `CP-8` `signal_authority` sealing (F3)

- **S2-1 (`src/deploy_workflow/owners/cpos.py`):**
  - At `cpos.py:815`, change `if ctx.execution == "host-session" and ctx.module_id == "CP-NEWS":` to `if ctx.execution == "host-session":` so every module attempt in host mode seals `<attempt>.signal_authority.json` with `ctx.seeded_admitted.to_bytes()` right before `execute(current)` raises `HostAnswerNeeded`.
  - On relaunch, `_existing_attempt_authority()` reads `<attempt>.signal_authority.json`, verifies `ctx.upstream_admitted.union(module_admitted).union(ctx.seeded_admitted)` against `ctx.verifier`, and `_handoff()` binds `review["signal_authority_sha256"] = _sha(auth_bytes)` into `<attempt>.review.json`.
  - **Trust-boundary invariants (`mx-invariants` & `mx-adversary`):**
    - `I-S2-1`: Every delivered module of a fresh completed `--config host` run has a non-symlink `<attempt>.signal_authority.json` whose SHA-256 matches `<attempt>.review.json["signal_authority_sha256"]`.
    - `I-S2-2`: `cpos_history.run_signal_authority(completed_host_run_dir)` returns `AdmittedSignalSet` without raising `SignalAuthorityRevoked`, and a second host run in the same workspace discovers the first run as an eligible `CP-8` prior and prepares `CP-8` cleanly.
    - `I-S2-3`: Tampering with or deleting any module's `<attempt>.signal_authority.json` after acceptance STILL fails closed with `SignalAuthorityRevoked("signal_authority_tampered" | "signal_authority_missing")`.
    - `I-S2-4`: Non-host (`live-provider`, `retained-response-replay`, `synthetic`) paths are unchanged byte-for-byte.

### Slice S3: `CP-1` Forecast Validation, Credit Snapshot PDF/Register Fixes, and OCR Citation Parser (F5, F6, F7)

- **S3-1 (F5 — gated on Owner Decisions `D-PDF-01` & `D-PDF-02`):**
  - **Under `D-PDF-01` Option A (Recommended):**
    - Add `SignedFractionDriver` (`values: tuple[Growth, Growth, Growth]`, pattern `^-?(0|1|0\.[0-9]{1,4}|1\.0{1,4})$`) in `cp2g.py` and type `BaseDrivers.tax_wc_pct_revenue` and `CaseDrivers.tax_wc_pct_revenue` (`cpos_forecast.py`) as `SignedFractionDriver` (optional in `CaseDrivers`).
    - Update `cp2g.DRIVER_LABEL["tax_wc_pct_revenue"]`, `src/deploy_workflow/prompts/texts/forward_credit_model.md`, and `cpos_launch_prompts.py` (`FORECAST_BLOCK` & `LAYER1_FORECAST_BLOCK`) to document signed `tax_wc_pct_revenue` (`-1` to `1`: positive = net outflow, negative = net cash inflow, e.g. negative working capital).
    - Verify `cp2g.forecast()` (`cfo = ebitda - interest - rev * w`) and `web/src/snapshot/engines/modelEngine.ts` (`taxSign` / `taxWcPp`) preserve exact sign & arithmetic for negative `tax_wc_pct_revenue` with dedicated unit tests (Python + Vitest).
  - **Under `D-PDF-01` Option B (Alternative):**
    - Keep `tax_wc_pct_revenue` as `FractionDriver` (`0..1`) and update `LAYER1_FORECAST_BLOCK` & `FORECAST_BLOCK` prompts to state `[0, 1]` explicitly and instruct clamping net inflows to `"0.0000"` with an explicit `limitation`.
  - **Under `D-PDF-02` Option A (Recommended):**
    - Add a dated ruling `docs/rulings/2026-12-21-layer1-forecast-acceptance.md` amending the 2026-11-11 non-blocking layer-1 rule.
    - In `cpos_launch.py` `_forecast_issues()`: when `task.module_id == "CP-1"` AND `LAYER1_FORECAST_BLOCK` was injected into `task.instructions` (checked via a pinned marker or exact heading instruction check), validate `cpos_forecast.parse(text, text, source="CP-1")` and `cpos_forecast.require_layer1_scale(raw)` at `CP-1` acceptance — allowing `[null, null, null]` explicit decline (same safe escape hatch as `CP-2G`) and keeping `cpos.py:2500` fail-open intact for legacy/retained runs.
  - **Under `D-PDF-02` Option B (Alternative):**
    - Keep `CP-1` non-blocking at acceptance; only clarify prompt wording.

- **S3-2 (F6 — `credit_snapshot.py` & `method_scripts_completeness.py`):**
  - **(6a) Skip non-spreadsheet formats in `_market_source()` (`credit_snapshot.py:3093-3130`):**
    - Skip known non-sheet document files (`.pdf`, `.htm`, `.html`, `.docx`, `.pptx`, `.md`, `.txt`, `.json`, `.jsonl`, or raw bytes starting with `b"%PDF"`) before attempting `decode_csv_text()` / `_rv_workbook_tabs()`, logging at `DEBUG` (`"credit snapshot: source %s is not a spreadsheet; skipped for RV market lookup"`) instead of `WARNING`.
    - Preserve exact `WARNING` log and refusal behavior for `.xlsx`, `.xlsm`, `.csv`, `.tsv`, ZIP-magic (`PK\x03\x04`), or unknown-extension files (`tests/test_workbook_refusals.py:133-145` stays byte-identical and passing!).
  - **(6b) Collapse adjacent heading + `<!-- table-id: ident -->` via `method_scripts._one_start_each()`:**
    - In `credit_snapshot.py:724-734` (`_Doc.register`): replace `found = [i for i, line in enumerate(self.lines) if pattern.match(line)]` with `found = _one_start_each(list(self.lines), [i for i, line in enumerate(self.lines) if pattern.match(line)])`.
    - In `method_scripts_completeness.py:230` (`_scan`): apply `core._one_start_each(lines, starts)` identically so completeness checks and `credit_snapshot` agree with `method_scripts.register_table()`.
    - Genuine duplicate registers (two separate tables, or two headings, or two tags for the same `ident`) STILL fail closed with `the handoff has 2 <ident> registers`.

- **S3-3 (F7 — `cpos_launch.py` OCR citation parser):**
  - In `cpos_launch._marked_ocr()` (`cpos_launch.py:2828-2835`):
    - Keep `Basis:` lines **strictly unchanged** so every case in `tests/test_cpos_ocr_citations.py:61-66` (`Basis: file.pdf, page 2 (read by OCR).`, `, read by OCR`, `Read by OCR`, `(not read by OCR)`, `| read by OCR`, `read by OCR..`) stays flagged!
    - For non-`Basis:` segments (e.g. table cells / prose mentions such as `... (quarterly0.pdf, page 1; read by OCR) ...` or `... (deck0.pdf, page 3; read by OCR); ...`): strip balanced enclosing parentheses around a parenthetical citation group containing `"; read by OCR"` (specifically matching `(?<!\w)\([^()]*;\s*read by OCR\)` or allowing a `; `-delimited item equal to `read by OCR` closed by `)` when an unmatched `(` opened earlier in the same `; `-separated prefix), while STILL rejecting `(read by OCR)`, `(not read by OCR)`, `, read by OCR`, `Read by OCR`, and unmarked OCR citations in another cell of the same row (`tests/test_cpos_ocr_citations.py:256-265`).

### Slice S4: End-to-End PDF CLI Retest (no code PR; verification evidence in `VERIFICATION.md`)

Gated on Owner Decision `D-PDF-03` (execution venue). Re-run on the candidate revision against the staged Air Canada 5-PDF pack (`~/cos-live/pdf-pathways-cli-20261221/`, fresh output folder `~/cos-live/pdf-pathways-cli-20261221-retest/`):
1. Offline CLI readiness matrix across all 10 active pathways (`rc=0`) + `short_snapshot` refused (`rc=2`).
2. `credit_screening` (`CP-0`, `CP-1`, `CP-DR`, `CP-L10`, `CP-5`) via `--config host --parallel-modules 4 --prior none` (Gemini Neon).
3. `earnings_update` (9 modules + `CP-MODEL`) via `--config host --parallel-modules 4 --prior none` — verifying `CP-1` forecast acceptance AND `cp_forecast_published: true`!
4. `deep_credit_assessment` (21 modules + `CP-MODEL`) via `--config host --parallel-modules 4` **WITHOUT `--prior none`** in the same `_engine/runs/` workspace — proving `CP-8` prior discovery succeeds against the completed host runs with zero `signal_authority_missing`!
5. Direct assertions on the retest artifacts:
   - `library.db` citation chips: `excerpts_resolved > 0` across all runs, `hash_matches_inventory == True` for resolved PDF chips, zero `no inventory` or `source text file not found` on pinned PDFs.
   - `host_codex_driver._bundle_file()` on `annual0.pdf`: produces clean UTF-8 `.jsonl` chunks (zero binary `%PDF` slices).
   - Host relaunch timing (Launch 2+ vs Launch 1): `< 1.0s` (down from `31.3s`, >30× speedup).
   - `credit_snapshot.load_run` + `gather` + `build_payload`: **0** `cannot be read as a sheet` warnings on PDFs, and **0** dropped blocks from adjacent `####` + `<!-- table-id -->` pairs.
   - OCR parenthetical mentions accepted cleanly without false-positive Attempt-2 retries.

## 4. Independently specified answer keys (implementers do not edit)

1. **AK-S1-1 (PDF staging & hash verification):** Launching `cpos_launch.prepare()` on a synthetic 2-page PDF (`doc.pdf`, page 1 text `"Revenue 1,234"`, page 2 OCR `"Net debt 567"`) writes `source-text/doc.pdf` (valid 2-line UTF-8 JSONL) and `source-text-manifest.json` (`source_sha256 == sha256(raw_pdf)`, `text_sha256 == sha256(jsonl)`), keeps `workflow.json["sources"]["doc.pdf"]["sha256"] == sha256(raw_pdf)`, and `credit_os_chips.chips()` resolves `"doc.pdf, page 1"` with `kind == "issuer_page"`, `excerpt` containing `"Revenue 1,234"`, and `hash_matches_inventory is True`. Tampering `source-text/doc.pdf` flips `hash_matches_inventory` to `False`.
2. **AK-S1-2 (CP-0 inventory backticks & Source register):** `inventory()` given CP-0 with `` | `doc.pdf` | ... | `<sha>` | `` in `## Sources` or `### T2 — Source register` (with `sha256` column) yields `{"doc.pdf": ("doc.pdf", "<sha>")}` with backticks stripped.
3. **AK-S1-3 (OCR disk cache hit & transient-failure refusal):** Calling `prepare()` twice on the same `--out` directory invokes `extract_pdf_pages` / `ocr_pdf_pages` on Launch 1 only (`call_count == 1`) and `0` times on Launch 2; `_ocr_pages(task)` also sees `0` new OCR calls. When Launch 1 hits a transient OCR failure (`OCR failed:`), `source-text-manifest.json` does NOT seal that file as a reusable cache entry, so Launch 2 retries OCR.
4. **AK-S1-4 (`host_codex_driver` PDF bundling):** `_bundle_file()` on a 20 KiB `.pdf` with a verified `source-text/<name>` + `source-text-manifest.json` emits clean UTF-8 `.jsonl` chunk(s) containing the extracted JSONL text and zero `%PDF` bytes; tampering the extract raises/falls back fail-closed; without a run-local extract, `_bundle_file()` writes one intact `.pdf` file matching the original SHA-256 (never sliced `.p01.pdf` fragments).
5. **AK-S2-1 (Host-mode `CP-8` signal authority):** A completed `--config host` run writes `<attempt>.signal_authority.json` and `review["signal_authority_sha256"]` for EVERY delivered module (e.g. `CP-0`, `CP-1`, `CP-DR`, `CP-5`), `cpos_history.run_signal_authority(run_dir)` returns `AdmittedSignalSet()`, and a second host run in the same workspace discovers the first run as an eligible `CP-8` prior without `SignalAuthorityRevoked`. Deleting or modifying `CP-0`'s `1.signal_authority.json` causes `run_signal_authority()` to raise `SignalAuthorityRevoked`.
6. **AK-S3-1 (Forecast `tax_wc_pct_revenue` & `CP-1` acceptance — conditional on `D-PDF-01`/`D-PDF-02`):**
   - If `D-PDF-01 = A`: `cp2g.forecast()` with `revenue=1000`, `ebitda_margin=0.20`, `interest_rate=0.05`, `debt=400`, `tax_wc_pct_revenue=-0.0200`, `capex_pct_revenue=0.05` produces exact `tax_wc = -20`, `cfo = 200 - 20 - (-20) = 200`, `fcf = 150` (and Vitest `modelEngine.test.ts` agrees for signed `tax_wc`).
   - If `D-PDF-02 = A`: `checker()` on `CP-1` with `LAYER1_FORECAST_BLOCK` in instructions rejects a malformed `Forecast inputs` block on Attempt 1 with an actionable `Forecast inputs:` issue, accepts a valid block, and accepts an explicit `[null, null, null]` decline.
7. **AK-S3-2 (`credit_snapshot` PDF skip & paired heading + `<!-- table-id -->`):**
   - `_market_sheets()` on a run containing `annual0.pdf` (raw `%PDF-1.7\n\xff\xfe` bytes) logs `0` `WARNING` messages and returns `()`, while a corrupt `rv.xlsx` STILL logs `WARNING ... it cannot be read as a sheet: ...`.
   - `_Doc.register("T2D.1")` on a handoff containing `#### T2D.1 Source Register\n<!-- table-id: T2D.1 -->\n| Col |\n|---|\n| Val |` returns the 1-row table cleanly; a handoff with two separate `T2D.1` tables STILL raises `_Unreadable("the handoff has 2 T2D.1 registers")`.
8. **AK-S3-3 (OCR citation parenthetical mentions):**
   - `| Quality | Cover image (annual.pdf, page 2; read by OCR) noted |` -> `()` (no issue).
   - `Basis: annual.pdf, page 2 (read by OCR).` -> `(ISSUE,)` (still flagged).
   - `| Net debt | 4,003.0 | annual.pdf, page 2 | Other.pdf, page 1; read by OCR |` -> `(ISSUE,)` (still flagged).

## 5. Analyst-visible & browser proof scope

- **S1** alters citation chip resolution shown in the Issuer Library's Trace drawer and Evidence page.
- **S3** alters `Credit Snapshot` register rendering (restoring dropped blocks) and, under `D-PDF-01 = A`, negative `tax_wc_pct_revenue` rendering in Forecast / Interactive Credit Snapshot.
- **S2** is engine/CLI prior-discovery only (no UI layout change; contract-verified via unit tests and S4).
- Under `docs/rulings/2026-12-15-nothing-heavy-runs-locally.md`, browser proofs (`npm --prefix web run proof:connected`) never run on the owner's Mac. If GitHub Actions / Codespace browser proof cannot run, S1 and S3 record `"browser proof pending cloud execution"` explicitly in the PR body and verification record per `2026-11-27-dev-coordinator.md` ("Acceptance at the product boundary").

## 6. Known limitations & open owner decisions

| ID | Decision Needed (Owner) | Recommended Choice | Alternative |
|---|---|---|---|
| **D-PDF-01** | **Financial meaning (F5a):** Should `tax_wc_pct_revenue` accept signed fractions `[-1, 1]` so negative-WC issuers (e.g. airlines with advance ticket sales) model net cash inflows instead of failing forecast publication? | **Option A:** Allow signed `[-1, 1]` (`SignedFractionDriver`) in `cp2g`, `cpos_forecast`, prompts, and verify `modelEngine.ts`. | **Option B:** Keep `[0, 1]` and instruct prompts to clamp net inflows to `"0.0000"` with a limitation. |
| **D-PDF-02** | **Standing ruling amendment (F5b):** Should `CP-1`'s layer-1 `Forecast inputs` block be validated at `CP-1` acceptance (amending the 2026-11-11 non-blocking rule) so malformed blocks repair on Attempt 2 instead of failing at final delivery? | **Option A:** Validate `CP-1` `Forecast inputs` at `CP-1` acceptance when `LAYER1_FORECAST_BLOCK` was sent (keeping `[null, null, null]` decline and delivery fail-open). | **Option B:** Keep `CP-1` non-blocking; tighten prompt wording only. |
| **D-PDF-03** | **S4 Retest venue (`2026-12-15-nothing-heavy-runs-locally.md`):** Where may the 4 end-to-end host-mode PDF CLI retest runs against `~/cos-live/pdf-pathways-cli-20261221/` execute? (All `pytest`/`quality_gate`/CI checks run strictly in GitHub Actions, never on the Mac.) | **Option A:** Narrow run-scoped exception (like D1177) to run the 4 host-mode CLI retest runs on the Mac (1 launcher process, `--parallel-modules 4`, Gemini Neon, zero paid providers, zero pytest/gates locally). | **Option B:** Run in a GitHub Codespace (requires active Codespaces billing) or hold S4 pending cloud availability. |
| **D-PDF-04** | **Gemini + Codex ONLY dual-vendor model policy:** Confirm excluding all Claude models (`claude-fable-5-2`, `claude-opus-5-5`, `claude-sonnet-5-5`), using Codex + Gemini dual-vendor reviews on every task & PR, and recording the omitted D539 Claude pre-merge seat as an owner-approved named gap in each PR body. | **Approve:** Gemini + Codex only, dual-vendor reviews on every task & PR, Claude seat recorded as owner-approved gap. | Restore Claude seat / routes. |
