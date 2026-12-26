# Credit OS 2 init checklist

## What this is

This checklist covers first use of the installed release. It tells the owner what to provide and the assistant what people should be able to do. Use CMD when the work needs a shell. The [Windows release guide](../windows-release.md) covers installation, updates and rollback. The work PC may use other available tools to reach the same outcome. If something is unavailable, note what served in its place, or say what is missing and who can supply it.

## What any approach must respect

- One host runs one service. The installation, live workspace and accounts are on its own disk. The shared drive carries the release ZIP, issuer documents and exports.
- Keys and other service secrets, including webhooks, come from the environment that starts the service. Invite codes and passcodes are entered by their holders. Keep secrets out of files, logs and chat.
- Keep security controls in force. A person reviews the summary and selects Submit for every paid run. The service enforces its cap. No page shows any role a price or cap.
- Keep installed release files and analytical methods intact. Only the desk's own refresh program changes its original workbooks. A needed code change goes back to the repository.

## Already settled

- **Python and Copilot.** The owner confirmed managed Python with the pinned packages, and Copilot sign-in with a live run, on 25 December 2026.
- **New data folders.** The older copy and its data stay intact. There is nothing to migrate.
- **Search and model.** Tavily is the web search provider. Copilot Fusion is out of scope.

## What the owner provides

| Item | Used for | Without it |
|---|---|---|
| **Release.** Approved Windows ZIP, its SHA-256 digest and full source revision. Local installation, workspace and private accounts folder choices, and a free local app port. | Starting and keeping the right release. | The installation cannot be verified or started. |
| **Office access.** Host IPv4 address and HTTPS port, a certificate colleagues' browsers trust for that address, and a network opening to it. The IP address serves colleagues no other HTTPS service on any port. | Shared access from colleagues' browsers. | The service can be used on the host alone. |
| **People and roles.** First Admin's name and work email, and each colleague's name, work email and role. | Invites and permissions. | The missing accounts cannot sign in. |
| **OCR.** Poppler and Tesseract with English language data and their local paths. They are optional at startup. Having them before first use makes scanned pages readable. | Reading scanned PDFs. | Scanned pages stay unread. |
| **Issuer cases.** Documents for the first cases, issuer name, public or private status, and as-of date. Include a prior case where comparison is needed and any analyst assumptions or portfolio decision inputs. | Reading, running and comparing cases. | The relevant results or comparisons have gaps. |
| **RV workbook.** The desk's saved `.xlsx` workbook with its Bloomberg formulas and the desired read interval. Include any issuer names that differ in the book. | Coverage and eligible paid runs. Coverage reads a Loans-layout book with Bloomberg formulas as saved. Paid runs leave that book out. | There are no desk quotes to show or use. |
| **Bloomberg refresh.** A licensed session and the desk's refresh program. The owner answers whether it can limit refresh by rows and by columns, whether the saved book can be read while open in Excel, and where the book lives. | Live refresh and its limits. [D414](../rulings/2026-12-07-last-items.md) | Coverage can still read the saved book. |
| **RV history permission.** The desk's permission to retain its market observations. | Dated comparisons. | History stays off. |
| **Sector map.** The desk's sector names and their BICS industry classifications where the names differ. | Coverage sector filters. | Unmapped names cannot be grouped under the intended sectors. |
| **Portfolios.** Holdings, exposure and mandate exports, with the portfolio names, dates and intended access. | Standing portfolios, run comparisons and mandate checks. | The relevant holdings or mandate checks are missing. |
| **Tavily key.** Available to the service at launch. | In-run web research, issuer news and opt-in web search for Signal briefings. | Tavily web search is unavailable. |
| **Public filings.** Firm name and contact email for the SEC, the SEC issuer identifier (CIK) of each issuer whose filings are wanted, and approval of each Signal filing source. | Run Start filing lookups, the Signal Filings filter and in-run SEC research. | SEC lookups or the affected feed are unavailable. |
| **Feeds.** Approved RSS or Atom feed addresses and any feed files to import. Include the topics and their keywords, groups and issuers people want to follow. | Signal stories, feeds, digests and watchlists. | The affected views have no fresh items. |
| **Market terms.** Confirmation that the desk can use the FRED and ICE series it wants. | The Signal market post. | The market source stays off. |
| **Signal AI cap.** The owner's monthly limit, up to the approved USD 25. | AI story labels, digests and briefings. [Signal AI ruling](../rulings/2026-12-25-signal-ai-pass.md) | Signal AI remains off. |
| **Vendor email.** The owner's export program and its exports, sender domains and the entitlement for each source, including who may see excerpts and whether AI may use them. | Signal's vendor archive and eligible issuer news. | The affected mail stays outside the archive. |
| **Teams.** A Teams webhook for the chosen channel and the report address readers can open. | Run cards in Teams. | Teams cards stay off. |
| **OpenFIGI key.** Optional. | Checking instrument identifiers. | The check still works, more slowly. |
| **Recovery.** A private backup location, a separate restore location and access to the previous verified release and interpreter when available. | Restoring service and rolling back an update. | Recovery or rollback cannot be confirmed. |

## Functions to turn live

### Foundation

| Function | Live when | Needs |
|---|---|---|
| Start and Workspace | The sign-in page is reachable while the service runs, and saved reports are still there after restart. Workspace shows desk status and links to Library, Coverage, Run Start, Run Activity and Signal. | Release, new data folders |
| Sign-in and roles | Invited people set personal passcodes and signed-out links require sign-in. Readers can read, Analysts can prepare and submit runs, and Admins can manage accounts, invites and resets. | People and roles |
| Colleague access | Colleagues and the host sign in at the same trusted HTTPS IPv4 address. The service itself listens only on the host. | Office access, people and roles |
| Document reading | Run Start shows what it read and what it could not read. Text and scanned PDFs, Word, PowerPoint and Excel yield usable text or tables in the run. | Issuer cases, OCR for scans |
| Account & settings and Help | People can view their profile and sign out. Help and Platform overview explain reports, runs and Signal. | Release, people and roles |
| Admin | Admins can view run access, configured pathways and models. Account & settings links to account and source controls. | Release, people and roles, Python and Copilot |

### Research and reports

| Function | Live when | Needs |
|---|---|---|
| Library and search | Filters narrow the Library's published issuers, whose rows open their latest reports. Search and the Evidence Hub lead to matching issuers and source documents the reader can access. | Issuer cases with published runs |
| Run Start | An Analyst or Admin can add or carry forward documents, choose work and enter context, including selecting loans matched from the RV book. The review shows inputs, missing items, modules and eligible prior runs, and asks the analyst to accept applicable limits before Submit. | Issuer cases, people and roles, Python and Copilot, RV workbook for loan matches |
| Assessment pathways | Lite, Full and Deep each show their own module scope in the review and publish their results after a successful run. | Issuer cases, Python and Copilot |
| Purpose pathways | Earnings Update, Relative Value, Covenant & Refinancing, Distressed & Restructuring, and Portfolio Decision each show their scope and publish the applicable report. | Issuer cases, Python and Copilot, RV workbook or portfolios where relevant |
| Credit Screening | The report shows the five screens and the issues that call for a fuller assessment. | Issuer cases, Python and Copilot |
| Custom | The analyst can choose modules and review the required additions before submitting. The finished report reflects the selected work. | Issuer cases, Python and Copilot |
| Run Activity | The run list and progress page show run state and module progress. An authorised user can resume an eligible stopped run or open a published report. | Issuer cases, people and roles, Python and Copilot |
| Web research and issuer news | The review shows the web search setting and news selected from Signal or supplied files. Published findings show eligible news and research with sources in Evidence. | Issuer cases, Tavily key, feeds or vendor email where used |
| Public filings at Run Start | SEC filing lookup finds public filings. Only documents selected by the analyst become run inputs. | Public filings, issuer cases |
| Bloomberg refresh for a run | Run Start's Sector relative value notice shows whether refresh is configured. A paid run refreshes an eligible workbook on Submit, records success or failure and leaves stale quotes out if refresh fails. | RV workbook, Bloomberg refresh |
| Issuer report | Overview, Modules, Forecast, News and Calendar open from a published run. Findings, figures and dates follow the run's results and show gaps where inputs are missing. | Issuer cases with published runs |
| Report Evidence | A trace opens the supporting passage or figure. Evidence shows sources, handoffs, checks and gaps, with access to supplied originals, model and calculation files. | Issuer cases with published runs |
| Deliverables | Available files download and purpose reports open for printing. The Thesis composer shows the analyst's text and the Credit Snapshot preview. | Issuer cases with published runs |
| Credit Snapshot | The interactive HTML Credit Snapshot opens in Reader and Edit modes, and Save HTML preserves the analyst's state. The app generates no Excel workbook. | Issuer cases with a published Credit Snapshot |
| Credit Snapshot model | Edit supports Base and Downside what-if changes, sensitivity checks and saved model checkpoints. The model exports CSV. | Issuer cases with a published Credit Snapshot |
| Run changes and history | History opens earlier reports. Changes compares eligible earlier runs with the current one and names each pathway. | Issuer cases with eligible prior runs |
| Portfolio decision inputs | The analyst can use a standing or run-specific comparison portfolio. Where the Credit Snapshot has a proposal, the analyst can record and confirm their own view. | Portfolios, issuer cases, people and roles |

### Coverage

| Function | Live when | Needs |
|---|---|---|
| Coverage lenses | Monitor, Screener, Charts & compare, Credit risk and Qualitative show the selected scope and period. Users can filter, inspect issuers and open traces or reports. | Issuer cases with published runs, RV workbook or portfolios where used |
| Screener | Issuers, Relative and Collective views show their own columns and the chosen filters. Results export as CSV. | Issuer cases with published runs, RV workbook or portfolios where used |
| RV book | Coverage shows the desk's saved quotes and identifiers. Market file settings shows what the app last read and the schedule for reading the saved file. | RV workbook |
| Signal in Coverage and reports | Coverage Monitor shows Signal stories for the selected scope. The issuer report's Overview shows stories for that issuer. | Feeds, issuer cases with published runs, portfolios where used |
| RV history | When retention is on, later saved workbook dates appear in history and support dated comparisons. Admin can clear the history without changing the workbook. | RV workbook, RV history permission |
| Sector map and issuer links | Admin can map the desk's sector names to BICS and see issuers in the matching Coverage sectors. Name aliases and issuer bindings link workbook rows to the right issuer. | RV workbook, sector map, issuer cases |
| OpenFIGI check | Admin can check the workbook's identifiers and see the results. The saved identifiers stay intact. | RV workbook, optional OpenFIGI key |
| Saved screens | A saved screen reopens with its original scope, filters and columns. Shared views open for people with access. | People and roles, issuer cases with published runs |
| Watchlists and alerts | Named watchlists can limit Coverage and the Library. The notification bell shows run activity and alerts for saved screens, including membership changes, news or chosen levels. | People and roles, issuer cases, feeds for news |
| Portfolios and mandates | Standing and run portfolios show the holdings from the exports to people with access. Coverage shows mandate status against the supplied limits. | Portfolios, people and roles |

### Signal

| Function | Live when | Needs |
|---|---|---|
| Feed | Fresh items arrive from approved sources fetched by the running service. Readers can search and filter stories and reopen bookmarks in Saved. | Feeds, people and roles, Python and Copilot |
| Run changes in Signal | The run-changes rail shows published changes. People can narrow the feed and rail by portfolio or watchlist and use the covenant-flag quick filters. | Issuer cases with eligible prior runs, people and roles, portfolios where used |
| Posting and moderation | People with write access can post, reply and share stories to groups. Moderators can review items and manage threads. | People and roles, feeds |
| Topics and preferences | Analysts and Admins can create topics with keywords, and followed topics appear in Signal. Settings shows topic follows, thread rules and notification preferences. | People and roles, feeds |
| Source management | Analysts and Admins can propose sources and use Import feed for eligible approved sources. Admins can review proposals, approve or pause sources and see their health and recent checks. | Feeds, people and roles |
| Groups | People with permission can create groups and manage members. Members can open group stories and threads, and people can join or leave where their access allows. | Feeds, people and roles |
| Digests | A saved digest publishes an issue for its owner when due. Past issues stay readable while new ones are paused. | Feeds, people and roles, Signal AI cap, Python and Copilot |
| Briefings | Readers, Analysts and Admins can create Pulse or Focused Research briefings for scopes they can access, and only the creator can see a private one. A finished briefing shows a headline, summary and any themes and citations, or “Nothing material”. | People and roles, Signal AI cap, Python and Copilot, feeds, public filings, vendor email or portfolios where used, Tavily key for optional web search |
| Issuer watchlist | Followed issuers show stories whose titles or summaries match their names or aliases. | Feeds, issuer cases |
| Filings | New SEC filings from approved sources appear under Signal's Filings filter. | Public filings, Python and Copilot |
| Market post | The feed shows dated observations from the approved FRED and ICE series, with missing series marked. | Market terms, Python and Copilot |
| Signal AI | Eligible stories gain AI labels and the AI settings show feature status. The monthly cap is set only from the command line. | Signal AI cap, Python and Copilot, feeds or vendor email |
| Vendor email | Eligible imported messages appear under their bound vendor source. Excerpts and AI use follow that source's entitlement. | Vendor email |
| Teams cards | The channel receives run start, ready or stopped cards as appropriate and a summary when due. Report buttons open the app. | Teams, issuer cases with runs |
| Logos | Story cards show available icons from approved feeds or their hosts. Cards without an icon show initials. | Feeds |

### Keeping it running

| Function | Live when | Needs |
|---|---|---|
| Backup and restore | A separate restored copy opens the saved reports and sources. Accounts, Signal items and account settings are present. | Recovery, local workspace and accounts from Release |
| Update and rollback | The updated release opens the existing data. Where a previous verified pair is available, rollback restores that release and its interpreter. | Release, recovery |
| Diagnostics | Admin sees the installed revision and the package, OCR, Copilot and rollback status in Account & settings. Startup and Signal logs report failures without exposing secrets. | Release, OCR, Python and Copilot, people and roles |

## Not available in this release

- **AI issuer matching.** People see matches based on issuer names and aliases. AI suggestions need a later release with a new dated Signal AI ruling from the owner naming the approved public issuers and phrases.
- **Scheduled whole-book Bloomberg refresh.** Coverage rereads the saved file on its schedule. Scheduled Bloomberg refresh needs a later release that supports it.
- **Per-run Bloomberg refresh for the Loans layout.** Coverage reads a Loans-layout workbook with Bloomberg formulas as saved. Paid runs leave it out. Per-run use needs a later release that supports refreshing this layout.

## What the app expects

- The installed launcher reads `settings.json` with `version`, `workspace_root` and `accounts_directory`. It also accepts `port`, `copilot_preflight` and `ocr` with `pdftoppm`, `tesseract` and `tessdata_dir`. Paths are absolute. The workspace is at most 80 characters when resolved. The accounts directory is outside it and under the launch user's `%LOCALAPPDATA%`.
- `python-path.txt` holds one absolute path to the managed interpreter, matching the active release pair. With `copilot_preflight` off, Submit and Signal's background updates are off. Saved Signal items remain readable.
- Office access reads `CREDIT_OS_HTTPS_ORIGIN` for the HTTPS address used by colleagues and the host, including the port if it differs from the HTTPS default. An unset address means host-only use. The `port` in `settings.json` is the local service port. The app relies on an HTTPS front on the host to terminate encryption and pass the browser's `Host` (including its port when present) and `Origin` headers through unchanged. The front limits connections per client, closes idle connections and does not cache replies.
- Copilot reads `COPILOT_CLI_PATH` and either `COPILOT_GITHUB_TOKEN` or `COPILOT_USE_GH_LOGIN` for the existing GitHub CLI sign-in. `CREDIT_OS_PARALLEL_MODULES` is an optional run setting.
- Search reads `TAVILY_API_KEY` or its fallback `CREDIT_OS_SEARCH_API_KEY`. `CREDIT_OS_SEARCH_PROVIDER` can only name Tavily. `CREDIT_OS_TAVILY_SEARCH_DEPTH` is optional.
- Signal reads `CREDIT_OS_SIGNAL_AI`, which must be exactly `1` for AI. The issuer check switch `CREDIT_OS_SIGNAL_ISSUER_CHECK` likewise requires exactly `1` and a ruling that allows AI matching.
- Signal stores the SEC contact for Run Start filing lookups and Signal's filing fetches. It also stores approved sources, market series and the monthly cap. In-run SEC research reads `DEPLOY_WORKFLOW_SEC_USER_AGENT` from the launching environment.
- Teams reads `CREDIT_OS_TEAMS_WEBHOOK` and `CREDIT_OS_TEAMS_LINK`. Instrument checks read `OPENFIGI_API_KEY`. Live startup refuses either retired setting, `CREDIT_OS_ENTRA_TENANT` or `CREDIT_OS_ENTRA_CLIENT`.
- The installed launcher takes the accounts and OCR paths from settings. The service can read `CREDIT_OS_ACCOUNTS_DIR` when no accounts path is supplied. The launcher passes OCR paths as `CREDIT_OS_OCR_PDFTOPPM`, `CREDIT_OS_OCR_TESSERACT` and `CREDIT_OS_OCR_TESSDATA_DIR`.
- `CREDIT_OS_SECTOR_RV_REFRESH_CMD` accepts a program path or a JSON list of the program and its arguments. The app appends `--input`, `--output`, `--run-id` and `--as-of`, each with its value. The program has 180 seconds to exit successfully, write an output workbook different from the input with resolved market values, and return one JSON object on standard output. It contains true `ok` and `reset_confirmed`, and a recent UTC `refreshed_at`. `reason` or `note` can explain a failure.
- Signal vendor imports use UTF-8 JSON with `schema` set to `import_envelope/1`, plus `exporter_version`, `exported_at_utc`, `mailbox_folder` and `raw_eml_b64` for the message in Base64. The timestamp includes a timezone. The allowed folder names are `Creditsight`, `Bloomberg`, `Moody's`, `S&P`, `Market` and `Inbox`. The envelope limit is 2 MiB and the decoded message limit is 1,500,000 bytes. The source must match the approved sender domain. Only the command-line ingest reads the optional `incoming/<domain>/` drop folder. Signal rejects bare mail, Outlook `.msg` and SyndTrak.
- Issuer sources can be `.pdf`, `.docx`, `.pptx`, `.xlsx`, `.csv`, `.htm`, `.html`, `.txt`, `.md`, `.json` or `.jsonl`. Portfolio inputs are `.csv` or `.xlsx`. Run Start news uploads accept `.eml` or `.json`.

## Finished when

Every function is live or listed as unavailable, with what is missing and who can supply it.
