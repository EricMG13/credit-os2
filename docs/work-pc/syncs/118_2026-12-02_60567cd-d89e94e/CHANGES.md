# Changes for the work PC

From `60567cd2e051` (the version the work PC last adapted) to `d89e94eefef1` (2026-12-02T18:09:51Z). 6 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `620e093b7` 2026-12-02 S3-1 round 3 (reopened from #324): carry refuses a written file whose record cannot come (Merge pull request #329 from EricMG13/claude/free-sources-s3-r3)
- `d89e94eef` 2026-12-02 docs(work-pc): change pack for 60567cd2e

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/public_origin.py` | +48 −18 | L26-27, L29-30, L275-288, L407, L411-413, L417-420, L425-438, L446-448, L457, L465-468 |
| modified | `src/deploy_workflow/run_start/public_sources.py` | +182 −55 | L39, L57, L143-145, removed after L719, removed after L722, L734-748, L757-759, L794, L797-800, L810, L812-820, L834-872, L874-876, L878-951, L953-971, L974-976, L984-989 |
| modified | `src/deploy_workflow/run_start/service.py` | +12 −5 | L557-568 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +19 −5 | L23, L800-804, L813-815, L830-831, L835-836, L2755, L2760-2764 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_run_fault_resume.py` | +22 −0 | L2200-2221 |
| modified | `tests/test_run_start_public_origins.py` | +637 −24 | L9, L11, L15-16, L628-630, L660-663, removed after L775, L891-1516 |
