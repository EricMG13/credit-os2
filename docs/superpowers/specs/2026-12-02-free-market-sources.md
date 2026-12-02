# Free market and identifier sources

Spec revision 3, 2 December 2026. Written by `mx-architect` on Opus 5.5 at `xhigh`: Fable is
rate-limited until 2026-12-02 07:00 London (owner routing, 2026-12-01).

- Revision 2 applied the `/advisor` critique (`advisor-r1.md`), the owner's answers and the
  coordinator's rulings.
- Revision 3 applies `advisor-r2.md`: how CP-OS finds the origin records at launch, the as-of
  check, the shared file contracts, and the owners of example 7.

Pre-flight and answer key for facts: `.superpowers/sdd/free-market-sources/preflight.md`. Plan:
`.superpowers/sdd/free-market-sources/plan.md` (revision 3).

## Decisions made

Owner (2026-12-02, chat):
- **D-01.** The capabilities are approved: "Approved - except do not remove ICE BofA".
- **D-02.** The five ICE BofA series stay in Signal's market backdrop. FRED tags them
  "Copyrighted: Pre-Approval Required" and its terms bar storing and caching. The owner accepted
  that risk. It is recorded as an owner ruling and is not reopened.
- **OD-1.** The Snapshot FIGI fill and the Coverage bond-to-issuer check are parked.
- **OD-2.** CP-8 matching stays as ruled (`docs/rulings/2026-11-30-cp8-history.md`). The run
  records the issuer's LEI, so a switch can come later.
- **OD-3.** OpenFIGI is deferred. GLEIF ships (ISIN to LEI, and parents) by GET only. There is no
  POST path in `signal/fetch.py`.

Coordinator rulings (2026-12-02):
- **O-1.** No module fetches anything. The identifier file is a run-start source file. CP-4
  (Legal & covenants) owns the written entity content (borrower, guarantors, parents) and cites the
  file. No new module is created.
- **O-2.** The fetches use `signal.fetch` as a library, without Signal's store, the SEC contact or
  the SEC pacing slot. A desk held only by the live application (`react_frontend`) owns them.
  Pacing is one request at a time per host. The standalone run-start service, synthetic mode and
  the preview hold no desk and say so.
- **O-3.** GLEIF is fetched through `fetch.fetch_document` with
  `Accept: application/vnd.api+json` and `Accept-Encoding: identity`. No decompression is added.
  An encoded answer is refused and becomes a written gap.
- **O-4.** SOFR comes from the New York Fed's Markets API, conditional on S0 reading its terms. If
  the terms bar this use, there is no SOFR source, the rate file has no SOFR row, and CP-3D shows
  the gap.
- **O-5.** The rate and identifier files are written by code as Markdown (values copied as text,
  gaps in words, attribution included). The raw answers are kept beside the origin record, never
  among the sources. Raw FRED answers are never kept.
- **O-6.** Origin records get schema `public-sources/2`, read alongside `/1`, with a `kind` of
  `sec` or `written`.

## Corrections to the pre-flight (checked against `main` at f16389586)

1. **The FRED backdrop already sends an accepted User-Agent.** `market.fetch_series` sends
   `Python-urllib/<major>.<minor>` and `Accept: text/csv, */*;q=0.5` (since b7278a89a), and
   `tests/test_signal_market.py` asserts it. The pre-flight's probe used the feed default instead.
   Capability 2a is therefore one owner-watched live post, recorded as a verification line.
2. **The 2 MB cap applies only to `fetch.fetch`.** `fetch.fetch_document` takes its cap from
   `Rules.max_bytes`.
3. **No ISIN reaches a join point.** No module register prints an ISIN, and the admin's market file
   has no ISIN column. This is why OD-1 parks the two joins.
4. **FRED's terms bar storing a run input.** SOFR therefore comes from the New York Fed (O-4).
5. **The live CP-OS path is not `owners/cp3d.py` or `owners/cp2e.py`.**
   - CP-OS sends every module the run's own sources, with only CP-8's prior-run files held back
     (`owners/cpos.py`, `_dispatch`: `task_sources` is every source not starting
     `PRIOR_PREFIX`). So a rate file in the submission reaches CP-3D's session.
   - CP-3D writes a Markdown handoff, which `method_scripts_cp3d` checks.
   - The `NEED_RATE` text and the all-in-yield arithmetic in `owners/cp3d.py`, and
     `owners/cp2e._gross`, sit on the G1 owner-journal path (`owner_workflow`, `prompts.compose`).
     No `owners/cpos*` module imports that path.
   - The live CP-3D check treats a floating coupon as "not checked"
     (`method_scripts_cp3d._parse_coupon`). The live CP-2E check recomputes the +100 bp impact on
     unhedged floating debt, with no floor (`method_scripts_cp2e._shock`).
   - The consumers below are therefore specified on the live path: the launcher's instructions and
     the method checks.
6. **Every rate provider accepts a date-bounded address** (probed 2026-12-02, all 200):
   - NY Fed: `.../sofr/search.csv?startDate=2026-11-10&endDate=2026-11-20` (11/20/2026 `3.92`).
   - ECB: `...&startPeriod=2026-11-10&endPeriod=2026-11-20` (2026-11-10 `2.442`).
   - BoE: `Datefrom=10/Nov/2026&Dateto=20/Nov/2026` (`10 Nov 2026,3.9837`).

## The capabilities

### C1. Reference rate file at run start

**Outcome.** On the Documents step an analyst adds a "Reference rates" file to the draft with one
free action before Submit. CP-3D can state an all-in yield for a floating-rate instrument,
labelled as resting on an overnight proxy. CP-2E and CP-2G can cite a level instead of leaving it
unstated.

**Scope.**
- Series: SOFR (NY Fed, if O-4 holds), €STR (ECB, `EST/B.EU000A2X2A25.WT`) and SONIA (BoE,
  `IUDSOIA`). All are ticked by default, and the analyst may untick any.
- Every address is bounded by the run's as-of date. The window runs from 14 days before the as-of
  date to the as-of date, using each provider's own date parameters (Correction 6). Nothing after
  the as-of date is asked for or written.
- For each series the file holds the latest observation in the window. Its name is
  `Reference rates <as-of>.md` and it has this layout:

  ```
  # Reference rates for a run as of 2026-12-01

  Fetched 2026-12-02 04:00 UTC. Overnight rates as each publisher wrote them, the latest
  on or before 2026-12-01. They are not Term SOFR (licensed by CME) or EURIBOR (licensed by
  EMMI). A module that uses one for a term-rate instrument labels it a proxy. Rows are copied
  from each publisher's answer and rearranged into this table.

  | Rate | Publisher | Series | Date | Rate (%) |
  | :--- | :--- | :--- | :--- | ---: |
  | SOFR (overnight) | Federal Reserve Bank of New York | SOFR | 2026-11-30 | 4.03 |
  | €STR (overnight) | European Central Bank | EST.B.EU000A2X2A25.WT | 2026-11-27 | 2.443 |
  | SONIA (overnight) | Bank of England | IUDSOIA | <date> | <value> |

  ## Attribution
  <each publisher's statement, verbatim from the S0 record>
  ```

- Values are copied as text, never through a float. Gaps are written in words, never blank and
  never `0`:
  - `Gap: no observation between <start> and <as-of> in the answer`.
  - `Gap: could not be fetched (<reason>)`.
  - If every series fails, no file is stored and the panel says why.
- Hosts reached: `markets.newyorkfed.org`, `data-api.ecb.europa.eu` and `www.bankofengland.co.uk`.
  Each address is built in code from a fixed table. The browser sends only the series choice and
  the as-of date.
- **When the as-of date changes after the file was added.**
  - The origin record holds the as-of date the file was written for.
  - The review summary is refused while the draft holds a rate or identifier file whose record's
    `as_of` differs from the draft's current as-of date (the answers' `run.as_of` when the summary
    is issued), earlier or later. The refusal names the file and says to remove it and add it
    again.
  - The check sits beside `submissions.refuse_filed_after_as_of` and is called from the same place
    in `_summarise`.
  - A resume does not re-run it. The scheduler's resume keeps the earlier record's as-of date and
    copies the files and origin records unchanged, so they cannot differ.
  - The panel shows the stored file's as-of date beside the current one.
- **The file layout is a contract.** The coordinator lands a hand-written
  `Reference rates 2026-12-01.md` (and `Identifiers 2026-12-01.md`) in the F0 fixtures.
  - The writer (plan S4a, S5) must produce these bytes from the F0 answers.
  - One parser, `deploy_workflow/reference_rates.py`, owned by plan S7a, must read them.

**Consumers (live CP-OS path).**
- **Which files count as proxies, and how CP-OS finds them.** The launcher is a separate program.
  It is given `--sources <engine>/drops/<run id>` and `--out <engine>/runs/<run id>`
  (`inbox/runs.py`, the launch argv) and knows no engine root. Its own `run_id`
  (`cpos_launch._target_directory`) is a different name. So the carrier is explicit:
  - The run-start side adds `--origins <engine>/public_sources/<run id>.json` to the argv when that
    file exists. The run id is the same one used for the drop folder.
  - The launcher reads it with `public_origin.read_file`. It keeps each `written` rate-provider
    record whose name is a pinned source with the same SHA-256, and reads that file's levels with
    the shared parser.
  - It stores the result (file name, SHA-256, and level texts) in the request (`HandoffPlan`,
    hence `workflow.json`). The proxy list is pinned with the run.
  - On resume, the origin records are copied to the new id (`public_origin.copy_run`), so the
    same list is rebuilt and checked against the held request. A different list is refused, as
    any changed request is.
  - A launch without `--origins` (a manual command-line run) has an empty list.
  - The list is keyed on the origin record, never on a file name.
- **CP-3D.** Its instructions name each of those files and its SHA-256. They say that its levels
  are overnight proxies, and that any all-in yield or discount margin using one is labelled
  "overnight <rate> on <date>, a proxy for the contractual reference rate". A new check in
  `method_scripts_cp3d` reads every T3E row whose Basis cites a proxy file. Such a row agrees
  only if it carries that label and its stated level equals the file's value text. Otherwise it
  disagrees, naming what is missing. A run with no proxy file gets no new outcome.
- **CP-2E.** Its instructions allow it to cite a proxy level when stating whether a floor binds,
  with the same label. The +100 bp arithmetic in `method_scripts_cp2e._shock` is unchanged in this
  build (O-7).
- **CP-2G.** Its instructions allow it to base `reference_rate` on a proxy level, named in its
  basis. The value stays an analyst assumption.

### C2. Signal market backdrop

**Outcome.** The daily "Market backdrop" post shows the FRED series as today, plus euro and
sterling rows from the ECB and the Bank of England, each with its publisher and the required
attribution.

**Scope.**
- (a) FRED: one live post, watched by the owner, recorded in `VERIFICATION.md` (Correction 1).
- (b) New series sit in `market_series` with a provider prefix in the stored id. A bare id is
  FRED, as now. `ECB:<FLOW>/<KEY>` and `BOE:<CODE>` are the others, so the table's shape does not
  change.
- Each provider has an id rule, applied before any address is built, an address template bounded
  by today, and a CSV reader:
  - ECB: `startPeriod` 45 days back, with the date in `TIME_PERIOD` and the value in `OBS_VALUE`.
  - BoE: `Datefrom` 45 days back, with the header `DATE,<CODE>` and dates like `02 Nov 2026`.
  - Values are read as `Decimal` from text. An empty cell is a missing observation, never zero.
- New defaults for a newly proposed source: €STR, the 10-year AAA euro spot rate
  (`ECB:YC/B.U2.EUR.4F.G_N_A.SV_C_YM.SR_10Y`) and SONIA (`BOE:IUDSOIA`). An existing store gets
  them only through `signal market series add`, run by the owner.
- Attribution: a row's `source` names its publisher, and FRED rows keep "..., via FRED". The post
  carries a `notices` list, drawn once under the table:
  - The BoE SONIA statement, when a SONIA row is present.
  - The ECB statement, when any ECB row is present.

### C3. Identifier lookup at run start (GLEIF only)

**Outcome.** On the Documents step an analyst enters up to ten ISINs, and optionally the issuer's
LEI, and adds an "Identifiers" file to the draft with one free action before Submit. The analyst
may mark one LEI as the issuer's. That LEI is recorded in the run (OD-2).

**Scope.**
- Inputs are checked before any request. An ISIN must pass ISO 6166 (12 characters, check digit).
  An LEI must pass ISO 17442 (20 characters, mod 97).
- GLEIF requests:
  - `GET /api/v1/lei-records?filter[isin]=<ISIN>`.
  - For each LEI found, `/direct-parent` and `/ultimate-parent`.
  - All are sent with the O-3 headers, and only to `api.gleif.org`.
- GLEIF answers with current data and has no as-of query. The file states this: "as GLEIF held it
  on <fetch date>". It is a limitation, not a gap.
- File: `Identifiers <as-of>.md`, a table with the columns
  `ISIN | LEI | Legal name (GLEIF) | Direct parent LEI | Ultimate parent LEI`, then Attribution. A
  cell is either the value as GLEIF wrote it or one of these:
  - `Gap: GLEIF lists no LEI for this ISIN` (a 200 answer with an empty `data`).
  - `Not recorded at GLEIF (HTTP 404)` for a parent. This states the answer and concludes nothing.
  - `Gap: could not be fetched (<reason>)`.
  - Several LEIs for one ISIN are all listed, in answer order. None is chosen.
- The issuer's LEI is recorded as `identity.lei` in the run's context file. The field is optional,
  and an empty value is omitted on dump, like `issue_classification`, so older files round-trip.
  It is pinned with the run. CP-8 does not read it in this build.

**Consumers.** CP-4 (O-1) may cite the file for LEIs and parents. It never writes a 404 as "no
parent".

### C4. Delivery adds no analysis

Values reach the issuer report only through module handoffs, or as source files drawn on Evidence.
The proxy label is written by CP-3D (or CP-2E or CP-2G) and checked by its method script.
Delivery copies it.

## How each capability keeps the invariants

| Invariant | C1 rate file | C2 backdrop | C3 identifiers |
| :--- | :--- | :--- | :--- |
| Delivery adds no analysis | Modules write the label and method checks check it; delivery copies | Signal only; the post's change arithmetic is the existing rule | CP-4 cites; delivery copies |
| Missing vs zero | Gaps written in words; values as text | Empty cell is missing; a failed series reads "Could not be read" | Every miss written; a 404 is stated as a 404 |
| Paid runs never fetch | Fetched before Submit by an analyst action; `owners`/`cpos` cannot import `run_start` or `signal` (`.importlinter` layers contract) | Signal's loop, not a run | As C1 |
| Inputs pinned for resume | A sealed submission file pinned by SHA-256; on resume the drop folder, origin record and raw answers are copied; nothing is fetched | n/a | As C1; `identity.lei` is pinned in the context file |
| Provenance on Evidence | `written` origin: each answer's address, SHA-256 and fetch time, plus the file's SHA-256 and as-of date; drawn on Evidence only, and named on the review sheet | Row source and notices | As C1 |

## Acceptance examples

The expected values are written by hand from retained answers. The coordinator lands those answers
first in `tests/fixtures/market-sources/` and `tests/fixtures/identifiers/`, and they are read-only
to tasks. No test reaches the network.

1. **FRED live post (C2a).** The owner runs one `signal market post` on the hosted store. Expected:
   a FRED row with a value. Recorded as a verification line.
2. **Backdrop with ECB and BoE rows (C2b).** Fixtures for €STR and SONIA, FRED fakes as today, and
   now set to 2 Dec 2026 07:00 UTC.
   - The post shows €STR ("European Central Bank", `2.443`, 27 Nov) and SONIA ("Bank of
     England", the fixture's last value and date).
   - The SONIA statement appears once under the table.
   - The FRED and ICE rows are unchanged, and ICE reads "ICE Data Indices, LLC, via FRED".
   - With the ECB fake answering 503, the €STR row reads
     "Could not be read: server answered HTTP 503" and the other rows post.
3. **Rate file and CP-3D proxy (C1).** The run's submission holds the rate file with SOFR `4.03`
   dated 2026-11-30, and its `written` origin.
   - A canned CP-3D handoff has a Term SOFR loan row at mid 100.00, margin 350 bp, all-in yield
     `7.53%`, Basis citing the rate file, and the label
     "overnight SOFR on 30 Nov 2026, a proxy for the contractual reference rate".
   - Expected: the CP-3D instructions name the file and its SHA-256, and the new check agrees.
   - The same handoff without the label disagrees, naming the missing label.
   - With a level of `4.05`, it disagrees, naming `4.05` against the file's `4.03`.
   - With the same file but no origin record (uploaded by hand), the instructions name no proxy
     file and the check gives no outcome.
4. **Rate file gaps and bounds (C1).**
   - For as-of 2026-12-01, each recorded request carries that provider's window, 2026-11-17 to
     2026-12-01.
   - With a NY Fed answer holding no row in the window, the SOFR row reads
     `Gap: no observation between 2026-11-17 and 2026-12-01 in the answer`.
   - With a BoE fake refusing the connection, the SONIA row reads `Gap: could not be fetched (...)`.
   - No cell is empty or `0`.
   - After the as-of date is changed to 2026-11-20, the review summary is refused, naming the file.
5. **Identifiers (C3).** Retained GLEIF answers for one ISIN that GLEIF maps and one that it does
   not. The coordinator picks both from public issuers and writes the expected LEI by hand.
   - The first row shows the LEI, the legal name and the parent cells as answered. A 404 reads
     `Not recorded at GLEIF (HTTP 404)`.
   - The second row's LEI cell reads `Gap: GLEIF lists no LEI for this ISIN`.
   - Nothing reads "no match", is left empty or shows `0`.
   - A bad check digit is refused before any request.
   - Marking the first LEI as the issuer's writes `identity.lei` with it.
6. **Evidence (C1, C3).** After a run holding both files, Evidence shows under each file:
   - The provider, each answer's address and SHA-256, the fetch time and the as-of date.
   - No other page draws any of this, and the review sheet names both files.
7. **Resume (C1, C3).** Submit a draft holding the files through the fake connector, then resume
   the run.
   - (a) The drop folder's rate file, the origin record and the raw answers are byte-equal, and the
     connector's request count does not change after Submit. Owned by plan task S4a-3.
   - (b) The same holds for the identifier file, and `identity.lei` is unchanged. Owned by plan
     task S6-4.
   - (c) The proxy list built at the resumed launch equals the first launch's, and the held
     request is accepted. Owned by plan task S7a-2.

The analyst-visible examples (2, 3, 4, 5 and 6) also run in a real browser on the candidate
revision with an Impeccable critique, as the coordinator spec requires.

Proof scope: no paid run. Examples 3 to 7 use synthetic or retained data and are labelled with
that scope.

Retained handoffs and regression checks:
- `tests/fixtures/live_2026_11_15`, `live_2026_11_25`, `tdg_sol_high_2026_11_13` and
  `sol_medium_run_2026_11_09` hold retained live handoffs, but none for CP-3D, CP-2E or CP-4. Their
  CP-2G handoffs are the regression set for the CP-2G change.
- For CP-3D, CP-2E and CP-4, the regression runs on the synthetic `proof/handoffs/` copies
  (Northbridge), labelled synthetic.
- Each regression shows the change adds no outcome to a run without a proxy file.

## Owner decision needed

This changes rate-shock arithmetic, so it stays with the owner.

- **O-7. CP-2E floor arithmetic.** Recommend no arithmetic change in this build. The live check
  computes +100 bp on unhedged floating debt with no floor, and the rate file only lets CP-2E
  state, labelled, whether a floor binds. Making `method_scripts_cp2e._shock` floor-aware is a
  method change to rate-shock arithmetic. If ruled in, it gets `mx-adversary` review, a
  `hypothesis` property test and a `mutmut` run (plan S8a-2).

## Decision records (coordinator work, plan S0; frozen before S2a is dispatched)

1. `docs/rulings/2026-12-02-ice-bofa-series-kept.md`: D-02 in the owner's words, the risk named,
   and the scope (Signal's backdrop only, never a run input).
2. `docs/rulings/2026-12-02-free-market-sources.md`, covering:
   - D-01, OD-1 to OD-3, O-1 to O-6, and O-7 as the owner answers it.
   - The hosts and exactly what each is asked, and when: by an analyst action before Submit, or by
     Signal's daily job, never by a run. The hosts are `markets.newyorkfed.org` (if O-4 holds),
     `data-api.ecb.europa.eu`, `www.bankofengland.co.uk` and `api.gleif.org`.
   - Licences and attribution, each copied verbatim from the provider's page on the day:
     - ECB: source cited, modifications disclosed.
     - BoE: Open Government Licence v3.0, plus the SONIA statement beginning "SONIA and/or SONIA
       Compounded Index data licensed under the Open Government Licence v3.0"
       (https://www.bankofengland.co.uk/legal).
     - FRED: "via FRED".
     - ICE: by reference to record 1.
     - NY Fed: its terms, or the finding that they bar this use.
     - GLEIF: CC0 data, access only through its Access Service (CHF 100,000 per breach), so only
       the documented API is used, with no scraping and its limits honoured.
   - No new dependency.

## Known limitations

- Overnight rates are proxies. Term SOFR and EURIBOR are licensed and not fetched.
- GLEIF answers with current data, not data as of the run's as-of date.
- No 10-year gilt row: its BoE code is not identified.
- The ECB keys are verified only by live answers.
- GLEIF's rate limits are unverified. A parent 404 is reported as a 404, and the
  reporting-exception endpoints are not read.
- FRED's User-Agent filtering is inferred.
- The fetches exist only in the live application.
- No paid run proves module use.
- The following are deferred or parked: OpenFIGI (OD-3), the Snapshot FIGI fill and the Coverage
  check (OD-1), and CP-8 on LEI (OD-2).

## Not verified

- The NY Fed terms of use, and the GLEIF content-encoding cause.
- Whether the G1 owner-journal path (`owner_workflow`) still runs in any live pathway: I found no
  `owners/cpos*` import of it, but did not trace every entry point.
- That `inbox/runs.py` is the only place the launch argv is built (`resume` is assumed to reuse
  it).
- That no retained live CP-3D, CP-2E or CP-4 handoff exists outside `tests/fixtures/` and
  `proof/`.
- The BoE gilt code.
