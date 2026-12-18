# Instruction compaction: index method files and read them on demand, 2026-12-18

Step: measurement only. No launcher, prompt or method text was changed and no issuer run was made.
Added: `tools/instruction_compaction.py` (offline sizes) and `tools/instruction_compaction_probe.py`
(model probe). Results in this folder.

## Bottom line

- `compact-v1` already sends CP-3, CP-5 and CP-6 their upstream handoffs as an index plus on-demand
  reads. The same idea applied to each module's **method files** would cut the deep pathway's
  instructions by 29% if SKILL.md stays inline (`refs`), or 56% if every large method file is
  indexed (`all`). The four largest modules gain most: CP-4, CP-3, CP-6 and CP-5 save 37 to 52%
  with `refs`.
- On a model probe (Sonnet 5.5, low effort, 8 modules, 2 trials) both variants kept most method
  detail: 86/90 questions correct with full instructions, 80/90 with `refs`, 84/90 with `all`. The
  gap is near this probe's noise floor: several `refs` misses were on SKILL.md text that `refs`
  keeps inline.
- `all` is not safe: it caused register-list errors in 5 of 16 runs (CP-4 dropped its seven T4
  registers, CP-2A dropped T2B registers, CP-3 added a cut register). `refs` caused none.
- Recommendation: `refs` for CP-4, CP-3, CP-6 and CP-5 only, after a paid trial on real handoffs.
  Before CP-4 is included, keep inline the runbook passages that override the general rule (see
  CP-4 below). Modules under about 20k tokens save little; CP-1D and CP-NEWS grow under `refs`.
- Not measured: Sol (gpt-6.1-sol). This environment has no Copilot sign-in and no OpenAI key. The
  probe takes `--model` and `--effort`, and its questions are saved, so a Sol run is comparable.

## Basis

| | |
| --- | --- |
| Tree | `main` at `9118510` |
| Instructions | Deep pathway prepared offline on the synthetic issuer (`cp1_check_proof.prepare_pathway`); 21 modules; CP-8 and CP-L10 are not in this preset |
| Token figures | Estimates at 3.85 bytes per token (`BYTES_PER_TOKEN_ESTIMATE`), not a provider's count |
| Compaction | A method file of 4 KiB or more is replaced by its sha256, size and headings at exact byte offsets (`handoff_transport.heading_index`) and read back verbatim in 10 KiB chunks (`read_handoff`). `refs` keeps the first method file (SKILL.md or the module's own method) inline; `all` does not. Nothing is summarised, in line with the 2026-11-25 instruction-length review |
| Probe | Per module 4 questions from reference passages and 2 from the first method file, written once by a model and saved (`*.probes.json`); plus the register list, keyed from the instructions' own `required_register_ids` less their Register scope cuts and routing registers. A model grader at medium effort marks answers against the passage. Calls through the `claude` CLI |
| Scope | A question-and-answer probe of what a module knows its method requires. It is not a module run, reads no issuer source, and does not show what a module would write |

## First-prompt instruction size (deep pathway, tokens)

`sizes-deep_credit_assessment.json` holds every row.

| Module | Full | `refs` | Saved | `all` | Saved |
| --- | --- | --- | --- | --- | --- |
| CP-4 | 51,834 | 24,979 | 52% | 14,961 | 71% |
| CP-3 | 47,908 | 27,176 | 43% | 13,828 | 71% |
| CP-6 | 35,473 | 22,424 | 37% | 12,049 | 66% |
| CP-5 | 30,925 | 16,095 | 48% | 10,697 | 65% |
| CP-1A | 28,083 | 19,931 | 29% | 10,274 | 63% |
| CP-2A | 27,572 | 20,680 | 25% | 11,239 | 59% |
| 15 smaller modules | 7,631 to 25,893 | | −2% to 35% | | −2% to 62% |
| **Total** | **491,379** | **350,284** | **29%** | **216,290** | **56%** |

For CP-3, CP-5 and CP-6, whose handoffs are already compact, `refs` would take about 21k, 15k and
13k tokens off a first prompt. Reads add tokens back during the run: the probe read 28 KB a run
with `refs` and 66 KB with `all`, on six targeted questions. A real module run may read more.

## Probe results (Sonnet 5.5, low effort, `sonnet-5-5-low/`)

| Module | Full | `refs` | `all` |
| --- | --- | --- | --- |
| CP-0 | 10/10 | 9/10 | 10/10 |
| CP-1A | 12/12 | 11/12 | 11/12 |
| CP-2A | 9/10 | 9/10 | 10/10 |
| CP-2G | 10/10 | 10/10 | 10/10 |
| CP-3 | 12/12 | 10/12 | 10/12 |
| CP-4 | 12/12 | 12/12 | 12/12 |
| CP-5 | 9/12 | 9/12 | 10/12 |
| CP-6 | 12/12 | 10/12 | 11/12 |
| **Total** | **86/90** | **80/90** | **84/90** |
| Register errors not also made with full instructions | | 0 runs | 5 runs |

Two answer-key limits, the same in every variant: CP-0's P1 to P8 and CP-2A's T2DS ids are counted
as misses or extras with full instructions too, so they are not compaction errors.

## CP-4: a reference file that overrides inline text

An earlier probe of the same design (main at PR #66, 2026-11-18, results not retained; recorded in
the session that wrote this report) drew different CP-4 questions. There CP-4 fell from 11/12 to
6/12 (`refs`) and 7/12 (`all`), and the cause was specific: the general rule writes an undisclosed
value as `[Insufficient Information]`, and the CP-4B runbook overrides it for entity, guarantee and
security tables (render `—`, keep the row, add a gap-ledger note). Compacted, the model read the
general rule and never fetched the override. This run's questions did not sample those passages,
so it neither confirms nor clears that risk. Any method whose reference file refines inline text has
it; for CP-4 the fix is to keep the runbook rendering rules inline.

That earlier probe agreed on the rest: Sonnet at default effort scored 89/83/82 of 92 (full, `refs`,
`all`), with 0 and 3 register-error runs; at low effort 88/83/80, with 1 and 5.

## Reproduce

```bash
uv run python tools/instruction_compaction.py --prepare SCRATCH_DIR --json sizes.json
uv run python tools/instruction_compaction_probe.py SCRATCH_DIR/instructions OUT_DIR --effort low
uv run python tools/instruction_compaction_probe.py SCRATCH_DIR/instructions OUT_DIR --summary-only
```

Copy `sonnet-5-5-low/*.probes.json` into a new OUT_DIR to ask another model the same questions.
`tools/cp1_check_proof.py --instructions` currently stops at the `covenant_refinancing` pathway
(it prepares every pathway with a USD 50 cap; that pathway's ceiling is USD 20); this tool prepares
only the deep pathway, which is unaffected.

Not verified: Sol or any non-Claude model; real module output on TDG or any issuer; total billed
tokens across a run's turns; question sets other than these two draws; the answer keys' CP-0 and
CP-2A quirks.
