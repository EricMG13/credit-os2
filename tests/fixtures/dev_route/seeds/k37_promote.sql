-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Apply with executescript AFTER tools.dev_route.connect_registry(path) has created the schema.
-- Rows are seeded because the new admission refuses to write them. Route text forms copy what
-- the code writes: selected = Route.model_dump_json() (compact, model first, dev_route.py:330);
-- previous = json.dumps(route, sort_keys=True) (dev_route.py:207-210). Cohort key = sha256 of
-- json.dumps(cohort, sort_keys=True) for the builder cohort in ../inputs/cohort_builder.json.
-- K3.7 (ii) promotion: current Luna medium; canary K37-C of gpt-6.2-astra medium (seeded, the
-- new code refuses to start it) with all 5 slots claimed by run-1 attempt-canary-0..4.
-- canary_claims.attempt_id = json.dumps([run, attempt], separators=(",",":")) (dev_route.py:256).
-- canary_claims.route = Route.model_dump_json().
INSERT INTO route_events VALUES('K37-O0','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override',NULL,
  '{"model":"gpt-6-luna","effort":"medium"}','initial Luna',1700000001);
INSERT INTO route_events VALUES('K37-C','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','canary-start',
  '{"effort": "medium", "model": "gpt-6-luna"}','{"model":"gpt-6.2-astra","effort":"medium"}',
  'trial_sha256:seeded',1700000002);
INSERT INTO active_routes VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','{"client":"codex","environment":"local","role":"builder","task_family":"parser-fixes","risk":"low","policy_epoch":"1","scoring_protocol":"frozen-oracle-1"}','gpt-6-luna','medium','1',1700000002,
  'gpt-6.2-astra','medium',5,0,'K37-C');
INSERT INTO canary_claims VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','["run-1","attempt-canary-0"]','{"model":"gpt-6.2-astra","effort":"medium"}','K37-C');
INSERT INTO canary_claims VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','["run-1","attempt-canary-1"]','{"model":"gpt-6.2-astra","effort":"medium"}','K37-C');
INSERT INTO canary_claims VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','["run-1","attempt-canary-2"]','{"model":"gpt-6.2-astra","effort":"medium"}','K37-C');
INSERT INTO canary_claims VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','["run-1","attempt-canary-3"]','{"model":"gpt-6.2-astra","effort":"medium"}','K37-C');
INSERT INTO canary_claims VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','["run-1","attempt-canary-4"]','{"model":"gpt-6.2-astra","effort":"medium"}','K37-C');
