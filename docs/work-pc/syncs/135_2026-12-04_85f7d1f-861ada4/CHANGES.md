# Changes for the work PC

From `85f7d1fbf766` (the version the work PC last adapted) to `861ada4fb8af` (2026-12-04T17:23:14Z). 6 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `a94436305` 2026-12-04 docs(work-pc): change pack for 85f7d1fbf
- `861ada4fb` 2026-12-04 fix(app): "Page not found" for unknown addresses; one Coverage screen per save (F4, F8) (Merge pull request #360 from EricMG13/claude/production-scale-local-testing-f999aa)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +10 −0 | L7-16 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +23 −10 | L625-643, L667, L688-690 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_auth_gate.py` | +26 −0 | L152-177 |
| modified | `tests/test_react_frontend.py` | +38 −0 | L114-151 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/Coverage.panel.test.tsx` | +89 −0 | L1087-1175 |
| modified | `web/src/pages/connected/Coverage.tsx` | +12 −4 | L1, L141-142, L205-207, L220-222, L226-227, L326 |
