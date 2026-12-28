# Changes for the work PC

From `6dc2d8009c87` (the version the work PC last adapted) to `32ef9631efbc` (2026-12-07T07:11:54Z). 10 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `5cc02bd21` 2026-12-07 docs(work-pc): change pack for 6dc2d8009
- `32ef9631e` 2026-12-07 feat(intel): add hardened import_envelope/1 email sanitizer and SafeLinks portal hygiene (S1.1b) (Merge pull request #513 from EricMG13/feat/ci-s1-1b-intel-sanitize)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +8 −21 | L7-14, removed after L976 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/superpowers/specs/2026-12-05-credit-intelligence-spec-plan.md` | +1 −1 | L134 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/intel/__init__.py` | +2 −2 | L5, L7 |
| added | `src/deploy_workflow/intel/sanitize.py` | +706 −0 | L1-706 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_intel_sanitize.py` | +678 −0 | L1-678 |
| added | `tests/test_intel_sanitize_d272.py` | +225 −0 | L1-225 |
| added | `tests/test_intel_sanitize_d274.py` | +79 −0 | L1-79 |
| added | `tests/test_intel_sanitize_d284.py` | +90 −0 | L1-90 |
| added | `tests/test_intel_sanitize_d286.py` | +117 −0 | L1-117 |
| added | `tests/test_intel_sanitize_d299.py` | +56 −0 | L1-56 |
