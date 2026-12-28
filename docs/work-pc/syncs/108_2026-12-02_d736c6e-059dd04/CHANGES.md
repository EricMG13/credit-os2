# Changes for the work PC

From `d736c6e553a7` (the version the work PC last adapted) to `059dd04a2db8` (2026-12-02T05:23:57Z). 8 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `f3512ed0` 2026-12-02 docs(work-pc): change pack for d736c6e5
- `059dd04a` 2026-12-02 #316 owner items: evaluator survives errors, one traceback per outage, Signal names, market-outage screens (Merge pull request #317 from EricMG13/claude/owner-items-316)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +15 −17 | L7-21, removed after L995 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage.py` | +31 −17 | L26, L590-597, L606-607, L610, L612-617, L619-620, L622-623, L627, L633-636, L640-641, L643, L742 |
| added | `react_frontend/failure_streak.py` | +49 −0 | L1-49 |
| modified | `react_frontend/screens.py` | +141 −21 | L36, L39, L500-524, L526-533, L535-536, L539-587, L607-609, L612-619, L626-634, L636-639, L646-648, L651-661, L713-728, L747 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_coverage_failure_streaks.py` | +199 −0 | L1-199 |
| modified | `tests/test_screens_membership.py` | +638 −0 | L6, L460-1096 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/signal/live/libraryBridge.tsx` | +10 −7 | L68-75, L77-78 |
| added | `web/src/pages/signal/live/normalizeKey.test.ts` | +35 −0 | L1-35 |
