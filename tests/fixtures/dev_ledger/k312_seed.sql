-- K3.12 seeds (PLAN.md rev 5, T1a item 6). Run with sqlite3 named parameters
-- :run, :candidate (full 40-hex commit the test created), :tree (that commit's tree).
-- The run row comes from `dev_ledger.py start`, attempts rv1/b1 come from real `launch`.
-- 1. accept: event seeded on reviewer attempt rv1 so `merged` reaches the role check.
INSERT INTO events(run, id, kind, result, created)
VALUES (:run, 'accept:rv1', 'accept',
        json_object('revision', 1, 'candidate_sha', :candidate, 'tree', :tree), 1765500000);
-- 2. Historical attempt h1: NULL role, already settled at zero, revision 1.
INSERT INTO attempts(run, id, revision, state, reserved, settled, role)
VALUES (:run, 'h1', 1, 'settled', 0, 0, NULL);
-- 3. Reviewer attempt rv2 (state settled, role reviewer) whose route event says builder.
--    observed:rv2 with returncode 0 is seeded too, so accept's observation check passes and
--    the role column is the only reason left to refuse.
INSERT INTO attempts(run, id, revision, state, reserved, settled, role)
VALUES (:run, 'rv2', 1, 'settled', 0, 0, 'reviewer');
INSERT INTO events(run, id, kind, result, created)
VALUES (:run, 'route:rv2', 'route-resolved',
        json_object('decision_id', 'D-k312', 'role', 'builder', 'model', 'gpt-6-luna',
                    'effort', 'medium', 'client', 'codex'), 1765500001);
INSERT INTO events(run, id, kind, result, created)
VALUES (:run, 'observed:rv2', 'observed', json_object('returncode', 0), 1765500002);
-- 4. Control b2: identical seeds on a builder attempt, accept must exit 0.
INSERT INTO attempts(run, id, revision, state, reserved, settled, role)
VALUES (:run, 'b2', 1, 'settled', 0, 0, 'builder');
INSERT INTO events(run, id, kind, result, created)
VALUES (:run, 'route:b2', 'route-resolved',
        json_object('decision_id', 'D-k312', 'role', 'builder', 'model', 'gpt-6-luna',
                    'effort', 'medium', 'client', 'codex'), 1765500003);
INSERT INTO events(run, id, kind, result, created)
VALUES (:run, 'observed:b2', 'observed', json_object('returncode', 0), 1765500004);
