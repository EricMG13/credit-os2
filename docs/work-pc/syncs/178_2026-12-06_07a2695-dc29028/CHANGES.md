# Changes for the work PC

From `07a2695bc5fa` (the version the work PC last adapted) to `dc2902809a30` (2026-12-06T14:16:15Z). 10 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `5f17f9584` 2026-12-06 docs(work-pc): change pack for 07a2695bc
- `dc2902809` 2026-12-06 Fix #478 Lows (share verdicts, delete oracle, alert memo) and add the v2 screen PUT route (Merge pull request #490 from EricMG13/claude/gifted-goodall-qjtieg)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +44 −54 | L7-50, removed after L978 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_engine/authz.py` | +49 −23 | L11, L13, L59-66, L214-219, L239-242, L244-253, L255, L259, L262-268, L281-282, L284, L287-288, L291-295 |
| modified | `react_frontend/screens.py` | +109 −9 | L32, L1093, L1096-1098, L1129, L1136-1222, L1224-1228, L1241-1244, L1250-1251, L1258-1259, L1263, L1296, L1309 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/accounts/screens.py` | +64 −25 | L64-67, L69-74, L82, L90-93, L101, L492, L494-497, L509-512, L514-518, L586-587, L589, L596, L623-625, L631-640, L644, L678-681, L683-692, L887, L894 |
| modified | `src/deploy_workflow/accounts/screens_v2.py` | +3 −0 | L72-74 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_screens_review460.py` | +7 −5 | L187, L189-191, L195, L254, L256 |
| added | `tests/test_screens_review478_answer_key.py` | +396 −0 | L1-396 |
| added | `tests/test_screens_v2_put_answer_key.py` | +293 −0 | L1-293 |
| added | `tests/test_screens_v2_put_round1_answer_key.py` | +262 −0 | L1-262 |
| added | `tests/test_screens_v2_put_round2_answer_key.py` | +112 −0 | L1-112 |
