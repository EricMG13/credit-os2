# Work-PC Performance Optimisations (Shared-Drive Release and HTTP Serving)

> The [25 December 2026 ruling](../rulings/2026-12-25-work-pc-init-checklist.md) supersedes the shared-drive release layout in the introduction and §1 and the local mirror and its approval in §2. The host now keeps the installed release and live data on its own disk.

This guide complements the [go-live prompt](WORK-PC-GO-LIVE-PROMPT.md) and the
[change-pack guide](README.md). It summarises performance notes for a Windows work PC that keeps
live run data on its local disk while the release sits on a shared network drive (`X:` / SMB),
and the remaining server-side HTTP optimisations.

> **Status note:** This document is an operational and engineering reference (not an owner ruling)
> and changes no runtime behaviour.

## 1. Storage Boundary — Keep Run Data, Stores and Accounts Off the Share

- **[Go-live rule 1](https://github.com/EricMG13/credit-os2/blob/818037c1131e02af9316ef2d666ba2a5eb21d516/docs/work-pc/WORK-PC-GO-LIVE-PROMPT.md#rules-that-hold-throughout) decides this.** `<SHARE>`
  holds a read-only release of the runtime. Run data, the SQLite stores and the accounts stay on
  the host's local disk, never on `<SHARE>`. This guide proposes no copy of any of them to the
  share: not `runs/`, not `library/downloads/`, not a database or a snapshot of one, and never
  `accounts.db` or `signal.db`. The
  [25 December 2026 ruling](../rulings/2026-12-25-work-pc-init-checklist.md) links to the current checklist for backup and restore.
- **Where they are.** In the connected service, `runs/`, `state/`, `library/downloads/` and
  `market.sqlite` live under `<root>/_engine/` (standalone
  `src/deploy_workflow/update_library.py --workspace` writes directly under `--workspace`),
  `signal.db` under `<root>/signal/`, and on Windows `accounts.db` under `%LOCALAPPDATA%`, outside
  `<root>`. PR #717 (not merged) adds `library.db`.
- **The code does not enforce this for a mapped drive.** On `main`, `ensure_layout`
  (`src/deploy_workflow/inbox/layout.py`) refuses only a workflow root written as a UNC path, so
  a mapped drive letter passes it. PR #717 (not merged) adds a mapped-drive refusal for the
  library folder only. Check that [`<root>` is on a local disk](WORK-PC-GO-LIVE-PROMPT.md#what-any-approach-must-respect).

## 2. Option: Run the Release From a Local `C:` Mirror (Needs Owner Approval)

In [WORK-PC-GO-LIVE-PROMPT.md](https://github.com/EricMG13/credit-os2/blob/818037c1131e02af9316ef2d666ba2a5eb21d516/docs/work-pc/WORK-PC-GO-LIVE-PROMPT.md) (Step 10), the host launches the service
from the release on `<SHARE>`. Python imports and `web/dist/` files are then read over SMB; the
cost of that has not been measured.

- **This changes a ruled outcome.** Running from a local copy departs from go-live rule 1 (the
  host launches the service from the release on `<SHARE>`) and changes the outcome of
  former [Platform row P25, superseded on 25 December 2026](../rulings/2026-12-25-work-pc-init-checklist.md). Do not do it without the owner's written
  approval.
- **If approved**, stop the service, then mirror:

  ```powershell
  robocopy X:\release C:\local-release /MIR /MT:8 /FFT /NP /NDL /NFL
  ```

  **Warning:** `/MIR` deletes every file and folder in the destination that is not in the source.
  Point it only at a folder that holds nothing but this release copy, never at the workflow root,
  the accounts folder, logs or `<ADAPTED>`. A `robocopy` exit code of 8 or higher means the copy
  failed. Check every file's SHA-256 against `RELEASE-MANIFEST.md` (go-live step 9) before
  starting the service; do not start it if the copy failed or a hash differs.

## 3. Remaining Server and HTTP Optimisations (Checked Against `main`; PR #717 Items Are Unmerged)

| Area | Current Behaviour | Proposed Optimisation | Expected Impact |
| :--- | :--- | :--- | :--- |
| HTTP compression & proxy offloading | On the connected server, all endpoints route through `react_frontend`'s `Handler.send_reply` (`react_frontend/__init__.py`): `/connected/library` and `/connected/library/evidence` return `dict`s serialized there before `_compressible` and `gzip.compress(body, mtime=0)` (default `compresslevel=9`), while `/connected/coverage/query` (`react_frontend/coverage_engine/http_routes.py`) and `/connected/snapshot` (`react_frontend/__init__.py`) return pre-encoded `bytes`; `/connected/sources/` (excluded by `_compressible`), bodies `< 256` B / non-text media types, and standalone `deploy_workflow.run_start.service` (`http_base.Handler.send_reply`) go uncompressed | Either **(A)** offload gzip/brotli to IT's reverse proxy with Python sending uncompressed payloads to the proxy to save Python CPU (which also covers `text/plain` `/connected/sources/` extracts if enabled at the proxy), or **(B)** keep Python compression at a lower `compresslevel` (`4`–`6`) and ensure the proxy forwards `Accept-Encoding: gzip` upstream | Lower Python CPU per JSON response and compressed transfer across LAN/VPN (size reduction not measured) |
| Reverse-proxy HTTP/2 & SQL pagination | `src/deploy_workflow/http_base.py` (`Handler`, `BaseHTTPRequestHandler`) speaks HTTP/1.0 (one TCP connection per request); `/connected/library` (`_library_index`) builds the full run list in Python | Terminate TLS, HTTP/2 multiplexing and compression in IT's reverse proxy (IIS/Caddy/nginx); paginate `/connected/library` in SQL once past ~300–500 reports (matching Evidence Hub SQL pagination in PR #717) | HTTP/2 between browser and proxy (Python still takes one connection per request); smaller Library responses |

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
- **HTTP/2 and Library pagination:** IIS/Caddy/nginx in front of the service can give browsers
  TLS, HTTP/2 multiplexing and compression. As the report count exceeds ~300–500 runs, SQL
  `LIMIT`/`OFFSET` pagination on `/connected/library` (mirroring Evidence Hub's SQL pagination in
  PR #717) would bound the size of the initial Library load. Neither threshold nor gain has been
  measured.

## 4. Recommended Priority Order

1. **Land PR #717** (SQLite WAL `library.db` and its incremental publisher).
2. **Reverse-proxy HTTP/2 and compression offloading**, or a lower `gzip` `compresslevel`.
3. **Add SQL pagination to `/connected/library`** as the library grows past ~300–500 reports.
4. **Only with the owner's written approval:** run the release from a local mirror (section 2).
