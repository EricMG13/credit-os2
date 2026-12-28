-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Ledger rows for escaped attempts. Apply AFTER tools.dev_ledger.connect(path) (T1a adds
-- attempts.role), tools.dev_observe.open_db(path) and the ledger_policy_*.sql seed.

-- fu-c1: attempt attempt-baseline-0, route decision K319-O1, flags complete
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','launch:attempt-baseline-0','launch','{}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','route:attempt-baseline-0','route-resolved','{"client": "codex", "cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "decision_id": "K319-O1", "effort": "medium", "model": "gpt-6-luna", "task": "baseline-0"}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','observed:attempt-baseline-0','worker-result','{"cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "elapsed_seconds": 60, "observed_effort": "medium", "observed_model": "gpt-6-luna", "requested_effort": "medium", "requested_model": "gpt-6-luna", "returncode": 0, "task": "baseline-0"}',1700000160);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','accept:attempt-baseline-0','accept','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}',1700000160);
INSERT INTO attempts(run,id,revision,state,reserved,settled,role) VALUES('run-1','attempt-baseline-0',1,'accepted',0,0,'builder');
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','merged:attempt-baseline-0','merged','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "merged_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}',1700000161);
