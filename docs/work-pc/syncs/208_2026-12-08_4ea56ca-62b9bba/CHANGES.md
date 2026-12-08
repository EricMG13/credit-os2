# Changes for the work PC

From `4ea56ca53cd5` (the version the work PC last adapted) to `62b9bba8b11b` (2026-12-08T00:51:49Z). 8 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `b8d8c94eb` 2026-12-08 docs(work-pc): change pack for 4ea56ca53
- `62b9bba8b` 2026-12-08 refactor(rv): move seniority, rating and D-13 tranche helpers to rv_dimensions (B2a) (Merge pull request #583 from EricMG13/claude/last-items-b2a)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.importlinter` | +1 −1 | L37 |
| modified | `VERIFICATION.md` | +5 −0 | L7-11 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_engine/analytics.py` | +3 −13 | L8, L11, removed after L20, removed after L267, L297 |
| modified | `react_frontend/coverage_engine/query_engine.py` | +7 −6 | L15, L163, L240, L528, L532, L562, L627 |
| modified | `react_frontend/coverage_engine/service_projections.py` | +4 −3 | L17, L990, L1020, L1050 |
| modified | `react_frontend/coverage_market.py` | +10 −69 | L19-25, L43, removed after L47, removed after L94, L200, L351 |
| modified | `react_frontend/market_history.py` | +5 −3 | L140-142, L147, L153 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| added | `src/deploy_workflow/rv_dimensions.py` | +90 −0 | L1-90 |
