-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Approved run run-1 for the observer path. Apply AFTER tools.dev_ledger.connect(path); the
-- historical policy is seeded because the new approval refuses it (T1a item 3).
INSERT INTO runs(id,spec,plan,cap,workers,base_sha,revision,state,created)
  VALUES('run-1','spec-sha','plan-sha',0,2,NULL,2,'approved',1700000000);
INSERT INTO dispatch_policies(run,policy) VALUES('run-1',
  '{"client":"codex","routes":[{"model":"gpt-6-luna","effort":"medium"},{"model":"gpt-6.2-astra","effort":"medium"}],"max_attempt_seconds":100,"unmetered":true}');
INSERT INTO decisions(run,id,revision,payload) VALUES('run-1','D-APPROVE-ROUTE',1,
  '{"action":"approve-route-policy","cohort":{"client":"codex","environment":"local","role":"builder","task_family":"parser-fixes","risk":"low","policy_epoch":"1","scoring_protocol":"frozen-oracle-1"},"incumbent":{"model":"gpt-6-luna","effort":"medium"},"challenger":{"model":"gpt-6.2-astra","effort":"medium"}}');
