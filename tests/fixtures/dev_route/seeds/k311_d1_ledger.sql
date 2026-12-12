-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Ledger rows for escaped attempts. Apply AFTER tools.dev_ledger.connect(path) (T1a adds
-- attempts.role), tools.dev_observe.open_db(path) and the ledger_policy_*.sql seed.

-- esc-d1: attempt att-d1, route decision K311D-O1, flags complete
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','launch:att-d1','launch','{}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','route:att-d1','route-resolved','{"client": "codex", "cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "decision_id": "K311D-O1", "effort": "high", "model": "gpt-6.2-sol", "task": "task-d1"}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','observed:att-d1','worker-result','{"cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "elapsed_seconds": 60, "observed_effort": "high", "observed_model": "gpt-6.2-sol", "requested_effort": "high", "requested_model": "gpt-6.2-sol", "returncode": 0, "task": "task-d1"}',1700000160);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','accept:att-d1','accept','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}',1700000160);
INSERT INTO attempts(run,id,revision,state,reserved,settled,role) VALUES('run-1','att-d1',1,'accepted',0,0,'builder');
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','merged:att-d1','merged','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "merged_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}',1700000161);
