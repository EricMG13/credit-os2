-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Apply with executescript AFTER tools.dev_route.connect_registry(path) has created the schema.
-- Rows are seeded because the new admission refuses to write them. Route text forms copy what
-- the code writes: selected = Route.model_dump_json() (compact, model first, dev_route.py:330);
-- previous = json.dumps(route, sort_keys=True) (dev_route.py:207-210). Cohort key = sha256 of
-- json.dumps(cohort, sort_keys=True) for the builder cohort in ../inputs/cohort_builder.json.
-- K3.14: Sol high incumbent (K314-S1) with a pending seeded gpt-6.3-astra high canary K314-C.
INSERT INTO route_events VALUES('K314-S1','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override',NULL,
  '{"model":"gpt-6.2-sol","effort":"high"}','owner selected Sol high',1700000001);
INSERT INTO route_events VALUES('K314-C','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','canary-start',
  '{"effort": "high", "model": "gpt-6.2-sol"}','{"model":"gpt-6.3-astra","effort":"high"}',
  'trial_sha256:seeded',1700000002);
INSERT INTO active_routes VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','{"client":"codex","environment":"local","role":"builder","task_family":"parser-fixes","risk":"low","policy_epoch":"1","scoring_protocol":"frozen-oracle-1"}','gpt-6.2-sol','high','1',1700000002,
  'gpt-6.3-astra','high',5,5,'K314-C');
