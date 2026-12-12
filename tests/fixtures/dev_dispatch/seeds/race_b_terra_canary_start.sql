-- Answer key, plan factory-gaps-p3 T2 (reviewer-built; the builder does not edit).
-- Apply with executescript AFTER the registry schema exists (tools.dev_route.connect_registry or
-- ensure_registry_schema). Named columns. Text forms copy what the code writes: selected is
-- Route.model_dump_json() (compact, model first); previous is json.dumps(route, sort_keys=True).
-- The cohort column holds the stdlib sha256 of json.dumps(cohort, sort_keys=True) for
-- ../inputs/cohort_builder.json or ../inputs/cohort_reviewer.json (values listed in KEYS-t2.md).
-- K7.9 supplementary race (T2 item 3, pending-admission comparison): applied on a SECOND
-- connection on top of b_luna.sql, after prepare_dispatch returned and before admission. Starts a
-- gpt-6.1-terra medium canary T2-B-RACE-TC over the Luna incumbent. Terra medium is an admissible
-- untiered writer route, so only the widened comparison can refuse this launch.
INSERT INTO route_events(decision_id, cohort, action, previous, selected, reason, created)
VALUES ('T2-B-RACE-TC', 'cdf0f0de68e4c9c6e9b0398f7a4fd57c940c7b4d5a8c3feff1a454683bef4d0f', 'canary-start',
        '{"effort": "medium", "model": "gpt-6-luna"}', '{"model":"gpt-6.1-terra","effort":"medium"}',
        'trial_sha256:seeded', 1700000003);
UPDATE active_routes
   SET canary_model = 'gpt-6.1-terra', canary_effort = 'medium', canary_limit = 5,
       canary_remaining = 5, canary_decision_id = 'T2-B-RACE-TC', updated = 1700000003
 WHERE cohort = 'cdf0f0de68e4c9c6e9b0398f7a4fd57c940c7b4d5a8c3feff1a454683bef4d0f';
