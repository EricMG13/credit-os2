# SEC filings fetched at run start

Ruling: [`docs/rulings/2026-11-30-public-filings-at-run-start.md`](../../rulings/2026-11-30-public-filings-at-run-start.md).
Plan: approved by the owner on 2026-11-30 ("approved complete plan"), Phases A (filings) and B
(debt documents).

## Outcome

On the Documents step an analyst adds an issuer's SEC filings to the draft with one free action
before Submit. The files behave exactly like uploads: same limits, same reading, same approved
digest. The review names the files fetched. After the run, Evidence shows where each one came
from.

## Who reads what

| Persona | Where | What they get |
| :--- | :--- | :--- |
| Analyst | Documents step, "SEC filings" | Find the registrant, see its filings by the as-of date with the default selection ticked, add them; list any filing's documents and add single exhibits, debt documents marked |
| Analyst | Review sheet, "Fetched from the SEC" | Each fetched file with its form and filing date, beside the documents read |
| Reviewer | Evidence, supplied files | Under the file's name: the provider, the filing, its date, the fetch time and a link to the filing at the SEC |

## Service

`deploy_workflow.run_start.public_sources`, routes in `run_start.service` (all for an Analyst or
Admin when sign-in is on):

| Route | Answer |
| :--- | :--- |
| `GET /api/public-filings/status` | `{available, message}`; asks the SEC nothing |
| `GET /api/public-filings/search?q=` | `{matches: [{cik, ticker, name}]}`: exact ticker first, then names holding the text; a number is a CIK |
| `GET /api/public-filings/filings?cik=&as_of=` | `{cik, name, tickers, as_of, later, more, rows}`; each row `{accession, form, filed, period, items, document, description, release, agreements, preselected}` |
| `GET /api/public-filings/documents?cik=&accession=&as_of=` | `{accession, form, filed, documents: [{document, type, description, size, release, debt}]}` |
| `POST /api/submissions/<id>/public-filings` | Body `{cik, accession, document, as_of}`; `{name, origin}` |

- Forms listed: 10-K, 10-KT, 20-F, 40-F, 10-Q, 8-K, 6-K and their amendments, newest first, at
  most 120 rows.
- Default selection: the latest annual report filed by the as-of date, each 10-Q filed after it,
  each 8-K with item 2.02 filed after it. The 8-K's file is its EX-99.1.
- `agreements`: annual and quarterly reports and 8-Ks with item 1.01 or 2.03. `debt`: EX-4 and
  EX-10 exhibits.
- Stored name: `SEC <form> <filed> [<type> ]<document>`, a bare file name (Evidence opens and cites only bare names).
- Only `www.sec.gov` and `data.sec.gov` are reached; a redirect elsewhere is refused before it is
  looked up, and a document must answer from the address asked. Signal's contact is the
  User-Agent, sent to that host only. Each request takes Signal's one-per-second slot; a desk makes
  at most three SEC requests at once and refuses a fourth ("try again in a moment"). The company
  list, filing lists and indexes are kept 10 minutes, at most 64 entries and 64 MB together.
- The index page is read with the standard library's HTML parser, in time linear in its size.
- A search lists each registrant once, its tickers (share classes) joined.
- Rule 5 holds at review too: the summary is refused while the draft holds a fetched filing filed
  after the answers' as-of date (one fetched before the date was moved earlier), naming it.
- The live application holds the desk (`react_frontend.make_server`); the standalone run-start
  service, synthetic mode and the preview hold none and say so.

## Origin

`deploy_workflow.public_origin` (engine layer). A record names the stored file and the SHA-256
of the bytes fetched; it is shown only while the stored file still has those bytes. Evidence draws
that SHA-256 as "SHA-256 of the fetched file": an HTML filing's row holds its text's hash.

1. Fetch: `<uploads>/<submission>/public_sources.json`.
2. Submit: the records of the sealed files still holding the fetched bytes go to
   `_engine/public_sources/<run id>.json`; removed again if the run's record is not saved.
3. Resume: copied to the new run id with the drop folder. Carry: the earlier run's records for
   the files carried with the same bytes.
4. Evidence: `credit_os.evidence.fetched_origins` reads the run's records against
   `_engine/drops/<run id>`; a source row gets `origin` under its pinned name: `<name>.jsonl` for
   an HTML filing (the launcher reads it as text pages), the stored name otherwise, and then only
   when the run pins it with the fetched hash. A file uploaded under a fetched file's other name
   gets no origin.
5. A Submit that seals the draft between a file being stored and its record being written keeps
   no origin for that file (never a wrong one): the page serialises the two.

## Acceptance examples

Retained Caesars Entertainment responses (`tests/fixtures/sec-edgar`), expected values written by
hand:

1. Search "czr": CIK 0001590895, CZR, Caesars Entertainment, Inc., first.
2. As of 2026-11-30 the default selection is the 10-K 0001590895-26-000011, the 10-Qs
   26-000016, 26-000028, 26-000033 and the 8-Ks 26-000015, 26-000027, 26-000032; the 8-K of the
   10-K's own day, 26-000010, is not ticked.
3. As of 2026-02-16 the 10-K of 2026-02-17 is not listed and 14 later filings are counted.
4. Fetching the release of 26-000032 stores `SEC 8-K 2026-10-27 EX-99.1
   ex991-2026q3ceiearningsrel.htm`, read as a document; its origin is listed for the summary.
5. A document the index does not list, a filing after the as-of date, a redirect to another
   host, another content type or no contact: refused, nothing stored.
6. Evidence shows the origin only while the drop file has the fetched bytes.

## Prior art and decisions

- Searched: this repository (`research/weblookup.py` SEC tools, `signal/filings.py`, `signal/fetch.py`,
  `reference_fetch.py`, `tools/swarm/prepare.py` on `claude/edgar-swarm-session-30f9cc`), the owner's
  `EricMG13/SECData` (`secdata/edgar.py`: the filing list's columns and the index page's
  "Document Format Files" table) and public GitHub (`gh search repos "sec edgar filings python"`,
  `gh search code "Document Format Files"`: `dgunning/edgartools` (MIT), `lefterisloukas/edgar-crawler`).
- Decision: adapt. The filing-list and index-table reading follow SECData's, rewritten on Signal's
  fetch (pinned, public-only, paced, declared contact); no dependency is added.
- The stored name's prefix names the filing (a 10-K, an 8-K), not the document: the launcher's
  guess for an exhibit's pages is the same under its own name and under the stored name (checked on
  the synthetic credit agreement, conformed copy, amendment and earnings release fixtures). An
  EDGAR exhibit with no execution marks reads as a credit agreement whose execution is unknown; the
  analyst confirms it under Legal documents (ruling, rule 7).

## The start page

- The page keeps its own record of the fetched files (name and filing date), so they stay listed,
  and the step may continue with them alone, whatever clears the service's reading; a draft the
  service lost takes them with it and the error says to add them again.
- A listing made for another as-of date is not offered; a fetched file filed after the as-of date
  shown is named in an alert, and the review refuses it.
- Add says what it did ("1 document added."), and says so when another action of the form kept it
  from running.
- The Legal & covenants fix names the panel: "Add the executed agreement (where SEC filings are
  available, its filed EX-4 or EX-10 exhibit can be added there) and choose it under Legal
  documents, or leave out CP-4."

## Limits

- No live SEC request was made in the build. The 10-K index with EX-4 and EX-10 rows is derived
  from a retained page, not retained.
- An agreement a report only cites (incorporated by reference) is found by listing the older
  filing's documents; nothing follows the citation.
- A filing older than the 120 newest listed rows, or in the SEC's older filing pages, is not
  offered.
