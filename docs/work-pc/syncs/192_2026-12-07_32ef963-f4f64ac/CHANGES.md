# Changes for the work PC

From `32ef9631efbc` (the version the work PC last adapted) to `f4f64ac064d0` (2026-12-07T07:25:09Z). 25 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `7741511c2` 2026-12-07 docs(work-pc): change pack for 32ef9631e
- `f4f64ac06` 2026-12-07 Coverage W2–W3 integration: v2 screens HTTP, evaluator and Wave 2 fixes (#462–#464, #472) (Merge pull request #566 from EricMG13/claude/int-cov-w2-w3)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +9 −0 | L7-14, L23 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `docs/superpowers/specs/2026-12-05-coverage-workbench.md` | +2 −2 | L151, L175 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +44 −30 | L13, L16, L59, L63, L1024, L1031-1032, L1039, L1041-1043, L1045, L1049-1055, L1057, L1059, removed after L1060, L1062-1063, L1065-1066, L1068-1069, L1151, L1157-1160, L1165-1166, L1168, L1194-1202 |
| modified | `react_frontend/coverage_engine/authz.py` | +28 −1 | L11-16, L50, L200-206, L257-270 |
| modified | `react_frontend/coverage_engine/live_builder.py` | +4 −3 | L85, L89, L154, L346 |
| modified | `react_frontend/coverage_engine/live_market.py` | +2 −0 | L133-134 |
| modified | `react_frontend/coverage_engine/query_engine.py` | +46 −14 | L65, L78-79, L84-92, L123-127, L140, L142, removed after L145, L149, L154, L161-162, L226-230, L233, L255-256, L263, L266, L268-269, L279-281, L291-298 |
| added | `react_frontend/coverage_engine/screens_v2_eval.py` | +396 −0 | L1-396 |
| modified | `react_frontend/coverage_engine/service_projections.py` | +5 −5 | L25, L235-236, L304-305 |
| modified | `react_frontend/coverage_engine/signal_projection.py` | +49 −18 | L9, L213-225, L228, L230-231, L234-248, L250-256, L259, L262, L264-267, L274, L282-283, L316 |
| modified | `react_frontend/coverage_engine/snapshot_store.py` | +17 −2 | L62, L71-85, L145 |
| modified | `react_frontend/coverage_engine/statements.py` | +1 −0 | L58 |
| modified | `react_frontend/market.py` | +13 −6 | L2066-2071, L2076-2077, L2083, L2096-2098, L2133 |
| modified | `react_frontend/screens.py` | +286 −52 | L21, L28, L35-36, L43-44, L60-66, L68-76, L207-213, L883-905, L917, L927-931, L944-950, L1036-1038, L1129-1138, L1145-1147, L1154-1156, L1158, L1209-1218, L1233-1248, L1250, L1258-1260, L1284-1287, L1320-1322, L1326-1335, L1338-1342, L1345-1351, L1354-1419, L1421, removed after L1422, L1425-1427, L1429-1430, L1434-1492, L1512, L1521-1528, L1542-1543 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/accounts/screens.py` | +88 −26 | L21, L107-110, L117, L129-137, L384, L397-401, L414-415, L420, removed after L422, L468-469, L471-472, L477-483, L489-492, L497-499, L512, L552-559, L565, L582-583, L621, L625-628, L630-631, L636, L657-671, L754-756, L783, L794-795, L814, L821, L835-836, L861 |
| modified | `src/deploy_workflow/accounts/screens_v2.py` | +6 −1 | L23, L149-150, L231, L246-247 |
| modified | `src/deploy_workflow/accounts/watchlists.py` | +5 −0 | L371-375 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/test_coverage_idor_http_answer_key.py` | +580 −0 | L1-580 |
| added | `tests/test_screens_comparable_period_alerts.py` | +112 −0 | L1-112 |
| added | `tests/test_screens_rv_identity_alerts.py` | +156 −0 | L1-156 |
| added | `tests/test_screens_v2_evaluator_answer_key.py` | +256 −0 | L1-256 |
| added | `tests/test_screens_v2_http.py` | +346 −0 | L1-346 |
| added | `tests/test_screens_v2_http_answer_key.py` | +306 −0 | L1-306 |
| modified | `tests/test_screens_v2_put_answer_key.py` | +6 −1 | L218, L222-226 |
| added | `tests/test_wave2_astra_fixes.py` | +284 −0 | L1-284 |
