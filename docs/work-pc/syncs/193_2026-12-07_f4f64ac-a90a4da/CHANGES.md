# Changes for the work PC

From `f4f64ac064d0` (the version the work PC last adapted) to `a90a4da2b5a9` (2026-12-07T08:01:55Z). 27 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `b3129a75a` 2026-12-07 docs(work-pc): change pack for f4f64ac06
- `a90a4da2b` 2026-12-07 Coverage engine, service and saved screens read one vocabulary (T2, M4) (Merge pull request #481 from EricMG13/claude/amazing-hypatia-hilhgu-t2)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `VERIFICATION.md` | +27 −34 | L7-31, L40, L58, removed after L978 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/__init__.py` | +4 −1 | L1042-1045 |
| modified | `react_frontend/coverage_engine/live_builder.py` | +64 −28 | removed after L11, L16, L26-27, L32-33, L122, L126-139, L141, L154, L171-173, L180, L268, L272-274, L279, L302, L315, L322, L328, L337, L354, L357-360, L369-376, L386, removed after L392, L394, L397-408, L415 |
| modified | `react_frontend/coverage_engine/live_market.py` | +95 −23 | L4, L6, L11-12, L14, L17-18, L25, L127-131, L139-148, L182-237, L239-243, L245-248, L250, L253-256, L261-262 |
| modified | `react_frontend/coverage_engine/profiles.py` | +3 −3 | L178, L183-184 |
| modified | `react_frontend/coverage_engine/query_engine.py` | +256 −128 | L3, L11, removed after L27, removed after L43, removed after L47, removed after L48, L50-51, L58-62, L64-66, L68, L83-86, L89-110, L112-118, L122-127, L129-130, L134-135, L148-169, L171-181, L183-185, L188, L191, L199, L224-227, L234-242, L244-249, L252-309, L313, L315, L318-319, L321-323, L327-332, L335-343, L346-364, L368, L370, L382, L384-387, L389-390, L400, L407-408, L423-430, L433-436, L439, L441-443, L450-451, L530, L533, L540-543, L560, L566-568, L581-583 |
| modified | `react_frontend/coverage_engine/screens_v2_eval.py` | +25 −6 | L152-158, L182-187, L200, L261-263, L266, removed after L273, L290-296 |
| modified | `react_frontend/coverage_engine/service.py` | +65 −12 | L15, L29, L66-67, L96-103, L112, L118, L195-196, L199, removed after L208, L210, L219-221, L229-230, L286-287, L292, L297-298, L301-304, L317, L337-364, L368, L373-375 |
| modified | `react_frontend/coverage_engine/service_projections.py` | +77 −16 | L12, L26, L160, L162-164, L235-242, L244-245, L247-249, L258, L292-297, L303, L306-309, L389-391, L402, L422-463 |
| modified | `react_frontend/market.py` | +24 −6 | L900, L985-990, L1013-1028, L1034 |
| modified | `react_frontend/screens.py` | +21 −15 | L36, L44, L69-77, L1276, L1284, L1286-1293 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/accounts/screens.py` | +3 −3 | L426, L429, L637 |
| modified | `src/deploy_workflow/accounts/screens_v2.py` | +24 −20 | L7, removed after L16, L50-52, L56-61, L210, L237, L247-258 |
| modified | `src/deploy_workflow/coverage_vocabulary.py` | +20 −5 | L231-232, L531-533, L537-540, L585-586, L597-599, L602-605, L617-618 |
| modified | `src/deploy_workflow/recommendation.py` | +2 −0 | L145, L665 |
| modified | `src/deploy_workflow/reference_portfolios.py` | +21 −10 | L1467, L1472, L1523-1526, L1529-1530, L1546, L1565, L1575-1578, L1583, L1585, L1603-1607 |
| modified | `src/deploy_workflow/run_start/standing_portfolios.py` | +11 −2 | L138-148 |
| modified | `src/deploy_workflow/rv_book.py` | +19 −8 | L212-221, L227, L432-433, L610-615 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_coverage_query_engine.py` | +264 −3 | L15, L76, L100, L274-534 |
| modified | `tests/test_coverage_vocabulary.py` | +112 −11 | L133-149, L152, L157-158, L160, L163-175, L180-190, L246-259, L271-279, L284-289, L568-574, L593-594, L612-640 |
| added | `tests/test_coverage_wiring_refusals_answer_key.py` | +155 −0 | L1-155 |
| modified | `tests/test_csv_export_and_query_ext.py` | +256 −4 | L5, L8, L80-82, L86, L151-400 |
| modified | `tests/test_live_builder.py` | +341 −3 | L5, L7, L11, L18, L22, L25, L30, L32, L41, L48, L52-53, L178-505, L534 |
| modified | `tests/test_market_store_corrupt.py` | +27 −0 | L171-197 |
| modified | `tests/test_rv_book.py` | +25 −0 | L129-153 |
| modified | `tests/test_screens_v2_store.py` | +102 −0 | L1, L3, L176-275 |
| modified | `tests/test_service_projections.py` | +112 −0 | L266-377 |
