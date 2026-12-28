# Changes for the work PC

From `1000507cda9c` (the version the work PC last adapted) to `7a04db8b2fca` (2026-12-06T12:28:56Z). 14 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `75ede1354` 2026-12-06 docs(work-pc): change pack for 1000507cd
- `7a04db8b2` 2026-12-06 Integration: #459 Signal pins and RV purge Lows, with review fixes (Merge pull request #479 from EricMG13/claude/tender-turing-rl3vf4-459)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +24 −31 | L7-30, removed after L981 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_engine/live_builder.py` | +1 −1 | L349 |
| modified | `react_frontend/coverage_engine/live_market.py` | +4 −1 | L42-45 |
| modified | `react_frontend/coverage_engine/signal_projection.py` | +22 −4 | L61, L97-100, L128-129, L131, L176-177, L204-205, L230-238, L285 |
| modified | `react_frontend/coverage_engine/snapshot_store.py` | +17 −2 | L2, L13-14, L59, L81-93 |
| modified | `react_frontend/market.py` | +137 −27 | L11, L334, L336-339, L342-347, L366, L409-420, L485-486, L513-521, L1450, L1475-1477, L1563-1565, L1568, L1571, L1573, L1576-1612, L1633-1636, L1640, L1711, L1714-1719, L1722, L1734, L1741, L1743, L1747, L1754-1756, L1763, L1772, L1779, L1784-1786, L1797, L1804, L1816, L1824, L1835, L1838-1840, L1842, L1845-1846, L1848, L1851-1852, L1987-1992, L2344-2351 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_pr458_low_findings.py` | +357 −0 | L1-357 |
| added | `tests/test_pr479_compaction_owed.py` | +121 −0 | L1-121 |
| added | `tests/test_pr479_epochs.py` | +72 −0 | L1-72 |
| added | `tests/test_pr479_purge.py` | +48 −0 | L1-48 |
| added | `tests/test_pr479_unmigrated.py` | +21 −0 | L1-21 |
| modified | `tests/test_snapshot_ring.py` | +3 −1 | L24-25, L44 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/MarketFileSettings.history.test.tsx` | +42 −0 | L36-77 |
| modified | `web/src/pages/connected/MarketFileSettings.tsx` | +7 −0 | L81-82, L1004-1008 |
