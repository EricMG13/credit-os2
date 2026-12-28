-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Ledger rows for escaped attempts. Apply AFTER tools.dev_ledger.connect(path) (T1a adds
-- attempts.role), tools.dev_observe.open_db(path) and the ledger_policy_*.sql seed.

-- esc-d2: attempt att-d2, route decision K311D-P1, flags complete
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','launch:att-d2','launch','{}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','route:att-d2','route-resolved','{"client": "codex", "cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "decision_id": "K311D-P1", "effort": "high", "model": "gpt-6.2-sol", "task": "task-d2"}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','observed:att-d2','worker-result','{"cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "elapsed_seconds": 60, "observed_effort": "high", "observed_model": "gpt-6.2-sol", "requested_effort": "high", "requested_model": "gpt-6.2-sol", "returncode": 0, "task": "task-d2"}',1700000160);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','accept:att-d2','accept','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}',1700000160);
INSERT INTO attempts(run,id,revision,state,reserved,settled,role) VALUES('run-1','att-d2',1,'accepted',0,0,'builder');
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','merged:att-d2','merged','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "merged_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}',1700000161);
