# Changes for the work PC

From `c153108b126f` (the version the work PC last adapted) to `9ce8865e1083` (2026-12-04T17:46:22Z). 2 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `2d4d2eb8d` 2026-12-04 docs(work-pc): change pack for c153108b1
- `9ce8865e1` 2026-12-04 fix(portfolios): read the pinned portfolio template's holdings (audit S6, E-ST-09) (Merge pull request #417 from EricMG13/fix/audit-s6-portfolio-template)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/reference_portfolios.py` | +82 −1 | L417, L521-598, L1230-1231, L1346 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_audit_s6_portfolio_template.py` | +236 −0 | L1-236 |
