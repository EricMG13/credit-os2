# Changes for the work PC

From `4b3f0e9f1922` (the version the work PC last adapted) to `7dc7008c3bae` (2026-12-01T22:48:01Z). 63 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `3eccd74c` 2026-12-01 docs(work-pc): change pack for 4b3f0e9f
- `7dc7008c` 2026-12-01 Redo R17: saved screens, notifications, Signal linking and News (Merge pull request #305 from EricMG13/claude/redo-r17-screens)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +29 −80 | L7-35, removed after L857 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +98 −9 | L22, L54, L350, L356-358, L378-380, L383-394, L562-586, L608, L629-637, L689, L698, L705-715, L887-911, L988, L991, L1009-1010 |
| modified | `react_frontend/coverage.py` | +288 −12 | L8, L10-12, L14, L17-18, L21-30, L162-163, L165-166, L171, L289-291, L360-364, L405-448, L481-643, L655-656, L661, L663, L670-672, L679, L683-687, L691-721, L724, L727-730, L732-733 |
| added | `react_frontend/coverage_market.py` | +284 −0 | L1-284 |
| added | `react_frontend/coverage_peers.py` | +167 −0 | L1-167 |
| added | `react_frontend/coverage_periods.py` | +189 −0 | L1-189 |
| added | `react_frontend/coverage_typed.py` | +179 −0 | L1-179 |
| modified | `react_frontend/market.py` | +43 −11 | L223-230, L332-333, L355, L358-360, L364-392 |
| added | `react_frontend/screen_periods.py` | +105 −0 | L1-105 |
| added | `react_frontend/screens.py` | +947 −0 | L1-947 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| added | `src/deploy_workflow/accounts/screens.py` | +561 −0 | L1-561 |
| modified | `src/deploy_workflow/credit_os_catalogue.py` | +3 −1 | L42-43, L255 |
| modified | `src/deploy_workflow/signal/api_issuers.py` | +25 −3 | L19-22, L63-72, L76-78, L88, L90-96 |
| modified | `src/deploy_workflow/signal/issuer_view.py` | +95 −2 | L18-19, L24, L109-200 |
| modified | `src/deploy_workflow/signal/issuers.py` | +144 −0 | L70-72, L472-612 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/fixtures/coverage/m3-synthetic-market.csv` | +10 −0 | L1-10 |
| added | `tests/fixtures/coverage/membership.cases.json` | +1388 −0 | L1-1388 |
| added | `tests/test_coverage_market.py` | +310 −0 | L1-310 |
| added | `tests/test_coverage_peers.py` | +103 −0 | L1-103 |
| added | `tests/test_coverage_service.py` | +182 −0 | L1-182 |
| added | `tests/test_coverage_typed.py` | +492 −0 | L1-492 |
| added | `tests/test_r17b_news_join.py` | +315 −0 | L1-315 |
| added | `tests/test_r17d_design_round.py` | +177 −0 | L1-177 |
| modified | `tests/test_react_coverage.py` | +32 −0 | L832-863 |
| added | `tests/test_react_screens_http.py` | +168 −0 | L1-168 |
| added | `tests/test_screens_fix_round1.py` | +405 −0 | L1-405 |
| added | `tests/test_screens_leading_plus.py` | +61 −0 | L1-61 |
| added | `tests/test_screens_membership.py` | +348 −0 | L1-348 |
| added | `tests/test_screens_membership_cases.py` | +53 −0 | L1-53 |
| added | `tests/test_screens_parity_round.py` | +184 −0 | L1-184 |
| added | `tests/test_screens_store.py` | +250 −0 | L1-250 |
| modified | `tests/test_signal_issuer_api.py` | +48 −10 | L82, L112, L115, L118, L168, L201, L207-209, L227, L242, L252-288 |
| added | `tests/test_signal_links_news.py` | +197 −0 | L1-197 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| added | `web/src/clean-sheet/NotificationsBell.follow.test.tsx` | +109 −0 | L1-109 |
| added | `web/src/clean-sheet/NotificationsBell.unread.test.tsx` | +185 −0 | L1-185 |
| modified | `web/src/clean-sheet/NotificationsDrawer.tsx` | +188 −27 | L4, L16-21, L25-27, L100, L120-165, L168-171, L173-182, L188-190, L193, L195-199, L201-216, L228-229, L231, L234-250, L255, L264-266, L270, L273-310, L330-336, L358-359, L367, L414-417, L420-434 |
| modified | `web/src/clean-sheet/OpsPages.test.tsx` | +129 −5 | L3, L109, L116-120, L122, L160-280 |
| added | `web/src/clean-sheet/screenNotifications.ts` | +58 −0 | L1-58 |
| modified | `web/src/pages/connected/ConnectedApp.auth.test.tsx` | +12 −5 | L31-34, L36-38, L45-46, L48, L52, L62 |
| modified | `web/src/pages/connected/ConnectedApp.signal.test.tsx` | +1 −0 | L59 |
| modified | `web/src/pages/connected/ConnectedApp.tsx` | +3 −1 | L372-374 |
| modified | `web/src/pages/connected/coverage/cohort.test.ts` | +78 −1 | L3, L251-327 |
| modified | `web/src/pages/connected/coverage/cohort.ts` | +69 −4 | L52-66, L115, L166-218 |
| modified | `web/src/pages/connected/coverage/coverageMath.cases.json` | +850 −1 | L38, L253-1101 |
| modified | `web/src/pages/connected/coverage/coverageMath.test.ts` | +318 −1 | L4-23, L29-45, L64-82, L156-417 |
| modified | `web/src/pages/connected/coverage/coverageMath.ts` | +235 −7 | L1-2, L9-17, L51, L53-55, L105, L123-125, L139-354 |
| modified | `web/src/pages/connected/coverage/direction.test.ts` | +87 −1 | L3-5, L65-148 |
| modified | `web/src/pages/connected/coverage/direction.ts` | +73 −2 | L2, L16-56, L58-59, L90-118 |
| modified | `web/src/pages/connected/coverageData.ts` | +124 −1 | L14-29, L36-38, L48-51, L83-91, L96-177, L183-192 |
| modified | `web/src/pages/signal/FeedPage.tsx` | +11 −6 | L8, L15, L48-50, L57-58, L79-80, L96, L100 |
| modified | `web/src/pages/signal/SettingsPage.tsx` | +1 −0 | L229 |
| modified | `web/src/pages/signal/SignalPage.tsx` | +10 −4 | L3, L48-51, L286-290 |
| modified | `web/src/pages/signal/issuers.test.tsx` | +4 −5 | L517-518, L522, L586 |
| modified | `web/src/pages/signal/live/issuers.test.tsx` | +81 −14 | L5, L26-28, L241-252, L266, L269, L283-321, removed after L338, L355-356, L363, L368, removed after L374, L379-397, L406 |
| modified | `web/src/pages/signal/live/libraryBridge.test.tsx` | +173 −1 | L63-70, L74, L141, L241-338, L382, L459-467, L484-538 |
| modified | `web/src/pages/signal/live/libraryBridge.tsx` | +94 −29 | L50-51, L60-61, L102, L128-131, L139, L144, L146-195, L218-226, L244, L258-267, L282-283, L289, L314-318, L321-325 |
| modified | `web/src/pages/signal/live/test-helpers.tsx` | +5 −3 | L95, L101-102, L105-106 |
| added | `web/src/pages/signal/settings/IssuerLinks.focus.test.tsx` | +64 −0 | L1-64 |
| added | `web/src/pages/signal/settings/IssuerLinks.test.tsx` | +254 −0 | L1-254 |
| added | `web/src/pages/signal/settings/IssuerLinks.tsx` | +211 −0 | L1-211 |
| added | `web/src/pages/signal/settings/IssuersSection.test.tsx` | +60 −0 | L1-60 |
| modified | `web/src/pages/signal/settings/IssuersSection.tsx` | +75 −16 | L8, L12-16, L23, L29, L31, removed after L54, L56, L59, removed after L68, L78, L83-84, L92-96, L125-144, L156-157, L161-163, L167, removed after L178, L180, L192-194, L224, L227-228, L237-250, L277-281, L285, L292, L299-300 |
| modified | `web/src/pages/signal/writes.ts` | +3 −3 | L18-20, removed after L25 |
