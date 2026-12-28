# Retained provider answers: GLEIF identifiers (F0)

Captured by the coordinator on 2026-12-02 (about 04:50 UTC) with `curl`,
`Accept: application/vnd.api+json` and `Accept-Encoding: identity` (the O-3 headers; with them
GLEIF sent no Content-Encoding, also through `signal.fetch.fetch_document`). Read-only to every
task (plan F0). Bytes are as GLEIF sent them. GLEIF has no as-of query: these are the records as
GLEIF held them on 2026-12-02. Base: `https://api.gleif.org/api/v1/lei-records`.

| File | Request | HTTP | Content |
| :--- | :--- | :--- | :--- |
| `gleif-isin-US14913QWH81.json` | `?filter[isin]=US14913QWH81` | 200 | One record: `EDBQKYOPJUCJKLOJDE72` CATERPILLAR FINANCIAL SERVICES CORPORATION |
| `gleif-EDBQKYOPJUCJKLOJDE72-direct-parent.json` | `/EDBQKYOPJUCJKLOJDE72/direct-parent` | 200 | `WRJR7GS4GTRECRRTVX92` CATERPILLAR INC. |
| `gleif-EDBQKYOPJUCJKLOJDE72-ultimate-parent.json` | `/EDBQKYOPJUCJKLOJDE72/ultimate-parent` | 200 | Same record as the direct parent |
| `gleif-isin-US89233BM616.json` | `?filter[isin]=US89233BM616` | 200 | One record: `Z2VZBHUMB7PWWJ63I008` TOYOTA MOTOR CREDIT CORPORATION |
| `gleif-Z2VZBHUMB7PWWJ63I008-direct-parent-404.json` | `/Z2VZBHUMB7PWWJ63I008/direct-parent` | 404 | JSON:API error "Related resource not found" |
| `gleif-Z2VZBHUMB7PWWJ63I008-ultimate-parent-404.json` | `/Z2VZBHUMB7PWWJ63I008/ultimate-parent` | 404 | Same error body |
| `gleif-isin-GB00B03MLX29-miss.json` | `?filter[isin]=GB00B03MLX29` | 200 | Empty `data` (a coverage miss; the ISIN's check digit is valid) |

Observed, not used in this build: when no parent is recorded, a record's `relationships` links
`direct-parent-reporting-exception` / `ultimate-parent-reporting-exception` instead of a parent.
The spec writes a 404 as `Not recorded at GLEIF (HTTP 404)` and concludes nothing; reading the
reporting exception is a possible later improvement, outside this build.

Through `signal.fetch.fetch_document` a 404 arrives as `FetchRefused("server answered HTTP 404")`
(`fetch.py:321-322`); the fetcher exposes no status attribute.

SHA-256:
```
50e56ea461c64eca3700b2c25fd17feafec799bc4095812ec8b159b11472540e  gleif-isin-US14913QWH81.json
57a9de756e127fcfb923fa9b7242d21d04bfb51154b16127124829418f25ee5c  gleif-EDBQKYOPJUCJKLOJDE72-direct-parent.json
57a9de756e127fcfb923fa9b7242d21d04bfb51154b16127124829418f25ee5c  gleif-EDBQKYOPJUCJKLOJDE72-ultimate-parent.json
e76c7858f8e029c215c18484bdce52fe74faf05ca692bea85a0aaa713134d748  gleif-isin-US89233BM616.json
13149c02acc66ee1f9754d434412cea56fa567a94c66eda1a6a79c7231ff942a  gleif-Z2VZBHUMB7PWWJ63I008-direct-parent-404.json
13149c02acc66ee1f9754d434412cea56fa567a94c66eda1a6a79c7231ff942a  gleif-Z2VZBHUMB7PWWJ63I008-ultimate-parent-404.json
fe847350e72c2aa4fd6c597bbe4495e7152a2243d367725a99cb8728f9608e0d  gleif-isin-GB00B03MLX29-miss.json
e1afedda72c2d25161c59d1118e4bcedd25edc647e6326c30c7da26f96b0cad1  Identifiers 2026-12-01.md
```

Licence: LEI data CC0, accessed only through GLEIF's Access Service (S0 decision record).

`Identifiers 2026-12-01.md` is the hand-written contract (spec C3): the bytes the writer (S5) must
produce for the inputs US14913QWH81, US89233BM616, GB00B03MLX29 with the fetch time fixed at
`2026-12-02 04:00 UTC`. No slice edits it.
