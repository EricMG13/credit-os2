-- K3.17 registry seed (PLAN.md rev 5, T1a item 7, P3R2-01, P3R3-01). Hand-written.
-- cohort key = sha256 of k317_cohort_builder.json bytes
--   (ff115ad4faca106c8998aab1cc3c7ff2e4fe04a8baa7b2649e33460a0375ff04), which is
--   json.dumps(cohort, sort_keys=True) for the builder cohort (cohort_key at dev_route.py 139).
INSERT INTO active_routes(cohort, cohort_json, model, effort, policy_epoch, updated,
                          canary_model, canary_effort, canary_limit, canary_remaining,
                          canary_decision_id)
VALUES ('ff115ad4faca106c8998aab1cc3c7ff2e4fe04a8baa7b2649e33460a0375ff04',
        '{"client":"codex","environment":"local","role":"builder","task_family":"k317","risk":"low","policy_epoch":"fg3-k317","scoring_protocol":"test"}',
        'gpt-6-luna', 'medium', 'fg3-k317', 1765500000,
        'gpt-6.2-sol', 'high', 5, 5, 'D-k317-canary');
INSERT INTO route_events(decision_id, cohort, action, previous, selected, reason, created)
VALUES ('D-k317-luna_with_sol_canary', 'ff115ad4faca106c8998aab1cc3c7ff2e4fe04a8baa7b2649e33460a0375ff04', 'owner-override', NULL,
        '{"model":"gpt-6-luna","effort":"medium"}', 'seeded incumbent', 1765500000);
INSERT INTO route_events(decision_id, cohort, action, previous, selected, reason, created)
VALUES ('D-k317-canary', 'ff115ad4faca106c8998aab1cc3c7ff2e4fe04a8baa7b2649e33460a0375ff04', 'canary-start',
        '{"effort": "medium", "model": "gpt-6-luna"}', '{"model":"gpt-6.2-sol","effort":"high"}',
        'trial_sha256:0000000000000000000000000000000000000000000000000000000000000000',
        1765500001);
