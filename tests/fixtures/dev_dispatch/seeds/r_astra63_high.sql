-- Answer key, plan factory-gaps-p3 T2 (reviewer-built; the builder does not edit).
-- Apply with executescript AFTER the registry schema exists (tools.dev_route.connect_registry or
-- ensure_registry_schema). Named columns. Text forms copy what the code writes: selected is
-- Route.model_dump_json() (compact, model first); previous is json.dumps(route, sort_keys=True).
-- The cohort column holds the stdlib sha256 of json.dumps(cohort, sort_keys=True) for
-- ../inputs/cohort_builder.json or ../inputs/cohort_reviewer.json (values listed in KEYS-t2.md).
-- K7.10: reviewer cohort, incumbent gpt-6.3-astra high (T2-R-ASTRA), no canary.
INSERT INTO route_events(decision_id, cohort, action, previous, selected, reason, created)
VALUES ('T2-R-ASTRA', 'e1adf1d4382addf79e2153afdf2623966c191e61c66d3cb48d6fb502f16327f7', 'owner-override', NULL,
        '{"model":"gpt-6.3-astra","effort":"high"}', 'seeded Astra reviewer', 1700000001);
INSERT INTO active_routes(cohort, cohort_json, model, effort, policy_epoch, updated,
                          canary_model, canary_effort, canary_limit, canary_remaining,
                          canary_decision_id)
VALUES ('e1adf1d4382addf79e2153afdf2623966c191e61c66d3cb48d6fb502f16327f7', '{"client":"codex","environment":"local","role":"reviewer","task_family":"t2-dispatch","risk":"low","policy_epoch":"1","scoring_protocol":"test"}', 'gpt-6.3-astra', 'high', '1', 1700000001, NULL, NULL, 0, 0, NULL);
