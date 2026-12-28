# Changes for the work PC

From `be787ca40376` (the version the work PC last adapted) to `8d3d8fd4d55e` (2026-12-05T10:33:10Z). 10 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `d3bf9c87c` 2026-12-05 test(quality-loop): offline live-mode harness (Merge pull request #349 from EricMG13/ql/stage0-harness)
- `755e4fda6` 2026-12-05 docs(work-pc): change pack for be787ca40
- `8d3d8fd4d` 2026-12-05 feat(quality-loop): extract entry points (ql anchors) (Merge pull request #350 from EricMG13/ql/stage0-anchors-1)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.gitignore` | +3 −0 | L37-39 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/audit/2026-12-04-quality-loop/tools/anchor-exclusions.json` | +19 −0 | L1-19 |
| added | `docs/audit/2026-12-04-quality-loop/tools/anchor-sources.json` | +34 −0 | L1-34 |
| added | `docs/audit/2026-12-04-quality-loop/tools/areas.json` | +29 −0 | L1-29 |
| added | `docs/audit/2026-12-04-quality-loop/tools/ql.py` | +488 −0 | L1-488 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/conftest.py` | +29 −0 | L1-29 |
| added | `tests/quality_loop/harness.py` | +257 −0 | L1-257 |
| added | `tests/quality_loop/test_guards.py` | +64 −0 | L1-64 |
| added | `tests/quality_loop/test_harness.py` | +333 −0 | L1-333 |
| added | `tests/test_quality_loop_tools.py` | +216 −0 | L1-216 |
