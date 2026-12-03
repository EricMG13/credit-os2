# P13-research sweep: optimization

Section `P13-research` (`src/deploy_workflow/research/`), optimization kind of the owner-authorised swarm loop sweep (owner, 2 Dec 2026). Stop state: **Blocked (row cap)**. The section register already holds 40 rows, so the two accepted memory candidates were recorded but not implemented. This kind changes no product code, so there is no PR diff beyond the evidence in RUN.

## Measured (baseline `5ccf2e783`, CONTRACT §5)

- Test critical path: median 12.37 s, IQR about 0.16 s. No candidate.
- Offline latency: every pure handoff, review, tables and dossier path takes under 3 ms. The PDF child takes a fixed ~115 ms. No candidate reaches score 2.0.
- Memory: two accepted candidates, not implemented.
  - A, `weblookup._norm_text`: peak -79%, score 3.0, risk 5. Implementing it needs mx-adversary.
  - B, `weblookup._indented_json`: peak -41%, score 3.0–5.0.
  - Probes, trial diffs and equivalence evidence are in `opt-o3mem.md` and `probes/o3mem-*.probe`.
- Deterministic work counts: not run.

## If the coordinator lifts the row cap (unchecked)

- [ ] Implement B, then A, each with a tracemalloc peak guard and an old-equals-new test across the window boundary; no wall-clock assertion
- [ ] Have mx-precise review A and B, and mx-adversary review A (it feeds cited-quote verification)
- [ ] Rerun the probes twice before and after (they must give identical numbers), then the section tests and `test_react_frontend.py`
- [ ] Run the deterministic work-counts lens

Not verified: confidence-review, rewrite-tournament, `/sweep` and the pre-merge `mx-architect` review were not run (the skills are absent in the cloud). Real retained-run pages and real EDGAR JSON were not measured; all fixtures are synthetic. Windows and Mac allocator and timing behaviour were not measured. The deterministic work-counts lens was not run.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01U8sRnCD3hQG6bXsBb3x9to
