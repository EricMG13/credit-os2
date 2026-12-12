-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Apply with executescript AFTER tools.dev_route.connect_registry(path) has created the schema.
-- Seeded because T1b admission refuses to write these rows through owner_route/override.
-- K3.17 (T1b part): builder cohort k317 whose registry row is gpt-6.3-astra high (K317-A).
INSERT INTO route_events VALUES('K317-A','7cdcf6b1ec70a280a31751016eb48b3a1fcb463ed4535a29c9e05c81fe2cf536','owner-override',NULL,
  '{"model":"gpt-6.3-astra","effort":"high"}','seeded Astra builder',1700000001);
INSERT INTO active_routes VALUES('7cdcf6b1ec70a280a31751016eb48b3a1fcb463ed4535a29c9e05c81fe2cf536','{"client":"codex","environment":"local","role":"builder","task_family":"k317","risk":"low","policy_epoch":"1","scoring_protocol":"test"}','gpt-6.3-astra','high','1',1700000001,
  NULL,NULL,0,0,NULL);
