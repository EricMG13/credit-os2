-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- K3.7: the observed attempt att-k37 that ran gpt-6.2-astra medium under the historical policy.
-- Apply AFTER tools.dev_ledger.connect(path), open_db(path) and ledger_policy_luna_astra62.sql.
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','launch:att-k37','launch','{}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','route:att-k37','route-resolved','{"client": "codex", "cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "decision_id": "K37-HIST", "effort": "medium", "model": "gpt-6.2-astra", "task": "task-k37"}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','observed:att-k37','worker-result','{"cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "elapsed_seconds": 60, "observed_effort": "medium", "observed_model": "gpt-6.2-astra", "requested_effort": "medium", "requested_model": "gpt-6.2-astra", "returncode": 0, "task": "task-k37"}',1700000160);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','accept:att-k37','accept','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}',1700000160);
INSERT INTO attempts(run,id,revision,state,reserved,settled,role) VALUES('run-1','att-k37',1,'accepted',0,0,'builder');
