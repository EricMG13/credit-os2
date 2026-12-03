# Probe regression after refactoring fixes (tree 8061c3cb0, 2026-12-03 00:11Z)

Every committed probe except the q4tstr ones (finder still writing them) run with `uv run python`, timeout 120 s. Exit 0 means the defect is gone.

| probe | exit | register |
|---|---|---|
| q1exec-blank-question | 1 |  P13-Q01 | open  |
| q1host-recursion-uncaught | 1 |  P13-Q03 | open  |
| q1host-whole-figure-quadratic | 0 |  P13-Q02 | fixed  |
| q2data-peer-name-dup | 0 |  P13-Q06 | fixed  |
| q2data-torn-brief-lock | 1 |  P13-Q05 | fixed  |
| q2ops-malformed-key-reported-unset | 1 |  P13-Q04 | open  |
| q2tstr-brief-bounds | 1 |  P13-Q09 | open  |
| q2tstr-brief-lock-hash | 1 |  P13-Q07 | fixed  |
| q2tstr-cutoff-dates | 1 |  P13-Q10 | fixed  |
| q2tstr-fetch-guards | 1 |  P13-Q14 | fixed  |
| q2tstr-lookup-boundaries | 1 |  P13-Q15 | open  |
| q2tstr-peer-amount-cell | 1 |  P13-Q12 | fixed  |
| q2tstr-peer-basis-readers | 124 |  P13-Q13 | duplicate  |
| q2tstr-peer-basis-review | 124 |  P13-Q11 | fixed  |
| q2tstr-reserved-source-id | 1 |  P13-Q08 | fixed  |
| q3host-cell-line-separators | 1 |  P13-Q18 | deferred  |
| q3host-h2-regex-quadratic | 1 |  P13-Q20 | open  |
| q3host-pdf-surrogate-crash | 1 |  P13-Q19 | open  |
| q3inv-evidence-reader-content | 1 |  P13-Q17 | open  |
| q3jour-dossier-drops-contrary-limitation | 1 |  P13-Q16 | open  |
| q4data-not-found-contrary-counted | 1 | not registered (invalid candidate or caveat) |
| q4ops-log-warning-home-path | 1 | not registered (invalid candidate or caveat) |
| r1dead-evidence-item | 0 |  P13-R05 | fixed  |
| r1dead-evidence-readers | 0 |  P13-R04 | fixed  |
| r1dead-fetch-outcome | 0 |  P13-R06 | fixed  |
| r1dead-tdr6-pages | 0 |  P13-R07 | fixed  |
| r1dead-test-only-api | 1 | not registered (invalid candidate or caveat) |
| r1def-duplicate-atomic-writers | 0 |  P13-R03 | fixed  |
| r1dup-identifier-max | 0 |  P13-R01 | fixed  |
| r1dup-text-cap | 1 | not registered (invalid candidate or caveat) |
| r2bnd-private-cross-module | 0 |  P13-R09 | fixed  |
| r2bnd-private-from-owners-prose | 1 |  P13-R10 | deferred  |
| r2cplx-assess-web | 0 |  P13-R11 | fixed  |
| r2cplx-dossier-input | 1 | not registered (invalid candidate or caveat) |
| r2cplx-intake-args | 1 | not registered (invalid candidate or caveat) |
| r2cplx-lock-brief | 1 | not registered (invalid candidate or caveat) |
| r2cplx-pinned-init | 1 | not registered (invalid candidate or caveat) |
| r3dead-write-error-code | 0 |  P13-R18 | fixed  |
| r3def-currency-in-suffix | 1 |  P13-R20 | decision  |
| r3def-dead-depthtracker-alias | 0 |  P13-R19 | fixed  |
| r3dup-cell-lookalike | 0 |  P13-R17 | fixed  |
| r3dup-published-date | 1 |  P13-R16 | decision  |

Non-zero on fixed rows, known causes: q2tstr-* probes hard-code a 12-file TESTS list and miss the new tests/test_sweep_p13_* files (kills verified by reviewers on copies); q2data-torn-brief-lock exits 1 by mechanism (first lock completes, retry correctly refused). q4data/q4ops probes are round-4 candidates awaiting validation.

Later note (after 0d9098e00): `r2cplx-intake-args.probe` now exits 0 only because the `# noqa: PLR0913` on the public `intake()` suppresses the finding it reads. No refactor of the signature was made, and the candidate (R12–R15 family) stays invalid.
