# Initialise, validate and bring Credit OS 2 live on the work PC

Paste the instructions below into the coding assistant on the work PC. Give it this
file and the full Credit OS 2 source archive or approved checkout. Start with the three
locations below if known. The assistant must discover what it can locally before asking
you for information.

---

Set up Credit OS 2 as the office application on this Windows PC. Inspect this machine’s
adapted `RBOT-HTML-main` first, carry forward the adaptations that the current application
still needs, and prove the installed application from intake through published reports.
Use one CP-OS workflow and one connected service. Verify each user-visible feature,
analytical module, registered model tool and enabled integration. Include negative and
recovery cases. Keep working on independent checks when a dependency is blocked.

- `<SOURCE>` is the approved Credit OS 2 checkout or extracted full source archive. Treat it
  as the reference revision. Use a separate editable candidate for the Windows installation.
- `<LEGACY>` is the actual adapted `RBOT-HTML-main` on this PC. Inspect it read-only.
- `<APPROVED>` is the company’s software catalogue, Python index, npm registry and approved
  source transfer route. Ask for missing entries if they cannot be established on this PC.
- Choose separate local paths for the adapted code, synthetic roots, pilot state, live
  state, private accounts and proof. Each workflow root must resolve to at most 80 characters
  on a local disk. Keep the private accounts directory under the launch user’s
  `%LOCALAPPDATA%`, outside the workflow root, and confirm the Windows ACL as that user.

Read [AGENTS.md](../../AGENTS.md), the [application README](../../README.md),
[React workflow](../react-workflow.md), [issuer library](../../apps/issuer-library/README.md),
[methodology review](../../METHODOLOGY-REVIEW.md), [quality gate](../QUALITY-GATE.md),
[Copilot setup](../COPILOT.md), [open deployment items](../TODO.md) and the relevant
owner rulings. Use the candidate’s source, lockfiles and current rulings to resolve
version and behavior questions. The [original audit prompt](WORK-PC-INIT-PROMPT.md)
documents a historical source pin and proof scope.

## 1. Identify the candidate and recover the local adaptations

1. Record the exact Credit OS source commit, archive SHA-256 if applicable, work-PC
   manifest head and any separate runtime ZIP’s SHA-256 and `SOURCE-COMMIT.txt`. Use
   `Get-FileHash -Algorithm SHA256` against the supplied archive checksum. Follow the
   [change-pack guide](README.md) and run `python tools/work_pc_delta.py check "<SOURCE>"`
   from the source directory when the archive has its matching manifest. For a stale or
   missing manifest, obtain the matching approved baseline or verify against the admitted
   Git revision. Explain every difference. Keep the full source and Windows runtime ZIP
   identities separate. Check archive revisions before installing.
2. Locate the predecessor, its upstream revision, adaptation notes, launch shortcuts,
   launcher scripts, package and build files, and data layout. Infer the base from its
   Git metadata, manifest, matching old download or recorded deployment. The historical
   `04e7221` baseline is usable if the evidence identifies it. Obtain the exact old
   upstream ZIP or Git revision when the base or a missing pack must be recovered.
   Distinguish Windows newline or generated-file differences from actual adaptations.
3. Compare the verified old upstream, the local predecessor and the current Credit OS
   source. Use `tools/work_pc_delta.py plan --new "<SOURCE>" --adapted
   "<LEGACY-SOURCE-COPY>" --base-manifest "<VERIFIED-BASE-MANIFEST>"` when the base is
   known. Make the comparison copy from source files only so the plan excludes credentials,
   run folders, accounts, logs, caches and company input data. Search the current callers of
   each changed behavior. Inventory launch account and startup, proxy and certificate
   handling, package mirrors and wheel availability, local paths and ACLs, file formats,
   Office/Bloomberg, Copilot, SEC/market feeds, Teams and any local adapters. Record each
   adaptation as reused via configuration, ported with a proof, already provided by the
   current code, or unresolved. Link the old and current file/symbol and a test for each
   ported behavior. Reuse current Windows support and approved local settings first.
4. Keep the predecessor, original input workbooks and historical run folders intact.
   Snapshot the approved state before migration. For SQLite use a consistent backup or
   copy after a clean stop. Work from an authorized copy when checking old publications
   or migrating schemas. Reconcile issuer IDs, case kind, as-of dates, module/source hashes,
   publication and quarantine status and eligible prior history before promoting anything.
   Review legacy queued and stopped jobs individually. An earlier approval, temporary draft,
   cached quote or unsettled provider hold must never become a new submission.
5. Give the owner a single table of verified adaptations, changes requiring a decision,
   missing evidence and the impact on go-live. Ask for approval of substitutions,
   scope changes, permission changes and production cutover. Continue safe setup and
   offline proof while decisions are pending. Follow the repository’s development
   coordinator rules for application code repairs. Retain the exact failure first,
   rerun it after the repair, and apply confidence review, the rewrite tournament where
   applicable and the changed-code gate. Keep method changes under the owner’s authority.

## 2. Request work-PC inputs and decisions

Ask the owner once for the missing items and ask IT for its portion through the owner.
Specify the local path, access or decision needed and the check it unblocks. Request
sanitised examples with representative schemas and edge cases for development. Request
separately approved real data for live validation. Leave originals, personal data,
subscription material and raw evidence on the work PC. Receive secrets only through
the approved launch environment or an interactive owner prompt.

| Ask for locally | What it unlocks |
|---|---|
| The adapted `RBOT-HTML-main` folder, original ZIP/revision, adaptation notes, launch instructions and previous Windows proof, where available | A grounded three-way adaptation review and a known rollback target |
| Approved mirrors, certificate trust/proxy rules and egress destinations, Windows build and launch account, app/data/evidence paths, browser policy, approved install permissions and package catalogue | Locked install, branded-browser proof and reliable service startup |
| IT’s dedicated office HTTPS origin and Entra tenant/client IDs, exact callback registration, proxy/ACL settings, and separate Reader, Analyst and Admin test identities including one colleague’s PC | Actual tenant sign-in, server-side permission checks and client-to-office access. The owner handles passcodes locally. |
| Approved public and private issuer cases with identity, case kind and as-of date. Supply annual/interim/earnings, statements and cash/debt schedules, executed agreements/indentures and amendments, transaction/peer/rating/market evidence, and a retained publishable prior of the same issuer where available. Supply separate stressed/restructuring and sparse-input examples as needed. | CP-OS pathways, legal/refusal cases, provenance, CP-8 and real report fidelity. Use eligible older or alternative cases when an input is unavailable and label the issuer, date and scope. |
| Sanitised or synthetic test copies that match work-PC inputs, including text and scanned PDF, `.docx`, `.pptx`, `.xlsx`, CSV, local text/Markdown/JSON/JSONL/HTML as accepted by the launcher, a folder with difficult filenames, a clean agreement and an incomplete one, and portfolio exports with known answers | Native file selection and extraction, including scanned numeric errors, unsupported or unreadable files, and portfolio limits. Reuse bundled files wherever they cover an example. |
| Portfolio mandate, constraints and exposure CSVs with matching holdings workbook, standing CLO/loan/high-yield reference holdings or approved fetch routes, an admin market file in its deployed format and dated RV/FX/rating observations | Portfolio Decision, reference freeze and coverage calculations. Include mismatched dates, missing units/values and a real zero in a local fixture. |
| The maintained formula-bearing Sector RV workbook, approved Excel/Bloomberg add-in and authenticated desktop, any established refresh wrapper and entitlement to the required fields. Also ask for the local test workbook and historical replay if used. | Native refresh connection, two distinct run snapshots, failed-refresh and stale-cache checks. Keep licensed worksheet content local. |
| Approved Copilot seat/runtime access and model/effort policy, authorization for any named paid test, Signal feed list/local RSS or Atom samples, SEC contact, approved FRED/ICE series, and CP-DR search provider with approved egress | Live integration checks. Ask for permission, configuration names and test windows. The owner supplies tokens in the launching environment. |
| Teams test channel/Workflow and a reader-reachable base link, whether real notifications are enabled, approved test issuer/analyst name and notification window | Owner-witnessed card delivery, privacy, replay and link checks. The webhook stays private. |
| Independent expected results for work-PC fixtures, with source page/cell, exact values, currency/unit, date/period, gaps and expected displayed decision or limitation | Evidence that calculations and reports agree with their source, including workbook, print and source download fidelity |

Make a small local fixture index recording ID, synthetic/retained/live kind, as-of date,
provider and licence where applicable, exact local inputs, hashes, expected outputs and
which capability each proves. Keep generated synthetic test data out of live folders.
Make fresh non-workbook fixtures when required. Reuse the bundled synthetic workbooks
and owner-supplied workbook copies. The Credit Snapshot with its Model sheet is the only
application-generated workbook.

## 3. Install and bring up the normal service

1. Inventory the Python, uv, Node/npm, native Chrome/Edge and Git versions, as well
   as the required build tools and native executables. Read `.python-version`,
   `pyproject.toml`, `uv.lock`, `web/package.json` and `web/package-lock.json`.
   Verify exact direct and transitive artifacts, build dependencies and Windows/architecture
   compatibility against approved sources. Include MSAL, the Copilot SDK/runtime and the
   optional `work-pc` PDF extra. Check both approved `pdftoppm` and `tesseract`, and
   use the [PDF/OCR guide](WORK-PC-PDF-OCR.md) for the supported extraction stack.
   Keep registry and proxy credentials out of files and evidence. Record approval and
   regenerate locks only when a needed substitution is authorized.
2. In the candidate source directory, use the approved package sources. Run each command
   separately and record its exit. For a pull request or code adaptation use an approved
   Git comparison ref with the actual upstream history. The source archive can install
   and run without Git. Record the changed-code gate as blocked if its genuine base is
   unavailable. Use the suite selections, known deselections and time limits in
   [the quality gate](../QUALITY-GATE.md) and [CI configuration](../../.github/workflows/checks.yml).

   ```powershell
   uv sync --locked --group dev --extra work-pc
   npm.cmd --prefix web ci
   uv run --locked python tools/quality_gate.py
   ```

   Run `npm.cmd --prefix web run gates` in a separate
   PowerShell session with `$env:CI = 'true'` so the native from-disk check is required.
   The npm gate includes a registry audit. Use the approved registry and record a disabled
   or unavailable audit separately. Run fast Python tests in bounded groups, excluding
   `live`, `browser` and `slow` for the ordinary offline selection. Run both
   changed-code and whole-tree import gates and any applicable CI-only checks. Then
   run `.\Run-React-Proof.cmd` with a build from the candidate. Follow the connected
   proof script’s clean-source and provenance requirements. Record the
   exact candidate and adaptation hashes even for an approved ZIP install. For a
   separately supplied runtime ZIP, run
   the [Windows release procedure](../react-workflow.md#run-the-browser-proof) on the
   checksummed extracted release as its own result. Confirm the proof JSON names both
   Chrome and Edge on Windows and the correct revision and ZIP hash.
3. Start the regular service under the intended Windows launch account on a disposable
   root. Keep provider/preflight, live feed sources, Teams, Signal AI and the production RV
   bridge unconfigured for the zero-egress check. Verify the address printed by the command,
   the empty-library first launch and a separate retained-data restart. Run the prepare-only
   CP-OS CLI against an approved local `context/1` and sources, with a fresh output
   folder, the intended `--config`, and its ruled cap. Omit `--live`. Retain the
   expected plan, pinned sources and evidence of zero provider calls.

   ```powershell
   uv run --locked python -m react_frontend --root "<PILOT-ROOT>"
   uv run --locked python -m deploy_workflow.accounts --help
   uv run --locked python -m deploy_workflow.signal --root "<PILOT-ROOT>" --help
   uv run --locked deploy-vii --help
   ```

   Example prepare-only Full case, with an approved context and a fresh output folder:

   ```powershell
   uv run --locked python -m deploy_workflow.owners.cpos_launch --context "<CONTEXT-JSON>" --sources "<ISSUER-SOURCE-FOLDER>" --config copilot-sol-medium --cap 30 --out "<PREPARE-OUTPUT>"
   ```

   To check local files before upload, use `deploy-vii validate-input portfolio`,
   `portfolio-exports` or `rv` with the corresponding input path. The portfolio modes
   take `--as-of YYYY-MM-DD`. Verify that a good fixture exits 0, an invalid input exits
   1 with a useful reason, and invalid usage exits 2.

4. To exercise hosted Signal locally without Entra, use a disposable private account
   store and the explicit `--local-user "<Test Admin display name>"
   --accounts-dir "<PRIVATE-DIR>"` flags. This mode creates or reuses the test Admin
   on loopback. Keep it off the office proxy. Use the regular app for hosted Signal,
   the offline account/Signal harnesses for role tests, and the Entra setup for the
   separate office pilot. Use the candidate’s
   [offline Signal ruling](../rulings/2026-11-28-offline-local-work-pc-signal.md).
   Replace the example source ID with the fixture source’s ID in the disposable store.

   ```powershell
   uv run --locked python -m deploy_workflow.signal --root "<PILOT-ROOT>" import --source 1 "<LOCAL-RSS-OR-ATOM-FILE>"
   ```

## 4. Prove the application and tools offline

Expand this matrix from the candidate’s route and CLI inventories, model tool registration,
pathway definitions and report module map. Record one result per feature or documented
tool, with the surface, role, operating mode, fixture, result and evidence. An installed
command’s help proves discovery. Exercise its working path and its expected refusal in
the intended environment. Include release, diagnostics and development commands in
the inventory and exercise them with a dry run or existing safe test in their
supported development context.

| Surface and source for the inventory | Required proof |
|---|---|
| Connected UI and file build — `react_frontend/`, `ConnectedApp.tsx`, `web/scripts/` | Visit Workspace where signed in, Library, Coverage, Start, Run activity/detail, report sections, Signal, Settings, Help and Admin for the relevant roles/modes. Check fresh and populated views, direct links, Back/Forward, focus and return paths, keyboard, clipboard, installed fonts, forced colours and desktop/narrow layouts. Confirm intended no-data/denial states, no unexpected page errors and zero external browser requests in offline mode. Check legacy/static route and file-open tooling separately from the office app. |
| Intake and admission — `run_start/`, `run_expectations.py`, `deploy_vii/preparation.py` | Use Windows file chooser, folder upload and drag/drop. Validate supported PDF, OCR, Word, PowerPoint, Excel and other formats through preparation and source/excerpt opening. Check duplicate, empty, unsupported, unreadable and misdated inputs, native filenames and source hashes. Confirm issuer identity, selected scopes, legal treatment, carried documents, the review’s data destinations and explicit limits. Cancelling or failing approval never queues a run. |
| Routing and scheduler — `deploy_vii/contracts.py`, `owners/cpos_*`, `inbox/`, `proof/` | Prepare Lite, Full, Deep, Earnings Update, Relative Value, Covenant & Refinancing, Distressed & Restructuring, Portfolio Decision, Credit Screening and Custom. Assert approved module order, dependencies, scoped legal phase, gates and caps against the rulings. Run the bundled synthetic Full with and without executed agreement, and the custom Structural priority walkthrough. Use existing bounded fixture suites for any pathway/module the canned launcher cannot execute. Prove queued, running, completed, stopped, refused, capped, interrupted and resumed states, duplicate refusal, restart recovery, no repeated call/charge and correct handling of an unsettled hold. |
| Model transport — `model/handoff.py`, `model/`, `research/` | Enumerate the registered tools per module. At minimum check `list_sources`, `read_pages`, `search_source`, `read_handoff`, `calculate`, `write_handoff`, `edit_handoff`, the guarded public fetch/SEC lookup tools, and host `web_search`, `sec_efts_search`, `signal_search`, `write_research_plan` where offered. Cover source scope, paging/cursors, a hand-calculated Decimal result and missing values, rejected and repaired output, and consumption by the downstream module. Use retained responses and fixtures for research, a denied private query, unsafe/unavailable destinations and a dated fetched excerpt. Record which tools were only tested offline and which the real seat later dispatches. |
| Analysis and delivery — module owners, `METHODOLOGY-REVIEW.md`, `apps/issuer-library/`, [React module map](../design/react-module-coverage.md) | For every active module, trace the actual sent method and inputs to a retained answer, accepted Markdown and its downstream consumer. Use independently selected values, periods, dates, units, zero/missing, limitations and source identities. Check the published Overview, Changes, Modules, Forecast and every Evidence tab, plus Calendar and History as available. Compare bottom line and other permitted prose to its handoff, then charts, traces, source excerpts, original downloads, HTML Model and calculation JSON to their inputs. A completed task needs an admitted publication and intact downloads. |
| CP-8 — `owners/cpos_launch.py`, `changes*`, [history ruling](../rulings/2026-11-30-cp8-history.md) | Check first run, same-issuer cross-pathway preset/purpose history, ineligible issuer/kind/date or custom module mismatch, matching custom set, `--prior none`, explicit eligible prior, and more than 25 eligible priors in fixtures. Verify the latest 25 in chronological order, overflow, immediate-prior fidelity and stable pins on resume. Use retained multi-run data or the history tests. The canned single-run launcher cannot establish this path. |
| Coverage, recommendations, portfolios and output — `react_frontend/coverage.py`, `deliverables.py`, `reference_portfolios.py`, and connected reader | Exercise filters, sorting, issuer drill-down and all Coverage views on populated data. Reconcile computed values to source figures by hand, including market/RV observations, missing data, cohort comparisons, portfolio constraints and the proposed recommendation. Test reference import/refresh, bad and unavailable quotes, frozen date and holdings/exposure reconciliation. Deliverables shows tiles only. Open Credit Snapshot in native Excel, compare its Model and formulas to handoffs and the independent answer key, and verify each supported purpose report’s print dialog and pagination. Check chart/model downloads and blocked export reasons. |
| Accounts and Signal — `accounts/`, `auth_routes.py`, `signal/` | Use the stand-in identity tests and actual local provider-free app to cover account creation, role restrictions, account admin, profile changes, disabled users and session invalidation. Import an approved offline RSS/Atom fixture in a scratch store, repeat it and verify deduplication, issuer/topic matching, reader restrictions, groups, posts, comments, moderation, settings, digests, source lifecycle and diagnostic persistence. Test AI off/cap and digest claim behavior with fakes. Exercise CLI aliases and administrative writes only on disposable stores. |
| Packaging and operational tools — `tools/`, `proof/`, CI, documented CLIs | Use native proof, Windows package checksum/readback, source delta and old-baseline tests, local publish/rebuild on copied state, input validator, OCR diagnostics, applicable fixture and regression tooling, and refusal to mutate an invalid or unverified state. Document which legacy and development-only tools were exercised and the supported contexts for each. |

Start with `proof/northbridge-*`, `proof/test_launcher.py`, `tests/fixtures/run-expectations/`,
`tests/fixtures/sec-edgar/`, `tests/fixtures/market-data/`, `tests/fixtures/changes-seam/`,
`tests/fixtures/credit_snapshot/`, `web/fixtures/` and the test suites named for each
component. Use a fresh short root per synthetic session. For fidelity, follow a source from
intake through report, trace and original download, and have the analyst independently find
Start/Resume, a limitation’s source, and a decisive output. Use Impeccable on the rendered
Windows candidate. Record the scope in the existing verification record.

For independent controls, check a true zero beside a missing value, two displayed
periods with differently stated units, and one reported leverage value beside a
distinct covenant test. Where the display rounds, check the exact written figure
in its trace. Use the module’s own finding and limitation, with one trace control per
applicable passage, row or figure. Check that source references appear in Evidence or
the trace drawer per the reader ruling. Compare a portfolio boundary case against the
owner’s approved recommendation table and verify the proposed label.

## 5. Prove each actual work-PC connection

Use a pilot root and approved accounts/data. Enable one integration at a time. Distinguish
the source connection and accounting checks from accepted business output. Paid issuer
execution requires the analyst-approved review, Submit and confirmation within the pathway
cap. Use a separately authorized ruling for paid CLI work and separate authorization for
Signal AI, real Teams posts and any additional paid scenario. Keep the owner present where
the cited rulings require it. Continue independent acceptance when an integration is blocked.
Use the smallest authorized set of live cases that can cover the deployed modules and
tool routes. Use one Deep case with the prerequisites it needs for broad coverage,
and targeted cases for gaps such as the screening method, eligible history and the
portfolio constraint workflow. Reuse eligible retained evidence where the owner
accepts its scope. Ask separately for the case, route, cap and approval for any
remaining real execution.

| Integration | Evidence on the installed candidate |
|---|---|
| **Office HTTPS and Entra** | IT terminates TLS at the dedicated trusted origin, forwards that Host to the loopback Python service and routes visitors to `/workspace`. Configure `CREDIT_OS_ENTRA_TENANT`, `CREDIT_OS_ENTRA_CLIENT`, `CREDIT_OS_HTTPS_ORIGIN`, the private `CREDIT_OS_ACCOUNTS_DIR` and the exact `/auth/callback` registration. Use the interactive accounts CLI to bootstrap approved elevation. From a colleague’s PC prove trusted TLS and first sign-in, Reader access, Analyst preparation, Admin controls, sign-out and expired/disabled session denial of reports, source downloads and protected writes. Confirm direct network access to the backend is unavailable and verify IT’s deadlines/request limits. |
| **Copilot and paid CP-OS** | Preflight the seat under the actual launch account with the approved runtime and `COPILOT_CLI_PATH`. The owner supplies `COPILOT_GITHUB_TOKEN` or explicitly uses `COPILOT_USE_GH_LOGIN=1`. Verify the advertised model/effort choices and Review-only behavior without them. On an authorized run, capture the approved summary and cap (Lite USD 20, Full 30, Deep 50, each purpose 20, Screening 10, Custom calculated under the USD 50 ceiling). Reconcile retained requests/responses, real tool dispatch, usage and ledger settlement, model and effort, accepted Markdown, downstream reads and all applicable published views. Use the limits in the Copilot guide for event order, stop/force-stop, output bounds and billing equivalence. Keep parallel execution off until separately authorized and proven. |
| **Run-start SEC filers and exhibits** | With the owner, set Signal’s contact on the actual pilot, witness first approved no-model SEC fetch and verify known registrant, filing/default rules, later filings excluded and EX-4/EX-10 treated as agreement exhibits, with the executed-document decision still gated. Check accepted bytes, digest and origin in Review and Evidence per the [public filings ruling](../rulings/2026-11-30-public-filings-at-run-start.md). Test fallback to upload if fetch fails and verify zero spend before Submit. |
| **In-run CP-DR research** | Use approved search configuration `CREDIT_OS_SEARCH_API_KEY` and `CREDIT_OS_SEARCH_PROVIDER` (Brave or Tavily), the separate `DEPLOY_WORKFLOW_SEC_USER_AGENT`, and a local Signal archive where intended. Compare Review’s destinations to the actual approved requests and retained provenance. Verify the date cutoff, public PDF worker behavior, query leakage refusal and source evidence per the [CP-DR ruling](../rulings/2026-11-29-cpdr-host-web-search-and-pdf.md). Prove external-PDF Windows resource controls independently before approving that path. |
| **Hosted Signal and standing reference feeds** | Verify the owner-approved feeds with the service loop, SEC filing contact/watchlist and FRED/ICE market data after licensing approval. Check freshness, persistence and status in `_engine/logs/signal.log` and analyst-visible pages. Test standing reference fetch where authorized and the supported local-file fallback. For Signal AI obtain the separate ruling and monthly cap, then set `CREDIT_OS_SIGNAL_AI=1` only for the approved test. Reconcile the retained AI lines/digest, spend and refusal/defer behavior. Check that opening a page incurs zero inference. |
| **Bloomberg Sector RV** | Exercise the real Work PC adapter from CP-OS using the contract below. A successful browser file inspection or a refreshed Excel window alone leaves the run’s facts unproved. Label the historical replay as such. |
| **Teams** | Keep both variables unset for zero-egress and prove local card payloads and link behavior with fixture tests. With the owner in the test channel, configure `CREDIT_OS_TEAMS_WEBHOOK` and `CREDIT_OS_TEAMS_LINK` in the launching environment and verify started, report ready, stopped and weekday summary (including quiet skip) under the [Teams ruling](../rulings/2026-11-16-teams-run-cards.md). Check analyst identity, permitted fields only and reader-PC links. Test a slow reply/retry and record any duplicate risk. |

### Bloomberg refresh contract

Inspect `src/deploy_workflow/sector_rv_refresh.py` and its launcher callers at the candidate
revision. Reuse the approved local refresh command if one exists. Set
`CREDIT_OS_SECTOR_RV_REFRESH_CMD` for the production launch account to the executable or
JSON argv array. The current bridge appends `--input`, `--output`, `--run-id` and
`--as-of` and runs it with a bounded timeout. The wrapper must use licensed, authenticated
Excel/Bloomberg, reset and refresh the formulas for that invocation, wait for required
cells to resolve, save the staged output and report truthful JSON status
(`ok`, `reset_confirmed`, a current UTC `refreshed_at`, and a safe failure reason when
needed). Leave the maintained source workbook unchanged. Confirm the launch account can
reach that desktop after routine restart or session changes. If no genuine bridge or
licensed session is available, report the gap and ask for the specific prerequisite.

Select the maintained formula-bearing book in each authorized run that needs it. Prove
two consecutive refreshes with their own retained `sector-rv-refresh.json` receipts and
snapshot hashes. Match a dated instrument observation and its limitation through CP-0,
CP-3 or CP-6 as applicable and into delivery. The bridge records observation dates
separately from refresh timestamps. Test a workbook with a quote after the run cutoff
and check that consumers withhold that quote. If a consumer accepts it, record a
fidelity failure and obtain a repair before using that path live. With a controlled failed
refresh and stale cache, prove dependent figures are withheld and the reason reaches the
analyst. Repeat targeted tests on resume behavior and preservation of pinned inputs.
Use the historical replay workbook for offline proof only.

### Prove the Bloomberg Coverage check on Windows

From the installed candidate, open a fresh PowerShell session for the proof. Use a short
disposable local pilot root, leave live integrations disabled, and start the regular
loopback service without Copilot preflight. Repeat each check in installed Chrome and
Edge at `http://127.0.0.1:8765/coverage?view=rv-book`.

1. Run this with the variable absent. Focus **Check Bloomberg runner** and press Enter.
   The result must say “Bloomberg runner is not configured.” Focus stays on the button.

   ```powershell
   $PilotRoot = '<SHORT-PILOT-ROOT>'
   Remove-Item Env:CREDIT_OS_SECTOR_RV_REFRESH_CMD -ErrorAction SilentlyContinue
   uv run --locked python -m react_frontend --root $PilotRoot
   ```

2. Stop the service with Ctrl+C. Set
   `$env:CREDIT_OS_SECTOR_RV_REFRESH_CMD = '['`, repeat the same launch and click again.
   Expect the same unconfigured result. Stop the service again.
3. Use a valid command which would create a marker if started. Select the check again.
   Expect “Bloomberg runner is configured” and the explanation that the next authorized
   run using the maintained workbook performs the refresh.

   ```powershell
   $ProofId = [guid]::NewGuid().ToString('N')
   $Marker = Join-Path $env:TEMP "cos2-rv-$ProofId.txt"
   $Python = (Resolve-Path '.venv\Scripts\python.exe').Path
   $Probe = 'import sys; from pathlib import Path; Path(sys.argv[1]).touch()'
   $env:CREDIT_OS_SECTOR_RV_REFRESH_CMD = ConvertTo-Json -Compress -InputObject @($Python, '-c', $Probe, $Marker)
   uv run --locked python -m react_frontend --root $PilotRoot
   ```

   Compare the RV rows before and after clicking, or verify the same empty state in
   the new pilot root. The browser Network tab must show one GET to
   `/connected/sector-rv/status` for each click. The live response contains only
   `{"configured":true}` or `{"configured":false}`. Stop the service and run
   `Test-Path -LiteralPath $Marker`; expect `False`. Remove the proof variable from this
   PowerShell session before leaving it.
4. Start the synthetic browser service with a separate short, empty root:
   `uv run --locked python -m proof.serve --root "<EMPTY-SYNTHETIC-ROOT>" --port 8765`.
   Open the same Coverage address and select the check. Expect
   “Bloomberg runner status could not be checked” and HTTP 404. Use a proof shell with Entra and
   the approved live integrations disabled.
5. Retain the candidate and browser versions, one screenshot per status, the response
   codes and the marker check. Prove the actual licensed refresh using the preceding
   Bloomberg refresh contract and the maintained workbook.

### Prove Windows PDF resource limits

Under the actual Windows service launch account, from the full candidate source and its
locked environment, run the following offline. Use the same Windows hosting context
or managed launch restrictions proposed for the running service.

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
uv run --locked python -c "import platform, sys; print(platform.platform(), sys.executable)"
uv run --locked python -m pytest -q -ra tests/test_cpdr_open_fetch_pdf.py -k "test_pdf_worker_extracts_exact_text_with_platform_limits or test_windows_pdf_setup_denial_precedes_parser or test_windows_pdf_job_enforces_kernel_limits"
if ($LASTEXITCODE -ne 0) { throw 'Windows PDF limit proof failed.' }
```

Expect **4 passed and zero skipped** in the selected tests. The synthetic one-page control
must return the exact text `Resource limit control`. The simulated setup denial must
refuse extraction before the parser is called. The Windows-only probes use the actual
kernel job setup with lower test budgets: the CPU probe must end with exit code 1816
and map to `pdf_timeout`. The memory probe must reject the 80 MiB allocation under a
48 MiB job cap, exit 42 and map to `pdf_memory_limit`. A parent subprocess timeout
does not satisfy either native probe. Capture the command exit, pytest output, Windows
build and candidate revision. If the service's Windows policy refuses nested job
assignment, investigate that policy with IT. Keep external-PDF activation pending
until the tests pass under the intended service account. Local document intake and OCR
retain their own proof.

### Other connection checks

- **Teams audit items R1-009 and C2-025.** Read the
  [original open proof list](../audit/2026-11-16-final/output/7-send-off/work-pc-known-unverified.md).
  Recheck the sender denominator when CP-8 is planned but a run stops before it starts,
  and the Run start analyst-name help when Teams is disabled. Preserve the
  forecast-excluding count. A slow webhook accepted after its timeout can yield a
  duplicate. Keep fixture proof and owner-witnessed live delivery separate.
- **Feature availability is configuration- and data-dependent.** Review-only mode,
  missing evidence, deliberately refused work, and a blocked publisher are valid
  outcomes when the corresponding conditions hold. Record each as an exercised
  refusal or limitation. Confirm all intended capabilities with a positive example.

## 6. Cut over and report what works

1. Present the candidate revision and local adaptations, known gaps, proof rows and
   rollback plan for the owner’s go-live decision. Rehearse a backup restore and normal
   restart using pilot copies. Close required failures or obtain an explicit owner
   decision about a narrower go-live. Preserve the recorded proof kind for each result.
2. After approval, have IT route the office address to the proven service under the
   intended managed start/restart mechanism and launch account. Use one service process
   for the chosen workflow root. Confirm there is no legacy writer or unresolved queue
   attached to that root. Capture the deployment revision, settings by name, service
   identity, activation time and the admitted data state. Re-run the smoke from the
   host and the colleague PC, covering login, an existing issuer report and source,
   Run review and the approved Signal/integration surfaces. Restart once and check persistence, logs and
   clean shutdown. Coordinate rollback to the known-good service and consistent backup
   with IT if the cutover checks fail. Preserve any post-cutover runs for review.
   When accepted, save the verified upstream manifest as the candidate’s update
   baseline and record locally changed files and hashes with it. Use the
   [change-pack guide](README.md) for subsequent syncs.
3. Return one local evidence record. For every capability include candidate/base, PC
   and browser/runtime versions, role, fixture/date, proof kind (static, synthetic,
   retained, native installed or live), expected and observed behavior, **pass / fail /
   blocked / outside agreed scope**, evidence location and the exact next owner or
   IT action for any gap. Attach redacted screenshots, command exits, request summaries
   and source/hash comparisons as permitted. Record approvals and approved differences in
   the local adaptations log. Keep originals, identifiers and secrets in authorized
   work-PC storage.
4. Report the local installation, authenticated office rollout and each real
   integration’s status individually. State which analytical pathways and
   tools were actually used with a real provider and where evidence remains synthetic
   or retained. An unapproved live test remains pending. Bring forward the local
   evidence and the exact remaining requests when handing the work back.

## Source-review reference for the handoff

The repository review used workspace `5921e3ff6` and the available `origin/main`
ref `91e52d37a` whose change-pack 079 records code head `a8eb4618e`. Record the actual
deployment pin from the supplied archive or checkout. The review covered the React host/UI and native
browser proof, run intake and scheduler, CP-OS and method owners, model and research
transport, handoff publisher and library, calculations and exports, accounts, Signal,
Teams, PDF/OCR and Sector RV, and the release/change-pack/development tools. The active
Windows copy of `RBOT-HTML-main`, corporate package and network routes, tenant, Office
and licensed services must be examined on the work PC. Use that installation to
establish the actual work-PC adaptations.

## Vendor Email Bridge Setup

When configuring local vendor-email ingestion on the Work PC, follow the Admin-only bridge steps below under the launch OS account:

1. **Bind the 11 allowlisted vendor domains (Admin only, default OFF):**
   Register each approved sender domain via `signal sources add-vendor-email --domain <domain> --name <label> --by <owner>` (creates `vendor-email://<domain>` with `shared_excerpt_permitted=0` and `ai_permitted=0` by default). Allowlisted domains: `creditsightsmail.com`, `spglobal.com`, `moodys.com`, `fitchsolutions.com`, `fitchratings.com`, `bloomberg.net`, `rbccm.com`, `morganstanley.com`, `ubs.com`, `bnpparibas.com`, and `mail.marquee.gs.com`. Use the source ID printed by registration in place of example ID `1`. Set a policy flag to `1` only after verifying the firm and vendor entitlement for that use.

   ```powershell
   uv run --locked python -m deploy_workflow.signal --root "<PILOT-ROOT>" sources add-vendor-email --domain "<domain>" --name "<label>" --by "<owner>"
   uv run --locked python -m deploy_workflow.signal --root "<PILOT-ROOT>" sources set-policy 1 --shared-excerpt 0 --ai 0
   ```

2. **Outlook / PowerShell `import_envelope/1` export and per-domain drop directories:**
   Configure the Windows PowerShell / Outlook COM script or Power Automate flow to emit UTF-8 `import_envelope/1` JSON wrappers (`schema: "import_envelope/1"`, `exporter_version`, `exported_at_utc`, allowlisted `mailbox_folder`, and base64-encoded RFC 5322 `raw_eml_b64`). Write each envelope to a temporary file first and move it via atomic rename into the matching bound subdirectory `<drop_dir>/incoming/<domain>/` (with `<drop_dir>/.claiming/` for exclusive watcher claims). Restrict `<drop_dir>` and all subdirectories to current-user-only Windows ACLs (`0700` on POSIX; symlinks and junctions are refused).
3. **Hard size limits and quarantine exclusions (zero persistence):**
   Envelopes are bounded to `2 MiB` (`2,097,152` bytes) encoded JSON and `1,500,000` bytes decoded RFC 5322 `.eml`. Emails from `SyndTrak`, payloads containing `MNPI`, `Debtdomain`, `Private investor`, `desk is private`, or case-sensitive `LOR`, non-allowlisted inline forwards or nested `message/rfc822`, unattested bare `.eml` files (run-local News Pack only), and binary OLE2 `.msg` files are hard-excluded and unlinked immediately with zero persistence on quarantine (0 content rows, no `quarantined/` copy).
4. **12M+ historical backfill:**
   Run the drop-folder watcher pass or single-envelope CLI import against the local Signal store:

   ```powershell
   uv run --locked python -m deploy_workflow.signal --root "<PILOT-ROOT>" ingest --email-drop-dir "<drop_dir>"
   uv run --locked python -m deploy_workflow.signal --root "<PILOT-ROOT>" import-email --source 1 "<file>"
   ```
