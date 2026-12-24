> **Archived.** This document records the previous setup process. Do not run its instructions or use it as evidence of current approval.

# Platform checklist: install, adaptations, sign-in and the share

Used by the [go-live prompt](../WORK-PC-GO-LIVE-PROMPT.md). Each row is an outcome to prove and a
default method. Another method that proves the same outcome is allowed if the evidence cell says
which and why. Changing a version or lockfile, or dropping a row, needs the owner's approval first.
The adapted `RBOT-HTML-main` on this PC is the main guide for versions and adaptations. Fill the
evidence cell with: passed, failed, blocked or dropped; date; browser; where the evidence is.
**Who** is the automated browser, a person, or the assistant. This checklist has no gate 3 of its
own: its rows close at gates 1, 2, 4 and 5 as marked.

## Install and adaptations

| # | Outcome to prove | Default method | Who | Gate | Evidence |
|---|---|---|---|---|---|
| P1 | The source is the download it claims to be | `python tools/work_pc_delta.py check "<SOURCE>"` prints `identical`; record `head` from `docs/work-pc/manifest.json` and the ZIP hash | Assistant | 1 | |
| P2 | This PC's facts are recorded, none assumed | `ENVIRONMENT.md` lists every fact named in prompt step 1 with how it was found | Assistant | 1 | |
| P3 | Every adaptation in `RBOT-HTML-main` is carried forward, already covered, or dropped for a stated reason | One adaptation-table row per adaptation found, each naming the old and new file | Assistant | 1 | |
| P4 | Every version and lockfile substitution is approved | Table row with pinned, installable and legacy versions; owner's yes recorded | Assistant, owner | 1 | |
| P5 | Dependencies install from approved sources only | `uv sync --locked --group dev --extra work-pc`, `npm.cmd --prefix web ci`; exit codes kept; no registry or proxy credential in any file | Assistant | | |
| P6 | Every local change has a patch and a log entry | Each changed file in `<ADAPTED>` matches one patch in `<RECORD>/patches/` and one `ADAPTATIONS.md` entry; `work_pc_delta.py check "<ADAPTED>"` lists only those files | Assistant | | |
| P7 | Web search no longer uses Brave or Tavily, and every caller still works | The approved replacement in `research/websearch.py`; HTTPS validation, neutralised text, cutoff tagging, `MAX_SEARCHES` and environment-only key kept; affected tests run, results logged; finish chain and security review (P33, P34); patch sent back for repository review | Assistant | 1, then 2 for the first live search | |
| P8 | Fusion is the default run model with effort and speed settings | Fusion entry in `model/configs.py`, a speed setting, the default switched; exact model name and seat options recorded; price entries confirmed and pathway caps enforced by the service (no price or cap is drawn in the UI, F-5); owner ruling names the configuration; affected tests run, results logged; finish chain and security review (P33, P34); patch sent back | Assistant, owner | 1, then 2 | |
| P9 | The service starts under the launch account and keeps its data | Start on a short local root, stop, restart, reopen the same issuer | Assistant | | |
| P10 | Paths obey the limits | Workflow root resolves to 80 characters or fewer on a local disk; accounts folder under the launch user's `%LOCALAPPDATA%`, outside the root; the Windows folder rule in `accounts/store.py` accepts it | Assistant | | |
| P11 | The bundled browser proof passes on this PC | `.\Run-React-Proof.cmd`; `proof.json` names Chrome and Edge; exit 0 | Automated browser | | |
| P12 | Scanned and text PDFs, Word, PowerPoint and Excel inputs are read | [PDF and OCR guide](../WORK-PC-PDF-OCR.md); one file of each kind from the corpus through preparation; a scanned table checked against its PDF | Assistant | | |
| P13 | The external-PDF worker enforces its Windows limits | [Prove Windows PDF resource limits](#prove-windows-pdf-resource-limits) below | Assistant | | |
| P14 | With nothing configured, the app makes no outside request | Browser network record and service log on the pilot root with every integration unset | Automated browser | | |

## Development skills and review workflow

| # | Outcome to prove | Default method | Who | Gate | Evidence |
|---|---|---|---|---|---|
| P31 | The development skills are installed where needed, checked first | Inventory what this seat already has and where it loads skills from. Repository skills: `grilling`, `prior-art`, `confidence-review`, `rewrite-tournament`, `adversarial-reviewer`, `sweep`, `security-review`; Impeccable comes from the owner's approved source. For each: installed and identical, installed and different, missing, or unloadable. After gate 1, copy only the missing ones from `<SOURCE>/.agents/skills/`; never overwrite a different one; nothing goes under `.github/`. A skill the seat cannot load gets a written substitute in the adaptation table | Assistant | 1 | |
| P32 | Only owner-approved skill text is followed | Skills come from `<SOURCE>/.agents/skills/` (Impeccable from the approved source), never the internet; each folder's per-file SHA-256 recorded; the owner approves the set at gate 1; a skill that asks for the network or a secret, or writes outside `<ADAPTED>` and `<RECORD>`, is refused and logged | Assistant, owner | 1 | |
| P33 | Every code change passes the finish chain | After affected tests: `confidence-review`; `rewrite-tournament` (post-edit, non-trivial functions); `sweep prepare` once (files under `<RECORD>/sweep/`, per-file SHA-256 manifest of `<SOURCE>` as base), then `sweep refactoring discover changed-update` on `<ADAPTED>`. Report paths in `ADAPTATIONS.md`, no secret in any report. Each High or Medium finding fixed with a failing-first test; Low and Info listed for one batch. Fresh chat where offered, else logged "not independent" | Assistant | | |
| P34 | Sensitive changes have a security review | `security-review` on the patch for the web-search replacement, the Fusion price and cap entries, and any proxy, certificate, sign-in or key setting, against the [security gates ruling](../../rulings/2026-12-01-security-gates.md) and `AGENTS.md`; no High or Medium finding open; reports shown at gate 4 | Assistant | 4 | |
| P35 | The patches go back for the repository's own review | Each patch and its reports handed to the owner, who carries them to the repository for pre-merge review, `/code-review` and, for sensitive code, `/security-review`. An item counts as done in the repository only after that review; go-live does not wait for it | Owner | | |

## Sign-in and office access

| # | Outcome to prove | Default method | Who | Gate | Evidence |
|---|---|---|---|---|---|
| P15 | Colleagues reach the app only through IT's HTTPS address | IT terminates TLS at an IT-provided test address (pilot root, before gate 4) and forwards to the loopback service without caching application replies; `CREDIT_OS_HTTPS_ORIGIN` set by name; a direct network connection to the service port is refused | IT, assistant | 2 | |
| P16 | Invite and passcode sign-in works from a colleague's PC | `CREDIT_OS_ACCOUNTS_DIR` set by name; the owner runs `accounts invite-admin` on the host, sets a passcode in the browser, invites a colleague; the colleague redeems the code via the test address, which shows a trusted certificate | Person, on a colleague's PC | 2 | |
| P17 | Roles are enforced by the server | Reader reads and cannot submit; Analyst prepares and reviews a summary; Admin sees account and Signal controls; invites and resets by an Admin only ([ruling](../../rulings/2026-12-14-front-page-and-invite-passcodes.md)) | Person | | |
| P18 | A signed-out, expired or disabled session gets nothing | After sign-out, a report, a source download and a protected write are each refused | Automated browser, then person | | |
| P19 | The accounts folder is selected | Owner names the private accounts folder on the work PC and records it in [the open list](../../TODO.md) | Owner | 1 | |

## Go-live and the share

| # | Outcome to prove | Default method | Who | Gate | Evidence |
|---|---|---|---|---|---|
| P20 | All seven integrations are live, or replaced by an approved alternative | Status line per integration from the Signal and Report checklists; each switch logged with who refused and who approved | Assistant | 4 | |
| P21 | A backup can be restored | Consistent SQLite backup after a clean stop, restored to a pilot copy, service started on it | Assistant | 4 | |
| P22 | One service owns the live root | One process; no legacy writer or old queue attached; old queued jobs, cached quotes and unsettled provider holds reviewed one by one, none resubmitted | Assistant | 4 | |
| P23 | The release holds only what the app needs | Clean-copy launch and smoke check (prompt step 9); none of the excluded kinds present; `RELEASE-MANIFEST.md` written | Assistant | 5 | |
| P24 | The share copy is exact and read-only | Every file hash on `<SHARE>` matches the manifest; IT confirms read-only | Assistant, IT | 5 | |
| P25 | The host runs from the share with data on its local disk | Service launched from `<SHARE>`; root, stores and accounts on the local disk; nothing new on `<SHARE>` after a restart and a smoke check | Assistant | 5 | |
| P26 | A colleague can use the live app | Sign-in, open a report and a source, reach the run summary, open Signal | Person, on a colleague's PC | 5 | |
| P27 | The next update has a baseline | `manifest.json` and the changed-file list with hashes saved in `<RECORD>` | Assistant | 5 | |
| P28 | Legacy data is migrated safely | On a copy, reconcile issuer IDs, case kind, as-of date, source hashes and quarantine status, and check old publications, before promoting anything | Assistant | 4 | |
| P29 | The gates and input validators pass on this PC | `npm run gates` with `CI=true`; `deploy-vii validate-input <kind> <file|folder>...` with kind `portfolio`, `portfolio-exports` (alias `portfolio-export`) or `rv`; `--as-of YYYY-MM-DD` for `portfolio` and `portfolio-exports` (checks dates against the run's as-of); `--json` prints the report as JSON; one good and one invalid fixture per kind; exits 0 on a good fixture, 1 on an invalid input and 2 on a usage error; exit codes kept | Assistant | | |
| P30 | Parallel execution stays off and IT's limits are known | Parallel execution off until separately authorised and proven; IT checks and records the proxy connection deadline and request limits | Assistant, IT | 2 | |
| P36 | Packaging and operational tools work on this PC | Windows package checksum and readback, source delta and old-baseline tests, local publish and rebuild on copied state, the input validator, OCR diagnostics, and refusal to mutate an invalid or unverified state; list which legacy and development-only tools were exercised and the supported context of each | Assistant | | |

## Prove Windows PDF resource limits

Under the service's real Windows launch account, from `<ADAPTED>` and its locked environment, run
this offline, in the same hosting context the live service will use.

```powershell
$env:PYTHONPATH = (Join-Path (Get-Location) 'src')
uv run --locked python -c "import platform, sys; print(platform.platform(), sys.executable)"
uv run --locked python -m pytest -q -ra tests/test_cpdr_open_fetch_pdf.py -k "test_pdf_worker_extracts_exact_text_with_platform_limits or test_windows_pdf_setup_denial_precedes_parser or test_windows_pdf_job_enforces_kernel_limits"
if ($LASTEXITCODE -ne 0) { throw 'Windows PDF limit proof failed.' }
```

Expect **4 passed and zero skipped**. The one-page control must return the exact text
`Resource limit control`. The simulated setup denial must refuse extraction before the parser is
called. The CPU probe must end with exit code 1816 and map to `pdf_timeout`. The memory probe must
reject the 80 MiB allocation under a 48 MiB job cap, exit 42 and map to `pdf_memory_limit`. A
parent subprocess timeout does not satisfy either probe. Keep the command exit, the pytest
output, the Windows build and the source `head`. If Windows policy refuses nested job assignment,
raise it with IT and keep external-PDF fetching switched off until the tests pass under the
service account. Local document intake and OCR have their own row (P12).
