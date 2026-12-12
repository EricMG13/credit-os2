# Changes for the work PC

From `ef7ef9671ff5` (the version the work PC last adapted) to `af476104b2a7` (2026-12-12T04:35:17Z). 7 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `46448441c` 2026-12-08 docs(work-pc): change pack for ef7ef9671
- `af476104b` 2026-12-12 feat(dev): done-gate hook for builders (factory-gaps Plan 2, D497) (Merge pull request #609 from EricMG13/claude/factory-gaps-done-gate)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### .claude

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.claude/commands/dev.md` | +13 −0 | L13-25 |
| modified | `.claude/settings.json` | +2 −2 | L7, L10 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_dev_claude_activity.py` | +21 −0 | L167-187 |
| added | `tests/test_dev_done_gate.py` | +1956 −0 | L1-1956 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/bandit-baseline.json` | +1 −0 | L79 |
| modified | `tools/dev_claude_activity.py` | +13 −3 | L145-153, L169-171, L175 |
| added | `tools/dev_done_gate.py` | +1171 −0 | L1-1171 |
