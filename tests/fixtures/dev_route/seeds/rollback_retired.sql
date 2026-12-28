-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Apply with executescript AFTER tools.dev_route.connect_registry(path) has created the schema.
-- Rows are seeded because the new admission refuses to write them. Route text forms copy what
-- the code writes: selected = Route.model_dump_json() (compact, model first, dev_route.py:330);
-- previous = json.dumps(route, sort_keys=True) (dev_route.py:207-210). Cohort key = sha256 of
-- json.dumps(cohort, sort_keys=True) for the builder cohort in ../inputs/cohort_builder.json.
-- K3.9: builder cohort on codex; owner-override to gpt-6.2-astra medium, then to gpt-6.2-sol
-- high whose previous is the Astra route. Current route: Sol high, decision K39-O2.
INSERT INTO route_events VALUES('K39-O1','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override',NULL,
  '{"model":"gpt-6.2-astra","effort":"medium"}','historical retired route',1700000001);
INSERT INTO route_events VALUES('K39-O2','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override',
  '{"effort": "medium", "model": "gpt-6.2-astra"}','{"model":"gpt-6.2-sol","effort":"high"}',
  'owner selected Sol high',1700000002);
INSERT INTO active_routes VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','{"client":"codex","environment":"local","role":"builder","task_family":"parser-fixes","risk":"low","policy_epoch":"1","scoring_protocol":"frozen-oracle-1"}','gpt-6.2-sol','high','1',1700000002,
  NULL,NULL,0,0,NULL);
