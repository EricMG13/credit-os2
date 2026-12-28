# Changes for the work PC

From `124d800aeaf8` (the version the work PC last adapted) to `abc29464329f` (2026-12-08T01:48:36Z). 7 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `43db04256` 2026-12-08 docs(work-pc): change pack for 124d800ae
- `abc294643` 2026-12-08 feat(rv): peer selection rule D377 (B2b) (Merge pull request #584 from EricMG13/claude/last-items-b2b)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.importlinter` | +1 −1 | L37 |
| modified | `VERIFICATION.md` | +5 −0 | L7-11 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| added | `src/deploy_workflow/rv_peer_selection.py` | +294 −0 | L1-294 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/rv_peer_rows.py` | +58 −0 | L1-58 |
| added | `tests/test_rv_peer_selection_answer_key.py` | +119 −0 | L1-119 |
| added | `tests/test_rv_peer_selection_edges.py` | +219 −0 | L1-219 |
| added | `tests/test_rv_peer_selection_properties.py` | +68 −0 | L1-68 |
