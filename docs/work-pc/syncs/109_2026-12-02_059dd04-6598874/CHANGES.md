# Changes for the work PC

From `059dd04a2db8` (the version the work PC last adapted) to `65988744af39` (2026-12-02T06:28:51Z). 8 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `0d7d1d86` 2026-12-02 docs(work-pc): change pack for 059dd04a
- `65988744` 2026-12-02 Screens survive a Signal-store outage and a corrupt market store (owner items T-E, T-F) (Merge pull request #318 from EricMG13/claude/owner-items-ef)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +12 −22 | L7-18, removed after L970 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage.py` | +1 −1 | L619 |
| modified | `react_frontend/market.py` | +37 −14 | L24, L120-124, L129-151, L160-167, removed after L168 |
| modified | `react_frontend/screens.py` | +57 −9 | L40, L578-584, L588-592, L718-730, L732-735, L739-754, L766, L779, L782-790 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/market_file.py` | +1 −0 | L58 |
| modified | `src/deploy_workflow/signal/issuers.py` | +13 −1 | L173-184, L189 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_market_store_corrupt.py` | +189 −0 | L1-189 |
| added | `tests/test_screens_signal_outage.py` | +318 −0 | L1-318 |
