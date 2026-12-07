# Changes for the work PC

From `28cfd7b8cd9b` (the version the work PC last adapted) to `7b9a248fcc44` (2026-12-07T04:50:53Z). 10 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `8d86ad85d` 2026-12-07 docs(work-pc): change pack for 28cfd7b8c
- `7b9a248fc` 2026-12-07 Merge 1aac746b1f1aee1e3d256280f9008f66b932b4a0 into 8d86ad85d4e9adff55007a7562c7f6be08385a42

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.importlinter` | +1 −1 | L41 |
| modified | `VERIFICATION.md` | +6 −0 | L31-36 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/superpowers/specs/2026-12-05-credit-intelligence-spec-plan.md` | +2 −2 | L202, L335 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| added | `src/deploy_workflow/intel/__init__.py` | +7 −0 | L1-7 |
| added | `src/deploy_workflow/intel/fusion.py` | +179 −0 | L1-179 |
| added | `src/deploy_workflow/intel/grounding.py` | +66 −0 | L1-66 |
| added | `src/deploy_workflow/intel/windows.py` | +87 −0 | L1-87 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_intel_fusion_mmr.py` | +68 −0 | L1-68 |
| added | `tests/test_intel_math.py` | +196 −0 | L1-196 |
| added | `tests/test_intel_windows_same_day.py` | +18 −0 | L1-18 |
