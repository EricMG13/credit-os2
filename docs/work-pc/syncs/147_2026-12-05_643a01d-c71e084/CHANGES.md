# Changes for the work PC

From `643a01d7f6c2` (the version the work PC last adapted) to `c71e0845975e` (2026-12-05T11:31:20Z). 60 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `2607b90be` 2026-12-05 fix(shell): palette, landing, drawer, account copy and review fixes (audit T0b, stacked on T0a) (Merge pull request #374 from EricMG13/fix/audit-t0-shell)
- `30be1a380` 2026-12-05 fix(signal): signal page audit fixes (S14) (Merge pull request #380 from EricMG13/fix/audit-s14-signal-pages)
- `6c37e12e0` 2026-12-05 docs(work-pc): change pack for 643a01d7f
- `c71e08459` 2026-12-05 fix(signal): write-route bodies, CIK line, empty digest name, creator membership (audit S15) (Merge pull request #416 from EricMG13/fix/audit-s15-signal-service)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/signal_host.py` | +2 −0 | L120-121 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/signal/cli_issuers.py` | +6 −1 | L114-118, L134 |
| modified | `src/deploy_workflow/signal/digestview.py` | +1 −1 | L310 |
| modified | `src/deploy_workflow/signal/groups.py` | +7 −2 | L150-151, L164-168 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_audit_s15_creator_member.py` | +78 −0 | L1-78 |
| added | `tests/test_audit_s15_digest_name.py` | +35 −0 | L1-35 |
| added | `tests/test_audit_s15_signal_transport.py` | +61 −0 | L1-61 |
| modified | `tests/test_signal_digest.py` | +1 −0 | L218 |
| modified | `tests/test_signal_digest_snapshot.py` | +1 −1 | L81 |
| modified | `tests/test_signal_group_api.py` | +2 −1 | L61, L326 |
| modified | `tests/test_signal_group_snapshot.py` | +4 −0 | L80, L86, L567, L630 |
| modified | `tests/test_signal_groups.py` | +9 −6 | L90, L92-93, L96, L115, L118, L130-131, L133 |
| modified | `tests/test_signal_settings.py` | +2 −0 | L495, L497 |
| modified | `tests/test_signal_snapshot.py` | +1 −1 | L443 |
| modified | `tests/test_signal_threads.py` | +1 −0 | L42 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/clean-sheet/AdminConsole.tsx` | +30 −5 | L48-76, L308 |
| modified | `web/src/clean-sheet/CleanShell.test.tsx` | +5 −0 | L265-269 |
| modified | `web/src/clean-sheet/CleanShell.tsx` | +2 −0 | L81-82 |
| modified | `web/src/clean-sheet/CommandPalette.tsx` | +7 −1 | L226-232 |
| modified | `web/src/clean-sheet/LandingPage.tsx` | +1 −14 | L33, removed after L111 |
| added | `web/src/clean-sheet/NotificationsBell.markError.test.tsx` | +62 −0 | L1-62 |
| modified | `web/src/clean-sheet/NotificationsDrawer.tsx` | +19 −4 | L27-28, L193-194, L210, L214-219, L224-227, L298, L306, L429, L437 |
| modified | `web/src/clean-sheet/OpsPages.test.tsx` | +4 −3 | L63, L75-76, L93 |
| added | `web/src/clean-sheet/copy.audit.test.tsx` | +219 −0 | L1-219 |
| modified | `web/src/pages/connected/AccountSettings.tsx` | +3 −2 | L126-128 |
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +14 −5 | L197-203, L275, L330-333, L376-377 |
| modified | `web/src/pages/connected/ReportLibrary.tsx` | +1 −1 | L100 |
| modified | `web/src/pages/connected/adminGate.audit.test.tsx` | +53 −1 | L4, L113-164 |
| modified | `web/src/pages/connected/api.ts` | +9 −4 | L392-393, L416-419, L421-423 |
| added | `web/src/pages/connected/reportPalette.audit.test.tsx` | +91 −0 | L1-91 |
| modified | `web/src/pages/connected/session.audit.test.tsx` | +31 −1 | L5, L114-143 |
| added | `web/src/pages/connected/session.localCard.test.tsx` | +112 −0 | L1-112 |
| modified | `web/src/pages/signal/DigestPage.tsx` | +1 −1 | L241 |
| modified | `web/src/pages/signal/FeedControls.tsx` | +2 −2 | L19, L21 |
| modified | `web/src/pages/signal/SignalPage.tsx` | +44 −21 | L5, L18, L444-446, L458, L491-508, L581-600 |
| modified | `web/src/pages/signal/ThreadPanel.tsx` | +13 −3 | L217-218, L359-363, L451-456 |
| modified | `web/src/pages/signal/actions.ts` | +5 −0 | L35-39 |
| modified | `web/src/pages/signal/controls.test.tsx` | +8 −8 | L213, L217, L219, L227, L229, L262, L369, L414 |
| modified | `web/src/pages/signal/issuers.test.tsx` | +1 −1 | L283 |
| modified | `web/src/pages/signal/live/SignalLive.test.tsx` | +1 −1 | L355 |
| modified | `web/src/pages/signal/live/admin-settings.test.tsx` | +10 −12 | L92, L115, L136, L140, L144, L147, L150, L159, L222, L226 |
| added | `web/src/pages/signal/live/follow-refresh.audit.test.tsx` | +91 −0 | L1-91 |
| added | `web/src/pages/signal/live/forms.audit.test.tsx` | +167 −0 | L1-167 |
| added | `web/src/pages/signal/live/names.audit.test.tsx` | +74 −0 | L1-74 |
| modified | `web/src/pages/signal/live/own-comments.test.tsx` | +1 −2 | L372 |
| modified | `web/src/pages/signal/live/screens.test.tsx` | +2 −1 | L50-51 |
| modified | `web/src/pages/signal/live/snapshot.sample.json` | +1 −1 | L1055 |
| modified | `web/src/pages/signal/live/sweep-digest-tab.test.tsx` | +4 −4 | L62, L104, L139, L173 |
| modified | `web/src/pages/signal/live/writes.test.tsx` | +1 −0 | L464 |
| modified | `web/src/pages/signal/parts/FormDialog.tsx` | +34 −4 | L29-39, L65-68, L142-152, L175, L210, L213-217, L222 |
| modified | `web/src/pages/signal/parts/Messages.tsx` | +1 −1 | L261 |
| modified | `web/src/pages/signal/save-state.test.tsx` | +1 −1 | L27 |
| modified | `web/src/pages/signal/settings/DigestsSection.tsx` | +72 −45 | L8, L19, L102-110, L112-148, L221-229, L232, L240, L242, L249, L251, L253-254, L256, L262, L308-312, L317 |
| modified | `web/src/pages/signal/settings/PendingSources.tsx` | +21 −9 | L11-29, L43, L52 |
| modified | `web/src/pages/signal/settings/SourcesSection.tsx` | +2 −1 | L355, L361 |
| modified | `web/src/pages/signal/settings/TopicsSection.tsx` | +5 −3 | L2-3, L43, L45-46 |
| modified | `web/src/pages/signal/shown.test.tsx` | +3 −3 | L106, L116, L167 |
| modified | `web/src/pages/signal/signal-colour.test.tsx` | +4 −4 | L104, L106, L148, L150 |
| modified | `web/src/pages/signal/tab-panels.test.tsx` | +3 −3 | L28, L30, L32 |
| modified | `web/src/pages/signal/topics-digests.test.tsx` | +7 −5 | L75, L77, L87-89, L125-126 |
