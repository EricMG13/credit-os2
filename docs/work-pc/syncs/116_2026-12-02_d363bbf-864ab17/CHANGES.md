# Changes for the work PC

From `d363bbf410d3` (the version the work PC last adapted) to `864ab17ece15` (2026-12-02T16:56:30Z). 6 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `f9cab7b1b` 2026-12-02 docs(work-pc): change pack for d363bbf41
- `864ab17ec` 2026-12-02 PR manager role (cross-client skill, command, ruling) (Merge pull request #330 from EricMG13/claude/pr-manager-agent-1d0531)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `AGENTS.md` | +5 −0 | L176-180 |
| modified | `VERIFICATION.md` | +9 −8 | L7-15, removed after L746 |

### .agents

| Status | File | +/- | Where |
|---|---|---|---|
| added | `.agents/skills/pr-manager/SKILL.md` | +114 −0 | L1-114 |

### .claude

| Status | File | +/- | Where |
|---|---|---|---|
| added | `.claude/commands/pr-manager.md` | +9 −0 | L1-9 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/rulings/2026-12-02-pr-manager.md` | +165 −0 | L1-165 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_repo_rules.py` | +27 −0 | L408-434 |
