# Ruling: CP-1D coverage period, Lead 20-word cap, CP-5 non-blocked YAML & T5.9 codes, and Cycle 3 Mac host runs

**Status:** ruled by the owner 2026-12-31 (`"both approved"`, after Cycle 2 real-PDF verification across `air-canada`, `allwyn-ag`, `altice-france`, `tdg`). **By:** owner.

## 1. S4-1 — `CP-1D` Coverage data one-period rule
- `CP-1D` writes all three Coverage data fields (`add-backs as a share of EBITDA`, `quality-adjusted EBITDA`, `quality-adjusted leverage`) under one current assessment `Period`; when leverage uses a balance-sheet date and add-backs use a flow period, note both in the `Basis` column (prompt-only alignment; `_coverage_rows` unchanged).

## 2. S4-2 — `Lead:` checker word cap `15 -> 20` (amends D-34)
- Amends D-34 in [redo review](2026-11-30-redo-review.md): writer guidance in `READER_METADATA_RULES` and `cp-news-issuer-news/SKILL.md` stays at 15 words as the stylistic target, while `prose_checks.lead_issues` raises its enforced ceiling from `15` to `20` words.
- **Tradeoff:** a 5-word figure-insertion buffer avoids Attempt-3 churn when inserting a stated paragraph figure into a `Lead:` line while keeping Leads capped at 20 words.

## 3. S4-3 — `CP-5` no-YAML-frontmatter & `T5.9` exact module codes
- Non-blocked CP-OS handoffs carry six canonical H2 headings (`## Request` through `## Next module`) and omit YAML front matter (preserving `module_status: Blocked` front matter under `PRESENCE_RULE`); `CP-5` must not log absent YAML front matter, missing front-matter fields, or CP-OS's six H2 headings in place of legacy six headings as a finding, gap, or clearance blocker.
- In `T5.9`, `CP-5` writes exact delivered upstream module codes (e.g. `CP-1`, `CP-2D`, comma-separated if multiple) in the `Module` column, never prose group labels.
- Hybrid `CP-5Q*`/`CP-5QL*` audit prompts (`cpos_cp5_plan.py`) remain out of scope while `CP5_HYBRID_PATHWAYS` is empty.

## 4. Cycle 3 Mac host offline execution exception
- Amends [nothing heavy runs locally](2026-12-15-nothing-heavy-runs-locally.md) for Cycle 3 offline real-PDF verification only: `1` launcher + `<= 4` `codex exec` clients + D1119 PDF audit (`--tier ultrafast`, `$0` API spend) across 5 issuers (`air-canada`, `allwyn-ag`, `altice-france`, `virgin-media-o2`, `tdg`). Automated tests, CI gates, builds, dev servers, and browser proofs continue to run only in cloud/CI or a Codespace.
