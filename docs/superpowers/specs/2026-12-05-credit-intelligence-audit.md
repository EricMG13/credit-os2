# Cross-Session, Live Base `f96681886`, Open-PR, `mx-advisor` & Codex Astra High Audit Record (Revision 13)

**Date:** 2026-12-05 · **Live Target Base (`EricMG13/credit-os2` `main`):** `f96681886fa430d3c2ea5fcae82aea5abe9e2865`  
**Paired Documents:** `credit_intelligence_spec_plan.md` (`spec-rev-13` / `plan-rev-13`), `draft_rulings_credit_intelligence.md` (Rev 13), `dispatch_policy.json` (multi-client `gemini` + `codex`, 8 routes)

---

## 1. Live Target Base (`f96681886`) Status & Merged Prerequisites

Reconciled at Pre-Flight `T0` onto live `origin/main` = `f96681886fa430d3c2ea5fcae82aea5abe9e2865` (`Merge pull request #346 from EricMG13/feat/host-mode-port`, following Codex Astra High Round 11 against pinned `a346cde14`; zero `AGENTS.md` diff between `a346cde14` and `f96681886`), which includes all merged prerequisites: **PR `#346`** (host mode `cpos_launch_host.py`), **PR `#364`** (`D-ORC-008`), **PR `#365`** (`D-DLV1-001`), **PR `#366`** (`D-ORC-006/007/011`, `D-MRS-009`), **PR `#370`** (`D-DLV1-002..012`), **PR `#394`**, **PR `#395`** (`D-SIG-064`), **PR `#404`** (`D-SVC-301` closed stop reasons), **PR `#405`** (`D-DLV1-005`), **PR `#408`** (`D-WRP2-107`/`108`/`D216`), **PR `#412`** (`D216` + `.importlinter` Layer 5), **PR `#428`** (`D-ORC-302`), **PR `#429`**, **PR `#430`** (`check_outgoing_query` D169–D213), **PR `#431`**, **PR `#432`**, **PR `#433`** (Coverage PR 0A — live 6th `AGENTS.md` delivery exception), **PR `#434`** (Coverage PR 0B), **PR `#435`**, **PR `#436`** (dev-ledger native multi-client `["gemini", "codex"]` + Astra `high` standard-speed support), and **PR `#437`** (RV Book v2).

---

## 2. Exact Open-PR Overlap Register (1 Remaining Open PR on `EricMG13/credit-os2` as of 2026-12-05 18:02 UTC)

| PR | Base → Head @ SHA | Exact Intersecting Paths | Affected Slice / Coordination Rule |
|---|---|---|---|
| **#424** | `main` → `claude/credit-snapshot-fable-design-19b9bd@c436e44aa` | **`.importlinter`, `AGENTS.md`** *(plus Credit Snapshot sheets — edits the delivery-exceptions paragraph!)* | **S1.0a, S1.1:** Reconcile `AGENTS.md` delivery-exceptions paragraph cleanly alongside `#424` and additive `.importlinter` Layer 5; never touch `credit_snapshot.py`. |

*(PRs `#346`, `#365`, `#404`, and `#437` merged cleanly into live `origin/main` `f96681886` prior to `T0`.)*

---

## 3. Coverage Re-Design (`#433`/`#434`, Merged on `main`) Reader, Cache, Publisher & Wave 2C/2D Gating

1. **Zero-SQLite-in-Coverage + Signal-Owned Freshness Boundary + Coverage PR 2C Gate (`R5-C1`, `R6-W2`, `R7-W2`):** Preserves `docs/rulings/2026-12-05-coverage-workbench-and-rv-book.md` §4 item 4 (**Coverage `coverage*.py`/`coverage_engine/` performs ZERO SQLite opens, writes, or WAL sidecars on `signal.db`**) while presenting an explicit scoped amendment in `draft_rulings_credit_intelligence.md` §0 & §1 item 9: `deploy_workflow/signal/store.py` increments durable `meta.signal_generation` and `meta.policy_epoch` atomically, and `react_frontend/signal_host.py` owns BOTH the serialized publisher AND `SignalHost.verify_projection_freshness(store_id, policy_epoch)`. **ONLY when `hasVendorEmail == true`** — across fresh, `SnapshotRevision` ring, endpoint-cache, AND timeout-fallback reads — Coverage delegates freshness verification to `SignalHost` inside its `200 ms` budget, failing closed by stripping all `vendor_email` rows (`signalState: "stale"`). **`S1.3a-1` unit-tests `SignalHost`'s publisher/freshness/timeout boundary, while publishing `vendor_email` rows to Coverage stays disabled by default (`publish_vendor_to_coverage = False`) until Coverage PR 2C lands AND integrated `EX-1` verifies 2C's real ring, endpoint cache, and timeout fallback!**
2. **Coverage Wave 2D Prerequisite (`R5-W4`), `AGENTS.md` & Work-PC Docs:** `S1.5` is explicitly gated on Coverage **PR 2D** (`2026-12-05-coverage-workbench.md` §4.2 & §8 PR 2D) landing on `origin/main` (or owner-directed `S1.5-pre` implementing 2D's exact contract so `EX-3` always runs against the actual shared authorizer). `S1.0a`–`S1.4` and Slice 2 (`S2.1`–`S2.5`) have zero Wave 2D dependency.

---

## 4. Final Codex Astra High Round 11 Dispositions (All 3 Criticals & 6 Warnings Folded into Rev 13 per Owner Option A)

*(Rounds 1–10 verified clean; Round 11 was the final Astra documentation review per owner instruction, with all 9 findings incorporated directly into Revision 13 prior to Pre-Flight `T0`.)*

| Round 11 ID | Codex Astra High Round 11 Finding | Exact Resolution in Revision 13 |
|---|---|---|
| **R11-C1** | Detached `RetainedHandoff` carrying only legacy fields could not prove pre-feature origin (`test_cpos_launch.py:9318`). | Required independently verifiable pre-feature origin evidence (signed pre-feature `delivery.json` lacking `signal_authority_schema`, `CP-NEWS`, and any module `signal_authority_sha256`) for any legacy exemption; post-feature bare legacy-field pin fails closed with 0 downstream calls in `EX-4`. |
| **R11-C2** | Revoked content could survive a 3-tree purge in `live/modules/<invocation-digest>/invocation.json`, current-run `inputs/<sha>`, or `pending-deliveries/<uuid>/`. | Bound cleanup to affected invocation digests and ALL unpublished current-run copies (`live/modules/<module>/`, `live/modules/<invocation-digest>/invocation.json`, `live/raw/`, outer `requests/<module>/`, current-run `inputs/<sha>`, and `pending-deliveries/<uuid>/` before rename); `EX-4` scans the entire unpublished run tree while preserving original completed bundles, clean siblings, spend & audit records. |
| **R11-C3** | `1 -> 0 -> 1` entitlement re-enable made a previously revoked historical handoff or sealed news pack pass verification again. | Added monotonic per-source `sources.ai_epoch` & `sources.excerpt_epoch` in `_MIGRATION_12` (incremented on every `1 -> 0` revocation), recorded in `<attempt>.signal_authority.json`, `delivery.json`, and `news_pack_sealed.json`, and enforced on every verify so `1 -> 0 -> 1` never resurrects old revoked artifacts (`EX-4`). |
| **R11-W1** | AI-only withdrawal (`--ai=0`) left derived `issuer_story_ai` verdicts stale and caused `UNIQUE` collision on reprocessing (`issuer_ai.py:144`). | Extended `--ai=0` (and `--shared-excerpt=0`) atomic policy transitions to delete/invalidate derived `issuer_story_ai` verdicts alongside `story_ai` while keeping `stories.summary` & `stories_fts` intact on AI-only revocation, testing reprocessing after re-enable in `EX-1`. |
| **R11-W2** | Shared `fetch_page()` cache returned rows before checking module discovery provenance and `_register_retained()` exposed all indexed rows (`weblookup.py:819`, `handoff.py:988`). | Checked calling module's discovery provenance BEFORE returning shared cached rows and scoped `_register_retained()` strictly to rows qualified by `task.module_id`, preserving shared SHA-256 body storage while charging each qualifying module independently (`EX-5`). |
| **R11-W3** | Deleting the entire counter-only `live/web/` directory reset the search allowance (`submissions.py:1939`). | Initialized `web/search_counts.json` at run start whenever a planned module is in `WEB_LOOKUP_MODULES` and anchored `"web_search_accounting": "search_counts/1"` outside `live/web/`, failing closed on whole-directory loss while accepting legitimate never-started runs (`EX-5`). |
| **R11-W4** | `S2.2` assigned a normal Run Start `CP-NEWS` proof before `CP-NEWS` enters the registry in `S2.3` (`submissions.py:2334`). | Assigned registered `CP-DR` normal-Run-Start counter/SEC-only/whole-dir-loss Resume proofs to `S2.2` and exact `CP-NEWS` 12-search & SEC-only normal-Run-Start proofs to `S2.3`. |
| **R11-W5** | Documented `codex exec` launch omitted explicit `service_tier="default"` and `1800s` wall-clock cap. | Added `-c 'service_tier="default"'` and explicit `1800s` subprocess cap to the Codex Astra High launch protocol and required recording observed route evidence in `.superpowers/dev.sqlite` (or queueing if unverifiable). |
| **R11-W6** | Direct `run_comparison()` lacked a proof that resolved Delivery-only `display_only_url` links stay outside model-readable `CP-8` sources (`cpos.py:1864`). | Kept resolved `display_only_url` metadata strictly in `news_pack_sealed.json` / UI delivery trace metadata outside `run_comparison()`'s model-readable files and added a golden-portal-URL direct-comparison proof in `EX-4`. |
