# Changes for the work PC

From `c71e0845975e` (the version the work PC last adapted) to `e595662e1572` (2026-12-05T11:31:37Z). 37 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `359ab8a9b` 2026-12-05 fix(runs): audit S2 — Reader gating, resumable re-read, stop reasons, --max-turns bound (Merge pull request #376 from EricMG13/fix/audit-s2-runs)
- `66423d3f1` 2026-12-05 fix(start): Start form audit fixes (S3) (Merge pull request #382 from EricMG13/fix/audit-s3-start-form)
- `5bc09bf1b` 2026-12-05 docs(work-pc): change pack for c71e08459
- `e595662e1` 2026-12-05 fix(start): unreadable documents and the Start page design fixes (audit S3b) (Merge pull request #392 from EricMG13/fix/audit-s3b-start)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/run_activity.py` | +22 −4 | L6, L32, L151, L158, L190-195, L214-215, L409-418 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +2 −0 | L3121-3122 |
| modified | `src/deploy_workflow/run_start/service.py` | +1 −1 | L78 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_audit_s2_launch.py` | +49 −0 | L1-49 |
| added | `tests/test_audit_s2_reasons.py` | +77 −0 | L1-77 |
| modified | `tests/test_react_frontend.py` | +3 −1 | L28, L862, L864 |
| modified | `tests/test_react_run_activity.py` | +3 −3 | L76, L79, L221 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/ConnectedApp.leaving.test.tsx` | +9 −2 | L448-452, L457-460 |
| modified | `web/src/pages/connected/RunActivity.tsx` | +18 −5 | L60-68, L80-84, L281-284 |
| added | `web/src/pages/connected/RunProgress.hiddenRetry.audit.test.tsx` | +65 −0 | L1-65 |
| modified | `web/src/pages/connected/RunProgress.tsx` | +65 −22 | L48, L62-63, L161-162, L176-192, L194-207, L232-234, L237-240, L254-257, L264, L297, L363, L391, L439-452 |
| modified | `web/src/pages/connected/StartRun.tsx` | +90 −39 | L1, L91, L100-103, L288-294, L629-650, L978-981, L983-990, L1025, L1029-1031, L1034-1039, L1093, L1558, L1663, L1703-1732 |
| modified | `web/src/pages/connected/api.ts` | +2 −0 | L70-71 |
| modified | `web/src/pages/connected/runActivityParts.tsx` | +9 −13 | L184, L234-241 |
| added | `web/src/pages/connected/runBackgroundPoll.audit.test.tsx` | +51 −0 | L1-51 |
| added | `web/src/pages/connected/runEndedReread.audit.test.tsx` | +102 −0 | L1-102 |
| modified | `web/src/pages/connected/runLayout.test.tsx` | +4 −4 | L272, L275, L351, L376 |
| added | `web/src/pages/connected/runReaderGate.audit.test.tsx` | +186 −0 | L1-186 |
| added | `web/src/pages/connected/runReasons.audit.test.tsx` | +50 −0 | L1-50 |
| modified | `web/src/pages/connected/runResume.test.tsx` | +7 −5 | L139, L154, L508-512 |
| modified | `web/src/pages/connected/runStates.test.tsx` | +1 −1 | L152 |
| modified | `web/src/pages/connected/shellFinalAudit.test.tsx` | +2 −2 | L180, L183 |
| modified | `web/src/pages/connected/start/CustomPicker.tsx` | +1 −1 | L80 |
| modified | `web/src/pages/connected/start/DocumentsStep.tsx` | +73 −12 | L15, L22, L29-31, L83, L91, L98, L112-115, L131-132, L136-138, L382, L385-392, L446, L506, L564-568, L592-596, L654-688 |
| added | `web/src/pages/connected/start/PurposeStep.cards.audit.test.tsx` | +71 −0 | L1-71 |
| modified | `web/src/pages/connected/start/PurposeStep.tsx` | +106 −1 | L1, L33, L36-136, L169-171 |
| added | `web/src/pages/connected/start/ReviewStep.cost.audit.test.tsx` | +104 −0 | L1-104 |
| modified | `web/src/pages/connected/start/ReviewStep.test.tsx` | +7 −6 | L4, L218-221, L245-246 |
| modified | `web/src/pages/connected/start/ReviewStep.tsx` | +36 −9 | L9, L12-15, L175-180, L184, L316-331, L333-336, L339-340, L343, L346 |
| added | `web/src/pages/connected/start/S3.impeccable.audit.test.tsx` | +228 −0 | L1-228 |
| added | `web/src/pages/connected/start/S3.unread.audit.test.tsx` | +90 −0 | L1-90 |
| modified | `web/src/pages/connected/start/StartRun.auth.test.tsx` | +6 −2 | L269-271, L285-287 |
| added | `web/src/pages/connected/start/StartRun.fieldErrors.audit.test.tsx` | +270 −0 | L1-270 |
| modified | `web/src/pages/connected/start/StartRun.finalAudit.test.tsx` | +5 −5 | L138-141, L558 |
| modified | `web/src/pages/connected/start/fields.tsx` | +53 −2 | L1, L3, L243-245, L250-297 |
| modified | `web/src/pages/connected/start/intake.ts` | +11 −4 | L91-94, L293-294, L539-543 |
| modified | `web/src/pages/connected/start/invalidControls.test.tsx` | +3 −1 | L144-146 |
