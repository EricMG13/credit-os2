## Summary

Section V2-live (src/deploy_vii/{bindings,live,model}/, execution.py), quality kind of the 2026-12-02 swarm loop sweep. Base 930f567.

- **fix(V2): V2-Q01** (9a32098d0): `model.dates.fiscal_year_number` read an ISO date from 2000 to 2011 as a two-year spelling, so `2008-09-30` gave 2009. Oracle: the 2026-11-13 cp1 ruling says "`2024-09-30` and `FY2024 / 2024-09-30` are one period".
- **fix(V2): V2-Q20** (777d796e7): `live.schema.payload_document` let `decimal.InvalidOperation` escape for an out-of-range exponent in model JSON. It now fails closed, as its docstring says (F22).
- **fix(V2): V2-Q09** (24a7fbf45): `model._cells.periods_at` and the history balance reader fell back to pro forma periods, so a PF cash or facility row showed as REPORTED on a reported column. Oracles: chart-periods spec :61-62 and :72-73, and the 2026-11-12 ruling item 10.

Each fix starts with a failing test in `tests/test_sweep_v2_*.py`, with expected values written by hand.

The kind stopped **Blocked (round cap)**. Round 4 still found new Low and Info rows, which stay open in `docs/sweeps/swarm-loop/runs/2026-12-02/V2/register.md`. Six rows need owner decisions.

## Checklist

- [ ] V2-Q01: `fiscal_year_number` gives its own year for `2008-09-30` and `2011-12-31`; two-year spellings such as `FY2025/26` and `FY2010/11` are unchanged
- [ ] V2-Q01 Low follow-up: decide how `FY2025/26-1H`-style labels should read (now the start year)
- [ ] V2-Q20: `json_object('{"a":1e999999999999999999999}')` is None; model payloads with it are refused, not crashed
- [ ] V2-Q36 (pre-existing, cross-section): Pydantic JSON-mode Decimal parsing via float, which turns tiny amounts into a known zero and rounds 16+ digits; assign an owner
- [ ] V2-Q09: an FY column with only a PF cash/facility row shows a gap; a reported PERIOD_END beats a PF period listed earlier; opening cash ignores PF
- [ ] Importer consumers of `periods_at` (debt stack, opening cash) re-checked on a real CP-1 book
- [ ] Owner decisions: V2-Q02, V2-Q04, V2-Q05, V2-Q21, V2-Q22, V2-Q27
- [ ] Ledger lines written to VERIFICATION.md at merge (coordinator)

## Gates

- Section tests plus `tests/test_sweep_v2_*.py`, known failure deselected: exit 0 (348 passed).
- `uv run python tools/quality_gate.py --checks code --base 930f567`: exit 0 (0 findings).
- `--checks imports`: exit 0.
- Diff size: 195 lines.

Not verified: confidence-review, rewrite-tournament, `/sweep refactoring discover changed-update` and the pre-merge `mx-architect` review were not run in this cloud section session (the coordinator owns them). `/code-review` and `/security-review` were not run. There was no browser or Impeccable check; no displayed figure was checked in a rendered page. No real issuer book was run end to end. V2-Q36 has no failing reproducer yet. File-permission paths were not exercised because the container runs as root.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnEB1DWoiD9HFPejfyH
