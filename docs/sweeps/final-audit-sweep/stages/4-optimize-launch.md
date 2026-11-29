# Stage 4: Launch Optimization

## Inputs

| Layer | File | Section | Why |
|---|---|---|---|
| L1 | `docs/sweeps/final-audit-sweep/FINDINGS-SCHEMA.md` | `perf` Fields | `acceptance` values and deterministic `guard` |
| L2 | `docs/sweeps/final-audit-sweep/CONTRACT.md` | §4, §5 | Noise >= 2x IQR, protected dims, revert/stop rules |
| L4 | `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/register.md`, `measurements.md` | `PERF-*` (`score >= 2.0`), baseline | Candidate queue and matched Stage 3 baselines |

## Process

1. **Sequential / disjoint implementation:** Land ranked `PERF-*` rows (`Confidence >= 2`, `score >= 2.0`) in isolated worktrees via `mx-feature` (`tools/dev_ledger.py` tracked). Never allow concurrent load during measurement.
2. **Matched before/after verification (same locked harness & workload):**
   - **Timed dimensions:** `K = 5` + 1 warm-up (Python/PDF/OCR/test) or `K = 3` cold browser contexts. Accept ONLY if median gain `>=` contract threshold **AND** `>= 2 * max(IQR_before, IQR_after)`, with zero protected-dimension regression.
   - **Deterministic dimensions (`noise = 0`, 2 runs):** Accept only if bundle/payload drops `>= 5%` or `>= 10 KiB`, or hot-path work counts / fixed-fixture retained heap drop `>= 15%`.
   - **Display-affecting note:** Mark any UI/render optimization (`checks.yml` `connected` paths) for Stage 5 real-browser + `impeccable` gate.
3. **Deterministic regression guards & review:** Add a work-count, byte-budget, or allocation test (no fragile wall-clock CI assertions). Fresh `mx-precise` (+ `mx-invariants`/`mx-adversary` on sensitive paths) reviews each change.
4. **Revert & stop rule:** Revert any failing/noisy candidate cleanly and mark `rejected-noise` / `deferred`. Two consecutive non-reproducing candidates halt that lane to re-profile.

## Outputs

- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/register.md` (`PERF-*` dispositions, gains, guards)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/measurements.md` (per-item matched before/after stats)
- `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/progress.md` (Stage 4 complete)
