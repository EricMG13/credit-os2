# Changes for the work PC

From `e595662e1572` (the version the work PC last adapted) to `9200d5290b91` (2026-12-05T11:31:52Z). 24 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `77b4d7635` 2026-12-05 fix(report): calendar traces every module; copy confirms (audit S7b) (Merge pull request #397 from EricMG13/fix/audit-s7b-report)
- `35806549f` 2026-12-05 fix(provenance): a refused run-kind read shows Not recorded (audit S9.6, D184) (Merge pull request #401 from EricMG13/fix/audit-s9d-not-recorded)
- `ac82033e6` 2026-12-05 docs(work-pc): change pack for e595662e1
- `9200d5290` 2026-12-05 fix(inputs): torn run-log append, unreadable quote cells, missing capital amounts (D-DLV2-004, D-ENG1-001, D-ENG1-008) (Merge pull request #375 from EricMG13/ql/fix-medium-calc-inputs)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/inputs/portfolio.py` | +3 −11 | L42, removed after L215, L874-875 |
| modified | `src/deploy_vii/inputs/portfolio_export.py` | +82 −6 | L3087-3091, L3097-3098, L3103, L3105-3115, L3117, L3123-3125, L3129-3187 |
| modified | `src/deploy_vii/inputs/rv_quotes.py` | +16 −0 | L94-95, L366-368, L388-398 |
| modified | `src/deploy_workflow/credit_snapshot.py` | +1 −1 | L2529 |
| modified | `src/deploy_workflow/library_index.py` | +25 −9 | L709, L715-717, L723-724, L790, L830-832, L834-838, L844-847, L851-853, L856, L860, L903 |
| modified | `src/deploy_workflow/run_events.py` | +34 −4 | L7, L9, L22-23, L87-110, L116-118, L124-126 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_f_dlv2_006.py` | +16 −0 | L1-16 |
| added | `tests/quality_loop/test_f_eng1_003.py` | +50 −0 | L1-50 |
| added | `tests/quality_loop/test_f_eng1_011.py` | +26 −0 | L1-26 |
| modified | `tests/test_audit_s9_chain.py` | +10 −4 | L63, L81, L86, L131, L135, L274, L348, L368, L382, L399 |
| added | `tests/test_audit_s9_refused.py` | +119 −0 | L1-119 |
| modified | `tests/test_audit_s9_run_kind.py` | +2 −2 | L78, L90 |
| modified | `tests/test_cpos_parallel.py` | +15 −0 | L2759-2773 |
| modified | `tests/test_portfolio_export.py` | +104 −0 | L2445-2548 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/connected-proof.mjs` | +36 −15 | L852-853, L855-859, L861-889 |
| modified | `web/src/pages/connected/report/ArtifactDownloads.audit.test.tsx` | +36 −4 | L1, L31, L40-45, L52-79 |
| modified | `web/src/pages/connected/report/ArtifactDownloads.tsx` | +32 −9 | L1, L9-11, L16-25, L27, L30-34, L37, L45-47, removed after L51, L53-60 |
| modified | `web/src/pages/connected/report/Calendar.audit.test.tsx` | +2 −2 | L41, L52 |
| added | `web/src/pages/connected/report/Calendar.modules.audit.test.tsx` | +75 −0 | L1-75 |
| modified | `web/src/pages/connected/report/Calendar.test.tsx` | +7 −6 | L34, L77-82, removed after L85 |
| added | `web/src/pages/connected/report/Calendar.trace.audit.test.tsx` | +139 −0 | L1-139 |
| modified | `web/src/pages/connected/report/Calendar.tsx` | +126 −10 | L1, L3-11, L13, L36-43, L127-129, L161-167, L304-388, L436, L498, L501-510 |
| modified | `web/src/pages/connected/report/calendarRows.ts` | +23 −1 | L2-8, L39-54 |
| modified | `web/src/pages/connected/report/overview/DatesRow.tsx` | +3 −3 | L6, L36, L208 |
