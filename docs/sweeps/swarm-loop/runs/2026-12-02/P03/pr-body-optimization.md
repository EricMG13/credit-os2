## P03-owners-cp2: optimization kind (swarm loop, 2026-12-02)

**No product change.** Stop state **Clean**: all four lenses ran on the final refactored tree (`bb066dc49`), one finder measuring at a time, and the confirm round found nothing new. 0 valid, 0 new, 0 fixed; 1 candidate ruled invalid below the score floor (P03-O-001).

- Owned code is at most about 0.25% of any section test and at most 0.03% of 15 further importer test files and selections.
- The only per-item owned call on a CP-OS path, `page_unit.page_unit_issue`, is linear in page size.
- No owned cache or growing structure; retained heap after repeated calls about 5.6 KB.
- P03-O-001: `cp2e._materialise` could make 66 instead of 137 `replace` calls, but cp2e is reached only by the retired OwnerWorkflow chain (score 1.5 < 2.0).

Records: `docs/sweeps/swarm-loop/runs/2026-12-02/P03/` (register.md, rounds.md, report.md, probes/).

### Checklist
- [ ] If the retired chain is kept (Stage c), decide whether P03-O-001 is worth a follow-up.
- [ ] Measure `cpdr.check_records` and `valuation_basis` on a fixture that reaches them, if one is added.

### Gates
No product change in this kind; final-tree gates are in report.md.

Not verified: confidence-review, rewrite-tournament, /sweep and the pre-merge review (no product diff in this kind); K=5 timed samples (no candidate reached them); live provider runs.
