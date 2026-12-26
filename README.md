# Credit OS 2

Credit OS 2 runs CP-OS with a connected React application for run intake, activity, the issuer library and reports. The browser application uses the local workflow workspace and serves its pages over localhost.

## Set up

Install Python 3.13, uv 0.12.5 and Node.js 24. From a checkout:

```sh
uv sync --locked
npm --prefix web ci
npm --prefix web run build
```

A release ZIP includes the compiled React assets. Setup, live and synthetic workflows, and the Windows browser proof are documented in [`docs/react-workflow.md`](docs/react-workflow.md).

## Start the connected application

```sh
uv run --locked python -m react_frontend --root /path/to/workflow-folder
```

Open the loopback address printed by the command. The application can read issuer files, prepare a run and review its summary offline. `--copilot-preflight` checks the launching seat and makes paid Submit available only for the model and effort choices that the seat advertises. The analyst reviews and explicitly approves the summary before submitting a paid run. Provider keys and runtime settings come from the launching environment.

CP-OS publishes completed runs to `_engine/library/data.js` and checked handoff downloads. The publisher verifies the recorded SHA-256 values, stages a new publication beside the current one, and swaps it into place only after it builds successfully. It writes no HTML page or separate report and does not change run folders. The React application serves the connected publication. More detail is in [`apps/issuer-library/README.md`](apps/issuer-library/README.md).

Credit analysts can provide Excel workbooks as analysis inputs. The app generates no Excel workbook. The Credit Snapshot is a self-contained interactive HTML report, opened in a browser tab or saved offline with the analyst's state through Save HTML. See the [owner ruling](docs/rulings/2026-12-14-interactive-html-credit-snapshot.md).

Issuer source files and CP-OS run inputs must be regular files, not symbolic links: the run-inputs and run-start readers open them through `regular_open`, which refuses a symlink on POSIX (owner ruling D1559). Other tools, such as `prepare` and the engine CLI `--context`, may follow links.

## Sign-in and accounts

The ordinary loopback launch reports sign-in as off when no account store is named.
Sign-in is on when the launch names an account store with `--accounts-dir` or
`CREDIT_OS_ACCOUNTS_DIR`, an absolute private directory outside the shared `--root`.
A shell that still exports `CREDIT_OS_ACCOUNTS_DIR` (for example for the accounts command) therefore starts the application with sign-in on, and startup prints `sign-in is on because CREDIT_OS_ACCOUNTS_DIR is set`; unset it to launch without sign-in.
For shared access, set `CREDIT_OS_HTTPS_ORIGIN` to the HTTPS address colleagues open. Open that
same address on the host. Use a hostname such as `https://credit-os.example.org` or an IPv4 address
such as `https://10.20.30.40` or `https://10.20.30.40:8443`. Only the IPv4 form accepts an explicit
port. Omit the port for 443. Leave the setting unset for use on the host alone. Give Credit OS a
dedicated hostname or IPv4 address. Browsers send the session cookie to every HTTPS port on that
host, so colleagues should have no other HTTPS service at that address.
Whoever runs the host's HTTPS front manages the trusted certificate and terminates TLS there.
The front passes the browser's `Host` header, including any port, and any `Origin` header unchanged.
The backend binds only to loopback and enforces the configured host and browser origin. The front
sets a connection deadline, limits connections and requests per client, and forwards application
replies without caching.
A reply already in flight when a session ends may still reach the browser.

People sign in with their work email and their own passcode. An Admin invites each person in
Settings, under Accounts, and passes on the code shown once; the person sets their passcode with
it. The first Admin, and an Admin who is locked out, is invited from the host:

```sh
uv run --locked python -m deploy_workflow.accounts --accounts-dir /path/to/private-accounts accounts invite-admin --name "First Last" --email name@example.org
```

The command shows the code once at the terminal. Set the personal passcode in the browser.
If invite entry is locked, an Admin can reset the account and give the person the replacement
code to redeem promptly. A replacement invite clears the lock, which can be visible to someone
checking whether invite entry is still locked.

Stop the old service before upgrading and keep a backup of `accounts.db` while it is stopped.
Opening a store from before version 4 that holds any account or passcode first copies it to `accounts.db.before-v4` beside it, with the store's permissions. An earlier copy there is used only if it matches the store exactly. If it does not, or the copy cannot be made, the upgrade is refused and the store is left unchanged: move the old copy aside and start again. A store with no accounts or passcodes gets no copy. To roll back, stop the new service and restore that
copy before starting the old build. That copy excludes changes made after the upgrade.
`CREDIT_OS_ENTRA_TENANT` and `CREDIT_OS_ENTRA_CLIENT` are no longer used; a live start that
finds either one stops and says so.

## Signal

Signal is a shared feed of external research: stories, groups and topics, an issuer watchlist and digests. It starts with the application: the one command above serves the Signal screens, which appear in the application's navigation, and fetches the sources the owner approved in the background. There is no second command and no second port. Signal is available in live mode only; the read-only preview and synthetic mode show no Signal screen.

Signal's AI lines and digests are off unless the application is started with `CREDIT_OS_SIGNAL_AI=1` in its environment, for example `CREDIT_OS_SIGNAL_AI=1 uv run --locked python -m react_frontend --root /path/to/workflow-folder`. Only the value `1` turns them on. They also need a standing owner ruling (`docs/rulings/`), a monthly cap (`signal ai cap`) and the provider key and runtime settings that analysis runs already use. The variable exists because those are already in the application's environment for analysis runs: without it, Signal would start spending as soon as the ruling and the cap were in place. With it set, Signal writes an AI line for new stories and writes digests in the background. Without it, the feed, groups and topics still work, no story shows an AI line and digests are paused. Opening a page never calls the model. The owner's `signal ai pass` command runs one pass over the new stories by hand and does not need the variable, but the lines it writes are shown only while the application was started with it.

The hosted Signal loop records timestamped diagnostics in `_engine/logs/signal.log` under the shared root. The application keeps two rotated copies.

Signal also keeps an issuer watchlist (issuers tied to stories by name, alias and SEC filings) and writes one deterministic market backdrop post a day from FRED's public CSV. Both new sources are owner-approved on the command line, and filings are fetched only after the owner sets the contact the SEC requires (`signal filings contact`); see `docs/superpowers/specs/2026-11-25-signal-issuers-filings-market.md`.

The owner administers Signal from the command line with the other commands of `python -m deploy_workflow.signal --root /path/to/workflow-folder` (`sources`, `topics`, `ingest`, `stories`, `threads`, `comments`, `groups`, `digests`, `ai`, `issuers`, `filings`, `market`, `logos`; add `--help` for each). It has no `serve` command.

## Project references

- [`docs/react-workflow.md`](docs/react-workflow.md): connected application setup, proof workflows and release process
- [`docs/windows-release.md`](docs/windows-release.md): build, install, update, roll back and troubleshoot one Windows installation
- [`docs/COPILOT.md`](docs/COPILOT.md): Copilot setup and environment requirements
- [`METHODOLOGY-REVIEW.md`](METHODOLOGY-REVIEW.md): method revision selection
- [`docs/QUALITY-GATE.md`](docs/QUALITY-GATE.md): changed-code gate and test schedule
- [`AGENTS.md`](AGENTS.md): project workflow and verification requirements

The React application under `web/` is the current frontend. The legacy static HTML/JS frontend was removed.
