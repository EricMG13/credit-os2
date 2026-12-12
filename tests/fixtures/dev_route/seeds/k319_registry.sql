-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Registry rows; same file as the ledger (shared coordinator ledger, dev_observe.py:600-602).
-- Apply AFTER tools.dev_route.connect_registry(path).
-- K3.19: owner-override K319-O1 to the incumbent Luna medium BEFORE the trial starts, so
-- start_canary records no baseline (dev_route.py:372) and baseline attempts launch under O1.
INSERT INTO route_events VALUES('K319-O1','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override',NULL,'{"model":"gpt-6-luna","effort":"medium"}','owner selected Luna',1700000001);
INSERT INTO active_routes VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','{"client":"codex","environment":"local","role":"builder","task_family":"parser-fixes","risk":"low","policy_epoch":"1","scoring_protocol":"frozen-oracle-1"}','gpt-6-luna','medium','1',1700000001,NULL,NULL,0,0,NULL);
