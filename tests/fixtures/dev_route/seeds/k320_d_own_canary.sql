-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Apply with executescript AFTER tools.dev_route.connect_registry(path) has created the schema.
-- Rows are seeded because the new admission refuses to write them. Route text forms copy what
-- the code writes: selected = Route.model_dump_json() (compact, model first, dev_route.py:330);
-- previous = json.dumps(route, sort_keys=True) (dev_route.py:207-210). Cohort key = sha256 of
-- json.dumps(cohort, sort_keys=True) for the builder cohort in ../inputs/cohort_builder.json.
-- K3.20 (d) control: incumbent Luna medium current; this trial's own canary K320D-C pending
-- (previous Luna medium, selected gpt-6.2-sol high), 5 slots, none claimed (the trial has no
-- canary reviews, so "every canary review is a claimed attempt" holds vacuously).
-- R-D545: digest computed with stdlib SHA-256 over the bytes of ../trials/k320_start.json.
INSERT INTO route_events VALUES('K320D-O0','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override',NULL,
  '{"model":"gpt-6-luna","effort":"medium"}','initial Luna',1700000001);
INSERT INTO route_events VALUES('K320D-C','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','canary-start',
  '{"effort": "medium", "model": "gpt-6-luna"}','{"model":"gpt-6.2-sol","effort":"high"}',
  'trial_sha256:02c8f8f55f2454c095dacc48809e343583f8584458538c14e6f213a70c2f150a',1700000002);
INSERT INTO active_routes VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','{"client":"codex","environment":"local","role":"builder","task_family":"parser-fixes","risk":"low","policy_epoch":"1","scoring_protocol":"frozen-oracle-1"}','gpt-6-luna','medium','1',1700000002,
  'gpt-6.2-sol','high',5,5,'K320D-C');
INSERT INTO applied_trials (cohort, trial_sha256, decision_id)
  VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','02c8f8f55f2454c095dacc48809e343583f8584458538c14e6f213a70c2f150a','K320D-C');
