# Changes for the work PC

From `7315e01e0d83` (the version the work PC last adapted) to `9250fab54632` (2026-12-12T11:00:04Z). 170 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `ab3ac50ed` 2026-12-12 docs(work-pc): change pack for 7315e01e0
- `9250fab54` 2026-12-12 Factory gaps P3 C1: current route admission, attempt roles, decision-bound escapes (Merge pull request #610 from EricMG13/claude/fg3-c1-route-rules)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.gitleaks.toml` | +12 −4 | L1-3, L7, L15-22 |
| modified | `VERIFICATION.md` | +25 −18 | L7-31, removed after L961 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/superpowers/gpt-pilot-launch.md` | +1 −1 | L25 |
| modified | `docs/superpowers/plans/2026-11-27-dev-coordinator.md` | +1 −1 | L87 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/fixtures/dev_ledger/k312_policy_row.sql` | +4 −0 | L1-4 |
| added | `tests/fixtures/dev_ledger/k312_seed.sql` | +30 −0 | L1-30 |
| added | `tests/fixtures/dev_ledger/k313_metered_astra62_medium.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k313_metered_astra63_high.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k313_metered_fable_low.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k313_metered_sol_high.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k313_metered_sol_ultrafast_high.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k313_seed_historical.sql` | +13 −0 | L1-13 |
| added | `tests/fixtures/dev_ledger/k317_cohort_builder.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k317_cohort_reviewer.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k317_policy.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k317_registry_astra63_high.sql` | +14 −0 | L1-14 |
| added | `tests/fixtures/dev_ledger/k317_registry_luna_medium.sql` | +14 −0 | L1-14 |
| added | `tests/fixtures/dev_ledger/k317_registry_luna_with_sol_canary.sql` | +19 −0 | L1-19 |
| added | `tests/fixtures/dev_ledger/k317_registry_sol_high.sql` | +14 −0 | L1-14 |
| added | `tests/fixtures/dev_ledger/k35_admission_cases.json` | +350 −0 | L1-350 |
| added | `tests/fixtures/dev_ledger/k35_policy_astra62_medium.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k35_policy_astra63_medium_high.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k35_policy_sol_high_default.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k35_policy_sol_high_fast.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k35_policy_sol_high_ultrafast.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k35_policy_sol_high_untiered.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_bad_epoch_list.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_bad_epoch_null.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_bad_previous_object.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_bad_ruling_empty.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_bad_ruling_number.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_bad_selected_five_parts.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_bad_selected_form.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_bad_sha_nonhex.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_bad_sha_short.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_bad_sha_upper.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_pause.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_redirect.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_resume.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_switch_complete.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_switch_epoch_int_tier.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_switch_missing_policy_sha256.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_switch_names_w1.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_ledger/k38_switch_names_w2.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/events/empty.jsonl` | +0 −0 | — |
| added | `tests/fixtures/dev_route/events/k311_a.jsonl` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/events/k311_b.jsonl` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/events/k311_c.jsonl` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/events/k311_d1.jsonl` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/events/k311_d2.jsonl` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/events/k311_e.jsonl` | +4 −0 | L1-4 |
| added | `tests/fixtures/dev_route/events/k319_a.jsonl` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/events/k319_a2_default_first_review.jsonl` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/events/k319_b.jsonl` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/events/k319_c1.jsonl` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/events/k319_c2.jsonl` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/events/k37_observation.jsonl` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/esc-a.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/esc-b.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/esc-c.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/esc-d1.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/esc-d2.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/esc-e-altered.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/esc-e-nolaunch.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/esc-e-nomerge.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/esc-e.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/fu-a.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/fu-a2.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/fu-b.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/fu-c1.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/fu-c2.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/evidence/obs-k37.txt` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/expected/k311_b_rollback.json` | +36 −0 | L1-36 |
| added | `tests/fixtures/dev_route/expected/k311_d2_rollback.json` | +37 −0 | L1-37 |
| added | `tests/fixtures/dev_route/expected/k319_c2_cancel.json` | +33 −0 | L1-33 |
| added | `tests/fixtures/dev_route/expected/k320_d_own_canary.json` | +40 −0 | L1-40 |
| added | `tests/fixtures/dev_route/expected/k39_rollback_positive.json` | +33 −0 | L1-33 |
| added | `tests/fixtures/dev_route/expected/notice_ids.json` | +29 −0 | L1-29 |
| added | `tests/fixtures/dev_route/inputs/cohort_builder.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/cohort_k317_builder.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/cohort_k317_reviewer.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/cohort_reviewer.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_astra62_high.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_astra62_medium.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_astra63_high.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_astra63_medium.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_astra63_xhigh.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_fable_low.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_luna62_medium.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_luna_medium.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_policy_astra62_sol.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_policy_luna_astra62.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_policy_luna_sol.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_sol_high.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/inputs/route_terra_medium.json` | +1 −0 | L1 |
| added | `tests/fixtures/dev_route/seeds/dispatch_cross_client.sql` | +13 −0 | L1-13 |
| added | `tests/fixtures/dev_route/seeds/dispatch_high_effort.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/k311_a_ledger.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/k311_a_registry.sql` | +7 −0 | L1-7 |
| added | `tests/fixtures/dev_route/seeds/k311_b_ledger.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/k311_b_registry.sql` | +8 −0 | L1-8 |
| added | `tests/fixtures/dev_route/seeds/k311_c_ledger.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/k311_c_registry.sql` | +8 −0 | L1-8 |
| added | `tests/fixtures/dev_route/seeds/k311_d1_ledger.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/k311_d2_ledger.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/k311_d_registry.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/k311_e_ledger.sql` | +26 −0 | L1-26 |
| added | `tests/fixtures/dev_route/seeds/k311_e_registry.sql` | +8 −0 | L1-8 |
| added | `tests/fixtures/dev_route/seeds/k314_astra_canary.sql` | +14 −0 | L1-14 |
| added | `tests/fixtures/dev_route/seeds/k314_retired_incumbent.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/k314_sol.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/k317_astra63_builder.sql` | +8 −0 | L1-8 |
| added | `tests/fixtures/dev_route/seeds/k317_sol_canary_over_luna.sql` | +12 −0 | L1-12 |
| added | `tests/fixtures/dev_route/seeds/k317_sol_incumbent.sql` | +9 −0 | L1-9 |
| added | `tests/fixtures/dev_route/seeds/k319_a_ledger.sql` | +6 −0 | L1-6 |
| added | `tests/fixtures/dev_route/seeds/k319_b_ledger.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/k319_c1_ledger.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/k319_c2_ledger.sql` | +6 −0 | L1-6 |
| added | `tests/fixtures/dev_route/seeds/k319_registry.sql` | +7 −0 | L1-7 |
| added | `tests/fixtures/dev_route/seeds/k320_a_promoted.sql` | +17 −0 | L1-17 |
| added | `tests/fixtures/dev_route/seeds/k320_b_owner.sql` | +14 −0 | L1-14 |
| added | `tests/fixtures/dev_route/seeds/k320_c_other_canary.sql` | +15 −0 | L1-15 |
| added | `tests/fixtures/dev_route/seeds/k320_d_own_canary.sql` | +16 −0 | L1-16 |
| added | `tests/fixtures/dev_route/seeds/k320obs_a_promoted.sql` | +8 −0 | L1-8 |
| added | `tests/fixtures/dev_route/seeds/k320obs_b_owner.sql` | +7 −0 | L1-7 |
| added | `tests/fixtures/dev_route/seeds/k320obs_c_other_canary.sql` | +7 −0 | L1-7 |
| added | `tests/fixtures/dev_route/seeds/k320obs_d_own_canary.sql` | +7 −0 | L1-7 |
| added | `tests/fixtures/dev_route/seeds/k37_ledger.sql` | +8 −0 | L1-8 |
| added | `tests/fixtures/dev_route/seeds/k37_promote.sql` | +22 −0 | L1-22 |
| added | `tests/fixtures/dev_route/seeds/k37_rollback.sql` | +15 −0 | L1-15 |
| added | `tests/fixtures/dev_route/seeds/k37_start.sql` | +11 −0 | L1-11 |
| added | `tests/fixtures/dev_route/seeds/ledger_policy_astra62_sol.sql` | +9 −0 | L1-9 |
| added | `tests/fixtures/dev_route/seeds/ledger_policy_luna_astra62.sql` | +9 −0 | L1-9 |
| added | `tests/fixtures/dev_route/seeds/ledger_policy_luna_sol.sql` | +9 −0 | L1-9 |
| added | `tests/fixtures/dev_route/seeds/rollback_positive.sql` | +14 −0 | L1-14 |
| added | `tests/fixtures/dev_route/seeds/rollback_retired.sql` | +15 −0 | L1-15 |
| added | `tests/fixtures/dev_route/seeds/rollback_retired_restore.sql` | +17 −0 | L1-17 |
| added | `tests/fixtures/dev_route/snap.py` | +72 −0 | L1-72 |
| added | `tests/fixtures/dev_route/trials/k310_reviewer_start.json` | +579 −0 | L1-579 |
| added | `tests/fixtures/dev_route/trials/k320_restore.json` | +579 −0 | L1-579 |
| added | `tests/fixtures/dev_route/trials/k37_promote.json` | +705 −0 | L1-705 |
| added | `tests/fixtures/dev_route/trials/k37_start.json` | +579 −0 | L1-579 |
| added | `tests/fixtures/dev_route/trials/k39_restore_astra62.json` | +579 −0 | L1-579 |
| added | `tests/fixtures/dev_route/trials/k39_start_astra63.json` | +579 −0 | L1-579 |
| modified | `tests/test_dev_claude_activity.py` | +11 −2 | L21-24, L157-163 |
| modified | `tests/test_dev_dashboard.py` | +8 −2 | L106-112, L168 |
| modified | `tests/test_dev_dispatch.py` | +211 −12 | L4, L10, L13-14, L387, removed after L404, L406-407, L436, L450, L467, L473-479, L525, L533, L582-773 |
| modified | `tests/test_dev_done_gate.py` | +7 −1 | L218-224 |
| modified | `tests/test_dev_ledger.py` | +641 −44 | L30, L34, L43-45, L55-60, L63-68, L74-79, L89-100, L110-115, L122-123, L127, L132-143, L186, L188, L308-309, L326-336, L356-357, L371-376, L411-412, L446-447, L450-454, L457-458, L475-480, L499-500, L518-523, removed after L596, removed after L597, L603-604, L660-674, L681, L685, L690, L692, L701-702, L707-708, L758, L765, L776-1285 |
| modified | `tests/test_dev_meter.py` | +2 −2 | L67, L329 |
| modified | `tests/test_dev_meter_gateway.py` | +66 −30 | L78-79, L111-112, L130-131, L149-150, L200-201, L220-221, L236-237, L253-254, L272-273, L293-294, L311-312, L332-333, L360-361, L396-397, L417-418, L447-448, L477-478, L505-506, L527-528, L558-559, L586-587, L605-606, L646-647, L694-695, L729-730, L749-750, L770-783 |
| modified | `tests/test_dev_observe.py` | +741 −47 | L5-8, L10-11, L17-24, L26, L40-41, L67-69, L163-169, L173, L206, L231-242, L247-248, L271, removed after L281, L484, L489-497, L501-509, L512, L516-519, L630-633, L637, L639-641, L645, L682-689, L691-712, L717-718, L726-727, L748-750, L776-777, L779, L784, L793-794, L801-802, L810-1428 |
| modified | `tests/test_dev_route.py` | +363 −11 | L4-5, L7, L12, L14-15, L146, L169-172, L300-304, L374-720 |
| modified | `tests/test_sweep_integration_low_policy_duplicate_key.py` | +2 −2 | L18-19 |
| modified | `tests/test_sweep_integration_t1_q38.py` | +2 −2 | L17-18 |
| modified | `tests/test_sweep_integration_t1_q41.py` | +1 −1 | L30 |
| modified | `tests/test_sweep_integration_t1_q42.py` | +6 −3 | L39-40, L57-58, L81-82 |
| modified | `tests/test_sweep_t1_budget_deadline.py` | +1 −1 | L30 |
| modified | `tests/test_sweep_t1_charge_held.py` | +3 −3 | L70, L142, L193 |
| modified | `tests/test_sweep_t1_charge_held_inflight.py` | +1 −1 | L69 |
| modified | `tests/test_sweep_t1_gateway_input_bound.py` | +2 −1 | L31-32 |
| modified | `tests/test_sweep_t1_ledger_guards.py` | +9 −1 | L40-48 |
| modified | `tests/test_sweep_t1_meter_guards.py` | +4 −1 | L27-30 |
| modified | `tests/test_sweep_t1_pause_resume.py` | +3 −2 | L17, L62-63 |
| modified | `tests/test_sweep_t1_settle_metered.py` | +5 −3 | L30, L84, L112-114 |

### tools

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tools/dev_dispatch.py` | +11 −2 | L34, L39, L47, L527-528, L533, L631, L655-658 |
| modified | `tools/dev_ledger.py` | +145 −36 | L26, L55-56, L102, L137-167, L301, L317, L333, L336-337, L483-485, L628-631, L635, L642, removed after L643, L647-669, L693-707, L718, L722-726, L728, L730-764, L826, L898-899, L925-926, L1266-1273, L1283, L1310, L1447 |
| modified | `tools/dev_observe.py` | +199 −85 | L22, L26, L28, L30, L35, L181-184, L218-220, L222-232, L234, L237, L245-255, L314-316, L331-332, L340, L357, L373-382, removed after L427, L430-453, removed after L454, L581-589, L599-618, L632-633, L642, L651-654, L658, L673, L675-679, L708, L711-729, L737-742, L745, L748, L752-755, removed after L756, L758-759, L764-766, L770-806, L817-818, L842, L919-920 |
| modified | `tools/dev_route.py` | +119 −42 | L13, L21-25, L39, L124, L144, L152-154, L170, L237-244, L254, L342-360, L377, L400-401, L404, L482-508, L549-550, L557, L570-572, L610, L616, L629-630, L635-655, L657-665, L779-784, L845 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/scripts/dev-dashboard-proof.mjs` | +16 −4 | L31, L78-88, L118-120, L126 |
