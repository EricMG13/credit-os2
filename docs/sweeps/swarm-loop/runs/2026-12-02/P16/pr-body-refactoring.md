## Summary

Swarm loop sweep, section P16-signal-core, kind **refactoring**, on the final quality tree (`0cb699d9c`). Stop state:
**Blocked (round cap)**. The find loop ran 2 rounds over 6 lenses and broke clean; confirm rounds 3 and 4 each found a
row introduced by an earlier fix of this kind, and round 4 is the cap. A fifth confirm round (run past the cap, evidence
only) found nothing new.

- Q30 (277215cad): a feed's encoding name was echoed unbounded into the stored check reason and every snapshot; a
  1.9M-character name made a 5.7 MB snapshot (budget 2.88 MB). The reason is now bounded to 200 characters (snapshot
  5,431 bytes in the same probe).
- Q31 (13fe38ac7, ab47fa5e8): a 304's fresh ETag/Last-Modified now replace the ones sent, except after a request that
  carried none (so entries left waiting by a capped pass are still read).
- Q33 (122bd6c2e, ba18611e0): the 200-character error-text bound has one definition, `texts.short_error`, used by
  `fetch` and `feeds`; refusal texts are byte-identical.
- Q35 (07daa3175, 74ba9a69e, 5f554732f): an ETag that is, or contains as a list member, the `*` wildcard is never stored
  or sent as `If-None-Match`; ingest decides "conditional or not" from the validators fetch actually sends.
- Q36 (44e213fe7): list members are split outside double quotes, so a legal tag such as `"a,*b"` is kept.

Register: rows Q28-Q36; valid 5, needs-decision 3, cross-section 1; fixed 5. Records:
`docs/sweeps/swarm-loop/runs/2026-12-02/P16/` (register.md, rounds.md, report.md, probes).

## Checklist

- [ ] `tests/test_sweep_p16_feed_error_text.py`, `..._not_modified_validators.py`, `..._not_modified_unconditional.py`,
      `..._error_text_bound.py`, `..._etag_star.py` pass on the merge candidate
- [ ] Signal own + importer test batches and `tests/test_signal_fetch.py`, `tests/test_signal_netguard.py`,
      `tests/test_signal_ingest.py` pass on the candidate against current main
- [ ] Probes `r1defect-feed-encoding-reason-unbounded`, `r1defect-304-validator-dropped`, `r3defect-short-twice`,
      `r4defect-etag-comma-star-dropped` exit 0 on the candidate
- [ ] Owner disposition of decision rows Q28, Q32, Q34
- [ ] P15 told of Q29 (`issuers.py:318` `plain_text` refuses a joiner `created_by`)
- [ ] Owner disposition of the unfixed review Lows on Q35 (a `*` after a closing quote; odd-quote values; the 304 race residual)
- [ ] Ledger lines written to VERIFICATION.md at merge:
      `Q30 agent=mx-feature fix-rounds=1 gates-first-pass=n`, `Q31 agent=mx-feature fix-rounds=2 gates-first-pass=n`,
      `Q33 agent=mx-scaffold fix-rounds=2 gates-first-pass=n`, `Q35 agent=mx-feature fix-rounds=2 gates-first-pass=n`,
      `Q36 agent=mx-feature fix-rounds=1 gates-first-pass=y`

## Gates (tree f5a4a6df3)

| Command | Exit |
|---|---|
| Signal own tests + sweep tests (1748 passed) | 0 |
| Signal importer tests (761 passed, 2 skipped) | 0 |
| `uv run python tools/quality_gate.py --checks code --base 930f567` (0 findings, 14 files) | 0 |
| `uv run python tools/quality_gate.py --checks imports --base 930f567` | 0 |
| ruff-gate on OWNED; jscpd threshold 3 (0 clones); lint-imports (5 kept) | 0 |

Not verified: confidence-review, rewrite-tournament, /sweep refactoring discover changed-update and the pre-merge
review (mx-architect) were not run in this cloud section (coordinator steps); /code-review and /security-review not
run (fetch and ingest are trust-boundary code: /security-review applies); behaviour against real feed servers (fakes
only, no network); interleavings simulated in one process; Go's If-None-Match reading checked with the local standard
library only; the unfixed Q35 review Lows; round 5 ran past the 4-round cap.
