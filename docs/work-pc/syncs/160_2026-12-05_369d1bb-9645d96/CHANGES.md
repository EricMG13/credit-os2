# Changes for the work PC

From `369d1bbd90e8` (the version the work PC last adapted) to `9645d969afa4` (2026-12-05T15:03:45Z). 8 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `1fd9064aa` 2026-12-05 docs(work-pc): change pack for 369d1bbd9
- `9645d969a` 2026-12-05 feat(dev-ledger): support multi-client policies, Astra high & service_tier guardrails (D-W1-01) (Merge pull request #436 from EricMG13/feat/dev-ledger-multi-client-astra-high)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_dev_claude_activity.py` | +53 −0 | L114-166 |
| modified | `tests/test_dev_dispatch.py` | +113 −4 | L389-391, L403, L405, L421, L428-534 |
| modified | `tests/test_dev_ledger.py` | +228 −1 | L391-392, L463-688 |
| modified | `tests/test_dev_observe.py` | +97 −0 | L638-734 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/dev_claude_activity.py` | +38 −29 | L18, L45-77, L79-82 |
| modified | `tools/dev_dispatch.py` | +21 −14 | L21, L30-38, L574, L581-585, L612, L616, L647, L778-779 |
| modified | `tools/dev_ledger.py` | +144 −21 | L220-314, L323-324, L326, L328, L330, L332-334, L366, L370-377, L567-571, L573-598, removed after L600, L602 |
| modified | `tools/dev_observe.py` | +10 −5 | L22, L209-216, removed after L217, L219 |
