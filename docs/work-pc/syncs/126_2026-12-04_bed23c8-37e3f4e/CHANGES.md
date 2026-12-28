# Changes for the work PC

From `bed23c88732e` (the version the work PC last adapted) to `37e3f4e33df7` (2026-12-04T13:03:21Z). 12 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `e0f2d8574` 2026-12-04 docs(work-pc): change pack for bed23c887
- `31e49c134` 2026-12-04 Tighten module instructions to the shapes the output checks accept (Merge pull request #352 from EricMG13/claude/pr-review-module-instructions-d88fc6)
- `37e3f4e33` 2026-12-04 docs: Credit Snapshot redesign ruling, plan and spec amendments (Merge pull request #335 from EricMG13/claude/credit-snapshot-records)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `METHODOLOGY-REVIEW.md` | +1 −1 | L96 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/TODO.md` | +1 −1 | L79 |
| modified | `docs/rulings/2026-11-25-deliverables-and-recommendations.md` | +2 −0 | L268-269 |
| added | `docs/rulings/2026-12-03-credit-snapshot-redesign.md` | +500 −0 | L1-500 |
| added | `docs/superpowers/plans/2026-12-03-credit-snapshot-redesign.md` | +297 −0 | L1-297 |
| modified | `docs/superpowers/specs/2026-11-25-deliverables-credit-snapshot.md` | +15 −14 | L5, L12, L14, L20, L22, L34, L60, L77-78, L96, L98, L112, L115, L176, L188 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_vii/live/prompts.py` | +15 −9 | L89-90, L371-374, L600-602, L637-638, L702-705 |
| modified | `src/deploy_workflow/owners/cpos_launch_prompts.py` | +17 −14 | L167-168, L422, L490, L516, L521-522, L672, L684, L701, L704-705, L717-721 |
| modified | `src/deploy_workflow/owners/cpos_launch_tables.py` | +6 −6 | L205-206, L210, L282-284 |
| modified | `src/deploy_workflow/owners/cpos_security_tables.py` | +8 −7 | L87-89, L93-94, L98-100 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_cpos_launch.py` | +4 −4 | L2629, L6059, L7949, L11533 |
| modified | `tests/test_credit_screening_pathway.py` | +4 −4 | L158, L160-162 |
