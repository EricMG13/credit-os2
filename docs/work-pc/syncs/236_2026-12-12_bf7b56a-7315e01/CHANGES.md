# Changes for the work PC

From `bf7b56a00426` (the version the work PC last adapted) to `7315e01e0d83` (2026-12-12T10:56:15Z). 6 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `e3e00ebb4` 2026-12-12 docs(work-pc): change pack for bf7b56a00
- `7315e01e0` 2026-12-12 PR manager: combined-tree runner pinned to the approved base; merge_group trigger; merge authority (Merge pull request #611 from EricMG13/claude/cranky-visvesvaraya-9a8408)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +11 −23 | removed after L910, L961-971 |

### .agents

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.agents/skills/pr-manager/SKILL.md` | +14 −10 | L104-117 |

### .github

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.github/workflows/checks.yml` | +13 −2 | L5-6, L27-36, L98 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/rulings/2026-12-02-pr-manager.md` | +7 −7 | L147-153 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_pr_combined_check.py` | +246 −0 | L1-246 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tools/pr_combined_check.py` | +397 −0 | L1-397 |
