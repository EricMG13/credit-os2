# Changes for the work PC

From `72bf104e1bbe` (the version the work PC last adapted) to `d3d75f9f9f92` (2026-12-01T04:03:53Z). 18 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `9eae12a8` 2026-12-01 docs(work-pc): change pack for 72bf104e
- `d3d75f9f` 2026-12-01 Flag doubtful Signal issuer matches with Luna (Merge pull request #252 from EricMG13/feat/signal-issuer-match-check)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +10 −52 | L7-16, removed after L957 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/signal/issuer-match-check.md` | +24 −0 | L1-24 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/signal/ai_call.py` | +4 −1 | L190, L200-201, L295 |
| modified | `src/deploy_workflow/signal/ai_gate.py` | +6 −3 | L62, L112, L198, L297, L361-362 |
| modified | `src/deploy_workflow/signal/ai_labels.py` | +8 −7 | L266-269, L271-272, L275-276 |
| modified | `src/deploy_workflow/signal/ai_pass.py` | +57 −12 | L42, L81-90, L149-155, L157-166, L171-173, L196, L217-218, L240-245, L261, L263-267, L269-270, L275, L280-286, L332 |
| modified | `src/deploy_workflow/signal/ai_price.py` | +2 −0 | L16, L26 |
| added | `src/deploy_workflow/signal/issuer_ai.py` | +182 −0 | L1-182 |
| modified | `src/deploy_workflow/signal/issuers.py` | +2 −0 | L281-282 |
| modified | `src/deploy_workflow/signal/snapshot.py` | +27 −1 | L80, L213, L290-291, L299-309, L474, L480-486, L506-507, L522-523 |
| modified | `src/deploy_workflow/signal/store.py` | +14 −0 | L540-552, L565 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_auth_signal_migration.py` | +13 −13 | L527, L567, L593, L622, L645, L692-693, L738-739, L897, L1026, L1085, L1183 |
| added | `tests/test_signal_ai_issuer_check.py` | +248 −0 | L1-248 |
| modified | `tests/test_signal_store.py` | +4 −4 | L158, L347-348, L405 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/signal/StoryCard.tsx` | +9 −3 | L126, L131-132, L139-144 |
| modified | `web/src/pages/signal/issuers-slice.test.ts` | +18 −0 | L43-60 |
| modified | `web/src/pages/signal/settings/IssuersSection.tsx` | +5 −0 | L150-154 |
| modified | `web/src/pages/signal/slice.ts` | +15 −2 | L98, L349, L418-428, L627, L1311 |
