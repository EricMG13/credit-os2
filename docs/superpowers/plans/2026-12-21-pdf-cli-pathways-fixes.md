# Implementation Plan: PDF CLI Pathways Defect Fixes & Retest

> **For agentic workers:** REQUIRED SUB-SKILL: use `subagent-driven-development` to execute this
> plan task by task. The coordinator plans, dispatches, verifies, and updates shared records; it
> writes no production code directly.

**Date:** 2026-12-21 (Rev 1). **Base:** `origin/main` `32108622aca06877c3d3b72d2576ceab54af9930`.
**Spec:** [`docs/superpowers/specs/2026-12-21-pdf-cli-pathways-fixes.md`](../specs/2026-12-21-pdf-cli-pathways-fixes.md).
**Briefs & Policy:** `<primary checkout>/.superpowers/sdd/pdf-cli-pathways-fixes/` (gitignored, never committed).

**Goal:** Fix all 7 confirmed PDF/CLI/delivery defects (`F1`–`F7`) in three clean, bounded PR slices using **Gemini and Codex models ONLY** with **dual-vendor reviews**, verify via GitHub Actions CI, and retest end-to-end on the Air Canada 5-PDF pack.

**Tech stack:** Python 3.13, stdlib (`json`, `hashlib`, `re`, `pathlib`), Pydantic v2, pytest, TypeScript/Vitest (if `D-PDF-01 = A`). **No new dependency.**

## 0. Rules stated in every brief and reviewer prompt

- **No stubs / fakes** standing in for real behavior in `src/` or `tools/`.
- **No catch-all** hiding a failure unless documented and logged.
- **Answer keys are read-only for implementers:** Spec Section 4 and every `T0` causal test are written first and never edited or weakened by `T1` implementers.
- **TDD:** Every code fix starts with a causal failing test (`T0`) before implementation (`T1`).
- **Nothing heavy runs locally (`docs/rulings/2026-12-15-nothing-heavy-runs-locally.md`):** Never run `pytest`, `tools/quality_gate.py`, `ruff`, `mypy`, `vitest`, `eslint`, builds, dev servers, or browser proofs on the owner's Mac. Reading, editing, `git`, `gh`, and commit hooks only on the Mac. Run tests and quality gates in **GitHub Actions** (`checks.yml` on PR push and `gh workflow run fast-tests.yml -R EricMG13/credit-os2 -f sha=<40-char SHA>`).
- **OS resource safety (macOS):** Keep all test loops ≤ 1,000 and threads/processes ≤ 4; simulate limits via mocks; never use shell `sleep`.
- **PR size cap:** ≤ 800 changed lines per PR (excluding lockfiles).
- **Every report** lists commands with exit codes (or `"not run by this reviewer"` for sandboxed Gemini reviewers) and ends with a `Not verified:` line.
- **Owner merge authority:** Coordinator hands ready PRs to the PR manager with candidate SHA, base SHA, and cleanup manifest at `<primary checkout>/.superpowers/pr-cleanup/<PR>.json`; **never merges** without explicit owner authorization.

## 1. Pre-flight (coordinator)

- [ ] **Prior-art search:** Skipped per global/project rule exemption (every fix is a bug fix inside existing repo modules; no new standalone tool, component, gate, script, or non-trivial module is created).
- [ ] **GitHub target verification:** Verified `origin/main` == `32108622aca06877c3d3b72d2576ceab54af9930` against live `git ls-remote origin refs/heads/main`.
- [ ] **GitNexus status:** Checked `gitnexus status` -> `Repository not indexed.` (no local indexing run on Mac under `2026-12-15-nothing-heavy-runs-locally.md`; recorded as not indexed).
- [ ] **Owner approval:** Present Spec, Plan, Approval Card (`tools/dev_ledger.py card`), and Open Decisions `D-PDF-01`..`D-PDF-04`. Record approval in `<primary checkout>/.superpowers/dev.sqlite` via `tools/dev_ledger.py approve` ONLY after owner explicitly approves.
- [ ] **Plan review (post-approval, before first writer dispatch):** Run Plan Review route (`codex/gpt-6.3-astra/medium/standard` via `tools/dev_dispatch.py`, fallback `gemini/gemini-4-neon-xhigh`) once on this revision; apply any High/Medium plan findings before dispatching writers.

## 2. Model routes (Gemini & Codex ONLY — zero Claude models, dual-vendor reviews)

Every route below is subscription-only (`unmetered: true`, USD 0 metered). **Zero Claude models** are included in the dispatch policy (`clients: ["codex", "gemini"]`).

| Role | Primary route (client / model / effort / tier) | Launch mode | Fallback (only under D632 usage < 0.10 or quota refusal; D633 vendor-skip applies) |
|---|---|---|---|
| Plan review | `codex/gpt-6.3-astra/medium/standard` | `tools/dev_dispatch.py --client codex` | `gemini/gemini-4-neon-xhigh/xhigh/standard` via `dev_dispatch.py --client gemini` |
| Writer (`mx-feature`, incl. fix rounds) | `codex/gpt-6.2-sol/high/ultrafast` | `tools/dev_dispatch.py --client codex --service-tier ultrafast` | `codex/gpt-6.1-terra/high/fast` (`--service-tier priority`) → Antigravity native `mx-feature` (`gemini-4-carbon-high`, reserved via `dev_ledger.py launch`) |
| Writer (`mx-scaffold`) | `codex/gpt-6-luna/medium/fast` | `tools/dev_dispatch.py --client codex --service-tier priority` | `codex/gpt-6.1-terra/medium/fast` → Antigravity native `mx-scaffold` (`gemini-4-hydrogen-low`, reserved via `dev_ledger.py launch`) |
| Task review Slot A (`mx-precise`) | `codex/gpt-6.2-sol/xhigh/ultrafast` | `tools/dev_dispatch.py --client codex --service-tier ultrafast --candidate <SHA>` | `codex/gpt-6.1-sol/xhigh/standard` → none (Slot B must stand) |
| Task review Slot B (`mx-precise`) | `gemini/gemini-4-neon-xhigh/xhigh/standard` | `tools/dev_dispatch.py --client gemini --candidate <SHA>` | `codex/gpt-6.3-astra/high/standard` **only** under D637 same-vendor exception if Gemini exhausted |
| Invariant review (`mx-invariants`) | `gemini/gemini-4-neon-high/high/standard` | `tools/dev_dispatch.py --client gemini --candidate <SHA>` | `codex/gpt-6.3-astra/high/standard` (D637 exception only if writer is Codex) |
| Sensitive / Security review (`mx-adversary`) | `gemini/gemini-4-neon-xhigh/xhigh/standard` | `tools/dev_dispatch.py --client gemini --candidate <SHA>` | `codex/gpt-6.3-astra/high/standard` (D637 exception only if writer is Codex) |
| Root-cause plan (round 2, `mx-autonomous`) | `gemini/gemini-4-neon-xhigh/xhigh/standard` | `tools/dev_dispatch.py --client gemini --candidate <SHA>` | `codex/gpt-6.3-astra/high/standard` (D637 exception only if writer is Codex) |
| PR Combined Pass 1 (D626/D539) | `codex/gpt-6.3-astra/high/standard` | `tools/dev_dispatch.py --client codex --candidate <SHA>` | none (combined prompt `.agents/skills/dev/combined-review-prompt.md`) |
| PR Combined Pass 2 (D626/D539) | `gemini/gemini-4-neon-xhigh/xhigh/standard` | `tools/dev_dispatch.py --client gemini --candidate <SHA>` | `gemini/gemini-4-neon-high/high/standard` |
| PR Pre-merge Claude seat (D539) | **Omitted per owner instruction (`D-PDF-04`)** | n/a | Recorded as an owner-approved named gap in each PR body; never filled by a second Codex/Gemini run |

**Dual-vendor invariant:** For every code task, both Slot A (Codex) and Slot B (Gemini) MUST return before the task is accepted. If a Gemini writer fallback is ever used, Slot A (Codex) supplies the cross-vendor review and Slot B (Gemini) is paired with Codex; every judging role strictly obeys D633 vendor-skip.

## 3. Delivery slices (3 independent code PRs + 1 retest verification)

Slices `S1`, `S2`, and `S3` touch disjoint files and can be built cleanly on `origin/main` in parallel (up to 2 active builders + 2 reviewers/verifiers, within the 4-worker ceiling).

| Slice | PR Branch | Defects | Files Touched | Sensitive? | Estimated Diff |
|---|---|---|---|---|---|
| **S1** | `fix/pdf-source-text-chips-driver` | F1, F2, F4 | `src/deploy_workflow/owners/cpos_launch.py`, `src/deploy_workflow/model/handoff.py`, `src/deploy_workflow/credit_os_chips.py`, `tools/host_codex_driver.py`, `tests/test_pdf_source_text_and_driver.py` | **Yes** (trust boundary: path confinement, symlink checks, hash pinning, D668 bundle isolation) | ~420 lines |
| **S2** | `fix/host-cp8-signal-authority` | F3 | `src/deploy_workflow/owners/cpos.py`, `tests/test_host_cp8_signal_authority.py` | **Yes** (security / signal authority provenance & tamper resistance) | ~180 lines |
| **S3** | `fix/forecast-snapshot-ocr-citations` | F5, F6, F7 | `src/deploy_workflow/owners/cp2g.py`, `src/deploy_workflow/owners/cpos_forecast.py`, `src/deploy_workflow/owners/cpos_launch.py` (only `_forecast_issues` + `_marked_ocr`), `src/deploy_workflow/owners/cpos_launch_prompts.py`, `src/deploy_workflow/prompts/texts/forward_credit_model.md`, `src/deploy_workflow/credit_snapshot.py`, `src/deploy_workflow/method_scripts_completeness.py`, `docs/rulings/2026-12-21-layer1-forecast-acceptance.md` (if `D-PDF-02=A`), `tests/test_pdf_forecast_snapshot_ocr.py`, `web/src/snapshot/engines/modelEngine.test.ts` (if `D-PDF-01=A`) | **Yes** (financial model math if `D-PDF-01=A`) | ~360 lines |
| **S4** | *(no code PR; `VERIFICATION.md` update)* | Retest all F1–F7 | `~/cos-live/pdf-pathways-cli-20261221-retest/`, `VERIFICATION.md` | Gated on `D-PDF-03` | — |

*(Note: `S1` and `S3` both touch different functions in `src/deploy_workflow/owners/cpos_launch.py`: `S1` touches `_issuer_files`/`_pin_one_issuer_file`/`_write_prepared_files`; `S3` touches `_forecast_issues`/`_marked_ocr`. Keep diffs tightly localized so PR merge conflict risk is trivial, or stack `S3` on `S1` if preferred during execution.)*

### Slice S1 tasks (F1, F2, F4)
- [ ] **S1-T0 (Answer-key causal tests, route: `mx-feature`):** Create `tests/test_pdf_source_text_and_driver.py` implementing `AK-S1-1`, `AK-S1-2`, `AK-S1-3`, and `AK-S1-4` (including symlink refusal, tampered manifest/extract fail-closed checks, transient OCR failure non-caching, and `CONVERTED_SUFFIXES` parity). Push & verify red in GitHub Actions (`fast-tests.yml`). Commit.
- [ ] **S1-T1 (Implementation, route: `mx-feature`, fresh writer):** Implement Spec S1-1 (`cpos_launch.py`, `model/handoff.py`), S1-2 (`credit_os_chips.py`), and S1-3 (`tools/host_codex_driver.py`). Do not edit `S1-T0` tests. Push & run `checks.yml` + `fast-tests.yml` targeting `tests/test_pdf_source_text_and_driver.py`, `tests/test_credit_os_chips.py`, `tests/test_qa_p637_fix1.py`, `tests/test_qa_pr636_fix1.py`, `tests/test_cpos_ocr_citations.py`. Commit.
- [ ] **S1-Review:** Dual-vendor Task Review Pair (Slot A `codex/gpt-6.2-sol/xhigh/ultrafast` + Slot B `gemini/gemini-4-neon-xhigh`) + `mx-adversary` (`gemini/gemini-4-neon-xhigh`) on symlink/path/hash/D668 bundle trust boundaries. Fix rounds capped at 2 (round 1 `mx-feature`, round 2 `mx-autonomous` root-cause plan + fresh `mx-feature`, else escalate to owner).

### Slice S2 tasks (F3)
- [ ] **S2-T0 (Answer-key causal tests, route: `mx-feature`):** Create `tests/test_host_cp8_signal_authority.py` implementing `AK-S2-1` (completed host run seals every module's `.signal_authority.json` & `review["signal_authority_sha256"]`, `run_signal_authority()` passes, second host run discovers prior for `CP-8`, tampering/deleting any module's sidecar fails closed with `SignalAuthorityRevoked`, non-host paths unchanged). Push & verify red in GitHub Actions. Commit.
- [ ] **S2-T1 (Implementation, route: `mx-feature`, fresh writer):** Implement Spec S2-1 in `src/deploy_workflow/owners/cpos.py`. Do not edit `S2-T0` tests. Push & verify green in GitHub Actions against `tests/test_host_cp8_signal_authority.py`, `tests/test_cpos_signal_authority_runtime.py`, `tests/test_cpos_signal_resume_and_cp8.py`, `tests/test_cpos_launch_host.py`. Commit.
- [ ] **S2-Review:** Dual-vendor Task Review Pair (Slot A Codex + Slot B Gemini) + `mx-invariants` (`gemini/gemini-4-neon-high`) against `I-S2-1`..`I-S2-4` + `mx-adversary` (`gemini/gemini-4-neon-xhigh`) on provenance sealing & revocation tamper checks.

### Slice S3 tasks (F5, F6, F7)
- [ ] **S3-T0 (Answer-key causal tests, route: `mx-feature`):** Create `tests/test_pdf_forecast_snapshot_ocr.py` (and Vitest case in `web/src/snapshot/engines/modelEngine.test.ts` if `D-PDF-01 = A`) implementing `AK-S3-1`, `AK-S3-2`, and `AK-S3-3`. Push & verify red in GitHub Actions. Commit.
- [ ] **S3-T1 (Implementation, route: `mx-feature`, fresh writer):** Implement Spec S3-1 (per approved `D-PDF-01`/`D-PDF-02`), S3-2 (`credit_snapshot.py` & `method_scripts_completeness.py`), and S3-3 (`cpos_launch.py` `_marked_ocr`). Write ruling `docs/rulings/2026-12-21-layer1-forecast-acceptance.md` if `D-PDF-02 = A`. Push & verify green in GitHub Actions against `tests/test_pdf_forecast_snapshot_ocr.py`, `tests/test_cpos_ocr_citations.py`, `tests/test_workbook_refusals.py`, `tests/test_credit_snapshot.py`, `tests/test_cp2g*.py`, `tests/test_cpos_forecast*.py`, and `tests/test_repo_rules.py`. Commit.
- [ ] **S3-Review:** Dual-vendor Task Review Pair (Slot A Codex + Slot B Gemini) + `mx-invariants` (`gemini/gemini-4-neon-high`) if `D-PDF-01 = A` (checking exact Decimal sign & Credit Snapshot parity).

### Slice S4: End-to-End PDF CLI Retest (gated on `D-PDF-03`)
- [ ] Create integrated candidate branch combining S1 + S2 + S3 (or run on merged `origin/main` after owner authorizes merges).
- [ ] Execute the 4 host-mode Air Canada PDF CLI runs + offline readiness matrix + `credit_os_chips` / `host_codex_driver` / `credit_snapshot` / relaunch-timing verification against `~/cos-live/pdf-pathways-cli-20261221/` into fresh `~/cos-live/pdf-pathways-cli-20261221-retest/`.
- [ ] Record base SHA, candidate SHA, exact before/after metrics (`excerpts_resolved`, `hash_matches_inventory`, relaunch seconds, `CP-8` prior discovery, `CP-1` forecast publication, `credit_snapshot` warnings & blocks, OCR retry count), and any remaining gaps in `VERIFICATION.md` (staying under 1,000 lines).

## 4. Per-PR Finish Checklist (every code PR: S1, S2, S3)

1. Push branch & open PR with scoped pre-merge checklist.
2. GitHub Actions `checks.yml` green (includes `tools/quality_gate.py --base origin/main`, ruff, mypy, security checks, repo rules).
3. Run `confidence-review` and `rewrite-tournament` (post-edit mode on nontrivial changed functions) once on the branch diff.
4. Run PR dual-vendor Combined Reviews on the candidate SHA with `.agents/skills/dev/combined-review-prompt.md`:
   - Pass 1: `codex/gpt-6.3-astra/high/standard`
   - Pass 2: `gemini/gemini-4-neon-xhigh/xhigh/standard`
   - Note D539 Claude pre-merge seat as owner-approved named gap (`D-PDF-04`).
   - Record browser proof status (`pending cloud execution` if no cloud browser runner ran `proof:connected`).
5. Apply all High, Medium, and in-diff Low/nit findings; out-of-diff findings go to `<primary checkout>/.superpowers/sdd/pr-inventory/end-batch.md`.
6. Write cleanup manifest at `<primary checkout>/.superpowers/pr-cleanup/<PR>.json` and present PRs to owner / PR manager with candidate SHA and base SHA. **Never merge without owner's explicit word.**

## 5. Ceilings & Ledger

- **Spend cap:** USD 0 metered (`unmetered: true`, subscription Codex & Gemini CLI only).
- **Workers ceiling:** max 4 active workers (max 2 concurrent builders + 2 reviewers/verifiers).
- **Per-attempt timeout:** 3,600 seconds (`max_attempt_seconds: 3600`).
- **Wall-clock deadline:** 24 hours from owner approval.
- **Fix rounds:** max 2 substantive rounds per task (round 1 `mx-feature`, round 2 `mx-autonomous` + fresh `mx-feature`), else escalate to owner.
- **Ledger (`VERIFICATION.md` + `<primary checkout>/.superpowers/dev.sqlite`):** One line per task (`S1-T0`, `S1-T1`, `S2-T0`, `S2-T1`, `S3-T0`, `S3-T1`) in `task=<id> agent=<name> route=<client>/<model>/<effort>/<tier> fix-rounds=<n> gates-first-pass=<y|n|n/a>` format.
- **Done line:** Every slice (`S1`, `S2`, `S3`) is a merge-ready PR with passing CI checks and clean dual-vendor reviews (H=0, M=0), each slice's answer key passes, and `S4` retest evidence is recorded in `VERIFICATION.md` (subject to `D-PDF-03`).
