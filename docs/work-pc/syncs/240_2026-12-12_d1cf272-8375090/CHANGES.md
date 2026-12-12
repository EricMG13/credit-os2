# Changes for the work PC

From `d1cf272eae41` (the version the work PC last adapted) to `8375090b5e38` (2026-12-12T12:24:54Z). 15 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `3cbc47321` 2026-12-12 docs(work-pc): change pack for d1cf272ea
- `8375090b5` 2026-12-12 fix(dev-route): bind a restore to its canary start digest (finding #3, R-D545) (Merge pull request #614 from EricMG13/claude/fg3-d545-restore-binding)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +42 −47 | L7-48, removed after L918, removed after L967 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/fixtures/dev_route/manifests/k320_d_e_wrong_digest.json` | +95 −0 | L1-95 |
| added | `tests/fixtures/dev_route/manifests/k320_d_f_missing_applied.json` | +95 −0 | L1-95 |
| added | `tests/fixtures/dev_route/manifests/k320_d_g_missing_decision.json` | +94 −0 | L1-94 |
| added | `tests/fixtures/dev_route/manifests/k320_d_own_canary.json` | +95 −0 | L1-95 |
| added | `tests/fixtures/dev_route/manifests/k320obs_d_own_canary.json` | +95 −0 | L1-95 |
| added | `tests/fixtures/dev_route/seeds/k320_d_e_wrong_digest.sql` | +12 −0 | L1-12 |
| added | `tests/fixtures/dev_route/seeds/k320_d_f_missing_applied.sql` | +10 −0 | L1-10 |
| modified | `tests/fixtures/dev_route/seeds/k320_d_own_canary.sql` | +4 −1 | L10, L15, L18-19 |
| modified | `tests/fixtures/dev_route/seeds/k320obs_d_own_canary.sql` | +4 −1 | L5, L7, L9-10 |
| added | `tests/fixtures/dev_route/trials/k320_start.json` | +1 −0 | L1 |
| modified | `tests/test_dev_observe.py` | +141 −7 | L1181, L1197-1201, L1387-1492, L1494-1509, L1512-1514, L1517-1523, L1525, L1527, L1532 |
| modified | `tests/test_dev_route.py` | +102 −10 | L7, L147-149, L171-172, L177-178, L412, L414, L478-494, L516, L521-527, L699-709, L721, L723-726, L733-771, L791-796, L802-807 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/dev_observe.py` | +46 −8 | L8, L12, L592-609, L678-690, L990-1001, L1006 |
| modified | `tools/dev_route.py` | +34 −3 | L125-131, L152, L486-498, L513, L528-529, L594-601, L813-814 |
