# Changes for the work PC

From `b932e3d4fd88` (the version the work PC last adapted) to `0bb5c8627205` (2026-12-02T16:20:15Z). 3 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `c6f2566e9` 2026-12-02 docs(work-pc): change pack for b932e3d4
- `0bb5c8627` 2026-12-02 fix(signal): Bank of England backdrop requests use Signal's feed User-Agent (Merge pull request #328 from EricMG13/claude/boe-user-agent)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +9 −9 | L7-15, removed after L981 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/signal/market.py` | +9 −2 | L59, L89, L219-225 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_signal_market_sources.py` | +74 −2 | L21, L23, L439-510 |
