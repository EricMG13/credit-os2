# Changes for the work PC

From `187af24bb225` (the version the work PC last adapted) to `be787ca40376` (2026-12-05T10:32:58Z). 10 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `5c4b9c1d2` 2026-12-04 docs(work-pc): change pack for 187af24bb
- `39747e34a` 2026-12-05 docs(rulings): record the quality loop's owner decisions (Merge pull request #409 from EricMG13/ql/rulings-amendments)
- `be787ca40` 2026-12-05 test(gate): pin the current live-lifting rulings and clear known failures (Merge pull request #348 from EricMG13/ql/gate-tests)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `AGENTS.md` | +1 −1 | L77 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/rulings/2026-11-11-reader-and-issuer-report.md` | +37 −0 | L417-453 |
| modified | `docs/rulings/2026-11-15-full-assessment-portfolio-workbook.md` | +13 −0 | L201-213 |
| modified | `docs/rulings/2026-11-15-method-script-checks.md` | +12 −0 | L609-620 |
| modified | `docs/rulings/2026-11-29-cpdr-host-web-search-and-pdf.md` | +43 −0 | L57-99 |
| modified | `docs/rulings/2026-11-30-redo-review.md` | +27 −0 | L252-278 |
| added | `docs/rulings/2026-12-04-quality-loop-decisions.md` | +61 −0 | L1-61 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/known-failures.txt` | +0 −2 | removed after L2 |
| modified | `tests/model/test_gate.py` | +130 −26 | L6-7, L19, L134-150, L152-180, L182, L185-187, L189-191, L193, L196-268 |
| modified | `tests/model/test_o5_done_when.py` | +3 −3 | L303-304, L309 |
