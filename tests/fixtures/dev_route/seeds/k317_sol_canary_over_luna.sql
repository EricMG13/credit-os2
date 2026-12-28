-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Apply with executescript AFTER tools.dev_route.connect_registry(path) has created the schema.
-- Seeded because T1b admission refuses to write these rows through owner_route/override.
-- K3.17 (T1b part): builder cohort k317, incumbent gpt-6-luna medium (K317-L) with a pending
-- gpt-6.2-sol high canary K317-C, 5 slots, none claimed.
INSERT INTO route_events VALUES('K317-L','7cdcf6b1ec70a280a31751016eb48b3a1fcb463ed4535a29c9e05c81fe2cf536','owner-override',NULL,
  '{"model":"gpt-6-luna","effort":"medium"}','Luna incumbent',1700000001);
INSERT INTO route_events VALUES('K317-C','7cdcf6b1ec70a280a31751016eb48b3a1fcb463ed4535a29c9e05c81fe2cf536','canary-start',
  '{"effort": "medium", "model": "gpt-6-luna"}','{"model":"gpt-6.2-sol","effort":"high"}',
  'trial_sha256:seeded',1700000002);
INSERT INTO active_routes VALUES('7cdcf6b1ec70a280a31751016eb48b3a1fcb463ed4535a29c9e05c81fe2cf536','{"client":"codex","environment":"local","role":"builder","task_family":"k317","risk":"low","policy_epoch":"1","scoring_protocol":"test"}','gpt-6-luna','medium','1',1700000002,
  'gpt-6.2-sol','high',5,5,'K317-C');
