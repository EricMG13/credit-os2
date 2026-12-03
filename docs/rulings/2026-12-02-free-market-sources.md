# Free market and identifier sources: hosts, licences and attribution

by: user
date: 2026-12-02

This is a decision record. It carries no `lifts:` or `configs:` line and does not lift the paid-run
pause: every fetch here is free, happens before Submit or in Signal's daily job, and calls no model
provider. The owner's decisions are quoted; the coordinator's rulings were part of the spec the
owner approved; the wording of the record is the drafting agent's (`mx-architect`, run on Opus 5.5
at `xhigh` because Fable is rate-limited until 2026-12-02 07:00 London, owner routing 2026-12-01).
Spec: `docs/superpowers/specs/2026-12-02-free-market-sources.md` (revision 3). Plan step S0: this
record is frozen before S2a is dispatched, and S2a, S2b, S4a and S5 copy the attribution texts
below into constants without rewording them.

## What the owner chose (2026-12-02, chat)

- **D-01.** The four capabilities (reference rate file at run start, Signal backdrop fix and new
  series, identifier lookup at run start, delivery adds no analysis) are approved: "Approved -
  except do not remove ICE BofA".
- **D-02.** The ICE BofA series stay; see `2026-12-02-ice-bofa-series-kept.md`.
- **OD-1.** The Snapshot FIGI fill and the Coverage bond-to-issuer check are parked.
- **OD-2.** CP-8 matching stays as ruled in `2026-11-30-cp8-history.md`. The run records the
  issuer's LEI (`identity.lei`), so a switch can come later; CP-8 does not read it in this build.
- **OD-3.** OpenFIGI is deferred. GLEIF ships (ISIN to LEI, and parents) by GET only; no POST path
  is added to `signal/fetch.py`.
- **O-7.** The owner ruled no change to CP-2E arithmetic: `method_scripts_cp2e._shock` stays as it
  is, and plan task S8a-2 is not briefed.
- **Approval.** Shown spec and plan revision 3 with the ceiling (4 working days excluding owner
  waits, at most 3 workers, subscription `mx-*` routing, USD 0 metered, no paid run or provider
  call, the owner merges), the owner answered "approved".

## Coordinator rulings (in the approved spec)

- **O-1.** No module fetches anything. The identifier file is a run-start source file. CP-4 (Legal
  & covenants) owns the written entity content and cites the file. No new module.
- **O-2.** The fetches use `signal.fetch` as a library, without Signal's store, the SEC contact or
  the SEC pacing slot. A desk held only by the live application owns them; one request at a time
  per host. The standalone run-start service, synthetic mode and the preview hold no desk and say
  so.
- **O-3.** GLEIF is fetched through `fetch.fetch_document` with
  `Accept: application/vnd.api+json` and `Accept-Encoding: identity`. No decompression is added;
  an encoded answer is refused and becomes a written gap.
- **O-4.** SOFR comes from the New York Fed's Markets API if its terms allow it. Settled below:
  they do.
- **O-5.** The rate and identifier files are written by code as Markdown (values copied as text,
  gaps in words, attribution included). Raw answers are kept beside the origin record, never among
  the sources. Raw FRED answers are never kept.
- **O-6.** Origin records get schema `public-sources/2`, read alongside `/1`, with a `kind` of
  `sec` or `written`.
- **R-1 (coordinator, 2026-12-02).** A `written` record's `provider` is `Reference rates` or
  `GLEIF`. Every answer URL is `https` on that provider's fixed hosts: `Reference rates` on
  `markets.newyorkfed.org`, `data-api.ecb.europa.eu` or `www.bankofengland.co.uk`; `GLEIF` on
  `api.gleif.org`. Any other provider or host makes the record malformed: it is left out, never
  repaired.
  Amended 2026-12-03 (`2026-12-03-desk-public-peers.md`): R-1's providers gain `Public peers`, whose
  answer URLs are `https` on the one Yahoo Finance host that ruling pins (a subdomain of
  `finance.yahoo.com`, frozen there after its spike). O-1, O-2 and O-5 apply to the "Public peers"
  file as written.

Coordinator rulings made at S0 (2026-12-02):
- **D-03 (applied, reversible).** Signal's backdrop shows ICE's first notice paragraph
  (`ICE_NOTICE`) once under the table whenever any ICE row is present, alongside the BoE and ECB
  notices. This complies with FRED's term to "include any copyright notices that appear with the
  data". See `2026-12-02-ice-bofa-series-kept.md`.
- The publisher named in `NYFED_SOFR_NOTICE` is "Credit OS".

## O-4 settled: SOFR from the New York Fed is allowed

Read on 2026-12-02: the Terms of Use at `https://www.newyorkfed.org/privacy/termsofuse` ("Last
Updated: 6/9/2023"; `https://www.newyorkfed.org/termsofuse` answers 404), linked from the SOFR page,
and the Markets Data API documentation (`https://markets.newyorkfed.org/static/docs/markets-api.html`
and its `markets-api.yml`), whose Notice says use of the API and its data "is subject to the Terms
of Use" at that address.

- The licence covers API content and lets a user "Download, store, and use Content in any format
  or media". Storing a fetched SOFR value in a run's source file for internal credit analysis is
  therefore allowed. Access by an automated process is allowed if it does not interfere with the
  site.
- Reference rates carry a Use Restriction: whoever uses or distributes reference rate data must
  include the New York Fed's notice and disclaimer with it (text below). That notice is the
  "specific form of attribution" the terms require; the general "© [year] Federal Reserve Bank of
  New York" form applies only where no specific form is given, so it is not used.
- The terms also require: keeping any copyright notice and source identifier the New York Fed
  includes with the content (the `search.csv` answer carries none: header and rows only, checked
  2026-12-02); labelling any modification; not implying endorsement; and indemnifying the New York
  Fed for the user's use. A value copied as text into a table is not modified.

So `markets.newyorkfed.org` is a host, the rate file has a SOFR row, and CP-3D does not need the
"no SOFR source" gap that O-4 provided for.

## Hosts, what each is asked, and when

No run fetches anything. Each address is built in code from a fixed table; the browser sends only
the series choice, the as-of date, ISINs and an optional LEI.

| Host | What is asked | When |
| :--- | :--- | :--- |
| `markets.newyorkfed.org` | `GET /api/rates/secured/sofr/search.csv?startDate=<as-of − 14 days>&endDate=<as-of>` | Analyst action on the Documents step, before Submit (C1) |
| `data-api.ecb.europa.eu` | `GET /service/data/EST/B.EU000A2X2A25.WT?format=csvdata&startPeriod=<as-of − 14 days>&endPeriod=<as-of>` | Analyst action before Submit (C1) |
| `data-api.ecb.europa.eu` | The same address shape for `EST/B.EU000A2X2A25.WT` and `YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y`, `startPeriod` 45 days back | Signal's daily market job (C2) |
| `www.bankofengland.co.uk` | `GET /boeapps/database/_iadb-fromshowcolumns.asp?csv.x=yes&Datefrom=<DD/Mon/YYYY>&Dateto=<DD/Mon/YYYY>&SeriesCodes=IUDSOIA&CSVF=TN&UsingCodes=Y`, window as-of − 14 days to as-of | Analyst action before Submit (C1) |
| `www.bankofengland.co.uk` | The same address for `IUDSOIA`, `Datefrom` 45 days back | Signal's daily market job (C2) |
| `api.gleif.org` | `GET /api/v1/lei-records?filter[isin]=<ISIN>` (up to ten ISINs), then for each LEI found `GET /api/v1/lei-records/<LEI>/direct-parent` and `/ultimate-parent`, with the O-3 headers | Analyst action before Submit (C3) |
| `fred.stlouisfed.org` | Unchanged: `fredgraph.csv` for Signal's existing FRED series | Signal's daily market job, as today |

## Licences and attribution

"Verbatim" means copied character for character from the provider's page on 2026-12-02, with
HTML whitespace collapsed to single spaces; curly quotes are kept as published. "Paraphrased" means
the provider requires a citation but gives no wording, and the text is the drafting agent's. The
exact constant texts are in "Attribution constants" below.

### New York Fed (SOFR) — rate file

`NYFED_SOFR_NOTICE`. The template is verbatim from the Terms of Use ("Reference Rates" Use
Restriction); the bracketed fields are filled by the drafting agent (data name
"Secured Overnight Financing Rate (SOFR)" and "SOFR", publisher "Credit OS", and the template's
"[sanction] or [endorse]" kept as words):

> The Secured Overnight Financing Rate (SOFR) is subject to the Terms of Use posted at
> newyorkfed.org. The New York Fed is not responsible for publication of the SOFR by Credit OS,
> does not sanction or endorse any particular republication, and has no liability for your use.

`NYFED_SOFR_DTCC`. Verbatim from the same section. The terms state it but do not say it must be
reproduced; it is included because it is the source statement the New York Fed attaches to SOFR:

> The Secured Overnight Financing Rate (SOFR) Data and Broad General Collateral Rate (BGCR) Data
> are calculated using data provided under a license granted to the New York Fed by DTCC Solutions
> LLC (“Solutions”), an affiliate of The Depository Trust & Clearing Corporation. Solutions, its
> affiliates, and third parties from which they obtained data have no liability for the content of
> this material.

### European Central Bank (€STR, 10-year AAA spot) — rate file and backdrop

Terms (`https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html`, section
Copyright), verbatim: "When such information is distributed or reproduced, it must appear accurately
and the ECB must be cited as the source." and "If the information is modified by the user (e.g. by
seasonal adjustment of statistical data or calculation of growth rates) this must be stated
explicitly." The ECB gives no wording, so both texts are paraphrased:

`ECB_FILE_NOTICE` (rate file; values are copied, not modified):

> Source: European Central Bank (ECB Data Portal, data-api.ecb.europa.eu). Values are copied as
> the ECB published them; only their arrangement into this table is Credit OS's.

`ECB_BACKDROP_NOTICE` (Signal post, which computes each row's change):

> Source: European Central Bank (ECB Data Portal, data-api.ecb.europa.eu). The changes shown are
> computed by Signal from the ECB's published values and are not ECB figures.

### Bank of England (SONIA) — rate file and backdrop

Terms (`https://www.bankofengland.co.uk/legal`, "Bank of England Database", page last updated
06 November 2026): database reproduction is "subject to the terms of the UK Open Government
Licence", and for SONIA a set statement must be used. Open Government Licence v3.0
(`https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/`) requires the
provider's attribution statement and, where possible, a link to the licence.

`BOE_SONIA_NOTICE`, verbatim:

> SONIA and/or SONIA Compounded Index data licensed under the Open Government Licence v3.0 and
> copyright the Governor and Company of the Bank of England. The trade marks “Bank of England” and
> “SONIA” are registered trade marks of the Bank of England.

`OGL_V3_URL`, added after the statement where the output can hold a link:
`https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/`.

No other BoE series is fetched in this build. A later BoE series without a set statement would
take OGL's default, verbatim: "Contains public sector information licensed under the Open
Government Licence v3.0."

### FRED — backdrop only

Terms (`https://fred.stlouisfed.org/legal/`), verbatim: "please cite the source of the data and
note that it was accessed via FRED. Also, be sure to include any copyright notices that appear with
the data." FRED's terms also bar storing or caching FRED content, which is why no run input comes
from FRED (spec, correction 4). Each row keeps its existing source text, ending ", via FRED"
(verbatim phrase from FRED's examples). Labels read from each series page on 2026-12-02:

| Series | FRED label | Row source (existing constant) |
| :--- | :--- | :--- |
| `BAMLH0A0HYM2`, `BAMLH0A1HYBB`, `BAMLH0A2HYB`, `BAMLH0A3HYC`, `BAMLHE00EHYIOAS` | Copyrighted: Pre-Approval Required | `ICE Data Indices, LLC, via FRED` |
| `DGS2`, `DGS10` | Public Domain: Citation Requested | `Board of Governors of the Federal Reserve System (US), via FRED` |
| `SOFR` | Copyrighted: Citation Required | `Federal Reserve Bank of New York, via FRED` |

FRED's legal page says the two "Citation" labels "may be used for internal commercial uses"
with attribution to FRED and the original source.

### ICE Data Indices — backdrop only

The owner's acceptance of the risk is in `2026-12-02-ice-bofa-series-kept.md`. Under D-03 the
backdrop draws `ICE_NOTICE`, the first paragraph of ICE's notice, verbatim from the notes of each
of the five FRED series pages (2026-12-02).

### GLEIF — identifier file

Terms (`https://www.gleif.org/en/meta/lei-data-terms-of-use`), verbatim: "The data available
through the Access Service are provided under the CC0 licence". Users agree to access LEI data
"only by way of using the Access Service" and to liquidated damages of "CHF 100'000 for any single
case of non-compliance". They must not create the impression that anything other than the
original LEI data is provided by GLEIF. So only the documented API at `api.gleif.org` is used,
nothing is scraped, the bulk download is not used, and requests go one at a time (O-2). CC0 needs
no attribution; this text is paraphrased, and its second sentence keeps the gap wording from being
read as GLEIF's:

`GLEIF_NOTICE` (`<fetch date>` filled by the writer):

> LEI data from the Global Legal Entity Identifier Foundation (GLEIF), api.gleif.org, as GLEIF held
> it on <fetch date>, available under CC0 1.0. The gap and HTTP 404 wording and the arrangement of
> this table are Credit OS's, not GLEIF's.

### Where each text is drawn

- Rate file `## Attribution`: `NYFED_SOFR_NOTICE` and `NYFED_SOFR_DTCC` when a SOFR row is present,
  `ECB_FILE_NOTICE` when an €STR row is present, `BOE_SONIA_NOTICE` and `OGL_V3_URL` when a SONIA
  row is present. A row written as a gap still names its publisher and draws its notice.
- Identifier file `## Attribution`: `GLEIF_NOTICE`.
- Signal post `notices`, each drawn once under the table: `BOE_SONIA_NOTICE` when a SONIA row is
  present, `ECB_BACKDROP_NOTICE` when any ECB row is present, and `ICE_NOTICE` when any ICE row is
  present (D-03).

## Attribution constants

Implementers copy each text byte for byte: the line inside the fence is the constant's whole value,
with no trailing newline, curly quotes (U+201C, U+201D) and the straight apostrophe as shown. In
`GLEIF_NOTICE`, `<fetch date>` is the only field; the writer replaces it with the fetch date and
changes nothing else. Origin: V verbatim, T verbatim template with fields filled by the coordinator
and drafting agent, P paraphrased (the provider gives no wording).

`NYFED_SOFR_NOTICE` (T):
```text
The Secured Overnight Financing Rate (SOFR) is subject to the Terms of Use posted at newyorkfed.org. The New York Fed is not responsible for publication of the SOFR by Credit OS, does not sanction or endorse any particular republication, and has no liability for your use.
```

`NYFED_SOFR_DTCC` (V):
```text
The Secured Overnight Financing Rate (SOFR) Data and Broad General Collateral Rate (BGCR) Data are calculated using data provided under a license granted to the New York Fed by DTCC Solutions LLC (“Solutions”), an affiliate of The Depository Trust & Clearing Corporation. Solutions, its affiliates, and third parties from which they obtained data have no liability for the content of this material.
```

`ECB_FILE_NOTICE` (P):
```text
Source: European Central Bank (ECB Data Portal, data-api.ecb.europa.eu). Values are copied as the ECB published them; only their arrangement into this table is Credit OS's.
```

`ECB_BACKDROP_NOTICE` (P):
```text
Source: European Central Bank (ECB Data Portal, data-api.ecb.europa.eu). The changes shown are computed by Signal from the ECB's published values and are not ECB figures.
```

`BOE_SONIA_NOTICE` (V):
```text
SONIA and/or SONIA Compounded Index data licensed under the Open Government Licence v3.0 and copyright the Governor and Company of the Bank of England. The trade marks “Bank of England” and “SONIA” are registered trade marks of the Bank of England.
```

`OGL_V3_URL` (V):
```text
https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/
```

`ICE_NOTICE` (V):
```text
Copyright, 2023, ICE Data Indices. Reproduction of this data in any form is prohibited except with the prior written permission of ICE Data Indices.
```

`GLEIF_NOTICE` (P):
```text
LEI data from the Global Legal Entity Identifier Foundation (GLEIF), api.gleif.org, as GLEIF held it on <fetch date>, available under CC0 1.0. The gap and HTTP 404 wording and the arrangement of this table are Credit OS's, not GLEIF's.
```

The existing FRED row sources in `signal/market.py` (`ICE Data Indices, LLC, via FRED`,
`Board of Governors of the Federal Reserve System (US), via FRED`,
`Federal Reserve Bank of New York, via FRED`) are unchanged.

## No new dependency

Every fetch uses `deploy_workflow.signal.fetch` and the standard library. No package is added.

## Deferred and parked

OpenFIGI (OD-3); the Snapshot FIGI fill and the Coverage bond-to-issuer check (OD-1); CP-8 matching
on LEI (OD-2); a floor-aware CP-2E rate shock (O-7).

## For the owner (predates this build): taken to the owner 2026-12-02, no ruling yet

FRED's bar on storing and caching applies to every FRED series Signal stores, not only ICE's:
Signal already keeps `DGS2`, `DGS10` and `SOFR` observations in its store. This record does not
change that and rules nothing on it.

## Not verified

GLEIF's API rate limits (its documentation page is rendered by script and was not read); whether
the New York Fed's other answer formats (JSON, XML) carry notices the CSV does not; the ECB Data
Portal's own help pages (they answered 404 or 503), so the ECB terms read are the ECB website's.
