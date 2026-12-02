## Summary

Quality pass of the T1 dev-tools section (swarm loop sweep, 2 Dec 2026). The sweep registered 40 findings (`docs/sweeps/swarm-loop/runs/2026-12-02/T1/register.md`) and fixed 7 rows: all 4 High rows and 3 of the Medium rows.

- **T1-Q01 (High):** `settle` refuses while an attempt has unaccounted metered requests, and refuses an actual below the accounted metered spend. `recover` lists such an attempt as awaiting.
- **T1-Q02 (Medium):** `set-budget` refuses a run or project cap below committed spend. The committed-spend formula is shared with the capacity check.
- **T1-Q03 (Medium):** budget and deadline can change more than once. Later changes get numbered event ids, and an unchanged request is a replay that writes nothing.
- **T1-Q04 (Medium):** the gateway's non-Sol input bound now counts the whole forwarded request.
- **T1-Q26, Q27, Q28 (High, test-only):** new tests for the ledger, gateway and meter guards, which kill 8, 7 and 7 probe mutations.

Base `930f567249b07567f03f48ef0c69762736ffe98c`. Size: 787 changed lines (RUN excluded).

## Checklist

- [ ] `tools/dev_ledger.py` `settle_run`: refuses with unaccounted metered requests and with an actual below accounted spend; rolls back on refusal
- [ ] `tools/dev_ledger.py` `recover_run`: lists an attempt with unaccounted metered requests as awaiting
- [ ] `tools/dev_ledger.py` `set_budget`: refuses caps below committed spend (run and project); lowering to or above committed is still allowed
- [ ] `tools/dev_ledger.py` `committed_spend` / `capacity_available`: same formula, unchanged capacity results
- [ ] `tools/dev_ledger.py` budget and deadline change events: first id unchanged, later ids `:n`, unchanged request writes nothing
- [ ] `tools/dev_meter_gateway.py` input bound: whole forwarded body on both branches; boundary 409 admitted / 410 refused in the framing test
- [ ] New tests `tests/test_sweep_t1_{settle_metered,budget_deadline,gateway_input_bound,ledger_guards,gateway_guards,meter_guards}.py` pass and fail on the parent where stated
- [ ] Existing ledgers: no schema change; existing `budget:{run}` / `deadline:{run}` events still read
- [ ] Owner decision on T1-Q01's no-exit settle (owner-entered actual with reason, or charge at `max_cost`)

## Gates

See `docs/sweeps/swarm-loop/runs/2026-12-02/T1/report.md` (Gates on the final tree): section tests, the code, imports and security gates, the repo rules, the six fast-suite shards and the empty protected diff.

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update` and the pre-merge review (`mx-architect`), all run later by the coordinator; the `/ship` code review and `/security-review` (the diff touches money code); gitleaks (not installed in the sweep image); no confirm round on the final tree; browser and Impeccable checks (no analyst-visible change).
