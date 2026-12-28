# Changes for the work PC

From `4eb4e653d3c4` (the version the work PC last adapted) to `6dc2d8009c87` (2026-12-07T06:58:12Z). 17 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `3fbcf7279` 2026-12-07 docs(work-pc): change pack for 4eb4e653d
- `6dc2d8009` 2026-12-07 PR #479 follow-up: owed compaction, VACUUM lock, cache key, restored projection, downgrade-safe side tables (Merge pull request #493 from EricMG13/claude/hopeful-cori-x80w0q)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +8 −16 | L7-14, removed after L989 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_engine/live_builder.py` | +46 −20 | L20, removed after L32, L46-51, L96, L99-118, L139, L141, L143-146, L150, L316, L318-319, L325, L362-366, L369-370 |
| modified | `react_frontend/coverage_engine/live_market.py` | +1 −0 | L45 |
| modified | `react_frontend/coverage_engine/signal_projection.py` | +51 −7 | L62, L74-78, L81-84, L86, L89-98, L107-113, L124, L202, L257-258, L261-270, L275-278, L325-329 |
| modified | `react_frontend/market.py` | +475 −37 | L5, L9, L13, L339, L341-363, L371-438, L458-463, L509-515, L519-522, L526-527, L530-532, L537-586, L605-730, L732-736, L739-741, L743-744, L746-747, L815-817, L1751-1757, L1876, L1884, L1887-1894, L1897-1898, L1900-1911, L1915-1963, L1966-1970, L1974-1989, L1995, L1998, L2000-2001, L2026, L2103, L2110-2116, L2139, L2145, L2170, L2178, L2183, L2186-2188, L2192-2194, L2201, L2208, L2221, L2229, L2241, L2245, L2248, L2252-2254, L2260-2264, L2402-2421, L2425-2431 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/conftest.py` | +15 −0 | L36, L104-117 |
| modified | `tests/test_live_builder.py` | +3 −1 | L128-129, L137 |
| added | `tests/test_pr479_cache_key.py` | +73 −0 | L1-73 |
| modified | `tests/test_pr479_compaction_owed.py` | +403 −18 | L6, L9, L14, L17, L34-35, L39, L87, removed after L88, L92, L109, L112-291, L293-361, L363-506 |
| added | `tests/test_pr479_restored_projection.py` | +150 −0 | L1-150 |
| added | `tests/test_pr479_round3_fix2.py` | +379 −0 | L1-379 |
| added | `tests/test_pr479_stamp_rule.py` | +105 −0 | L1-105 |
| added | `tests/test_pr493_projection_reconciliation.py` | +89 −0 | L1-89 |
| added | `tests/test_pr493_store_downgrade.py` | +150 −0 | L1-150 |
| modified | `tests/test_rv_desk.py` | +3 −1 | L1194-1196 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/MarketFileSettings.history.test.tsx` | +35 −0 | L76, L78-111 |
| modified | `web/src/pages/connected/MarketFileSettings.tsx` | +10 −1 | L83-84, L1007-1014 |
