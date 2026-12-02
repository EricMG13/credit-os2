# Changes for the work PC

From `eaf2c7734a7f` (the version the work PC last adapted) to `8b71d7f2ff51` (2026-12-02T15:01:14Z). 43 file(s) changed. See docs/work-pc/README.md for how to use this.

## Packages and versions

### pyproject.toml requirements

No change.

### uv.lock installed versions (direct and transitive)

No change.

## Changes merged to main (oldest first)

- `848342c1` 2026-12-02 docs(work-pc): change pack for eaf2c773
- `8b71d7f2` 2026-12-02 docs(free-sources): S0 rulings and F0 fixtures for free market sources (Merge pull request #319 from EricMG13/claude/free-sources-f0)

## Files changed

`Where` gives line ranges in the new version; open those lines first.

### docs

| Status | File | +/- | Where |
|---|---|---|---|
| added | `docs/rulings/2026-12-02-free-market-sources.md` | +289 −0 | L1-289 |
| added | `docs/rulings/2026-12-02-ice-bofa-series-kept.md` | +80 −0 | L1-80 |
| added | `docs/superpowers/specs/2026-12-02-free-market-sources.md` | +356 −0 | L1-356 |

### src

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `src/deploy_workflow/credit_os/evidence.py` | +25 −5 | L340, L345-348, L350-353, L359-374 |
| modified | `src/deploy_workflow/inbox/scheduler.py` | +6 −1 | L736-740, L771 |
| modified | `src/deploy_workflow/public_origin.py` | +265 −34 | L11-29, L39, L41, L44, L46-49, L52, L54-63, L114-190, L194, L209-215, L217, L219-232, L236-247, L249-252, L257-259, L264, L266, L268-276, L293-320, L330, L340-345, L347-352, L357, L362-366, L377-403, L406-409, L412-421, L423-427, L430-433, L438 |
| modified | `src/deploy_workflow/run_start/public_sources.py` | +174 −33 | L43, L45, L50, L75, L680, L708, L712, L716-755, L757-762, L764-805, L807, L812-815, L819-824, L826-827, L829-862, L866-880, L885-890, L892-895, L897, L899-904 |
| modified | `src/deploy_workflow/run_start/service.py` | +4 −1 | L558-561 |
| modified | `src/deploy_workflow/run_start/submissions.py` | +79 −6 | L954-956, L959-963, L972-1021, L1479-1480, L2643, L2712-2713, L2716-2717, L2724-2725, L2739-2750 |
| modified | `src/deploy_workflow/signal/cli_issuers.py` | +14 −7 | L17-19, L73, L77-81, L194-196, L198-199 |
| modified | `src/deploy_workflow/signal/market.py` | +190 −25 | L1-4, L8-13, L23-24, L55, L97-124, L133-135, L168-174, L249-252, L256-294, L298-322, L540-554, L556-564, L598-609, L611-641, L652, L691, L766-767 |

### tests

| Status | File | +/- | Where |
|---|---|---|---|
| added | `tests/fixtures/identifiers/Identifiers 2026-12-01.md` | +15 −0 | L1-15 |
| added | `tests/fixtures/identifiers/README.md` | +43 −0 | L1-43 |
| added | `tests/fixtures/identifiers/gleif-EDBQKYOPJUCJKLOJDE72-direct-parent.json` | +1 −0 | L1 |
| added | `tests/fixtures/identifiers/gleif-EDBQKYOPJUCJKLOJDE72-ultimate-parent.json` | +1 −0 | L1 |
| added | `tests/fixtures/identifiers/gleif-Z2VZBHUMB7PWWJ63I008-direct-parent-404.json` | +1 −0 | L1 |
| added | `tests/fixtures/identifiers/gleif-Z2VZBHUMB7PWWJ63I008-ultimate-parent-404.json` | +1 −0 | L1 |
| added | `tests/fixtures/identifiers/gleif-isin-GB00B03MLX29-miss.json` | +1 −0 | L1 |
| added | `tests/fixtures/identifiers/gleif-isin-US14913QWH81.json` | +1 −0 | L1 |
| added | `tests/fixtures/identifiers/gleif-isin-US89233BM616.json` | +1 −0 | L1 |
| added | `tests/fixtures/market-sources/README.md` | +39 −0 | L1-39 |
| added | `tests/fixtures/market-sources/Reference rates 2026-12-01.md` | +24 −0 | L1-24 |
| added | `tests/fixtures/market-sources/backdrop-boe-sonia-2026-10-17_2026-12-01.csv` | +32 −0 | L1-32 |
| added | `tests/fixtures/market-sources/backdrop-ecb-estr-2026-10-17_2026-12-01.csv` | +33 −0 | L1-33 |
| added | `tests/fixtures/market-sources/backdrop-ecb-yc-aaa10y-2026-10-17_2026-12-01.csv` | +33 −0 | L1-33 |
| added | `tests/fixtures/market-sources/boe-sonia-2026-11-17_2026-12-01.csv` | +11 −0 | L1-11 |
| added | `tests/fixtures/market-sources/boe-sonia-empty-2026-11-28_2026-11-29.csv` | +1 −0 | L1 |
| added | `tests/fixtures/market-sources/ecb-estr-2026-11-17_2026-12-01.csv` | +12 −0 | L1-12 |
| added | `tests/fixtures/market-sources/ecb-estr-empty-2026-11-28_2026-11-29.csv` | +0 −0 | — |
| added | `tests/fixtures/market-sources/ecb-yc-aaa10y-2026-11-17_2026-12-01.csv` | +12 −0 | L1-12 |
| added | `tests/fixtures/market-sources/nyfed-sofr-2026-11-17_2026-12-01.csv` | +11 −0 | L1-11 |
| added | `tests/fixtures/market-sources/nyfed-sofr-empty-2026-11-28_2026-11-29.csv` | +2 −0 | L1-2 |
| modified | `tests/test_run_fault_resume.py` | +105 −0 | L2124-2228 |
| modified | `tests/test_run_start_public_fetch.py` | +1 −1 | L269 |
| modified | `tests/test_run_start_public_origins.py` | +711 −4 | L10-12, L14-15, L17, L44, L66-69, L77, L87, L206-903 |
| modified | `tests/test_signal_issuer_cli.py` | +26 −5 | L19, L23-36, L133, L137, L148, L150, L157-161, L193-194 |
| modified | `tests/test_signal_market.py` | +3 −0 | L385-387 |
| added | `tests/test_signal_market_sources.py` | +438 −0 | L1-438 |

### web

| Status | File | +/- | Where |
|---|---|---|---|
| modified | `web/src/pages/connected/api.ts` | +11 −0 | L537-547 |
| modified | `web/src/pages/connected/publishedReport.ts` | +3 −3 | L4, L98-99 |
| modified | `web/src/pages/connected/report/EvidenceSources.test.tsx` | +124 −0 | L110-127, L634-739 |
| modified | `web/src/pages/connected/report/EvidenceSources.tsx` | +37 −6 | L6, L376, L521-526, L528-556 |
| modified | `web/src/pages/connected/report/evidenceCoverage.ts` | +2 −1 | L85-86 |
