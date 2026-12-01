# Changes for the work PC

From `f09fa505a37c` (the version the work PC last adapted) to `a8eb4618e970` (2026-12-01T03:00:15Z). 4 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `ad2d0d4b` 2026-12-01 docs(work-pc): change pack for f09fa505
- `a8eb4618` 2026-12-01 Meter Sol Standard cache writes in the development gateway (Merge pull request #272 from EricMG13/fix/metered-cache-accounting)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/superpowers/gpt-pilot-launch.md` | +17 −12 | L4-9, L25, L43-46, L53-58 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_dev_meter_gateway.py` | +153 −6 | L720-810, L812-873, removed after L874 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/dev_meter_gateway.py` | +133 −108 | L21, L34-35, L39, L220-312, L338-343, L346, removed after L347, L349, removed after L356, L360-366, L368-380, L383, L386-388, L402-405 |
| added | `tools/dev_meter_sol.py` | +129 −0 | L1-129 |
