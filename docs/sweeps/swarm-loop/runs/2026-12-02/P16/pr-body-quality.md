## Summary

Swarm loop sweep, section P16-signal-core, kind **quality**. Stop state: **Blocked (round cap)**. The find loop ran
4 rounds over 7 lenses against a frozen answer key; round 4 still produced new valid rows, so only the validated
High/Medium rows were fixed.

- Q22 (`fix(P16)` b08f7314c): `identity.clean_name` now keeps U+200C/U+200D like account display names, so a member
  added by their exact display name (e.g. Persian ZWNJ names) can see an invited group.
- Q11 (`fix(P16)` 7f0cf230a): the digest "In Signal" notification switch now clears the digest rail unread mark
  (design spec §5.9), applied in `snapshot.build` beside the existing "signal" switch.

Register: 27 rows; valid 16, needs-decision 8, cross-section 1, not-a-defect 2; fixed 2; open 14 Low/Info.
Records: `docs/sweeps/swarm-loop/runs/2026-12-02/P16/` (register.md, rounds.md, report.md, probes, answer key).

## Checklist

- [ ] `tests/test_sweep_p16_identity_joiners.py` and `tests/test_sweep_p16_digest_switch.py` pass on the merge candidate
- [ ] Signal own + importer test batches pass on the candidate against current main
- [ ] Probes `q3host-name-joiners.probe` and `qops-digest-switch-ignored.probe` exit 0 on the candidate
- [ ] Browser check: Settings > Notifications, digest "In Signal" off removes the digest rail dot; on restores it
- [ ] Impeccable critique of the rail with the switch off
- [ ] Owner disposition of decision rows Q06, Q07, Q08, Q13, Q14, Q16, Q19, Q23
- [ ] P15 told of Q20 (cli.py ingest --loop first-pass interrupt)
- [ ] Ledger lines written to VERIFICATION.md at merge: `Q22 agent=mx-feature fix-rounds=1 gates-first-pass=n`, `Q11 agent=mx-feature fix-rounds=1 gates-first-pass=n`

## Gates

| Command | Exit |
|---|---|
| Signal own tests + new sweep tests (1692 passed) | 0 |
| Signal importer tests (761 passed, 2 skipped) | 0 |
| `uv run python tools/quality_gate.py --checks code --base 930f567` | 0 |
| `uv run python tools/quality_gate.py --checks imports` | 0 |

Not verified: confidence-review, rewrite-tournament, /sweep refactoring discover changed-update and the pre-merge
review (mx-architect) were not run in this cloud section (coordinator steps); /code-review and /security-review not
run; no browser or Impeccable evidence for the Q11 rail-mark change; existing member rows stored before Q22 keep the
stripped name (no migration); 14 Low/Info rows remain open because of the round cap.
