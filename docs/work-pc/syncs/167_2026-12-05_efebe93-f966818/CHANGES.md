# Changes for the work PC

From `efebe937fb88` (the version the work PC last adapted) to `f96681886fa4` (2026-12-05T17:56:05Z). 23 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `39888d260` 2026-12-05 docs(work-pc): change pack for efebe937f
- `2d11f893f` 2026-12-05 feat(rv-book): support two_tab_v2, legacy_peer tabs, atomic cutover, and tranche identity (PR 1A-1) (Merge pull request #437 from EricMG13/feat/cov-w1a1-rv-book-v2)
- `f96681886` 2026-12-05 Host mode for CP-0, Layer 1 and CP-2 (launcher), with review hardening (Merge pull request #346 from EricMG13/feat/host-mode-port)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### (root)

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `.importlinter` | +2 −2 | L38, L70 |

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/superpowers/plans/2026-12-03-host-mode-port.md` | +347 −0 | L1-347 |
| added | `docs/superpowers/specs/2026-12-03-host-mode-port.md` | +311 −0 | L1-311 |
| added | `docs/templates/host-analyst-checklist.md` | +56 −0 | L1-56 |

### react_frontend

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `react_frontend/coverage_market.py` | +7 −6 | L356, L457, L472, L547-550 |
| modified | `react_frontend/market.py` | +53 −18 | L339-342, L347, L511-517, L534, L628, L632-638, L658, L667, L669-674, L882-887, L895, L1176, L1276, L1346, L1661, L1840, L1865, L1871-1874, L1877-1879, L1882-1884, L1905 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_os/evidence.py` | +76 −3 | L8, L20, L319-382, L391-392, L394-397, L408-411 |
| modified | `src/deploy_workflow/owners/cpos.py` | +86 −7 | L31, L77-78, L1178-1190, removed after L1193, L1381-1450 |
| modified | `src/deploy_workflow/owners/cpos_launch.py` | +248 −53 | L11-14, L161-175, L318, L345-348, L350, L356, L398-399, L401-402, L502-505, L624, L648-651, L988-991, L1313, L1673-1730, L1777-1796, L1909-1918, L1964, L2032, L2079-2080, L2123-2124, L2132, L2153, L2187-2188, removed after L3071, removed after L3073, L3077, L3087, L3092-3123, L3168-3170, L3174-3176, L3180-3182, L3189-3194, L3390-3441, L3449-3450, L3454-3455, L3527 |
| added | `src/deploy_workflow/owners/cpos_launch_host.py` | +412 −0 | L1-412 |
| modified | `src/deploy_workflow/rv_book.py` | +275 −42 | L15, L20-21, L33-57, L132-135, L139, removed after L142, L148-149, L218-224, L248, L255-258, L270-277, L291, removed after L295, L310-371, L421, L447-449, L456, L459-466, L469, L472, L476, L554, L556, L573-577, L580-585, L588-589, L594-595, L606-609, L613-618, L623, L626-629, L633, L636, L649-706, L708-749, L772, L779-783, L795 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `tests/test_coverage_market.py` | +61 −0 | L67-127 |
| added | `tests/test_cpos_launch_host.py` | +686 −0 | L1-686 |
| added | `tests/test_cpos_launch_host_hardening.py` | +641 −0 | L1-641 |
| modified | `tests/test_market_admin_http_answer_key.py` | +4 −1 | L145, L151-153 |
| modified | `tests/test_market_desk.py` | +4 −4 | L37, L61, L68, L79 |
| modified | `tests/test_rv_book.py` | +158 −2 | L87-111, L165-187, L324-327, L504-508, L772-872 |
| modified | `tests/test_rv_book_answer_key.py` | +12 −7 | L21, L51-52, L55-56, L59-65 |
| modified | `tests/test_rv_book_path.py` | +1 −1 | L62 |
| added | `tests/test_rv_book_v2_answer_key.py` | +295 −0 | L1-295 |
| modified | `tests/test_rv_desk.py` | +129 −3 | L834, L863-864, L1764-1889 |
| modified | `tests/test_rv_desk_answer_key.py` | +15 −13 | L37-39, L153-154, L160, L164-167, L170, L205, L235-236, L458 |
| modified | `tests/test_sweep_p10_evidence_depth.py` | +11 −0 | L3, L25-34 |
