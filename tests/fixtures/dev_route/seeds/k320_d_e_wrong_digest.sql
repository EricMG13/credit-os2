-- R-D545 K320D-E: Luna medium, same Sol high challenger, five unclaimed slots.
-- Cohort key computed with stdlib SHA-256 of sorted-key cohort_builder.json data.
-- The start digest is computed from k320_start.json with baseline-0 accepted_seconds = 61.
INSERT INTO route_events VALUES('K320DE-O0','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','owner-override',NULL,
  '{"model":"gpt-6-luna","effort":"medium"}','initial Luna',1700000001);
INSERT INTO route_events VALUES('K320DE-C','0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','canary-start',
  '{"effort": "medium", "model": "gpt-6-luna"}','{"model":"gpt-6.2-sol","effort":"high"}',
  'trial_sha256:6d65d309b12b15053183e66082687ce4c587fcd05f47d9c4504bd454d2c1e123',1700000002);
INSERT INTO active_routes VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','{"client":"codex","environment":"local","role":"builder","task_family":"parser-fixes","risk":"low","policy_epoch":"1","scoring_protocol":"frozen-oracle-1"}','gpt-6-luna','medium','1',1700000002,
  'gpt-6.2-sol','high',5,5,'K320DE-C');
INSERT INTO applied_trials (cohort, trial_sha256, decision_id)
  VALUES('0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274','6d65d309b12b15053183e66082687ce4c587fcd05f47d9c4504bd454d2c1e123','K320DE-C');
