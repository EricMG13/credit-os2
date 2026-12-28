# Final audit sweep · 30 November 2026

The base is the live GitHub `main` revision used at launch. The artifact and runtime checks identify the tested code revision. The draft's evidence commits record the same source tree for the code under review. Approval D-38 raised the native worker ceiling to six. Incremental provider spend was USD 0.

| Item / Check | Scope / Identity | Baseline -> Final (or Exit) | Guard / Artifact |
|---|---|---|---|
| BASE & Tree | origin/main SHA -> candidate SHA | `7ec20130b432394e216e0f86f97cf44c09cf5da9` -> `a1faf4d3eb329bdc8779ea091fbca284f4def185`. Final code tree matches the Stage 2 seal. | [knowledge.md](knowledge.md), [progress.md](progress.md) |
| Gates & Tests | quality_gate, pytest, web, fallow, proof:connected, gitleaks | 0 quality findings, five import contracts, 14,422 Python passes with one historical skip, 10,636 Vitest passes across 696 files at 98.42% merged line coverage, 84 Node script passes, Fallow 3.8.1 clean, both secret scans exit 0. Locked dependencies, lint, formatting, types, dependency audit, duplication, build, file gates and connected proof passed. | Private Stage 5 run logs and offline browser artifacts `run-cY9IFx` and `run-h9ln2t` |
| Refactoring Rows | Fixed / Deferred / Decision / Not-a-defect | Four fixed. Three structural rows deferred. Two baseline environment observations. One performance trial reverted and deferred. | [register.md](register.md) |
| Perf Dimensions | Production & CI/test Median +/- IQR or deterministic bytes | Final clean build identical to the Stage 3 seal, 4,497,978 raw bytes and 1,309,266 gzip-9 bytes. Reverted Coverage trial reached 48 reads from 1,312. Protected matched latency evidence was incomplete. | [measurements.md](measurements.md) |
| PR(s) & Verdict | Unmerged PR URL(s) (<=800 lines), mx-architect H/M/L | Independent verdict CLEAN, H0/M0/L0. [Draft PR #230](https://github.com/EricMG13/credit-os2/pull/230) targets `main`. 477 changed lines. | [report.md](report.md) |

The tracked secret gate now covers nine TypeScript files missed by the base directory pass while retaining nested archive scanning. Ruff formatting attribution follows removed lines and proven insertion anchors. Credit Snapshot and sector refresh share the RV header recognizer. Exact values and provenance matched on the 811-row retained source and focused fixtures.

The first Python shard exceeded the local time budget. Three smaller invocations completed the same selection. An unchanged Signal timing assertion passed on a separate rerun. Vitest retained eight disjoint coverage blobs. The merged suite applied the repository's 80% line requirement and passed.

The synthetic connected browser journey passed in Chrome and Edge with zero non-loopback page requests. At 1024 × 900 and 1440 × 900 the Forecast test held the preexisting fallbacks, floors and rounding and retained FY2026E values of 1.23x, 1.80x and 500. The independent visual review drove chart and table states and the evidence drawer. The official Impeccable URL scan returned identical findings on base and candidate at each size, nine and eight respectively. Both serving origins published clean manifests and returned all 33 listed assets with the recorded hashes. The GitNexus graph mapped 25 symbols and three chart flows. Direct source review covered cross-file Python calls and the shell entry point.

Not verified: Live provider and live-issuer delivery, Windows Work-PC release rehearsal, weekly slow/marked tests and the historical retained-run fixture, mutation testing, mobile or assistive technology visuals, Library LCP, protected latency for the reverted trial, and independent native model and effort telemetry.
