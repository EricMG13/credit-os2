# Changes for the work PC

From `8ed4b1d58dcc` (the version the work PC last adapted) to `79d75911fae4` (2026-12-05T12:58:44Z). 39 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `508af036f` 2026-12-05 fix(kit): table cards take no Expand button (D253) (Merge pull request #425 from EricMG13/ql/fix-medium-table-expand)
- `583121557` 2026-12-05 fix(signal): the issuer command line says deleted or paused correctly (D-SIG-005) (Merge pull request #379 from EricMG13/ql/fix-medium-signal-cli)
- `129b16579` 2026-12-05 docs(work-pc): change pack for 8ed4b1d58
- `8e0f14ccb` 2026-12-05 fix(web): five medium state and Submit defects (quality loop) (Merge pull request #363 from EricMG13/ql/fix-medium-web-states)
- `79d75911f` 2026-12-05 fix(web): unverified runs, basket usage and withheld events are stated (D-SIG-056, D-WCV-015, D-WRP1-012, D-WRP2-104) (Merge pull request #368 from EricMG13/ql/fix-medium-web-display)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/superpowers/specs/2026-11-30-redo-redesign.md` | +5 −4 | L208-210, L669-670 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/signal/cli_issuers.py` | +7 −6 | L129, L132-134, L142-144 |
| modified | `src/deploy_workflow/signal/issuers.py` | +21 −15 | L270, L273, L275, L285, L288, L359-361, L363, L369, L371-372, L398, L401-402, L410, L425, L428, L430-431, L436 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/quality_loop/test_f_sig_031.py` | +45 −0 | L1-45 |
| modified | `tests/test_audit_s15_signal_transport.py` | +5 −1 | L52, L55-58 |
| modified | `tests/test_signal_issuer_cli.py` | +1 −1 | L68 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/clean-sheet/NotificationsBell.unread.test.tsx` | +10 −0 | L170-179 |
| added | `web/src/clean-sheet/NotificationsDrawer.ql-F-WSH-012.test.tsx` | +42 −0 | L1-42 |
| modified | `web/src/clean-sheet/NotificationsDrawer.tsx` | +1 −0 | L437 |
| modified | `web/src/components/kit/Bento.tsx` | +3 −2 | L39-40, L79 |
| added | `web/src/pages/connected/ReportContent.ql-F-WRP3-007.test.tsx` | +33 −0 | L1-33 |
| modified | `web/src/pages/connected/ReportContent.tsx` | +11 −9 | L835-838, L840-846 |
| added | `web/src/pages/connected/ReportLibrary.ql-F-WRP3-001.test.tsx` | +32 −0 | L1-32 |
| added | `web/src/pages/connected/ReportLibrary.runLookup.test.tsx` | +29 −0 | L1-29 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +18 −7 | L733-749, L755 |
| added | `web/src/pages/connected/StartRun.ql-F-WST-007.test.tsx` | +125 −0 | L1-125 |
| added | `web/src/pages/connected/StartRun.ql-F-WST-026.test.tsx` | +78 −0 | L1-78 |
| added | `web/src/pages/connected/StartRun.support.tsx` | +13 −0 | L1-13 |
| modified | `web/src/pages/connected/StartRun.tsx` | +16 −5 | L87-88, L972-980, L986, L1327-1329, L1428 |
| modified | `web/src/pages/connected/issuerEntry.ts` | +14 −0 | L44-57 |
| added | `web/src/pages/connected/libraryRows/group.ql-f-wcv-028.test.ts` | +76 −0 | L1-76 |
| modified | `web/src/pages/connected/libraryRows/nextEvent.ts` | +4 −1 | L30-33 |
| added | `web/src/pages/connected/report/Calendar.ql-F-WRP2-072.test.tsx` | +64 −0 | L1-64 |
| modified | `web/src/pages/connected/report/Calendar.tsx` | +23 −18 | L47-53, L187, L192, L197-206, L212, L228-230, removed after L232 |
| added | `web/src/pages/connected/report/Modules.tableExpand.test.tsx` | +26 −0 | L1-26 |
| added | `web/src/pages/connected/report/leads/covenantBaskets.d-wrp1-012-join.test.tsx` | +124 −0 | L1-124 |
| added | `web/src/pages/connected/report/leads/covenantBaskets.ql-F-WRP1-050.test.tsx` | +63 −0 | L1-63 |
| modified | `web/src/pages/connected/report/leads/covenantBaskets.tsx` | +143 −13 | L1-6, L9-10, L45-72, L74, L79, L82-84, L90-92, L97-101, L110-112, L119-196, L201-203, L216-225 |
| modified | `web/src/pages/connected/report/overview/rows.fixture.ts` | +8 −0 | L39-46 |
| modified | `web/src/pages/connected/start/StartRun.basicAdvanced.test.tsx` | +4 −10 | L10, L130-131, L133 |
| modified | `web/src/pages/connected/start/StartRun.finalAudit.test.tsx` | +50 −26 | L5-6, L29-30, removed after L58, L64-69, L425-426, L466, L668-704 |
| modified | `web/src/pages/connected/start/StartRun.publicFilings.test.tsx` | +7 −29 | L11-17, removed after L27 |
| modified | `web/src/pages/connected/start/connectedTesting.ts` | +33 −0 | L8, L88-119 |
| modified | `web/src/pages/connected/start/intake.ts` | +12 −0 | L656-658, L691-699 |
| modified | `web/src/pages/connected/start/invalidControls.test.tsx` | +2 −6 | L4, L16 |
| modified | `web/src/pages/connected/start/publicFilingsTesting.tsx` | +29 −0 | L72-100 |
| modified | `web/src/pages/library/parts/TraceDrawer.tsx` | +5 −1 | L108, L113-114, L120-121 |
| added | `web/src/pages/signal/live/libraryBridge.ql-f-sig-073.test.tsx` | +88 −0 | L1-88 |
| modified | `web/src/pages/signal/live/libraryBridge.tsx` | +3 −5 | L15, removed after L19, L55, removed after L129, L145 |
