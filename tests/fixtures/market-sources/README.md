# Retained provider answers: reference rates (F0)

Captured by the coordinator on 2026-12-02 (about 04:40 UTC) with `curl`, `Accept-Encoding: identity`,
for a run as of 2026-12-01 (window 2026-11-17 to 2026-12-01: 14 days back, spec C1). Read-only to
every task (plan F0). Bytes are as the provider sent them; do not reformat.

| File | Address | Notes |
| :--- | :--- | :--- |
| `nyfed-sofr-2026-11-17_2026-12-01.csv` | `https://markets.newyorkfed.org/api/rates/secured/sofr/search.csv?startDate=2026-11-17&endDate=2026-12-01` | Newest first; dates `MM/DD/YYYY`; latest 11/30/2026 `4.03` |
| `nyfed-sofr-empty-2026-11-28_2026-11-29.csv` | same, `startDate=2026-11-28&endDate=2026-11-29` | Header only, CRLF |
| `ecb-estr-2026-11-17_2026-12-01.csv` | `https://data-api.ecb.europa.eu/service/data/EST/B.EU000A2X2A25.WT?format=csvdata&startPeriod=2026-11-17&endPeriod=2026-12-01` | Oldest first; `TIME_PERIOD`, `OBS_VALUE`; latest 2026-12-01 `2.444` |
| `ecb-estr-empty-2026-11-28_2026-11-29.csv` | same, `startPeriod=2026-11-28&endPeriod=2026-11-29` | **Empty body (0 bytes) with HTTP 200**, not a header-only CSV |
| `ecb-yc-aaa10y-2026-11-17_2026-12-01.csv` | `https://data-api.ecb.europa.eu/service/data/YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y?format=csvdata&startPeriod=2026-11-17&endPeriod=2026-12-01` | For the Signal backdrop (C2); latest 2026-12-01 `3.3454382362` |
| `boe-sonia-2026-11-17_2026-12-01.csv` | `https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom=17/Nov/2026&Dateto=01/Dec/2026&SeriesCodes=IUDSOIA&CSVF=TN&UsingCodes=Y` | `DATE,IUDSOIA`; dates `17 Nov 2026`; latest 30 Nov 2026 `3.9855` (1 Dec not yet published at capture) |
| `backdrop-ecb-estr-2026-10-17_2026-12-01.csv`, `backdrop-ecb-yc-aaa10y-2026-10-17_2026-12-01.csv`, `backdrop-boe-sonia-2026-10-17_2026-12-01.csv` | the same addresses with `startPeriod=2026-10-17&endPeriod=2026-12-01` and `Datefrom=17/Oct/2026&Dateto=01/Dec/2026` | Signal backdrop (C2), 45-day window for Week/Month changes |
| `boe-sonia-empty-2026-11-28_2026-11-29.csv` | same, `Datefrom=28/Nov/2026&Dateto=29/Nov/2026` | Header line only |

SHA-256:
```
042a0bbfa73921067c5f0776e0b73c040feb464f8d3af0fa515960ab696f7a15  nyfed-sofr-2026-11-17_2026-12-01.csv
475098fea35089af4726196e5e3e55c9f1eacd95fda77aa2418840140a795a0a  nyfed-sofr-empty-2026-11-28_2026-11-29.csv
1329ab2805782454b6378db929df4356f3ceca227baa406b5d013e030273967b  ecb-estr-2026-11-17_2026-12-01.csv
e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  ecb-estr-empty-2026-11-28_2026-11-29.csv
b790d5c9eb907af15f6272c1580fb07afdaaed70b4c9c313d1619e2cdd1b4163  ecb-yc-aaa10y-2026-11-17_2026-12-01.csv
db159ce2589bad3cccc800f5d7befe2987e9c769a3f5cfc4d78be857b6be8ee4  boe-sonia-2026-11-17_2026-12-01.csv
7b9a459567ce75703bebec4ef669f2480d9fd0350c46f9f9f80e76d227a256ac  backdrop-ecb-estr-2026-10-17_2026-12-01.csv
f3545b334119477c65f85bce09f9d0bf1c747dab4e669f6cce06fe4c76442540  backdrop-ecb-yc-aaa10y-2026-10-17_2026-12-01.csv
eb3d8d4d2c4365c0a2f638a7e571773c0d5f121f0455999de2db95ab8fcd6407  backdrop-boe-sonia-2026-10-17_2026-12-01.csv
2de87bc1a8048592ba894344fb5d453cd7105cf1d88a6001b852ddc83690dc1d  Reference rates 2026-12-01.md
b72e0c9df468a269895dbaf9b0eb5eed1dd13a8aea8d95a804a3a8955d505299  boe-sonia-empty-2026-11-28_2026-11-29.csv
```

Licences (full text and attribution statements: the S0 decision record in `docs/rulings/`):
NY Fed per its terms of use; ECB free reuse with the ECB cited as source; BoE Open Government
Licence v3, with the required SONIA statement.

`Reference rates 2026-12-01.md` is the hand-written contract (spec C1): the bytes the writer (S4a)
must produce from these answers with the fetch time fixed at `2026-12-02 04:00 UTC`, and the bytes
the parser (`deploy_workflow/reference_rates.py`, S7a) must read. No slice edits it.
