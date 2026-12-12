-- Answer key, plan factory-gaps-p3 T1b, K3.20 observer variant (R-F3-2; the builder does not edit).
-- Same file as the ledger. Apply AFTER connect_registry(path) and ledger_policy_luna_sol.sql, BEFORE
-- the trial-1 events are recorded. Trial prefix D-route-fad3a83851d6 = D-route- + sha256("run-1:trial-1")[:12].
-- (b) Sol high current by owner-override K320OB-O1.
INSERT INTO route_events VALUES('K320OB-O0','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override',NULL,'{"model":"gpt-6-luna","effort":"medium"}','initial Luna',1700000001);
INSERT INTO route_events VALUES('K320OB-O1','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override','{"effort": "medium", "model": "gpt-6-luna"}','{"model":"gpt-6.2-sol","effort":"high"}','owner selected Sol high',1700000002);
INSERT INTO active_routes VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','{"client":"codex","environment":"local","role":"builder","task_family":"parser-fixes","risk":"low","policy_epoch":"1","scoring_protocol":"frozen-oracle-1"}','gpt-6.2-sol','high','1',1700000002,NULL,NULL,0,0,NULL);
