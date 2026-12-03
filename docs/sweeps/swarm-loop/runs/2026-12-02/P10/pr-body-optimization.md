## Summary

P10-credit-os swarm loop sweep, kind 3 (optimization), on the final refactored tree. Stop state **Clean**: the confirm round found no new valid finding, and the one accepted change met the measurement contract.

- O-02: `source.source_table_cells` interns each table cell string, so repeated values (units, dashes, labels) share one object. On the tracked handoffs (`tests/fixtures/live_2026_11_15/*.md`) 8,477 cell strings become 2,357. Retained heap of `source.structured` -33.2% steady state (-17.7% on a first parse counting intern-table growth), pickled parse -23.1%; parsed output byte-identical over all 36 tracked fixture handoffs; no parse-time regression beyond noise.

Rejected with measurements: O-01 (repeated `workflow.json` reads; gain inside noise, cache seam), O-03 (`_column_failure` rescan; test workload, score below floor). Owned code is about 1% of the section's test critical path (cost in `deploy_vii`/pydantic).

Register rows O-01..O-03 and the report's "Kind 3" section are in `docs/sweeps/swarm-loop/runs/2026-12-02/P10/`.

## Checklist (derived from the diff)

- [ ] `src/deploy_workflow/credit_os/source.py`: `source_table_cells` cell text byte-identical (no normalisation); `table_block` and `structured` signatures unchanged; module stays stdlib-only
- [ ] interned strings released when unreferenced on the pinned Python (pyproject `>=3.13,<3.14`); revisit if the pin moves to 3.12
- [ ] guard `tests/test_sweep_p10_cell_strings.py` deterministic (no wall-clock), totals from an independent split
- [ ] library build (`update_library`) memory on a real issuer library (only tracked fixtures measured)

## Gates (on efe49bf47)

| Command | Exit |
|---|---|
| own section tests + `tests/test_sweep_p10_*.py` (386 passed) | 0 |
| importer batch 1 (930 passed, 2 skipped) | 0 |
| importer batch 2 (322 passed; 2 root-only baseline reds B-1/B-2) | 1 |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 |
| probe `o3-mem-table-cell-strings` | 0 |

Diff 61 lines (cap 800).

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update` and the pre-merge `mx-architect` review were not run in this cloud section session (coordinator steps); no measurement on a real library or long-lived server; no browser check (no visible change).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnCBsFQTvTiKBm89WGU
