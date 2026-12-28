-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Ledger rows for escaped attempts. Apply AFTER tools.dev_ledger.connect(path) (T1a adds
-- attempts.role), tools.dev_observe.open_db(path) and the ledger_policy_*.sql seed.

-- esc-e: attempt att-e, route decision None, flags {'route_event': False}
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','launch:att-e','launch','{}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','observed:att-e','worker-result','{"cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "elapsed_seconds": 60, "observed_effort": "high", "observed_model": "gpt-6.2-sol", "requested_effort": "high", "requested_model": "gpt-6.2-sol", "returncode": 0, "task": "task-e"}',1700000160);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','accept:att-e','accept','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}',1700000160);
INSERT INTO attempts(run,id,revision,state,reserved,settled,role) VALUES('run-1','att-e',1,'accepted',0,0,'builder');
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','merged:att-e','merged','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "merged_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}',1700000161);
-- esc-e-nolaunch: attempt att-e-nolaunch, route decision None, flags {'route_event': False, 'launch': False}
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','observed:att-e-nolaunch','worker-result','{"cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "elapsed_seconds": 60, "observed_effort": "high", "observed_model": "gpt-6.2-sol", "requested_effort": "high", "requested_model": "gpt-6.2-sol", "returncode": 0, "task": "task-e-nolaunch"}',1700000160);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','accept:att-e-nolaunch','accept','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}',1700000160);
INSERT INTO attempts(run,id,revision,state,reserved,settled,role) VALUES('run-1','att-e-nolaunch',1,'accepted',0,0,'builder');
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','merged:att-e-nolaunch','merged','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "merged_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}',1700000161);
-- esc-e-altered: attempt att-e-altered, route decision None, flags {'route_event': False}
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','launch:att-e-altered','launch','{}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','observed:att-e-altered','worker-result','{"cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "elapsed_seconds": 60, "observed_effort": "high", "observed_model": "gpt-6.2-sol", "requested_effort": "high", "requested_model": "gpt-6.2-sol", "returncode": 0, "task": "task-e-altered"}',1700000160);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','accept:att-e-altered','accept','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}',1700000160);
INSERT INTO attempts(run,id,revision,state,reserved,settled,role) VALUES('run-1','att-e-altered',1,'accepted',0,0,'builder');
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','merged:att-e-altered','merged','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "merged_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}',1700000161);
-- esc-e-nomerge: attempt att-e-nomerge, route decision None, flags {'route_event': False, 'merged': False}
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','launch:att-e-nomerge','launch','{}',1700000100);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','observed:att-e-nomerge','worker-result','{"cohort_key": "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274", "elapsed_seconds": 60, "observed_effort": "high", "observed_model": "gpt-6.2-sol", "requested_effort": "high", "requested_model": "gpt-6.2-sol", "returncode": 0, "task": "task-e-nomerge"}',1700000160);
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','accept:att-e-nomerge','accept','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}',1700000160);
INSERT INTO attempts(run,id,revision,state,reserved,settled,role) VALUES('run-1','att-e-nomerge',1,'accepted',0,0,'builder');
