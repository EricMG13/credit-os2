# Changes for the work PC

From `78bca4e80b3e` (the version the work PC last adapted) to `931c3c9acc4b` (2026-12-02T01:57:33Z). 5 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `fabff669` 2026-12-02 docs(work-pc): change pack for 78bca4e8
- `931c3c9a` 2026-12-02 ci: run the fast tests as six parallel shards (Merge pull request #314 from EricMG13/claude/eloquent-blackburn-65f0d9)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### .github

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.github/workflows/checks.yml` | +24 −3 | L25-26, L29-32, L50-52, L55-69 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/QUALITY-GATE.md` | +4 −2 | L108-111 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/conftest.py` | +29 −0 | L27-29, L34, L37, L149-172 |
| added | `tests/test_ci_shards.py` | +108 −0 | L1-108 |
| modified | `tests/test_react_coverage.py` | +29 −4 | L123-128, L135, L558-563, L615-617, L621-622, L628, L634-637, L646-649, L655-656 |
