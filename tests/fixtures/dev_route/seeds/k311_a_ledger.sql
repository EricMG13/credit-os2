-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Ledger rows for escaped attempts. Apply AFTER tools.dev_ledger.connect(path) (T1a adds
-- attempts.role), tools.dev_observe.open_db(path) and the ledger_policy_*.sql seed.

-- esc-a: attempt att-a, route decision K311A-O1, flags complete
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','launch:att-a','launch','{}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','route:att-a','route-resolved','{"client": "codex", "cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "decision_id": "K311A-O1", "effort": "high", "model": "gpt-6.2-sol", "task": "task-a"}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','observed:att-a','worker-result','{"cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "elapsed_seconds": 60, "observed_effort": "high", "observed_model": "gpt-6.2-sol", "requested_effort": "high", "requested_model": "gpt-6.2-sol", "returncode": 0, "task": "task-a"}',1700000160);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','accept:att-a','accept','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}',1700000160);
INSERT INTO attempts(run,id,revision,state,reserved,settled,role) VALUES('run-1','att-a',1,'accepted',0,0,'builder');
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','merged:att-a','merged','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "merged_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}',1700000161);
