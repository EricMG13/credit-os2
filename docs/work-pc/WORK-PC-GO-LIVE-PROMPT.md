# Take Credit OS 2 from development to live on the work PC

Paste everything below the line into VS Code Copilot (Fusion) on the work PC. Give it this file
and the six locations listed first. It is the only first-time setup prompt. Later updates use the
[change-pack prompt](WORK-PC-PROMPT.md).

---

Take Credit OS 2 from a source download to a live office application on this Windows PC: installed,
adapted, tested, connected and proven end to end, then released to the shared folder. You are
VS Code Copilot running on Fusion. Work through the ten steps in order. There are five approval
gates. At each gate, stop, present what the gate asks for, and wait for the owner's written yes.
Never pass a gate on your own judgement, and never treat silence as approval.

The owner gives you these locations. If one is missing, ask once and continue with work that does
not need it.

- `<SOURCE>`: the extracted archive of a published commit whose summary says `download: yes`.
  Read only. Verify it and record its source in step 1.
- `<ADAPTED>`: your working copy of `<SOURCE>`. Every change you make goes here.
- `<LEGACY>`: this PC's adapted `RBOT-HTML-main`. Read only; never edit, move or run it in place.
  It is your main guide to versions and adaptations that work on this PC.
- `<CORPUS>`: the owner's folder of issuer files for offline and live tests. Read only.
- `<RECORD>`: a new local folder for the go-live record. Keep it outside `<ADAPTED>`, because a
  later change-pack sync replaces `<ADAPTED>/docs/work-pc/`.
- `<SHARE>`: the shared network folder. You do not write to it before gate 5.

## Rules that hold throughout

1. **How the office uses it.** One host PC (this one, unless the owner names another) runs the
   single live service. `<SHARE>` holds a read-only release of the runtime, and the host launches
   the service from that release. Run data, the SQLite stores and the accounts stay on the host's
   local disk, never on `<SHARE>`. Colleagues open the office address in their browser, through
   IT's proxy and Entra sign-in. Nobody else starts a second service.
2. **Nothing about this PC is assumed.** The model's exact name, your search tool, installed
   versions, the proxy, the package sources, the browser-automation policy and the share path are
   unknown to this prompt. Find each one, and write it in `<RECORD>/ENVIRONMENT.md` with how you
   found it and the date. Where you cannot find a fact, ask the owner, or IT through the owner, and
   record who answered.
3. **No git here.** Every code or configuration change in `<ADAPTED>` is recorded twice before you
   move on: a patch file in `<RECORD>/patches/` (a unified diff of the changed file against the
   same file in `<SOURCE>`; Python's `difflib` is enough) and an entry in
   `<RECORD>/ADAPTATIONS.md` giving the file, what was replaced, why, the gate-1 row that approved
   it, the tests run and their exit codes. The owner carries patches back to the repository.
4. **Checklists state outcomes, not rituals.** Each item gives an outcome to prove and a default
   method. Any other method that proves the same outcome is allowed if you log it in the item's
   evidence cell with the reason. Changing a version or lockfile, or dropping an item, needs the
   owner's approval first.
5. **A failed check is reported.** Never skip a check silently, mark it passed on partial
   evidence, or replace real behaviour with a stand-in. A check that cannot run is recorded as
   blocked with the missing permission, release or service, and who can unblock it.
6. **Money.** Nothing that costs money or sends data to an outside service runs before its gate 2
   approval; the one exception is fetching packages from the approved sources in step 4
   (`uv sync`, `npm ci`), which sends no issuer data. A person, signed in as an Admin so the cost is visible, presses Submit on every paid run, on a summary that person approved
   ([AGENTS.md](../../AGENTS.md) run-start rule,
   [Submit ruling](../rulings/2026-11-11-run-start-submit.md)). You and any browser automation
   stop at the summary and never press Submit or Confirm on a service that has a live provider
   configured. The bundled offline proof's canned confirmation makes no paid call and is the
   only exception. An earlier approval, temporary draft, cached quote or unsettled provider hold
   never becomes a new submission.
7. **Secrets.** Write no credential, token, passcode, webhook address or user name into any file,
   log, patch or evidence. Provider keys come only from the environment that launches the
   service, set by the owner. Record settings by variable name only.
8. **Scope.** Do not change analytical methods. Do not generate any Excel workbook other than the
   Credit Snapshot. Do not edit `<SOURCE>`, `<LEGACY>`, `<CORPUS>`, original input workbooks or
   historical run folders. Do not write or edit an owner ruling; draft the text and give it to
   the owner.
9. **Browser checks.** Where automation is allowed, run automated checks in both Chrome and Edge
   for every page and state a checklist names. Five checks are always done by a person:
   sign-in from a colleague's PC, visual sign-off, opening a file in Excel, the print dialog and
   Teams cards. If this PC blocks browser automation, write a numbered step list for each
   affected item (address, action, expected result), have a person follow it, and record their
   result and name of role (not user name) in the evidence cell.

## 1. Read and take inventory (change nothing)

1. Read [AGENTS.md](../../AGENTS.md), the [application README](../../README.md),
   [React workflow](../react-workflow.md), [quality gate](../QUALITY-GATE.md),
   [Copilot setup](../COPILOT.md), [PDF and OCR guide](WORK-PC-PDF-OCR.md), the
   [change-pack guide](README.md), the five [checklists](checklists/) and the rulings they cite.
2. To obtain `<SOURCE>`, open the latest successful "work-pc pack" run on `main` for
   `.github/workflows/work-pc-pack.yml` with event `push` or `workflow_dispatch` whose summary
   says `download: yes`. Open the run from
   <https://github.com/EricMG13/credit-os2/actions/workflows/work-pc-pack.yml>.
   A run saying `download: no` is never a source. A failed run is never a source.
   Never use the `work-pc-packs` branch's ZIP.
   On the run page, open the run's own commit and confirm GitHub shows it on branch `main`.
   A tag named `main` can also appear on the run page. Verify the branch on the commit page.
   Open the summary's commit and confirm GitHub shows it on branch `work-pc-packs`.
   Stop if either check fails. Copy `commit` from the summary and download
   `https://github.com/EricMG13/credit-os2/archive/<commit>.zip`. Confirm the extracted
   `docs/work-pc/manifest.json` `head` equals the summary's `head` before running anything from it.
   Run `python "<SOURCE>/tools/work_pc_delta.py" check "<SOURCE>"`. Continue only if it prints
   `identical`. Otherwise, stop and ask. Record the summary's `commit` and the verified
   `head` and `last_pack` from `<SOURCE>/docs/work-pc/manifest.json`. If you have the ZIP,
   record its SHA-256 (`Get-FileHash -Algorithm SHA256`). The tool needs only Python 3.11 or later.
3. Inventory this PC into `<RECORD>/ENVIRONMENT.md`: Windows build, launch account (by role),
   Python, uv, Node and npm, Chrome and Edge, Excel and the Bloomberg add-in, `pdftoppm` and
   `tesseract`, the approved Python index and npm registry, proxy and certificate handling,
   outbound destinations IT allows, whether Playwright or other browser automation may run, the
   VS Code Copilot model name exactly as the seat shows it, and the web-search tool you have.
4. Inventory `<LEGACY>` without changing it: its upstream revision, adaptation notes, launch
   scripts and shortcuts, package and lock files, proxy and certificate settings, local paths,
   and any Excel or Bloomberg refresh wrapper. For each adaptation you find, note the file and
   what it changes. Tell Windows newline and generated-file differences apart from real
   adaptations, and log only the real ones.
5. Compare the required versions in `<SOURCE>` (`.python-version`, `pyproject.toml`, `uv.lock`,
   `web/package.json`, `web/package-lock.json`) with what this PC can install from its approved
   sources. Where they differ, look at what `<LEGACY>` uses first.
6. List `<CORPUS>`: issuer, document types, latest period covered, and whether the issuer is
   public or private. Record file names and hashes only in `<RECORD>`.
7. Ask the owner once for what is still missing, and IT through the owner: IT's office HTTPS
   address, Entra tenant and client IDs, callback registration and Reader, Analyst and Admin test
   identities; approved issuer cases (identity, case kind, as-of date); sanitised test files of
   each input kind with known answers; the legacy folder's adaptation notes; and, for Impeccable only, the owner's approved source
   to install it from (it is not in the repository). Secrets arrive
   only through the launch environment or an interactive owner prompt.
8. Inventory the development skills before installing any (Platform P31). The repository holds
   them in `<SOURCE>/.agents/skills/`: `grilling`, `prior-art`, `confidence-review`,
   `rewrite-tournament`, `adversarial-reviewer`, `sweep` and `security-review`. Impeccable is not
   in the repository. For each skill, check whether this seat already has it, and where the seat
   loads skills from (a user folder, a workspace folder, or `<ADAPTED>/.agents/skills/` itself).
   Where one exists, compare its SHA-256 manifest with the repository copy. Record each as
   installed and identical, installed and different, missing, or unloadable. Also record whether
   the seat offers a second agent or a fresh chat for independent review.

## 2. Review everything still open

Do this before proposing any change. Read [the open list](../TODO.md), starting with its
"Items only the work PC can close" table, and
[the outstanding-work plan](../superpowers/plans/2026-11-27-outstanding-work.md). Add anything
your inventory found that is unbuilt, unproven or blocked.

1. Sort every open item, unbuilt feature and work-PC-only item into exactly one of:
   **done** (name the evidence), **needs building**, **needs IT**, **needs owner decision**.
2. Add each item that is not done to the checklist that owns its surface, as a new row with an
   outcome and a default method. Platform owns install, adaptations, sign-in and the share.
3. Pull requests #587 to #596 were open when this prompt was written. For each, check whether
   `<SOURCE>` already holds it (the merged-PR list in the newest pack's `CHANGES.md`). If not,
   list it as "arrives by change pack; re-check the item" and name the checklist rows it touches.
4. "Needs building" has two kinds. A work-PC adaptation is built here after gate 1. A missing
   application feature is not built here: report it to the owner for the repository, and re-check
   the item when it arrives by change pack.
5. Save the sorted list as `<RECORD>/OPEN-ITEMS.md`. It is presented at gate 1, and you write
   each result back into the last column of the `docs/TODO.md` table in `<ADAPTED>`.

## 3. Gate 1: the adaptation table

Build one table in `<RECORD>/ADAPTATIONS.md`. One row per proposed change: what and where, the
reason, what `<LEGACY>` does for the same need, the tests that will prove it, and the risk if it
is refused. It must contain at least:

- every version or lockfile substitution, with the version `<SOURCE>` pins, the version this PC
  can install and the version `<LEGACY>` runs;
- every setting for paths, proxy, certificates, package sources and launch;
- the web-search replacement (below);
- Fusion as the default run model (below);
- the development skills and review workflow (below);
- every checklist item you propose to drop or prove by a different method.

**Web-search replacement.** Remove the Brave and Tavily adapters from
`src/deploy_workflow/research/websearch.py`. Replace them with Copilot's native web search, but
only if the Python service itself can call it; a search tool that only you can use in the editor
does not count. [Copilot setup](../COPILOT.md#search-and-charging) says native search stays
unavailable until this deployment proves its query and source records, usage accounting and a
spending bound, so prove those three or choose an approved alternative with the owner. Callers
you must keep working: in-run research (CP-DR), `signal/briefing_prep.py`,
`owners/cpos_launch.py`, `model/handoff.py` and `run_start/submissions.py`, and through them
issuer news (CP-NEWS) and Signal AI briefings. Search `<ADAPTED>` for others. The replacement
must keep: every result URL validated as HTTPS, result text neutralised, each hit tagged against
the run's research cutoff, the `MAX_SEARCHES` bound, and any key read only from the launching
environment. Follow the [CP-DR search ruling](../rulings/2026-11-29-cpdr-host-web-search-and-pdf.md).

**Fusion as the default run model.** Confirm Fusion's exact model name and which effort and speed
options this Copilot seat offers; record them in `ENVIRONMENT.md`. Then propose: a Fusion entry in
`src/deploy_workflow/model/configs.py`, using the existing effort field (`ModelConfig.effort`,
`configs.py:24`); a new speed setting, which the code does not have today; and Fusion as the
default for new runs. Other files name model configurations too (found so far: `model/turn.py`,
`model/pricing.py`, `model/copilot.py`, `inbox/runs.py`, `owners/cpos_launch.py`,
`deploy_vii/contracts.py`); search for the rest. Two things are owner decisions, not yours.
First, a live launch is refused unless an owner ruling names the configuration on its `configs:`
line (`model/adapter.py`, `check_ruling`): draft all four lines the check needs (`lifts: live-provider-pause`, `by: user`, `date: YYYY-MM-DD`, and a `configs:` line naming the configuration) for the owner to write into the ruling. Second, Fusion's price:
the price and cost-estimate entries must be confirmed from the seat's published rates, and you
must show that the AGENTS.md pathway caps still bind with them, before any gate 2 request. If
the price is unknown, stop and ask the owner; never guess a rate or reuse another model's.

**Development skills and review workflow.** Build and finish every code change here as the
repository does, adapted to this seat. Skills are instructions you will follow, so the owner
approves the set at gate 1. Take them only from `<SOURCE>/.agents/skills/` (Impeccable from the
owner's approved source). Never take one from the internet. Refuse and log any skill that asks
for the network or a secret, or writes outside `<ADAPTED>` and `<RECORD>`. Use `grilling` when two
reasonable answers would change the outcome, and `prior-art` before creating anything new. The
Claude `mx-*` agent routing and model names do not apply on Copilot.

After a change's affected tests pass, run in order:

1. `confidence-review`.
2. `rewrite-tournament`, in post-edit mode, on each non-trivial changed function.
3. `sweep`. Run `prepare` once, keeping its contract, goal, register and evidence under
   `<RECORD>/sweep/`, with a per-file SHA-256 manifest of `<SOURCE>` as the base identity. Then run
   `sweep refactoring discover changed-update`, with `<ADAPTED>` as the candidate. It registers
   findings and repairs nothing.
4. `security-review` on the patch, for a sensitive change. Sensitive means money, ordering,
   security, auth, secrets or a trust boundary: the web-search replacement, the Fusion price and
   cap entries, and any proxy, certificate, sign-in or key setting.

Fix each High or Medium finding with a test that fails first. List Low and Info findings in
`ADAPTATIONS.md` for one batch later. Keep reports free of secrets (rule 7). Run reviews in a
fresh chat if the seat offers one; otherwise run them in the same chat and record "not
independent". If the seat cannot follow a skill, say so in the gate 1 table and propose a written
substitute. Do not skip the step silently (P31 to P34).

**Present at gate 1:** the adaptation table, `OPEN-ITEMS.md`, the version comparison, and the
list of what you could not establish. **Gate 1 approves intent only.** For the two code changes
above, the item counts as done only when the affected tests have run on this PC with their
results in the adaptations log, and the patch has gone back to the repository for review.
Rows the owner refuses are not built.

## 4. Install and adapt

1. Install the approved skills first (P31): copy each folder from `<SOURCE>/.agents/skills/` to
   the location this seat loads from, skipping any that is installed and identical. Never
   overwrite a different one. Put nothing under `.github/`. Then apply only approved rows, one at
   a time. After each: patch file, log entry, affected tests, and the review chain from step 3.
2. Install from the approved sources. Run each command separately and record its exit code:

   ```powershell
   uv sync --locked --group dev --extra work-pc
   npm.cmd --prefix web ci
   uv run --locked python tools/quality_gate.py
   ```

   If an approved substitution changes a lockfile, drop `--locked` only for that approved change
   and record the new lock's hash. If `pypdfium2` cannot be installed, follow the fallback in the
   [PDF and OCR guide](WORK-PC-PDF-OCR.md). The quality gate needs a comparison base; without
   git, record it as blocked for changed-code scope and run the affected tests instead.
3. For the web-search and Fusion changes, run the tests that name the changed code. Find them by
   searching `tests/` for the symbols you changed (for search, start with
   `tests/test_cpdr_websearch.py`, `tests/test_web_lookup_tools.py`,
   `tests/test_run_start_submissions.py` and the `test_signal_ai_briefing*` and `test_*cpnews*`
   files). A test that fails because it pinned Brave or Tavily is rewritten to hold the same
   requirement against the replacement; it is never deleted or loosened. Record every result.
4. Choose local paths on the host for the workflow root, pilot root, accounts and logs. A workflow
   root resolves to at most 80 characters on a local disk. The accounts folder sits under the
   launch user's `%LOCALAPPDATA%`, outside the workflow root.
5. Work through the install and adaptation rows of the [Platform checklist](checklists/PLATFORM.md).

## 5. Offline proof on the corpus (no cost)

Leave every provider, feed, Teams, Signal AI and Bloomberg setting unset. Use a new short pilot
root.

1. Start the service and check the address it prints, the empty first launch and a restart with
   data kept:

   ```powershell
   uv run --locked python -m react_frontend --root "<PILOT-ROOT>"
   ```

2. Run the bundled browser proof (`.\Run-React-Proof.cmd`, described in
   [React workflow](../react-workflow.md#run-the-browser-proof)). It must name Chrome and Edge and
   exit 0. If automation is blocked, rule 9 applies.
3. Pick issuers from `<CORPUS>`, a different issuer for each test, and record which you used for
   what. Prepare each pathway without `--live`, with its ruled cap, into a new output folder,
   and keep the plan, the pinned sources and the evidence that no provider was called:

   ```powershell
   uv run --locked python -m deploy_workflow.owners.cpos_launch --context "<CONTEXT-JSON>" --sources "<ISSUER-SOURCE-FOLDER>" --config "<CONFIG-ID>" --cap <CAP> --out "<PREPARE-OUTPUT>"
   ```

4. Work through every row marked offline in the four surface checklists. Confirm in the browser's
   network record that the pages made no outside request.
5. Offline proof is complete when every offline row is passed, failed with a report, or blocked
   with a named cause. Paid execution is allowed only after this point.

## 6. Gate 2: each first live or paid call

Gate 2 is asked separately for each first live call to an outside service and for each paid run.
One approval covers one call.

**Present at each gate 2:** the service or run; exactly what leaves this PC and where it goes; the
most it can cost; the offline rows that show readiness; how to stop it; and what you will check
afterwards.

**All seven integrations must be live at go-live:** RSS feeds, SEC filings, FRED/ICE market data,
Signal AI, the vendor email bridge, Teams cards and Entra sign-in. Enable one at a time. If IT or
the firm refuses one because it is not approved, tell the owner, propose an approved alternative
that delivers the same outcome, and log the switch in `ADAPTATIONS.md` with who refused and who
approved the alternative. An integration that is neither live nor replaced blocks gate 4.

**Paid runs: four, at most USD 130 in total.** The service binds each run's cap itself.

| Run | Issuer and documents | Cap (AGENTS.md) |
|---|---|---|
| Deep | An issuer you pick from `<CORPUS>`, with documents up to FY25 only | USD 50 |
| One purpose pathway | A different issuer | USD 20 |
| Credit Screening | A different issuer | USD 10 |
| Lite rerun, to prove Run changes (CP-8) | The Deep issuer again, adding its 2026 documents | USD 20 |

A Custom selection is not one of the four paid runs here; prepare it without `--live` (Report row
R3). Its cap is the sum of its modules' estimates plus one call's hold, rounded up to the whole
dollar, at most USD 50 ([custom-routing ruling](../rulings/2026-11-26-custom-routing.md)); it launches at
that cap, never at the table's 50.

For each: prepare the run, stop at the summary, and hand over to a person. After that person has
approved the summary and gate 2 is given, the person, signed in as an Admin, presses Submit. Then reconcile the retained
requests and responses, the model and effort used, tool calls, recorded spend against the cap, the
accepted handoffs and the published pages. If the four runs' recorded spend would pass USD 130,
stop before the next Submit and ask the owner. Signal AI spends under its own monthly cap
([ruling](../rulings/2026-11-25-signal-ai-pass.md)); present that cap at its own gate 2.

**Office sign-in before gate 4.** Entra sign-in and HTTPS (Platform P15, P16) are proven in this
gate with an IT-provided test HTTPS address that forwards to the pilot root, and a first sign-in
from a colleague's PC. The production office address is not switched until gate 4.

## 7. Prove each surface and get its sign-off (gate 3)

Work through the four surface checklists. Fill every evidence cell with the result (passed,
failed, blocked, or dropped with the owner's approval), the method used if not the default, the
date, the browser and where the evidence is.

| Checklist | Covers |
|---|---|
| [Signal](checklists/SIGNAL.md) | Feeds, filings, market data, Signal AI, the vendor email bridge, posting and moderation |
| [Coverage](checklists/COVERAGE.md) | The Coverage workbench and the desk's real RV book |
| [Report](checklists/REPORT.md) | A case from intake to publication: Run Start, CP-OS, Copilot, in-run research, the Bloomberg RV refresh, the issuer report pages and Deliverables |
| [Library](checklists/LIBRARY.md) | The listing, search, the Evidence hub, history and the Run changes page |

Each checklist ends at its own gate 3. **Present at each gate 3:** the filled checklist, every
failed or blocked row with its cause and next action, every method that differed from the
default, and the items a person checked. The owner signs each checklist separately. A surface
with an unresolved failed row is not signed unless the owner accepts that row in writing.

## 8. Gate 4: go-live

**Present:** the four signed surface checklists; the [Platform checklist](checklists/PLATFORM.md)
up to its go-live rows; the status of all seven integrations; the adaptations log and patches, with their review
reports (P33) and security reviews (P34); `OPEN-ITEMS.md` with every item's result; the recorded spend; a rehearsed backup and restore on
pilot copies; and the rollback plan.

After the owner approves, IT switches the production office address from the test address to the
live service, which runs from `<ADAPTED>` on the host's local disk, under the launch account. Confirm one service process owns the workflow root, with no legacy writer or old queue
attached. Re-run the smoke check from the host and from a colleague's PC: sign-in, an existing
issuer report and one of its sources, the run summary (stopping before Submit), and Signal.
Restart once and check that data, logs and sessions behave as expected. If a check fails, roll
back with IT and report.

## 9. Build the release from a clean copy and smoke-test it

The share gets only what the app needs to run. Find that set by test, not by guess.

1. Make a new empty local folder. Copy into it only what you believe the running service needs.
   `tools/package_react_windows.py` and `apps/issuer-library/packaging/` show what earlier
   runtime bundles held; the packager builds from committed sources, so read it as a guide if it
   cannot run without git.
2. The release must hold none of: assistant and agent files (`AGENTS.md`, `CLAUDE.md`,
   `GEMINI.md`, `.claude/`, `.codex/`, `.agents/`, `.superpowers/`), GitHub material
   (`.github/`), `docs/`, `tests/`, fixtures, `<RECORD>`, run data, SQLite stores, accounts,
   logs, caches, `<CORPUS>` files, or any secret.
3. Launch the service from the clean copy alone, with a new empty root, under the launch account.
   Run the smoke check from step 8 plus one offline run preparation. If it fails for a missing
   file, add that file, record why it is needed, and repeat from a fresh copy. If a needed file
   falls under an excluded kind, stop and take it to the owner at gate 5 rather than including it.
4. Record whether the Python environment and built web files sit inside the release or are a
   prerequisite on the host, and prove the choice by the same clean launch.
5. Write `<RECORD>/RELEASE-MANIFEST.md`: every file in the release with its SHA-256, the source
   `head`, and the patches applied.

## 10. Gate 5: copy to the share

**Present:** the release manifest, the clean-copy smoke result, the exclusion check, and the exact
`<SHARE>` path the owner gave.

After approval: copy the release to `<SHARE>`, verify every file's hash against the manifest, ask
IT to make the folder read-only for everyone but its maintainer, switch the host's service to
launch from the release on `<SHARE>` with its data still on the local disk, and repeat the smoke
check from the host and a colleague's PC. Confirm nothing was written to `<SHARE>` by the running
service. Complete the last rows of the Platform checklist.

Then save `<SOURCE>/docs/work-pc/manifest.json` with the list of locally changed files and their
hashes in `<RECORD>` as the baseline for the next update. Later updates arrive as change packs:
use [WORK-PC-PROMPT.md](WORK-PC-PROMPT.md), re-run the checklist rows a pack touches, and rebuild
the release through steps 9 and 10.

## Final report

Return one record: the source `head`; `ENVIRONMENT.md`; every adaptation with its patch, test
results and review reports (confidence, tournament, sweep, security); each checklist with its sign-off; each integration as live, replaced (by what, approved
by whom) or blocked; the four paid runs with pathway, issuer, model, effort and recorded spend;
which evidence is synthetic, retained or live; every open item with its result; and each
remaining request with who must act. Claim go-live only for what passed on this PC.
