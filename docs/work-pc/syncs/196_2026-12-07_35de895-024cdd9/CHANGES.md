# Changes for the work PC

From `35de89542609` (the version the work PC last adapted) to `024cdd970012` (2026-12-07T10:49:50Z). 72 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `f63959abe` 2026-12-07 docs(work-pc): change pack for 35de89542
- `024cdd970` 2026-12-07 Signal S1.4–S1.6 integration (#533–#548): briefings, digest, feed (Merge pull request #569 from EricMG13/claude/int-sig-s1b)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +15 −0 | L7-14, L490-496 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/audit/2026-12-04-quality-loop/tools/anchor-sources.json` | +1 −0 | L18 |
| modified | `docs/signal/sources.json` | +70 −1 | L1649-1718 |
| modified | `docs/superpowers/specs/2026-12-05-credit-intelligence-spec-plan.md` | +3 −1 | L311, L313-314 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +85 −21 | L13, L20, L40-45, L47, removed after L1067, L1073, L1080-1138, removed after L1200, L1211-1226 |
| modified | `react_frontend/coverage_engine/service.py` | +6 −0 | L168-173 |
| modified | `react_frontend/signal_host.py` | +261 −10 | L51, L55, L58-60, L64-66, L68-69, L84, L366-572, L588, removed after L589, L596-625, L839-848, L857-858 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/inbox/scheduler.py` | +6 −0 | L341-346 |
| modified | `src/deploy_workflow/intel/leak_guard.py` | +18 −6 | L31, L35-37, L113-125, removed after L136, L144 |
| modified | `src/deploy_workflow/research/websearch.py` | +110 −48 | L14-15, L128-156, L166, L171, L178, L188-211, L213-222, removed after L224, L226, L228-229, L232, L234-242, L250, L254, L258-269, L281, L286, L290-291, L293, L296, L298-306 |
| added | `src/deploy_workflow/signal/ai_briefing.py` | +751 −0 | L1-751 |
| modified | `src/deploy_workflow/signal/ai_call.py` | +4 −2 | L189, L199-200, L295 |
| modified | `src/deploy_workflow/signal/ai_gate.py` | +69 −4 | L79-81, L116, L122-125, L197-228, L239, L293-300, L346-355, L420-421, L476-481, L498-499 |
| modified | `src/deploy_workflow/signal/ai_ledger.py` | +130 −23 | L69-70, L79-80, L180-183, L190-196, L342-360, L365, L368, L374-382, L388, L391, L396, L399, L488-490, L492, L496-502, L510-534, L544, L554, L556, L573-582, L585, L603-607, L613-627, L668-669, L676-679, L685-687, L703-704 |
| modified | `src/deploy_workflow/signal/ai_run.py` | +134 −12 | L20, L22, L25-35, L66-69, L86-88, L93, L109-169, L173-175, L177-183, L205, L216-256 |
| added | `src/deploy_workflow/signal/api_briefings.py` | +58 −0 | L1-58 |
| added | `src/deploy_workflow/signal/briefing_prep.py` | +778 −0 | L1-778 |
| added | `src/deploy_workflow/signal/briefings.py` | +420 −0 | L1-420 |
| modified | `src/deploy_workflow/signal/feeds.py` | +100 −5 | L1, L23-26, L135-143, L231-286, L290-295, L300-316, L365-366, L377, L397-398, L402, L407 |
| modified | `src/deploy_workflow/signal/feedview.py` | +125 −8 | L11, L16, L19-20, L82-84, L93-102, L166-168, L312-363, L369, L382-421, L424-425, L435-444 |
| modified | `src/deploy_workflow/signal/market.py` | +21 −10 | L12, L27-29, removed after L47, L61, L97, L111, L178-184, L351, L367-371, L646 |
| modified | `src/deploy_workflow/signal/routing.py` | +8 −1 | L13, L18, L30, L57-59, L84-85 |
| modified | `src/deploy_workflow/signal/service.py` | +121 −7 | L49, L51, L56, L59, L61, L66, L71-72, L99-105, L123, L133, L136-139, L147-162, L223-239, L247-283, L285, L293-316, L396, L462, L520-522 |
| modified | `src/deploy_workflow/signal/snapshot.py` | +17 −3 | L240-241, L493-496, L500, L505, L507, L783-790 |
| modified | `src/deploy_workflow/signal/store.py` | +15 −1 | L670-681, L696-697, L1430 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_auth_signal_migration.py` | +16 −16 | L358, L467, L533, L573, L599, L628, L651, L698-699, L744-745, L903, L1032, L1091, L1189, L1191 |
| added | `tests/test_signal_ai_briefing.py` | +1227 −0 | L1-1227 |
| added | `tests/test_signal_ai_briefing_hardening.py` | +648 −0 | L1-648 |
| added | `tests/test_signal_ai_briefing_r2.py` | +597 −0 | L1-597 |
| added | `tests/test_signal_ai_briefing_r3.py` | +437 −0 | L1-437 |
| modified | `tests/test_signal_ai_pass.py` | +18 −0 | L51-68 |
| modified | `tests/test_signal_ai_pass_guards.py` | +29 −4 | L261-274, L278-280, L282-284, L286-294 |
| modified | `tests/test_signal_ai_recover.py` | +34 −0 | L13, L21, L48-79 |
| added | `tests/test_signal_briefing_identity.py` | +147 −0 | L1-147 |
| added | `tests/test_signal_briefing_watchlist_scopes.py` | +132 −0 | L1-132 |
| added | `tests/test_signal_briefings_authz_and_claim.py` | +415 −0 | L1-415 |
| added | `tests/test_signal_description_dates.py` | +91 −0 | L1-91 |
| added | `tests/test_signal_feed_window_market.py` | +573 −0 | L1-573 |
| modified | `tests/test_signal_formats.py` | +8 −5 | L219-224, L244-245 |
| modified | `tests/test_signal_issuer_cli.py` | +6 −6 | L133, L137, L148, L150, L156, L169 |
| modified | `tests/test_signal_market.py` | +28 −13 | L182-187, L193-196, L198, L243, L255, L272-280, L285-289, L402 |
| modified | `tests/test_signal_market_sources.py` | +13 −6 | L37, L41, L108-110, L115-118, L253, L259, L261, L267 |
| modified | `tests/test_signal_migration_12_and_policy.py` | +2 −2 | L99-100 |
| added | `tests/test_signal_s1_4_regulators_market.py` | +354 −0 | L1-354 |
| added | `tests/test_signal_s1_5a_gate_websearch_recover.py` | +463 −0 | L1-463 |
| modified | `tests/test_signal_store.py` | +4 −4 | L158, L347-348, L405 |
| added | `tests/test_signal_vendor_email_revocation.py` | +26 −0 | L1-26 |
| added | `tests/test_watchlist_preset_edit.py` | +81 −0 | L1-81 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| added | `web/src/pages/signal/BriefingComposer.tsx` | +365 −0 | L1-365 |
| added | `web/src/pages/signal/BriefingRunView.tsx` | +218 −0 | L1-218 |
| added | `web/src/pages/signal/BriefingsPage.tsx` | +420 −0 | L1-420 |
| modified | `web/src/pages/signal/FeedControls.tsx` | +114 −0 | L5, L9-42, L116-120, L128-132, L187-255 |
| modified | `web/src/pages/signal/FeedPage.tsx` | +461 −36 | L1-12, L18-26, L29, L147-170, L172-178, L181, L240, L248, L266-273, L282, L289, L303, L347-352, L354-355, L386-388, L391, L400, L403-404, L406, L410-480, L488-493, removed after L499, L502-615, L618-640, L649-728, L730-744, L748-777, L895, L915-916, L922-928, L930-932, L946, L959, L965-969, L973, L975-976, L982, L986, L993, L1002, L1007-1018 |
| modified | `web/src/pages/signal/FeedStates.tsx` | +2 −2 | L44, L62 |
| modified | `web/src/pages/signal/SignalFrame.tsx` | +13 −2 | L12, L33, L59, L345-352, L419-420 |
| modified | `web/src/pages/signal/SignalPage.tsx` | +16 −4 | L34, L48, L219, L257, L298, L378-382, L519-522, L536, L538 |
| modified | `web/src/pages/signal/StoryCard.tsx` | +20 −5 | L32, L53, L70, L89-93, L119, L365-374, L406 |
| modified | `web/src/pages/signal/actions.ts` | +4 −0 | L12-13, L46-47 |
| added | `web/src/pages/signal/briefing-lifecycle.test.tsx` | +93 −0 | L1-93 |
| added | `web/src/pages/signal/briefingsApi.ts` | +173 −0 | L1-173 |
| modified | `web/src/pages/signal/choices.ts` | +4 −3 | L7-8, L48, L53 |
| modified | `web/src/pages/signal/frame.test.tsx` | +3 −2 | L57, L341, L350 |
| modified | `web/src/pages/signal/issuers-slice.test.ts` | +4 −4 | L404, L411, L418, L425 |
| added | `web/src/pages/signal/live/filtered-feed-actions.test.tsx` | +244 −0 | L1-244 |
| modified | `web/src/pages/signal/live/screens.test.tsx` | +2 −0 | L55-56 |
| modified | `web/src/pages/signal/live/service.ts` | +229 −1 | L7, L97-324 |
| modified | `web/src/pages/signal/live/useLiveSignal.ts` | +11 −1 | L104-105, L149, L160-167 |
| modified | `web/src/pages/signal/parts/MarketTable.tsx` | +9 −5 | L25, L154-155, L170-175 |
| modified | `web/src/pages/signal/routes.tsx` | +6 −0 | L21-26 |
| added | `web/src/pages/signal/s1-6b-signal-ui.test.tsx` | +945 −0 | L1-945 |
| modified | `web/src/pages/signal/slice.ts` | +41 −19 | L58, L304-305, L388, L543-544, L560, L563, L576, L602-618, L620, removed after L646, L650, L667, L1239-1240, L1353, L1922-1930 |
| modified | `web/test-fixtures/signal-scenes.json` | +1 −0 | L3876 |
