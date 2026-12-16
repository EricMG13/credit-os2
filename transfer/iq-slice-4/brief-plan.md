# Brief: write the IQ slice 4 plan (mx-architect)

You write one document: `docs/superpowers/plans/2026-12-14-iq-slice-4.md` in the checkout at
`/home/user/credit-os2` (branch `claude/exciting-volta-v5znon`, based on `origin/main` `a2f974b9`).
You write no code and touch no other file. Do not commit; the coordinator commits.

## Read first (in this order)

1. `docs/superpowers/plans/2026-12-14-iq-slice-0.md`: the FORM to follow (header lines Date/Spec/Base/Branches, Global
   constraints, Review focus, Answers from the code, Plan decisions PD-n, File map, Tasks with Agent/Consumes/Produces/Tests/Done,
   Answer key to tests, Finish per PR, Not verified). Same plain, short-sentence register. No marketing words.
2. `docs/superpowers/specs/2026-12-14-iq.md` revision 9: sections 2 (row "Document grid (slice 4)"), 3 (row 4), 5 (store rules:
   forward-only migrations, nothing deleted, `rev`, account ids), 10 (labels: attached file marks, label only rises, 1a-7 card),
   11 (holds), 12 (role row "Verify a method skill (D676) ... Admin only"), 14 (row 4, and the D1013 wording in rows 2 and 3),
   15 (later slices write their own decision record), 16 (gates, PR under 800 lines), 17 (Skills row: "Own 22 methods read as
   finished output; three Apache-2.0 sources adapted; one unlicensed source not copied"), 19 (D676, D1003: "Full set, spread over
   slices by D1004"), 20.
3. `src/deploy_workflow/method_scripts.py:1-140`: the hash-pinned loading pattern (`registered`, `_verified`, `ScriptRefused`)
   that this plan repurposes, and `docs/reuse/selected-methods/manifest.json` (161 files, every file under `skills/` registered
   with its sha256; checked by the coordinator: no unregistered file on disk).
4. `.importlinter` (the exhaustive `deploy-workflow-layers` contract: a new child of `deploy_workflow` must be placed; slice 0
   PR 0-2a puts `iq` on the top layer beside `accounts`).
5. `CLAUDE.md` and `AGENTS.md` (rules for briefs, reviews, fix rounds, finish steps).

## Facts the coordinator established (state them in "Answers from the code" with their evidence)

- Slice 4's spec is one row. Its inputs are "Slice 2 skills". No slice 1a plan and no slice 2 plan exists on `origin/main` or on
  any remote branch (`git ls-remote --heads origin`, 2026-12-16: only `claude/iq-ledger-868` and `claude/iq-spec-rev4b` carry
  "iq"); slice 0's plan is on main, its code is not. Slices 0, 1a and 2 are being built in parallel (owner D1214). So every
  interface this plan consumes from them is named as "awaits slice N" with the spec section it comes from.
- The spec's inputs `skills-and-workflows.md` (P1 to P18, section 1), `swarm/grill-answers.md` (D586 to D1067, so D676, D1003,
  D1004) and `session-consolidation.md` are not in the repository (`git grep` finds them only as names in the spec). So the names
  of plugins two to four, the text of P7 and of D676 were not read. The plan reads them only as the spec states them and lists
  that as an owner item.
- The 23 folders under `docs/reuse/selected-methods/skills/` are the own methods (22 plus `cp-os-credit-os`). Each is written for
  a CP-OS module run ("Run CP-4", invocation digests, handoffs). IQ re-runs no module (proposed slice 1a AGENTS text, spec 15), so
  a method's own SKILL.md is never loaded into an IQ session as a skill.
- Signal's market names (in `docs/work-pc/syncs/194_*/changes.patch`) include Leveraged Loans, High Yield Bonds, Investment Grade,
  CLOs, Private Credit, Distressed & LME. Do not use them to name plugins two to four: that is the owner's (O-3).
- Reuse search (CLAUDE.md rule), run by the coordinator 2026-12-16: this repository: `git grep` for notice/licence/approved-copy
  loaders found none; `method_scripts.py` hash-pinned loading found (repurpose). GitHub code search
  `repo:EricMG13/credit-os2 sha256 manifest verify`: `method_scripts.py`, `rv_history_pin.py`, `tools/dev_route.py` (pattern
  only). Public GitHub `search/repositories` "document grid matrix questions columns documents rows llm" and "third party notices
  generator sha256 apache": no result returned. The owner's other repositories: not searchable from this session (scope is this
  repository). Decision: repurpose `method_scripts`'s registered-hash pattern for both registers; build the grid model new (small,
  pure; the table component exists: `web/src/components/application/table`).

## Plan decisions (the coordinator's; write each as PD-n with its reason)

- **PD-1 What a plugin is.** A named bundle of IQ skills and approved third-party texts, offered through slice 2's / menu under
  the plugin's name (awaits slice 2). A plugin carries no command, no MCP server, no hook and no script (spec 3: plugin commands
  and local MCP servers are out of v1; "skills carry no scripts" stays, spec 19 A-row). Plugins are code constants in
  `src/deploy_workflow/iq/plugins.py`, reviewed like code; no plugin is loaded from a user-writable place.
- **PD-2 Method skill.** An IQ skill adapted from one own method: its own text files (`src/deploy_workflow/iq/skills/<plugin>/<skill>/`,
  written for chat, reading a pinned run's finished output of that method and running nothing), plus the name of the own method
  folder it adapts. Its **skill digest** is the sha256 of the canonical JSON list of `[relative POSIX path, sha256 of bytes]` for
  every regular file under its folder, sorted by path; a symlink or a non-regular file refuses the skill. Its **method digest**
  is the same over the `(archive_path, sha256)` pairs `manifest.json` registers under the method folder, after checking each
  file's bytes equal the registered sha256 (repurposing `method_scripts.registered` and `_verified`); a mismatch or an
  unregistered file on disk refuses it.
- **PD-3 Verification (D676).** An Admin (`profile_type == "admin"`, spec 12) verifies one skill at one pair `(skill digest,
  method digest)`, with a reason, recorded under the Admin's account id and the server clock (spec 5). A skill is offered only
  while its current pair equals the pair of its latest verification that is not withdrawn. Changed skill bytes: withheld,
  `changed_since_verified`. Changed method bytes: withheld, `method_changed`. Never verified, or withdrawn: `not_verified`. Nothing
  is deleted: a verification is withdrawn with a reason (spec 5, D1008). Slice 4 builds the pure decision now
  (`iq/method_skills.py`); the `skill_verifications` table in `iq.db`, its compare-and-set and the Admin route await slice 0
  (the store, version 1) and slice 1a's PR 1a-1 (the first real migration and its backup step, spec 16).
- **PD-4 Third-party texts.** One register, `src/deploy_workflow/iq/third_party/register.json`, shipped with zero entries. An
  entry: `id`, `file`, `sha256`, `licence` (SPDX id), `origin` (URL), `upstream_revision`, `notice_file`, `notice_sha256`,
  `changes` (the statement of changes Apache-2.0 section 4(b) asks for), `approved_by` (an owner decision id) and `approved_on`
  (date). The loader (`iq/third_party.py`) refuses the whole register, naming the entry, when: the licence is not in
  `APPROVED_LICENCES = ("Apache-2.0",)` (widened only by an owner ruling; so the unlicensed source can never be registered);
  `approved_by` or `approved_on` is missing or empty; a file's or notice's bytes differ from its sha256; a path is absolute,
  holds `..`, resolves outside the folder or is a symlink; a file in the folder is in no entry; two entries share an id or a
  file. A refusal is one exception type naming the entry and the reason code, never the text. `notice_text(register)` renders,
  for every entry, its notice file's bytes as text, its origin, revision, licence and statement of changes, in register order;
  with zero entries it returns the empty string. No third-party text is copied into the repository by this slice until the owner
  approves it with its hash and notice (O-1).
- **PD-5 Resolution.** `plugins.resolve(plugin, ...)` returns the plugin's state: each skill offered, or withheld with one fixed
  code (`not_verified`, `changed_since_verified`, `method_changed`, `skill_refused`, `method_refused`, `no_text`), each named
  text offered or withheld (`text_not_registered`; a refused register withholds every text with `register_refused`), and the
  plugin `available` when at least one skill or text is offered, else `unavailable` with every reason listed. The function reads
  files and records it is handed and writes nothing.
- **PD-6 The five plugins.** Leveraged Loans first; Sovereign is one of the five and has no content (an own method for sovereign
  risk does not exist, spec 14; O-2), so its manifest names no skill and no text and resolves `unavailable` with `no_content`;
  plugins two to four are named in `skills-and-workflows.md`, which this session could not read (O-3), and get no manifest until
  named. Leveraged Loans' proposed skills (O-4, owner to confirm), each adapting one own method:
  `covenants` (cp-4-legal-covenant-interpreter), `refinancing` (cp-3c-refinancing-lme-risk), `liquidity`
  (cp-2d-liquidity-cash-flow-bridge), `downside` (cp-2a-downside-pathway), `recovery` (cp-4c-restructuring-fulcrum), `relative-value`
  (cp-3-relative-value-security-selection). Their texts are not written in this slice: each resolves `no_text` until the owner
  approves the Leveraged Loans frozen case (O-4) and slice 2 fixes the skill format (awaits slice 2).
- **PD-7 Document grid (P7).** One question per column, one document per row (spec 2). `iq/grid.py` is a pure model: a grid
  belongs to one session (awaits slice 1a) and has that session's label; rows are the session's attached files (spec 5 `files`:
  name, sha256, mark; awaits slice 1a); columns are questions, numbered from 1 within the grid, each with its own `rev`. A cell
  `(row, column)` has one state: `empty`, `queued`, `answered`, `refused` (with a fixed reason code: `budget`, `label`, `size`),
  `failed`, `stale`. Adding a privately marked file to a public grid needs the analyst's confirmation and then raises the label
  before any cell is sent (mirrors 1a-7; label only rises). Editing a question gives the column a new `rev` and turns its
  answered cells `stale`, kept (nothing deleted, D1008). A replaced file (spec 5 `files.replaces`) turns its row's answered cells
  `stale`. An answered cell carries the file's sha256 and a locator, and is drawn "not checked" until slice 2's evidence check
  (P2) checks it (awaits slice 2). Each cell is one message under one hold (spec 11): the grid sends no cell its budget does not
  cover, and such a cell is `refused` with `budget` (execution awaits slice 1a). No fixed row or column limit is invented here.
- **PD-8 Single branch.** This cloud session may push only `claude/exciting-volta-v5znon`. Each task is its own commit range on
  it, so the PR manager can split the one PR at those commits; that is stated in the PR body.
- **PD-9 No ruling yet.** Spec 15 says each later slice writes its own decision record. Slice 4's
  (`docs/rulings/2026-12-14-iq-plugins.md`) is written after the owner answers O-1 to O-4, so it records decisions, not
  proposals. No `AGENTS.md` text is proposed for slice 4 (spec 15 gives none).

## Owner items (write as O-1 to O-7, each with what waits on it)

- O-1 Licence and origin of each adapted third-party text (spec 14). Nothing is copied in until the owner approves it, with its
  hash and notice; the loader and notice are built, the content is not. The unlicensed source is never copied.
- O-2 An own method for sovereign risk does not exist: no sovereign plugin content. The Sovereign plugin ships empty and
  unavailable.
- O-3 Plugins two to four, P7's text and D676's text are in `skills-and-workflows.md` and `swarm/grill-answers.md`, not in the
  repository; the owner names the plugins and confirms PD-3 and PD-7 as readings of D676 and P7.
- O-4 Approve the Leveraged Loans frozen case (LL-2 below) and the proposed skill list of PD-6 before any skill text is written
  (the D1013 practice of slices 2 and 3).
- O-5 Slices 0, 1a and 2: awaited interfaces (store, migrations, sessions, files, holds, / menu, evidence check). Rework accepted
  under D1214.
- O-6 Route gaps in this cloud session: Codex writers cannot be launched, so writers are Claude `mx-feature`/`mx-scaffold`
  (owner asked for Codex); task review slot A (`gpt-6.2-sol`, fallback `gpt-6.1-sol`) has no route; slot B's primary
  (`gemini-4-neon-xhigh`) cannot launch, so slot B is the Opus `mx-precise` fallback, a same-vendor fallback under D637, flagged;
  plan review's Astra routes cannot launch, so it is `mx-advisor` (Opus), same-vendor to this Fable-written plan, flagged;
  combined passes 1 and 2 have no route; `confidence-review`, `rewrite-tournament` and `/sweep` are absent in the cloud.
- O-7 The plan was not shown to the owner before building: the owner's D1214 ("start every slice build now ... accepting rework")
  is the authority used; the owner may redirect any PD by id.

## Frozen cases (the answer key; hand-written from the rules, not from code; the implementer does not edit them)

One per plugin, plus the shared machinery:

- **LL-1 (Leveraged Loans, availability; deterministic, built now).** With the shipped manifest and register: the plugin is
  `unavailable`; each of its six skills is withheld `no_text`; no text is named. With test fixtures (synthetic skill folders and a
  synthetic method archive in a temporary directory, our own words): a skill verified at its current pair is offered; one byte
  changed in the skill: `changed_since_verified`; one byte changed in the method's registered file: `method_refused` (bytes not
  the registered); the method manifest's sha256 updated to new bytes: `method_changed`; a verification withdrawn: `not_verified`;
  a symlink in the skill folder: `skill_refused`; a text named by the plugin and absent from the register:
  `text_not_registered`.
- **LL-2 (Leveraged Loans, analysis; needs a model, not built or run in this slice).** Outline for the owner to approve (O-4),
  to be drafted in full by a reviewer that builds nothing (D1013 practice): on a retained run of a synthetic leveraged-loan issuer
  (`Example L`), naming the covenants skill answers the run's covenant headroom from the run's own covenant row, cited, as a
  sourced claim in slice 2's sense; a question the run does not answer is said to be unanswered, not guessed.
- **SV-1 (Sovereign).** The plugin names no skill and no text; `resolve` returns `unavailable` with the single reason
  `no_content`; nothing is offered.
- **Plugins two to four.** No case until the owner names them (O-3); stated as such, not invented.
- **T-1 to T-8 (third-party register).** T-1 the shipped register loads with zero entries and `notice_text` is the empty string.
  T-2 a fixture entry (synthetic text, synthetic notice, licence Apache-2.0, approval D-test) loads, and `notice_text` holds its
  notice bytes, origin, revision, licence and statement of changes. T-3 licence `NOASSERTION`: refused, code `licence`.
  T-4 `approved_by` empty: refused, `approval`. T-5 one byte of the text changed: refused, `hash`; of the notice: refused,
  `notice_hash`. T-6 `file` is `../x.md`, or an absolute path, or a symlink: refused, `path`. T-7 a file in the folder in no
  entry: refused, `unregistered`. T-8 two entries with one id: refused, `duplicate`. No refusal message contains the text's
  bytes.
- **G-1 to G-7 (document grid).** G-1 two files and three questions give six `empty` cells, rows in attach order, columns
  numbered 1 to 3. G-2 a private file added to a public grid without confirmation is refused and changes nothing; with
  confirmation the grid is private before any cell is queued. G-3 a private grid never becomes public (removing the private file
  is not possible: nothing is deleted; replacing it with a public file keeps the grid private). G-4 editing question 2 makes column
  2's answered cells `stale` and leaves other columns alone; the old answers are kept. G-5 a replaced file makes its row's answered
  cells `stale`. G-6 an answered cell holds the file's sha256 and a locator, and is "not checked". G-7 with budget for two cells,
  queuing six sends at most two and marks the rest `refused` with `budget` (the budget figure is handed in; execution awaits 1a).

## Tasks to write (each with Agent, review slots, Consumes, Produces with Python signatures, the tests by name, Done)

- Task 0 pre-flight: the checks on the tip (method_scripts names, manifest shape, `.importlinter` layer line, `accounts.store`
  `PROFILE_TYPES`), and `git ls-remote` for slice 0/1a/2 branches; merge `origin/main` in as they land (never rebase).
- Task 1 (PR 4-0): this plan. Docs: one batched review by a vendor that did not write it (O-6 gap: same-vendor, flagged).
- Task 2 (PR 4-1a): `src/deploy_workflow/iq/__init__.py` (one docstring line; identical intent to slice 0's, which wins on merge),
  `iq/third_party.py`, `iq/third_party/register.json` (`{"entries": []}`), `tests/test_iq_third_party.py` (T-1 to T-8);
  `.importlinter` (`iq` on the top layer beside `accounts`, as slice 0's PR 0-2a). Agent `mx-feature`; slot B `mx-precise`;
  `mx-adversary`: yes (trust boundary: third-party text that will reach a model).
- Task 3 (PR 4-1b): `iq/method_skills.py` (digests, `Verification`, `skill_state`), `iq/plugins.py` (`Plugin`, `PLUGINS` with
  Leveraged Loans and Sovereign, `resolve`), `tests/test_iq_method_skills.py`, `tests/test_iq_plugins.py` (LL-1, SV-1). Agent
  `mx-feature`; slot B `mx-precise`; `mx-adversary`: yes (permission: an Admin-only verification decides what reaches a model).
- Task 4 (PR 4-g1): `iq/grid.py`, `tests/test_iq_grid.py` (G-1 to G-7). Agent `mx-feature`; slot B `mx-precise`; `mx-invariants`:
  no (single-threaded pure model); `mx-adversary`: yes for the label rule only.
- Later tasks, each listed with what it awaits and not built now: 4-1c `skill_verifications` table and Admin verify/withdraw
  routes (awaits slice 0, 1a-1); 4-1d plugins in the / menu with the notice shown beside each third-party text (awaits slice 2);
  4-1e Leveraged Loans skill texts and LL-2 (awaits O-4, slice 2); 4-g2 grid execution under holds (awaits 1a-2, 1a-1); 4-g3 the
  grid page on `application/table` with its own browser proof and Impeccable (awaits 1a-5); plugins two to four (O-3); the slice 4
  decision record (PD-9).

Every code task: no new dependency; no `assert` in `src/`; strict mypy on changed lines; targeted tests only (`timeout 300 uv run
pytest <files> -q`); then `uv run python tools/quality_gate.py` and `--checks security`; this cloud session is a cloud route, so
they run here. Mutation (spec 16): `third_party.py` and `method_skills.py` are role/trust code: mutate each in a scratch copy
with its own `[tool.mutmut]`, report the count, zero mutants is a failed gate; if mutmut cannot run here, report it not run.

## Answer key to tests and Not verified

Give the table mapping LL-1, SV-1, T-1..T-8, G-1..G-7 to test names. End the document with a `Not verified:` paragraph naming:
nothing built or run when written; the inputs not read (O-3); slices 1a and 2 have no plan, so every awaited interface is the
spec's wording; P7 and D676 readings unconfirmed; the LL skill list is a proposal; licences of the three Apache-2.0 sources not
read (no source named in the repository).

Keep the plan under about 330 lines. Every `path:line` you cite must be one you opened on this tip. Return a short report ending
with `Not verified:`.
