-- K3.17 registry seed (PLAN.md rev 5, T1a item 7, P3R2-01, P3R3-01). Hand-written.
-- cohort key = sha256 of k317_cohort_builder.json bytes
--   (ff115ad4faca106c8998aab1cc3c7ff2e4fe04a8baa7b2649e33460a0375ff04), which is
--   json.dumps(cohort, sort_keys=True) for the builder cohort (cohort_key at dev_route.py 139).
INSERT INTO active_routes(cohort, cohort_json, model, effort, policy_epoch, updated,
                          canary_model, canary_effort, canary_limit, canary_remaining,
                          canary_decision_id)
VALUES ('ff115ad4faca106c8998aab1cc3c7ff2e4fe04a8baa7b2649e33460a0375ff04',
        '{"client":"codex","environment":"local","role":"builder","task_family":"k317","risk":"low","policy_epoch":"fg3-k317","scoring_protocol":"test"}',
        'gpt-6.3-astra', 'high', 'fg3-k317', 1765500000,
        NULL, NULL, 0, 0, NULL);
INSERT INTO route_events(decision_id, cohort, action, previous, selected, reason, created)
VALUES ('D-k317-astra63_high', 'ff115ad4faca106c8998aab1cc3c7ff2e4fe04a8baa7b2649e33460a0375ff04', 'owner-override', NULL,
        '{"model":"gpt-6.3-astra","effort":"high"}', 'seeded incumbent', 1765500000);
