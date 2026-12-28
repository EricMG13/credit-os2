# Changes for the work PC

From `9200d5290b91` (the version the work PC last adapted) to `07857d6280ae` (2026-12-05T12:58:05Z). 24 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `1cfb2065b` 2026-12-05 docs(work-pc): change pack for 9200d5290
- `1de2548cd` 2026-12-05 fix: saved-screens strip on a failed list; no ids in app.js's own strings on model.html (Merge pull request #388 from EricMG13/ql/fix-medium-surfaces-2)
- `07857d628` 2026-12-05 fix: partial snapshot weight, path in library reasons, cross-unit screen crossings (quality loop) (Merge pull request #355 from EricMG13/ql/fix-critical-backend)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/screens.py` | +33 −16 | L461-462, L476-479, L486, L516-517, L673-674, L679-682, L686-687, L689, L692-694, L698-699, L780-789 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/assets/app.js` | +56 −40 | L193, L442, L444, L532, L580-586, L588-589, L606-635, L637-638, L653-654, L658, L660, L662, L687, L712, L812, L818-819, L865 |
| modified | `src/deploy_vii/bindings/cp_model.py` | +2 −2 | L4-5 |
| modified | `src/deploy_workflow/changes.py` | +4 −1 | L91, L435-437 |
| modified | `src/deploy_workflow/changes_publication.py` | +7 −1 | L5, L17, L20, L159-162 |
| modified | `src/deploy_workflow/credit_os_chips.py` | +6 −2 | L12, L51, L611, L623-625 |
| modified | `src/deploy_workflow/credit_snapshot.py` | +25 −6 | L454-456, L466, L2211-2212, L2220-2230, L2335, L2337, L2343-2348 |
| modified | `src/deploy_workflow/credit_snapshot_workbook.py` | +18 −2 | L382-384, L396-410 |
| modified | `src/deploy_workflow/method_scripts.py` | +7 −1 | L24, L38-39, L1083-1086 |
| modified | `src/deploy_workflow/sector_rv_refresh.py` | +8 −3 | L321, L325-326, L640-641, L1044-1046 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_f_dlv1_008.py` | +80 −0 | L1-80 |
| added | `tests/quality_loop/test_f_dlv3_036.py` | +48 −0 | L1-48 |
| added | `tests/quality_loop/test_f_eng1_037.py` | +85 −0 | L1-85 |
| added | `tests/quality_loop/test_f_eng1_037_trace.py` | +68 −0 | L1-68 |
| added | `tests/quality_loop/test_f_svc_052.py` | +65 −0 | L1-65 |
| modified | `tests/test_credit_snapshot_formulas.py` | +26 −0 | L1157-1182 |
| added | `tests/test_published_reasons_name_no_path.py` | +109 −0 | L1-109 |
| added | `tests/test_screens_level_units.py` | +55 −0 | L1-55 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/Coverage.bento.answerKey.test.tsx` | +2 −2 | L180, L341 |
| modified | `web/src/pages/connected/Coverage.impeccable.audit.test.tsx` | +2 −2 | L44, L52 |
| modified | `web/src/pages/connected/Coverage.page.test.tsx` | +1 −1 | L462 |
| modified | `web/src/pages/connected/Coverage.panel.test.tsx` | +5 −5 | L585, L739, L752, L763, L1102 |
| added | `web/src/pages/connected/Coverage.ql-F-WCV-004.test.tsx` | +32 −0 | L1-32 |
| modified | `web/src/pages/connected/Coverage.tsx` | +60 −57 | L281-301, L303-315, removed after L316, L318-341, L344-345 |
