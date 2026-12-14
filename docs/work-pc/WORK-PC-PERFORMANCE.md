# Work-PC Performance Optimisations (C: to Shared Drive X: and HTTP Serving)

This guide complements the [go-live prompt](WORK-PC-GO-LIVE-PROMPT.md) and the
[change-pack guide](README.md). It summarises operational and code-level performance
optimisations when a Windows work PC holds live run data on local `C:` and interacts with a
shared network drive (`X:` / SMB), alongside remaining server-side HTTP and SQLite optimisations
after PR #717 (SQLite WAL `library.db` migration).

> **Status note:** This document is an operational and engineering reference (not an owner ruling)
> and changes no runtime behaviour.

## 1. Storage Boundary — Keep Live Data and Tiny Files Off `X:`

- **Never place live SQLite databases or workflow state on `X:` or any UNC/mapped SMB share.**
  Live SQLite databases (`library.db` in WAL mode introduced by PR #717, `signal/signal.db` and
  `accounts.db` in WAL mode, and `market.sqlite` in rollback-journal mode), `runs/`, `state/`,
  `library/downloads/`, and `accounts` must stay on the host PC's local `C:` drive. In the
  connected service (`src/deploy_workflow/inbox/layout.py`), `runs/`, `state/`,
  `library/downloads/`, and `market.sqlite` live under `<root>/_engine/` (while standalone
  `src/deploy_workflow/update_library.py --workspace` writes directly under `--workspace`), and
  `accounts.db` lives outside `<root>` under `%LOCALAPPDATA%`. `ensure_layout` in
  `src/deploy_workflow/inbox/layout.py` already refuses UNC network roots, and PR #717's
  `src/deploy_workflow/credit_os/library_store.py` refuses UNC/mapped drives because SQLite WAL
  `-shm` shared-memory locks are unsafe over SMB. One host PC serves live data from local `C:`
  over HTTP through IT's proxy.
- **Eliminate tiny-file SMB amplification from `library/downloads/`.** In
  `src/deploy_workflow/update_library.py`, `handoff_zip` / `handoff_zips` writes separate files per
  run (`CP-*.md`, `instructions/CP-*.md`, and `handoffs.zip` — roughly 15+ small files per run,
  or ~4,500+ small files at 300 reports) into `library/downloads/<run>/`. Over SMB, per-file
  `CreateFile` and `stat` round trips dominate transfer time. Do not mirror `downloads/` to `X:`;
  serve downloads directly from the host PC on `C:` (or, for offline archives, copy a single
  `.zip` per newly published run rather than thousands of loose `.md` files).
- **Use incremental delta pushes instead of full-tree walks.** Avoid `Copy-Item -Recurse` or
  full-tree `robocopy /MIR` over hundreds of run folders. Push only newly published run folder(s).
  For a read-only SQLite backup to `X:`, create a consistent single-file snapshot locally on `C:`
  via `sqlite3.Connection.backup()` (or `VACUUM INTO`) and copy that single file with:

  ```powershell
  robocopy C:\local-backup X:\backup library.snapshot.sqlite /J /FFT /NP /NDL /NFL
  ```

  `/J` uses unbuffered I/O for large files, `/FFT` accounts for SMB's 2-second timestamp
  granularity, and `/NP /NDL /NFL` suppresses per-file console chatter.
- **Never push raw `runs/` to `X:` during publication.** Source PDFs, OCR pages, and `requests/`
  logs belong only on local `C:` (and local backup), not on the publication share.

## 2. Run the Python Release From a Local `C:` Mirror (Not Directly Over SMB)

In [WORK-PC-GO-LIVE-PROMPT.md](WORK-PC-GO-LIVE-PROMPT.md) (Step 10), `<SHARE>` holds the canonical
read-only release. Launching Python and serving `web/dist/` directly from `X:` triggers thousands
of SMB `CreateFile` and `stat` round trips during startup, module imports, and static asset
requests.

- **Local release mirror on startup/update:** Keep `X:\release` as the canonical read-only release
  distribution share, and have the host launch script mirror it to `C:\local-release` before
  starting the service:

  ```powershell
  robocopy X:\release C:\local-release /MIR /MT:8 /FFT /NP /NDL /NFL
  ```

  Omitting `/XO` ensures that rolling `X:\release` back to an earlier release still replaces
  newer-timestamped files in `C:\local-release` cleanly. Then launch Python and serve `web/dist/`
  from `C:\local-release`. Because running from `C:\local-release` adapts
  [WORK-PC-GO-LIVE-PROMPT.md](WORK-PC-GO-LIVE-PROMPT.md) Step 10 and
  [checklists/PLATFORM.md](checklists/PLATFORM.md) row P25 (which verifies launching from
  `<SHARE>`), record this choice under Rule 4 / Gate 1 adaptations if adopted.
- **Publisher digest caching (follow-up after PR #717):** PR #717's incremental publisher hashes
  `.py` and prompt/method `.md` files in `_publisher_digest()` / `_method_digest()` on each
  `update_library()` run (PR #717). Caching those digests per process (or in a release manifest)
  eliminates hundreds of repeated file reads per publish—especially noticeable if code ever sits
  on SMB.

## 3. Remaining Server, HTTP, and Windows Optimisations (Verified in Codebase)

| Area | Current Behaviour | Proposed Optimisation | Expected Impact |
| :--- | :--- | :--- | :--- |
| HTTP compression & proxy offloading | On the connected server, all endpoints route through `react_frontend`'s `Handler.send_reply` (`react_frontend/__init__.py`): `/connected/library` and `/connected/library/evidence` return `dict`s serialized there before `_compressible` and `gzip.compress(body, mtime=0)` (default `compresslevel=9`), while `/connected/coverage/query` (`react_frontend/coverage_engine/http_routes.py`) and `/connected/snapshot` (`react_frontend/__init__.py`) return pre-encoded `bytes`; `/connected/sources/` (excluded by `_compressible`), bodies `< 256` B / non-text media types, and standalone `deploy_workflow.run_start.service` (`http_base.Handler.send_reply`) go uncompressed | Either **(A)** offload gzip/brotli to IT's reverse proxy with Python sending uncompressed payloads to the proxy to save Python CPU (which also covers `text/plain` `/connected/sources/` extracts if enabled at the proxy), or **(B)** keep Python compression at a lower `compresslevel` (`4`–`6`) and ensure the proxy forwards `Accept-Encoding: gzip` upstream | Lower Python CPU per JSON response and consistent 5–10× wire reduction across LAN/VPN |
| Conditional caching (`ETag` / `304`) | Connected endpoints (`react_frontend/__init__.py`, `react_frontend/coverage_engine/http_routes.py`, `react_frontend/library_evidence.py`) emit `Cache-Control: no-store` with no `ETag` | Emit an encoding-scoped `ETag` hashing all live state contributing to the response alongside `Cache-Control: private, no-cache` (auth/session still revalidated on every request) and `Vary: Accept-Encoding` | Zero-body `304 Not Modified` on unchanged Library, Coverage meta, and Snapshot reloads |
| Read-only SQLite connection reuse & Windows AV | WAL-mode `accounts.db` (`react_frontend/auth_gate.py` -> `src/deploy_workflow/accounts/store.py`, per-request on sign-in) and `signal/signal.db` (`src/deploy_workflow/signal/store.py`, plus `react_frontend/signal_host.py` when `hasVendorEmail` is true), PR #717's WAL-mode `library.db` (`src/deploy_workflow/credit_os/library_store.py`), and rollback-journal `_engine/market.sqlite` (`react_frontend/market.py`, on Coverage builds/key checks and market history queries) open fresh connections per operation | Reuse thread-local read-only SQLite connections (reopening on inode/schema change), evaluate `PRAGMA mmap_size` on local `C:`, and request a policy-compliant IT AV exclusion for local `_engine` | Eliminates per-request NTFS `CreateFile`, WAL `-shm` attach, and AV overhead on Windows |
| Reverse-proxy HTTP/2, static assets & SQL pagination | `src/deploy_workflow/http_base.py` (`Handler`, `BaseHTTPRequestHandler`) speaks HTTP/1.0 (one TCP connection per request); `/connected/library` (`_library_index`) builds the full run list in Python | Terminate TLS, HTTP/2 multiplexing, compression, and static `web/dist/` serving in IT's reverse proxy (IIS/Caddy/nginx); paginate `/connected/library` in SQL once past ~300–500 reports (matching Evidence Hub SQL pagination in PR #717) | Removes HTTP/1.0 connection churn on Python `ThreadingHTTPServer` and keeps Library load `O(1)` at 500–1,000+ reports |

- **HTTP compression (`react_frontend/__init__.py` & IT's reverse proxy):** On the connected
  server, every route uses `react_frontend`'s `Handler.send_reply`, which serializes non-`bytes`
  `dict` bodies (`/connected/library`, `/connected/library/evidence`) before running `_compressible`
  and `gzip.compress(body, mtime=0)`, while `/connected/coverage/query`
  (`react_frontend/coverage_engine/http_routes.py`) and `/connected/snapshot`
  (`react_frontend/__init__.py`) supply pre-encoded `bytes` directly to `Handler.send_reply`. Only
  `/connected/sources/` (excluded by `_compressible`), payloads `< 256` B or non-text media types,
  and standalone `deploy_workflow.run_start.service` (`src/deploy_workflow/http_base.py`
  `Handler.send_reply`) are uncompressed. Choose one clean setup:
  - **Option A (reverse-proxy compression):** Offload gzip/brotli to IT's reverse proxy and have
    Python send uncompressed responses to the proxy, saving Python CPU (`gzip.compress` default
    level `9`) and optionally compressing `text/plain` `/connected/sources/` extracts at the proxy.
  - **Option B (Python compression):** Keep gzip in `react_frontend`'s `Handler.send_reply` with
    a lower `compresslevel` (e.g., `4`–`6` instead of `9`) and confirm IT's reverse proxy forwards
    `Accept-Encoding: gzip` upstream.
- **Conditional `ETag` + `304 Not Modified`:** Replacing `Cache-Control: no-store` with
  `Cache-Control: private, no-cache` preserves per-request Entra/session revalidation while
  enabling zero-body `304` reloads. Each `ETag` must hash **all live state contributing to the
  response**, not `publication_digest` (PR #717) alone:
  - `/connected/snapshot`: publication digest + `credit_bands` (`react_frontend/__init__.py`).
  - `/connected/library`: publication digest + `rv`, `portfolios`, `watchlists`, and `signalState`
    (`react_frontend/library.py`).
  - `/connected/coverage/meta`: the full `SnapshotKey` (`react_frontend/coverage_engine/snapshot_store.py`:
    market, portfolios, Signal, watchlists, credit bands, UTC hour, etc.).
  Scope tags to content encoding (e.g., weak-tagging or encoding suffix alongside
  `Vary: Accept-Encoding`) when responses are gzipped.
- **Thread-local read-only SQLite connections & Windows AV:** On Windows, opening a fresh
  `sqlite3.connect` incurs NTFS `CreateFile`, WAL `-shm` attach (for WAL stores), and real-time
  antivirus filter-driver scanning. Specifically:
  - **WAL mode:** `accounts.db` (opened per request on sign-in via `react_frontend/auth_gate.py` ->
    `src/deploy_workflow/accounts/store.py`), `signal/signal.db` (`src/deploy_workflow/signal/store.py`
    on Signal API reads, plus `react_frontend/signal_host.py` when `hasVendorEmail` is true), and
    PR #717's `library.db` (`src/deploy_workflow/credit_os/library_store.py`). Note that
    `react_frontend/coverage_engine/signal_projection.py` opens `signal.db` only when publishing
    projections, not per HTTP read request.
  - **Rollback-journal mode (not WAL):** `_engine/market.sqlite` (`react_frontend/market.py`, read
    during Coverage snapshot builds/key checks and market history queries, not cached query hits).
  Reusing thread-local read-only connections (checking file inode/mtime or schema cookie before
  reuse), pairing with bounded `PRAGMA mmap_size` on local `C:`, and obtaining a scoped IT AV
  exclusion on the local `_engine` directory cuts per-request tail latency and publish I/O churn.
- **HTTP/2 & static offloading + Library pagination:** Because `http_base.Server`
  (`ThreadingHTTPServer`) and `http_base.Handler` (`BaseHTTPRequestHandler`) serve HTTP/1.0,
  placing IIS/Caddy/nginx in front for TLS, HTTP/2 multiplexing, compression, and static files
  from `web/dist/` shields Python threads from static/connection bursts. As the report count
  exceeds ~300–500 runs, adding SQL `LIMIT`/`OFFSET` pagination to `/connected/library`
  (mirroring Evidence Hub's SQL pagination in PR #717) keeps initial Library load `O(1)`.

## 4. Recommended Priority Order

1. **Land PR #717** (SQLite WAL `library.db` + incremental (`O(1)` per unchanged run) publisher +
   zero-`data.js` Coverage and Evidence endpoints).
2. **Mirror the read-only release from `X:` to local `C:`** on startup/update (without `/XO`), and
   stop mirroring `library/downloads/` or raw `runs/` to `X:`.
3. **Add `ETag` / `304` + reverse-proxy HTTP/2/compression offloading** (or tune `gzip`
   `compresslevel`) and **thread-local read-only SQLite connections** on Windows (plus a scoped IT
   AV exclusion on local `_engine` where permitted).
4. **Cache `_publisher_digest()` / `_method_digest()`** per process and add **SQL pagination to
   `/connected/library`** as the library grows past ~300–500 reports.
