# Changes for the work PC

From `abc29464329f` (the version the work PC last adapted) to `845bbb2e2d80` (2026-12-08T05:50:01Z). 18 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `36c44d80d` 2026-12-08 docs(work-pc): change pack for abc294643
- `845bbb2e2` 2026-12-08 feat(launcher): pathway typical time and depth (C-b1a1) (Merge pull request #586 from EricMG13/claude/last-items-c-b1a1)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +5 −35 | L7-11, removed after L965 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/rulings/2026-12-07-last-items.md` | +7 −0 | L245-251 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +2 −0 | L62, L404 |
| added | `react_frontend/pathway_profile.py` | +92 −0 | L1-92 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| added | `src/deploy_workflow/accounts/cost_visibility.py` | +31 −0 | L1-31 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/quality_loop/test_harness.py` | +1 −1 | L30 |
| added | `tests/test_cost_visibility_gate.py` | +45 −0 | L1-45 |
| added | `tests/test_pathway_profile_answer_key.py` | +198 −0 | L1-198 |
| modified | `tests/test_react_frontend.py` | +20 −0 | L195-212, L230, L731 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/StartRun.tsx` | +6 −0 | L30, L131-132, L507, L521, L1745 |
| modified | `web/src/pages/connected/api.test.ts` | +1 −0 | L90 |
| modified | `web/src/pages/connected/api.ts` | +24 −0 | L479-499, L503, L511, L534 |
| modified | `web/src/pages/connected/start/PurposeStep.capBars.test.tsx` | +1 −0 | L11 |
| modified | `web/src/pages/connected/start/PurposeStep.tsx` | +15 −2 | L6, L17-18, L151-160, L169-170 |
| modified | `web/src/pages/connected/start/intake.ts` | +3 −0 | L16, L334-335 |
| added | `web/src/pages/connected/start/pathwayProfile.test.tsx` | +174 −0 | L1-174 |
| added | `web/src/pages/connected/start/pathwayProfile.ts` | +15 −0 | L1-15 |
| modified | `web/src/pages/run/start/Purpose.tsx` | +36 −2 | L16-19, L50-71, L168-176, L179 |
