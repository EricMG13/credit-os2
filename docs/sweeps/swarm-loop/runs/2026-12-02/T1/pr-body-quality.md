## Summary

Quality pass of the T1 dev-tools section (swarm loop sweep, 2 Dec 2026). The sweep registered 40 findings (`docs/sweeps/swarm-loop/runs/2026-12-02/T1/register.md`) and fixed 12 rows: all 4 High rows and the 8 Medium rows that are not owner decisions (5 of them after the owner raised the per-kind size cap to 1,200 lines on 2026-12-03).

- **T1-Q01 (High):** `settle` refuses while an attempt has unaccounted metered requests, and refuses an actual below the accounted metered spend. `recover` lists such an attempt as awaiting.
- **T1-Q02 (Medium):** `set-budget` refuses a run or project cap below committed spend. The committed-spend formula is shared with the capacity check.
- **T1-Q03 (Medium):** budget and deadline can change more than once. Later changes get numbered event ids, and an unchanged request is a replay that writes nothing.
- **T1-Q04 (Medium):** the gateway's non-Sol input bound now counts the whole forwarded request.
- **T1-Q26, Q27, Q28 (High, test-only):** new tests for the ledger, gateway and meter guards, which kill 8, 7 and 7 probe mutations.
- **T1-Q35 (Medium):** after a plain pause and resume, an attempt launched before the pause can be preserved by a redirect with `revalidated_attempts` and then accepted; a pause or resume that carries `supersedes` or `choice` still supersedes earlier work.
- **T1-Q36 (Medium):** `export-trial` and the observer hash the same canonical trial bytes, so evidence applied manually is recognised; rows written before the fix (no trailing newline) are still recognised.
- **T1-Q37 (Medium):** with all five canary slots holding outcomes, a failed, timed-out or late attempt returns `restore-incumbent` instead of holding forever; fewer than five still holds.
- **T1-Q29, Q30 (Medium, test-only):** tests for the dashboard handler (Host and path-prefix guards, four security headers) and the route trial-gate thresholds and owner reason; 6/6 and 6/6 mutations killed.

Base `930f567249b07567f03f48ef0c69762736ffe98c`. Size: 1,182 changed lines (RUN and lockfiles excluded; cap 1,200 per the owner ruling of 2026-12-03).

## Checklist

- [ ] `tools/dev_ledger.py` `settle_run`: refuses with unaccounted metered requests and with an actual below accounted spend; rolls back on refusal
- [ ] `tools/dev_ledger.py` `recover_run`: lists an attempt with unaccounted metered requests as awaiting
- [ ] `tools/dev_ledger.py` `set_budget`: refuses caps below committed spend (run and project); lowering to or above committed is still allowed
- [ ] `tools/dev_ledger.py` `committed_spend` / `capacity_available`: same formula, unchanged capacity results
- [ ] `tools/dev_ledger.py` budget and deadline change events: first id unchanged, later ids `:n`, unchanged request writes nothing
- [ ] `tools/dev_meter_gateway.py` input bound: whole forwarded body on both branches; boundary 409 admitted / 410 refused in the framing test
- [ ] `tools/dev_ledger.py` revalidation: a plain pause/resume (no `supersedes`/`choice`) is transparent; any other decision, or a pause/resume carrying either key, supersedes; accept without revalidation is still refused
- [ ] `tools/dev_observe.py` `trial_artifact_bytes`: export and observer hash the same bytes; legacy no-newline rows still recognised; `trial.json` and manifest format unchanged
- [ ] `tools/dev_route.py` `assess_canary`: five outcomes with a failed, gate-failed or past-deadline attempt -> `restore-incumbent`; four -> hold; deadline 100 eligible, 101 restore
- [ ] Consumers of `restore-incumbent` (`apply_trial` -> `restore_trial`, observer rollback) handle the new trigger once
- [ ] New tests `tests/test_sweep_t1_{settle_metered,budget_deadline,gateway_input_bound,ledger_guards,gateway_guards,meter_guards,pause_resume,export_digest,canary_failure,dashboard_handler,route_gates}.py` pass and fail on the parent where stated
- [ ] Existing ledgers: no schema change; existing `budget:{run}` / `deadline:{run}` events still read
- [ ] Owner decision on T1-Q01's no-exit settle (owner-entered actual with reason, or charge at `max_cost`)

## Gates

See `docs/sweeps/swarm-loop/runs/2026-12-02/T1/report.md` (Gates on the final tree): section tests, the code, imports and security gates, the repo rules, the six fast-suite shards and the empty protected diff.

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update` and the pre-merge review (`mx-architect`), all run later by the coordinator; the `/ship` code review and `/security-review` (the diff touches money code); gitleaks (not installed in the sweep image); no confirm round on the final tree; the six fast-suite shards ran one commit before the final tree (T1-Q35 round 1 covered by section tests and gates); T1-Q29 and T1-Q30 expectations that are code-only; browser and Impeccable checks (no analyst-visible change).
