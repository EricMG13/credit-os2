-- R-D545 K320D-F: Luna medium, same Sol high challenger, five unclaimed slots.
-- Cohort key computed with stdlib SHA-256 of sorted-key cohort_builder.json data.
-- The reason binds the computed SHA-256 of k320_start.json. The applied row is absent.
INSERT INTO route_events VALUES('K320DF-O0','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override',NULL,
  '{"model":"gpt-6-luna","effort":"medium"}','initial Luna',1700000001);
INSERT INTO route_events VALUES('K320DF-C','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','canary-start',
  '{"effort": "medium", "model": "gpt-6-luna"}','{"model":"gpt-6.2-sol","effort":"high"}',
  'trial_sha256:02c8f8f55f2454c095dacc48809e343583f8584458538c14e6f213a70c2f150a',1700000002);
INSERT INTO active_routes VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','{"client":"codex","environment":"local","role":"builder","task_family":"parser-fixes","risk":"low","policy_epoch":"1","scoring_protocol":"frozen-oracle-1"}','gpt-6-luna','medium','1',1700000002,
  'gpt-6.2-sol','high',5,5,'K320DF-C');
