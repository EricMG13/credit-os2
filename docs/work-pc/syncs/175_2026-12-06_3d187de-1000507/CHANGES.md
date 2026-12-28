# Changes for the work PC

From `3d187de20dda` (the version the work PC last adapted) to `1000507cda9c` (2026-12-06T11:47:19Z). 4 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `98841085f` 2026-12-06 docs(work-pc): change pack for 3d187de20
- `1000507cd` 2026-12-06 Review fixes for #460: screen sharing and alert authorisation (Merge pull request #478 from EricMG13/claude/tender-turing-rl3vf4-460)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +26 −17 | L7-32, removed after L988 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_engine/authz.py` | +79 −15 | L5-6, L11-12, L15-20, L187-203, L208-210, L225-239, L241-245, L250-254, L259-282 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/accounts/screens.py` | +97 −33 | L14, L20, L26, L28, L72-74, L77-84, L86, L94-100, L464, L468-474, L481, L483-489, L491, L496, L556-558, L563, L565-567, L569-580, L582-588, L596-622, L682, L688, L858 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_screens_review460.py` | +329 −0 | L1-329 |
