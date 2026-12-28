-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Ledger rows for escaped attempts. Apply AFTER tools.dev_ledger.connect(path) (T1a adds
-- attempts.role), tools.dev_observe.open_db(path) and the ledger_policy_*.sql seed.

-- esc-c: attempt att-c, route decision K311C-P1, flags complete
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','launch:att-c','launch','{}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','route:att-c','route-resolved','{"client": "codex", "cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "decision_id": "K311C-P1", "effort": "high", "model": "gpt-6.2-sol", "task": "task-c"}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','observed:att-c','worker-result','{"cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "elapsed_seconds": 60, "observed_effort": "high", "observed_model": "gpt-6.2-sol", "requested_effort": "high", "requested_model": "gpt-6.2-sol", "returncode": 0, "task": "task-c"}',1700000160);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','accept:att-c','accept','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}',1700000160);
INSERT INTO attempts(run,id,revision,state,reserved,settled,role) VALUES('run-1','att-c',1,'accepted',0,0,'builder');
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','merged:att-c','merged','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "merged_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}',1700000161);
