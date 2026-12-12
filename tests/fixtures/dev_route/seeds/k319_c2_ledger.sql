-- Answer key, plan factory-gaps-p3 T1b (reviewer-built; the builder does not edit).
-- Ledger rows for escaped attempts. Apply AFTER tools.dev_ledger.connect(path) (T1a adds
-- attempts.role), tools.dev_observe.open_db(path) and the ledger_policy_*.sql seed.

-- fu-c2: attempt attempt-canary-0, route decision None, flags {'only_merged': True}
INSERT INTO events(run,id,kind,result,created) VALUES('run-1','merged:attempt-canary-0','merged','{"candidate_sha": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "merged_sha": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}',1700000161);
