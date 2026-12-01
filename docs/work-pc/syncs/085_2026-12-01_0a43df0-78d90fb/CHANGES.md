# Changes for the work PC

From `0a43df0f5d79` (the version the work PC last adapted) to `78d90fb736e5` (2026-12-01T04:32:58Z). 11 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `0ea9422e` 2026-12-01 docs(work-pc): change pack for 0a43df0f
- `78d90fb7` 2026-12-01 Fix Bloomberg Coverage status and Windows PDF limits (Merge pull request #275 from EricMG13/codex/wpc-01-pr)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +19 −0 | L7-25 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +13 −8 | L21, L543, L549-552, L581, removed after L583, L585, L878-882 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/research/pdf_extract.py` | +19 −2 | L22-23, L33, L141, L155-160, L391-399 |
| added | `src/deploy_workflow/research/pdf_windows.py` | +81 −0 | L1-81 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_cpdr_open_fetch_pdf.py` | +70 −0 | L47-116 |
| modified | `tests/test_office_proxy_origin.py` | +13 −0 | L290-302 |
| modified | `tests/test_react_frontend_signal.py` | +37 −0 | L37, L187-222 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/Coverage.test.tsx` | +13 −1 | L316, L322-333 |
| modified | `web/src/pages/connected/Coverage.tsx` | +14 −1 | L978-979, L983, L1002, L1014-1023 |
| modified | `web/src/pages/connected/coverage/RvBookAndPortfolio.test.tsx` | +31 −14 | L141-143, L164-171, L175-194 |
| modified | `web/src/pages/connected/coverage/RvBookHub.tsx` | +48 −47 | L4, L30-34, L37-59, L212, L308, L318, L320-321, L442, L468-469, L472, L477-486 |
