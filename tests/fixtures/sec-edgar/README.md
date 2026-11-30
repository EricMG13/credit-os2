# SEC EDGAR fixtures for the start page's public filings

Used by `tests/test_run_start_public_sources.py`. Nothing here was fetched by this repository.

| File | What it is | Source |
| :--- | :--- | :--- |
| `czr-submissions.json` | Retained SEC response: the filing list of Caesars Entertainment, Inc. (CIK 1590895), `https://data.sec.gov/submissions/CIK0001590895.json` | `EricMG13/SECData` at `30f8f96848f3f9b668742cf66dbf888a597e5425`, `tests/fixtures/edgar/czr-submissions.json`, byte for byte (SHA-256 `c0408af5…c3923`) |
| `czr-0001590895-26-000032-index.htm` | Retained SEC response: the index page of the 8-K of 2026-10-27 (item 2.02, results) | Same commit, `tests/fixtures/edgar/czr-0001590895-26-000032-index.htm`, byte for byte (SHA-256 `50cd2f74…0df9`) |
| `czr-0001590895-26-000011-index.DERIVED.htm` | **Derived, not an SEC response.** The retained index page of the 8-K `0001590895-26-000010` (same commit), with its accession changed to the 10-K of 2026-02-17 (`0001590895-26-000011`), its form heading set to 10-K, and its document table rewritten to list the 10-K, an EX-4.1, an EX-10.1, an EX-21.1, a graphic and the complete submission text file. The document names and sizes are invented. | Written for these tests; it keeps the SEC page's real HTML structure |

The bodies of the documents fetched in the tests are short synthetic HTML written in the test
file. No SEC company list (`company_tickers.json`) is retained; the tests use a synthetic one with
the SEC's field names (`cik_str`, `ticker`, `title`).
