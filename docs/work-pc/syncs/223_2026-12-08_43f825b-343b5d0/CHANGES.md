# Changes for the work PC

From `43f825b7e137` (the version the work PC last adapted) to `343b5d0e09b5` (2026-12-08T12:08:08Z). 21 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `8c1b80bc0` 2026-12-08 docs(work-pc): change pack for 43f825b7e
- `343b5d0e0` 2026-12-08 feat(run-start): hide run costs from non-admins (C-b1a2) (Merge pull request #587 from EricMG13/claude/last-items-c-b1a2)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `AGENTS.md` | +1 −1 | L98 |
| modified | `VERIFICATION.md` | +5 −16 | L7-10, L56, removed after L984 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/rulings/2026-11-11-run-start-submit.md` | +2 −0 | L62-63 |
| modified | `docs/rulings/2026-11-15-pathway-tiers-and-caps.md` | +4 −0 | L83-86 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +8 −0 | L24, L398, L409-410, L837, L866-868 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/inbox/scheduler.py` | +1 −4 | L734 |
| modified | `src/deploy_workflow/run_start/service.py` | +44 −14 | L201, L266, L337-342, L384-390, L419-435, L690, L795-796, L805-812, L834 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +1 −0 | L1269 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_cost_visibility_answer_key.py` | +310 −0 | L1-310 |
| modified | `tests/test_pathway_tiers.py` | +2 −1 | L10, L395 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/StartRun.tsx` | +11 −6 | L507, L522-523, L1316-1317, L1337, L1360, L1427, L1430, L1445, L1749 |
| modified | `web/src/pages/connected/api.test.ts` | +1 −0 | L90 |
| modified | `web/src/pages/connected/api.ts` | +16 −9 | L141-144, L480-481, L535-536, L804-805, L808-811, L815, L817 |
| modified | `web/src/pages/connected/start/CustomPicker.tsx` | +11 −5 | L66, L115-116, L129-132, L179-182 |
| modified | `web/src/pages/connected/start/IntakePanels.tsx` | +6 −2 | L164-166, L219-220, L249 |
| modified | `web/src/pages/connected/start/PurposeStep.tsx` | +9 −4 | L149-150, L172-178 |
| modified | `web/src/pages/connected/start/ReadinessRail.tsx` | +24 −15 | L72, L87-88, L101-105, L107-122 |
| modified | `web/src/pages/connected/start/ReviewSheet.tsx` | +9 −6 | L620, L674-681 |
| modified | `web/src/pages/connected/start/ReviewStep.tsx` | +42 −13 | L74, L90-94, L149, L164, L169-170, L185, L224, L246-247, L282-289, L310, L312, L336, L342, L351-356, L377, L382, L385, L389, L396-401 |
| added | `web/src/pages/connected/start/costVisibility.test.tsx` | +169 −0 | L1-169 |
| modified | `web/src/pages/connected/start/intake.ts` | +7 −3 | L146, L161, L334-335, L540-542 |
