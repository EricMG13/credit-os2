# Findings & Register Schema

Investigators write per-lane JSONL into `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/raw/`. Skeptics validate and promote confirmed rows into `docs/sweeps/final-audit-sweep/runs/<YYYY-MM-DD>/register.md` (max **40 rows** total across the sweep).

## JSONL Fields (Refactoring & Optimization Rows)

| Field | Type | Required / Notes |
|---|---|---|
| `id` | string | `REF-001`..`REF-040` or `PERF-001`..`PERF-040` (max 40 combined). |
| `lane` | string | `refactor` or `perf`. |
| `status` | string | `open`, `fixed-at-base`, `fixed`, `duplicate`, `deferred`, `decision`, `not-a-defect`, `platform-only`. |
| `severity` | string | `High`, `Medium`, `Low`, `Info` (`High`/`Medium` sensitive paths require `mx-invariants`/`mx-adversary`). |
| `root_cause` | string | Concise single-root-cause statement; duplicates reference owning `id`. |
| `owned_paths` | string[] | Exact file paths (must be disjoint across concurrent Stage 2/4 writers). |
| `evidence` | string[] | Measured output: `fallow`/`knip`/`jscpd`/`ruff`/`.importlinter` or profile/trace summary path. |
| `probe` | string | Reproducer command or probe script path under `.superpowers/sdd/final-audit-sweep-<YYYY-MM-DD>/probes/`. |
| `protected_invariants` | string[] | Contract invariants/behavior verified preserved. |
| `decision_ref` | string | `none`, or `OD-*` / owner decision ID if blocked. |
| `fix_commit` | string | Candidate SHA or patch identity when `fixed`; `none` otherwise. |
| `checks` | string[] | Exact commands + exit codes verifying the disposition. |

## Additional Required Fields for `lane: "perf"`

| Field | Type | Required / Notes |
|---|---|---|
| `workload` | string | `production` or `ci-test` (never mix in one comparison). |
| `dimension` | string | e.g. `route-lcp-ms`, `bundle-gzip-bytes`, `retained-heap-bytes`, `pdf-ocr-ms`, `pytest-critical-s`. |
| `harness` | string | `chrome-devtools-mcp`, `playwright-cdp`, `cprofile-tracemalloc`, `vite-bundle`, or `pytest-durations`. |
| `baseline_stat` | object | `{ "k": int, "warmup": int, "median": number, "iqr": number, "unit": string }` (`iqr=0` for deterministic). |
| `after_stat` | object\|null | Identical shape & harness on final candidate tree; `null` until measured. |
| `impact` | integer | `1..5` per `CONTRACT.md` §5 numeric bands. |
| `confidence` | integer | `1..3` (`>= 2` required for launch). |
| `risk` | integer | `1..5` (include named invariant if `>= 4`). |
| `score` | number | `impact * confidence / risk` (`>= 2.0` required for launch). |
| `acceptance` | string | `accepted` (`>= threshold` AND `>= 2*max(iqr)`), `rejected-noise`, `rejected-regression`, or `deferred`. |
| `guard` | string | Deterministic work-count/byte/allocation test or `none` if deferred. |
