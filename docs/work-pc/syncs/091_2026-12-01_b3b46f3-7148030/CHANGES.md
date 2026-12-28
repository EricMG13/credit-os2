# Changes for the work PC

From `b3b46f314864` (the version the work PC last adapted) to `71480306631d` (2026-12-01T09:26:14Z). 12 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `9c882f05` 2026-12-01 docs(work-pc): change pack for b3b46f31
- `71480306` 2026-12-01 Redo R14 — Admin market file and refresh (Merge pull request #278 from EricMG13/codex/redo-r14-market-file)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.importlinter` | +1 −1 | L37 |
| modified | `VERIFICATION.md` | +4 −0 | L989-992 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +34 −13 | L13, L50, L545-560, L566, L638, L646, L669, L901-911, L920, removed after L921 |
| added | `react_frontend/market.py` | +385 −0 | L1-385 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| added | `src/deploy_workflow/market_file.py` | +303 −0 | L1-303 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_market_desk.py` | +121 −0 | L1-121 |
| added | `tests/test_market_file.py` | +191 −0 | L1-191 |
| modified | `tests/test_react_frontend_signal.py` | +1 −1 | L6 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/clean-sheet/AdminConsole.tsx` | +17 −0 | L13-14, L34-46, L143-144 |
| modified | `web/src/pages/connected/AccountSettings.test.tsx` | +78 −3 | L8-28, L50, L60, L102-105, L124-125, L132, L154, L156-157, L166, L169, L179-221 |
| modified | `web/src/pages/connected/AccountSettings.tsx` | +2 −0 | L6, L139 |
| added | `web/src/pages/connected/MarketFileSettings.tsx` | +299 −0 | L1-299 |
