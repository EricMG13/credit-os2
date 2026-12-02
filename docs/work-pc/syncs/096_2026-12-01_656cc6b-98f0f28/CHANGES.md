# Changes for the work PC

From `656cc6b67644` (the version the work PC last adapted) to `98f0f282a691` (2026-12-01T22:24:48Z). 38 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `c2197095` 2026-12-01 docs(work-pc): change pack for 656cc6b6
- `98f0f282` 2026-12-01 CP-8 history 4/4: pin and resume multi-run history in the launcher (Merge pull request #303 from EricMG13/claude/cp8-history-wiring)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.importlinter` | +2 −2 | L38, L70 |
| modified | `VERIFICATION.md` | +15 −0 | L7-21 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/rulings/2026-12-01-cp8-trajectory-lead-exemption.md` | +11 −0 | L1-11 |
| modified | `docs/superpowers/specs/2026-11-30-redo-redesign.md` | +2 −1 | L209-210 |

### proof

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `proof/launcher.py` | +3 −3 | L203-205 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/changes.py` | +2 −2 | L711, L722 |
| modified | `src/deploy_workflow/changes_check.py` | +539 −16 | L66, L69-79, L85, L742-754, removed after L758, L785, L911-1399, L1408-1410, L1692-1697, L1712-1716, removed after L1743, L1745-1753 |
| modified | `src/deploy_workflow/credit_os_chips.py` | +23 −5 | L14, L60-63, L267-278, L280-282, L285-286, L288 |
| modified | `src/deploy_workflow/handoff_contract.py` | +2 −0 | L48-49 |
| modified | `src/deploy_workflow/inbox/runs.py` | +11 −2 | L22, L383-386, L419-424 |
| modified | `src/deploy_workflow/model/handoff.py` | +8 −1 | L2797-2804 |
| modified | `src/deploy_workflow/owners/cpos.py` | +46 −11 | removed after L50, L75, L77-78, L129-132, L165-197, L669, L688, L1244-1246, L1248 |
| modified | `src/deploy_workflow/owners/cpos_custom.py` | +2 −1 | L155-156 |
| added | `src/deploy_workflow/owners/cpos_history.py` | +218 −0 | L1-218 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +124 −38 | L56, L133, L181, L1308-1309, L1313, L1326, L1342, L1345, L1360-1367, L1369, L1371-1373, L1375, L1389, L1391-1418, L1420-1438, L1522-1523, L1531, L1545, L1576, L1592-1593, L1615-1622, L1633, L1748, L1774-1775, L1779, L1789, L1794-1795, L1907, L1944-1957, L1990-1991, L2005, L2008-2016, L2896-2897, L2899, L3093 |
| modified | `src/deploy_workflow/owners/cpos_launch_prompts.py` | +23 −0 | L724-746 |
| modified | `src/deploy_workflow/prose_checks.py` | +4 −0 | L137-139, L1964 |
| modified | `src/deploy_workflow/run_start/service.py` | +13 −8 | L54-55, L57-60, L62-68 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +48 −21 | L40, L54, L1001-1003, L1455-1463, L1465, L1475-1479, L1603-1604, L1784-1785, L1971, removed after L2249, L2251-2256, L2267, L2271-2272, L2317-2319, L2362-2366, L2506-2507, L2751-2754 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/fixtures/canned_provider_launcher.py` | +20 −0 | L10, L114-132 |
| modified | `tests/fixtures/fake_launcher.py` | +10 −1 | L24-33 |
| modified | `tests/fixtures/real_shape_launcher.py` | +10 −1 | L34-43 |
| modified | `tests/test_changes.py` | +34 −4 | L718, L763, L2054-2061, L2175, L2177-2186, L2209-2219, L2342, L2348 |
| added | `tests/test_changes_check_multi_run.py` | +935 −0 | L1-935 |
| added | `tests/test_cp8_history_launch_publish.py` | +458 −0 | L1-458 |
| added | `tests/test_cpos_history_pins.py` | +422 −0 | L1-422 |
| modified | `tests/test_cpos_parallel.py` | +1 −0 | L914 |
| modified | `tests/test_credit_os_chips.py` | +35 −0 | L31, L1188-1221 |
| modified | `tests/test_inbox_runs.py` | +2 −2 | L491, L493 |
| modified | `tests/test_run_fault_resume.py` | +6 −4 | L590-591, L608, L616, L1058-1059 |
| modified | `tests/test_run_start_scheduler.py` | +24 −8 | L254, L272-286, L290, L294-299, L320 |
| modified | `tests/test_run_start_submissions.py` | +3 −2 | L411, L414-415 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/api.ts` | +4 −0 | L154-157 |
| modified | `web/src/pages/connected/runProgressParts.tsx` | +6 −0 | L18, L26, L58-59, L341, L378 |
| modified | `web/src/pages/connected/runResume.test.tsx` | +40 −0 | L157-196 |
| modified | `web/src/pages/connected/start/ReviewSheet.test.tsx` | +33 −0 | L227-259 |
| modified | `web/src/pages/connected/start/ReviewSheet.tsx` | +2 −0 | L23, L895 |
| modified | `web/src/pages/connected/start/plain.ts` | +12 −0 | L7, L213-223 |
