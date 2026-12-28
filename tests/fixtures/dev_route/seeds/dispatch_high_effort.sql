-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Apply with executescript AFTER tools.dev_route.connect_registry(path) has created the schema.
-- Seeded because T1b admission refuses to write these rows through owner_route/override.
-- K3.6b: replaces owner_route(...) at tests/test_dev_dispatch.py:406 in
-- test_existing_high_effort_route_cannot_reserve_worker. Cohort smoke/legacy/test; route
-- gpt-6.2-astra xhigh, decision D-OLD, reason "previous approval" (the same values the call wrote).
INSERT INTO route_events VALUES('D-OLD','ffdbddbefabb68f06c3d423ad4c732581701b4ffe800182019923fdb40b452fa','owner-override',NULL,
  '{"model":"gpt-6.2-astra","effort":"xhigh"}','previous approval',1700000001);
INSERT INTO active_routes VALUES('ffdbddbefabb68f06c3d423ad4c732581701b4ffe800182019923fdb40b452fa',
  '{"client":"codex","environment":"local","role":"builder","task_family":"smoke","risk":"low","policy_epoch":"legacy","scoring_protocol":"test"}',
  'gpt-6.2-astra','xhigh','legacy',1700000001,NULL,NULL,0,0,NULL);
