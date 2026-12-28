-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Registry rows; same file as the ledger (shared coordinator ledger, dev_observe.py:600-602).
-- Apply AFTER tools.dev_route.connect_registry(path).
-- K3.11 (d): same-model reselection. O1 Sol high (attempt att-d1), override O2 to Luna,
-- canary-start, then promote P1 back to Sol high (attempt att-d2). P1 current.
INSERT INTO route_events VALUES('K311D-O0','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override',NULL,'{"model":"gpt-6-luna","effort":"medium"}','initial Luna',1700000001);
INSERT INTO route_events VALUES('K311D-O1','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override','{"effort": "medium", "model": "gpt-6-luna"}','{"model":"gpt-6.2-sol","effort":"high"}','owner selected Sol high',1700000002);
INSERT INTO route_events VALUES('K311D-O2','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override','{"effort": "high", "model": "gpt-6.2-sol"}','{"model":"gpt-6-luna","effort":"medium"}','owner returned to Luna',1700000003);
INSERT INTO route_events VALUES('K311D-C','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','canary-start','{"effort": "medium", "model": "gpt-6-luna"}','{"model":"gpt-6.2-sol","effort":"high"}','trial_sha256:seeded',1700000004);
INSERT INTO route_events VALUES('K311D-P1','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','promote','{"effort": "medium", "model": "gpt-6-luna"}','{"model":"gpt-6.2-sol","effort":"high"}','trial_sha256:seeded',1700000005);
INSERT INTO active_routes VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','{"client":"codex","environment":"local","role":"builder","task_family":"parser-fixes","risk":"low","policy_epoch":"1","scoring_protocol":"frozen-oracle-1"}','gpt-6.2-sol','high','1',1700000005,NULL,NULL,0,0,NULL);
