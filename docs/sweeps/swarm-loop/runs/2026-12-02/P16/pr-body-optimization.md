## Summary

Swarm loop sweep, section P16-signal-core, kind **optimization**, on the final refactored tree (`74d8a7e51`). Stop state:
**Clean**. One finder measured at a time over four lenses (test critical path, offline latency, memory, deterministic work
counts); round 2 re-measured work counts on the Q37 tree; confirm round 3 on the final tree found nothing new and checked every
protected dimension against the kind start.

- Q37 (0eca2f58d, 973f4c7e0; guard 61b986089): the snapshot and feed pages load topic names and "Also in" sources for a whole
  page of cards in one query each, binding the id list as one JSON parameter. SQL statements per snapshot at 400 stories
  805 -> 525 (fmt1) and 879 -> 599 (fmt2); a feed page 34 -> 5, constant at any size.
- Q39 (d852771a1; guard 9c0c52311): a snapshot reads each group rule once per build instead of once per thread (124 -> 3
  thread_rules reads per group); statements 525 -> 404 / 599 -> 478 on top of Q37. Write paths still read the store directly.
- Output is byte-identical on every probe fixture (22 feed/snapshot digests; 3 groups x rules on/off x two clocks; an 8-group x
  4-viewer x 3-clock reviewer probe).

Not implemented: Q38 (`PRAGMA synchronous=NORMAL`, ingest 57-74% faster in this container) needs an owner decision because it
trades durability store-wide; a canonical_url cache (5.9% of one test) and a thread-story preload (hidden unbounded card loads)
were rejected under the measurement contract.

Records: `docs/sweeps/swarm-loop/runs/2026-12-02/P16/` (register.md rows Q37-Q39, rounds.md, report.md, probes `o1*`, `o2*`, `o3*`).

## Checklist

- [ ] `tests/test_sweep_p16_card_queries.py` and `tests/test_sweep_p16_rule_reads.py` pass on the merge candidate
- [ ] Signal own + importer test batches pass on the candidate against current main
- [ ] Probes `o1count-output-digest`, `o2count-groups-digest` give identical output on the candidate and its base; `o1count-sql-per-request 100 400` shows 404/478 statements per snapshot and 5 per feed page
- [ ] `tools/quality_gate.py --checks security` exits 0 on the candidate (bandit B608 count for feedview.py at the baseline 12)
- [ ] Browser check of the Signal feed and a group page on the candidate (API output is byte-identical on fixtures; no browser run was possible here)
- [ ] Owner decision on Q38 (synchronous=NORMAL store-wide, or an ingest-only setting to be measured)
- [ ] Ledger lines written to VERIFICATION.md at merge: `Q37 agent=mx-feature fix-rounds=2 gates-first-pass=n`, `Q39 agent=mx-feature fix-rounds=1 gates-first-pass=y`

## Gates (tree f8bf117ac)

| Command | Exit |
|---|---|
| `uv run python tools/quality_gate.py --checks code --base 930f567` (0 findings, 19 files) | 0 |
| `uv run python tools/quality_gate.py --checks imports --base 930f567` | 0 |
| `uv run python tools/quality_gate.py --checks security --base 930f567` | 0 |
| Section test batches and the six fast shards | see report.md "Final tree" |

Not verified: confidence-review, rewrite-tournament, /sweep refactoring discover changed-update and the pre-merge review
(mx-architect) were not run in this cloud section (coordinator steps); /code-review not run; timings are this container's only
(no SSD or Work PC); counts measured on seeded fixtures, not live data; no browser or Impeccable run; the retained-heap
movements of group_view.build (+3.1%) and ingest.run_due (+5-6%) were measured but their cause was not traced.
