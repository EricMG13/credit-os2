-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Apply with executescript AFTER tools.dev_route.connect_registry(path) has created the schema.
-- Seeded because T1b admission refuses to write these rows through owner_route/override.
-- K3.6b: replaces the owner_route registration for cross_ctx (attempt a-cross, task family
-- gemini-task, client codex) in test_multi_client_dispatch_admits_codex_route_and_rejects_gemini_route
-- (tests/test_dev_dispatch.py:472). Route gemini-4-neon high under a codex builder cohort,
-- decision D-a-cross, reason "route". The codex-task and claude cohorts keep owner_route with the
-- Codex route moved to gpt-6-luna medium.
INSERT INTO route_events VALUES('D-a-cross','d51839a102d419811ecf656ce6ab26949d05d8c371b9b72c24c697fc5bcc9222','owner-override',NULL,
  '{"model":"gemini-4-neon","effort":"high"}','route',1700000001);
INSERT INTO active_routes VALUES('d51839a102d419811ecf656ce6ab26949d05d8c371b9b72c24c697fc5bcc9222',
  '{"client":"codex","environment":"local","role":"builder","task_family":"gemini-task","risk":"low","policy_epoch":"1","scoring_protocol":"test"}',
  'gemini-4-neon','high','1',1700000001,NULL,NULL,0,0,NULL);
