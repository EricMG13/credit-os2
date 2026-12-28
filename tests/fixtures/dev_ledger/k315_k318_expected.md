# K3.15 and K3.18 Reachability and confirmation

Run `sh "$F/make_fixture_repo.sh" "$REPO"` with `REPO` an empty scratch directory. Run the ledger CLI from inside that repository with an absolute script path and a fresh, separate database per scenario. Resolve a named commit for `link-escape` with `git rev-parse <tag>^{commit}`.

The row keys below are Git tags. A dash means that the escape is excluded from this report's import scope.

| Imported tip | `side-revert` | `unresolved` | `x-revert` | `y-revert` | Task labels in `task_records` |
|---|---|---|---|---|---|
| `older` | verified-revert | — | — | — | Base |
| `newer` | verified-revert | unresolved-target | — | — | Base, Newer |
| `x` | verified-revert | unresolved-target | verified-revert | — | Base, Newer, X |
| `y` | verified-revert | unresolved-target | — | verified-revert | Base, Newer, Y |

`side-revert` targets `side-target`. Both enter the first-parent line through the same merge, `older`, so `post_merge` is false. `Side-only` is absent from the task table for all four tips. The real source record appeared only in a non-first-parent version of `VERIFICATION.md`.

`unresolved` has a null `target_sha` and retains the trailer text `This reverts commit ffffffffffffffffffffffffffffffffffffffff.` in `evidence`. Its subject deliberately lacks a revert prefix. `x-revert` and `y-revert` target `x-target` and `y-target`, respectively. No report here has any `candidate` rows.

- **K3.15.** Import `newer` and report. Expect one verified revert and one unresolved target. Run `link-escape` for `side-revert` with `--confirm --evidence x`. Its status becomes `confirmed-escape` and its evidence is exactly `x`. Import `newer` again and report. Expect one confirmed escape, zero verified reverts, and one unresolved target. Read `escapes` by the resolved SHA and verify that the confirmation and evidence survived. The unresolved row and both task labels remain.
- **K3.18, older tip.** In one database import `newer` and then `older`. In a fresh database import only `older`. Both reports and task projections must describe the `older` row of the table. The former database still holds the `unresolved` row in `escapes`, and the latter has never stored it. Both reports count one verified revert and zero unresolved targets.
- **K3.18, divergent tips.** In a fresh database import `x` and report. Expect two verified reverts and one unresolved target. Confirm `x-revert` with `--confirm --evidence "confirmed under X"`. Import `y` and report. Expect the `y` row of the table, zero confirmed escapes, two verified reverts, and one unresolved target. A SQL read by SHA must show that `x-revert` still exists with status `confirmed-escape` and evidence `confirmed under X`. Import `x` again and report. Expect the `x` row of the table with `x-revert` now `confirmed-escape` with the same evidence. Expect one verified revert, one unresolved target, and one confirmed escape. `y-revert` still exists in the backing table and is outside this report's scope. Compare the per-SHA scope as well as counts, since the initial X and Y counts coincide.
