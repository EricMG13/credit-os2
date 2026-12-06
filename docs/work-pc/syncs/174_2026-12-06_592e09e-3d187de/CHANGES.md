# Changes for the work PC

From `592e09e65d9a` (the version the work PC last adapted) to `3d187de20dda` (2026-12-06T11:20:37Z). 43 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `b67017058` 2026-12-06 docs(work-pc): change pack for 592e09e65
- `3d187de20` 2026-12-06 Integration: renderer handoffs H1–H5 (#466–#471) (Merge pull request #475 from EricMG13/claude/tender-turing-rl3vf4)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.importlinter` | +1 −1 | L41 |
| modified | `VERIFICATION.md` | +67 −76 | L7-31, L77-118, removed after L979 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/TODO.md` | +2 −2 | L100, L102 |
| modified | `docs/sweeps/final-audit-sweep/CONTRACT.md` | +2 −2 | L31, L53 |
| modified | `docs/sweeps/final-audit-sweep/SWARM-PROMPT.md` | +1 −1 | L14 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage.py` | +6 −1 | L164-169 |
| modified | `react_frontend/sources.py` | +3 −1 | L415-416, L422 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_os/handoff_fields.py` | +59 −98 | L12, L21-22, L27, L29, L35, L38, L41, L47, L53, L59, L65, L71, L85, L101-102, L132-133, L137-140, L142-143, L145-147, L178-179, L197, L223, L225, L227, L260, L279, L281-282, L285-286, L288-294, L436-439, L451, L464, L469-472, L485, L488, L579 |
| modified | `src/deploy_workflow/credit_os/source.py` | +202 −64 | L19-20, L112-116, L126-131, L134-148, L152-154, L157-173, L175, L178-199, L210-216, L231-329, L332, L334-337, L339-341, L343-346, L348, L352-354, L356, L361-364, L366-369 |
| modified | `src/deploy_workflow/credit_os/store.py` | +10 −1 | L221, L347, L906-910, L927, L1001-1002 |
| modified | `src/deploy_workflow/credit_os_catalogue.py` | +183 −10 | L12, L16, L22, L176-227, L257-368, L374-378, L385-388, L390, L392, L394, L396-399 |
| modified | `src/deploy_workflow/credit_os_chips.py` | +5 −1 | L824-825, L830, L832-833 |
| added | `src/deploy_workflow/handoff_schemas.py` | +67 −0 | L1-67 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +26 −14 | L2375, L2388-2393, L2405, L2429, L2431-2447 |
| modified | `src/deploy_workflow/owners/cpos_launch_prompts.py` | +5 −3 | L179-181, L342-343 |
| modified | `src/deploy_workflow/owners/cpos_launch_tables.py` | +103 −60 | L16, L18-19, L55, L69, L95, L105, L800, L809, L822, L838, L841, L846, L879, L899, L919, L926, L941, L955, L957, L960, L990, L1008, L1082, L1106, L1120, L1222, L1233-1234, L1241-1242, L1250, L1252, L1259, L1261, L1268, L1270, L1277, L1279, L1286, L1288, L1292, L1294, L1299, L1301, L1334-1336, L1345, L1477-1478, L1696, L1749-1750, L1768, L1772, L2831, L3106-3151 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_confidence_trace_projection.py` | +27 −6 | L113-119, L130-144, L176-179, L203 |
| modified | `tests/test_coverage_typed.py` | +8 −2 | L150, L157, L170-172, L174, L177-178 |
| modified | `tests/test_cpos_launch.py` | +197 −4 | L1891-1893, L1906-1907, L2630-2632, L2634, L11603-11790 |
| modified | `tests/test_credit_os_catalogue.py` | +289 −0 | L889-1177 |
| modified | `tests/test_credit_os_store.py` | +387 −0 | L3033-3419 |
| modified | `tests/test_credit_screening_pathway.py` | +8 −7 | L154-157, L159, L161-163 |
| modified | `tests/test_quality_gate.py` | +10 −0 | L275-284 |
| modified | `tests/test_react_sources.py` | +50 −3 | L165-170, L187-230 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/publishedReport.ts` | +13 −2 | L13-19, L21-25, L85 |
| modified | `web/src/pages/connected/report/Downside.test.tsx` | +21 −0 | L635-655 |
| modified | `web/src/pages/connected/report/Downside.tsx` | +9 −13 | L20, removed after L77, L79-81, L89-93 |
| modified | `web/src/pages/connected/report/Evidence.test.tsx` | +54 −0 | L521-574 |
| modified | `web/src/pages/connected/report/Evidence.tsx` | +15 −0 | L190-204 |
| added | `web/src/pages/connected/report/ModuleRecords.malformed.test.tsx` | +55 −0 | L1-55 |
| modified | `web/src/pages/connected/report/Record.test.tsx` | +37 −0 | L136-172 |
| modified | `web/src/pages/connected/report/Record.tsx` | +8 −1 | L54-58, L304-306 |
| modified | `web/src/pages/connected/report/leads/cp2a.test.tsx` | +74 −0 | L6, L172-244 |
| modified | `web/src/pages/connected/report/leads/cp2a.tsx` | +4 −6 | L10, L21-23 |
| modified | `web/src/pages/connected/report/leads/earningsDelta.test.tsx` | +64 −3 | L1714-1716, L1719-1779 |
| added | `web/src/pages/connected/report/leads/earningsDelta.unsignedBps.test.ts` | +51 −0 | L1-51 |
| modified | `web/src/pages/connected/report/leads/earningsDeltaData.fidelity.test.ts` | +116 −0 | L62-177 |
| modified | `web/src/pages/connected/report/leads/earningsDeltaData.ts` | +49 −17 | L161-163, L166-197, L225-226, L228-239 |
| modified | `web/src/pages/connected/report/leads/read.test.ts` | +130 −0 | L14, L510-638 |
| modified | `web/src/pages/connected/report/leads/read.ts` | +47 −14 | L48-49, L51-71, L73-96 |
| modified | `web/src/pages/connected/report/moduleRecordsModel.ts` | +6 −4 | L148-151, L155-156 |
| added | `web/src/pages/connected/report/overview/stressData.test.ts` | +74 −0 | L1-74 |
| modified | `web/src/pages/connected/report/overview/stressData.ts` | +7 −7 | L15, L199, L203-204, L206, L210-211 |
