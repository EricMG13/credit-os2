-- K3.12 dispatch policy row so `dev_claude_activity.py bind` accepts the attempt (bind reads
-- dispatch_policies and needs client claude). Named parameter :run. Same shape the existing
-- tests/test_dev_claude_activity.py reserve() helper inserts.
INSERT INTO dispatch_policies(run, policy) VALUES (:run, '{"client": "claude"}');
