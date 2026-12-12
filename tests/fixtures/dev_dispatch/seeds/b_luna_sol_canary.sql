-- Answer key, plan factory-gaps-p3 T2 (reviewer-built; the builder does not edit).
-- Apply with executescript AFTER the registry schema exists (tools.dev_route.connect_registry or
-- ensure_registry_schema). Named columns. Text forms copy what the code writes: selected is
-- Route.model_dump_json() (compact, model first); previous is json.dumps(route, sort_keys=True).
-- The cohort column holds the stdlib sha256 of json.dumps(cohort, sort_keys=True) for
-- ../inputs/cohort_builder.json or ../inputs/cohort_reviewer.json (values listed in KEYS-t2.md).
-- K7.9 / K7.8: builder cohort, incumbent gpt-6-luna medium (T2-B-LUNA) with a pending
-- gpt-6.2-sol high canary T2-B-SC, 5 slots, none claimed.
INSERT INTO route_events(decision_id, cohort, action, previous, selected, reason, created)
VALUES ('T2-B-LUNA', 'cdf0f0de68e4c9c6e9b0398f7a4fd57c940c7b4d5a8c3feff1a454683bef4d0f', 'owner-override', NULL,
        '{"model":"gpt-6-luna","effort":"medium"}', 'seeded Luna incumbent', 1700000001);
INSERT INTO route_events(decision_id, cohort, action, previous, selected, reason, created)
VALUES ('T2-B-SC', 'cdf0f0de68e4c9c6e9b0398f7a4fd57c940c7b4d5a8c3feff1a454683bef4d0f', 'canary-start',
        '{"effort": "medium", "model": "gpt-6-luna"}', '{"model":"gpt-6.2-sol","effort":"high"}',
        'trial_sha256:seeded', 1700000002);
INSERT INTO active_routes(cohort, cohort_json, model, effort, policy_epoch, updated,
                          canary_model, canary_effort, canary_limit, canary_remaining,
                          canary_decision_id)
VALUES ('cdf0f0de68e4c9c6e9b0398f7a4fd57c940c7b4d5a8c3feff1a454683bef4d0f', '{"client":"codex","environment":"local","role":"builder","task_family":"t2-dispatch","risk":"low","policy_epoch":"1","scoring_protocol":"test"}', 'gpt-6-luna', 'medium', '1', 1700000002,
        'gpt-6.2-sol', 'high', 5, 5, 'T2-B-SC');
