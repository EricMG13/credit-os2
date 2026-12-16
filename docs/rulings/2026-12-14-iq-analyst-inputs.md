# Ruling: analysts' inputs beside the model's call (IQ slice 0)

**Status:** ruled by the owner. The owner approved the design on 14 December 2026 ("Approved, plan slice 0") and answered the open items on 16 December 2026 (D1175, D1186 to D1210); the approval of the slice 0 plan ("Yes, after review") took effect the same day when the scoped re-review passed (D1211). **Date:** 2026-12-14, completed 2026-12-16. **By:** owner; drafted by `mx-architect`.
**Spec:** [`docs/superpowers/specs/2026-12-14-iq.md`](../superpowers/specs/2026-12-14-iq.md) revision 9 (sections 4 to 7, 12, 15, 18 to 20) · **Plan:** [`docs/superpowers/plans/2026-12-14-iq-slice-0.md`](../superpowers/plans/2026-12-14-iq-slice-0.md) revision 9.

This is a decision record for slice 0 only. It lifts no paid-run pause, changes no pathway cap, authorises no provider call, no workbook and no merge, and adds no dependency. Slice 0 makes no model call. Slices 1a to 6 each write their own record. Every `path:line` below was opened on `origin/main` at `a2f974b923971c94be80009493b5caf36841d349`. The acceptance examples S0-1 to S0-32 are the spec's section 7 and are not restated or changed here.

## 1. What is ruled

- **D1024.** Every published view stays under its author. Analysts' inputs stay with the issuer, whatever the run's type or date. Inputs differ in weight by kind (below).
- **D1025.** A Reviewed click is enough to earn the Library mark; a comment is optional.
- **D1026.** No run reads analysts' inputs. A comparison with the model is made only after the run has ended, and only IQ reads inputs.
- **D1028.** The Reviewed mark, the note, the Overview block, the Library mark and one filter are the first slice, built in Credit OS.
- **D1061.** The latest published Recommendation leads. There is no holder and no coverage list. The term "desk view" is no longer used; say "leading recommendation".
- **D1063.** Any analyst account may publish a Recommendation, after writing their own view first. The author's name and date always show. A reader cannot publish.
- **D1066.** Recommendations and Research are published only from IQ. The report page offers Reviewed and Add note and nothing else, so slice 0 writes two kinds.
- **D1067.** A reader account sees everything analysts publish on an issuer, notes included. Sessions, drafts and private work stay closed to readers.
- **D1175.** Compare-and-set on a thesis waits for slice 2, with the thesis store. Slice 0 carries account ids on every author and actor column and compare-and-set on its own rows.

## 2. The four kinds and what each may carry

| Kind | Carries | Written in slice 0 |
| :--- | :--- | :--- |
| Recommendation | One of the five owner-approved grades (`src/deploy_workflow/recommendation.py:39`), conviction, what would change it; the thesis version it publishes | No (D1066); slice 2, from IQ |
| Research | Analysis with no call | No (D1066); slice 2, from IQ |
| Note | A remark: plain text, 1 to 2,000 characters, accepted only after the author ticks "This note holds only public information". A note that contains a digit carries "figures not checked" wherever it is shown | Yes |
| Reviewed | A click, "I have read this run". No text. One per author and run; it belongs to that run | Yes |

Every input also carries its author's account id, the server's commit time, and a copy of the run it was written on (run id, as-of date, delivery digest, `case_kind`) with its label. There is no edit: an input is withdrawn and written again. Nothing is deleted; rows change state (published, replaced, withdrawn). The store's schema holds all four kinds, so slice 2 adds no table for them.

## 3. The store and its one writer

- One SQLite file, `iq.db`, in the account store's folder: the folder `--accounts-dir` names, which must be outside `--root` (`react_frontend/__main__.py:55-57`), where `screens.db` already sits (`src/deploy_workflow/accounts/screens.py:3`). It is outside every run folder, the release ZIP and `library.db`. Inputs are never written to a run folder or to `library.db`.
- One writer: the Credit OS service process (L3). The file is opened in WAL mode under the account store's privacy checks (`src/deploy_workflow/accounts/store.py:335-341`), following the watchlist store's pattern (`src/deploy_workflow/accounts/watchlists.py:200-250`), and a request reads topics, inputs and run marks in one read transaction, as that store reads one snapshot (`src/deploy_workflow/accounts/watchlists.py:250`).
- A store this build did not make is refused, never deleted or rebuilt. Every write names the `rev` it read; a mismatch is refused with the row's id, current `rev` and state and nothing else.
- **Ruling 1 of the brief: no migration code.** Slice 0 ships version 1 of the store and builds no migration. The spec's forward-only migration rule (copy, verify, then migrate) stands for the later slice that first changes the schema.
- **Ruling 2 of the brief: the library is read in `react_frontend/iq.py`.** `deploy_workflow.iq` imports nothing from `react_frontend`; the routes module reads the library and hands the rules plain data. `iq` joins the import layer that holds `accounts` (`.importlinter:37`), above `credit_os` (`.importlinter:39`).

## 4. Rules

### 4.1 Leading recommendation (spec section 6.1; H1, D1061)

- Candidates are Recommendations on the topic that are published and whose label is public.
- One live Recommendation per author and topic: a new one sets the author's earlier one to replaced, kept in history.
- Order is commit time descending, then id descending. The first leads; the rest show under it with their own grade, as "Agrees" when the direction (4.4) is the leader's, else "Differs".
- When the leader is withdrawn, the next in that order leads. A disabled author's Recommendation stays, with name and date.
- A new run clears no input. Each input shows the date of the run it was written on; one written on a run that is gone still shows, with "run no longer available" and the stored date (M5).
- A private-label input is never a candidate and is never drawn on a report or the Library, with no hint that it exists.
- Slice 0 writes no Recommendation, so it draws no leader; the rule is ruled now and built with slice 2.

### 4.2 Library mark precedence (spec section 6.3; M13)

- One badge per row, beside the run state and never in its place. The issuer row and a run's line are two projections.
- **Issuer row**, with its "+n", `has`, `needs` and both filter choices: public-label inputs only. It counts every published public input on the issuer plus the public Reviewed marks on the issuer's latest admitted run. A private-label input changes nothing on it (D1194).
- **Run line**: the line of the latest admitted run counts every published public input on the issuer plus the Reviewed marks on that run; any other line counts only inputs written on its run. One rule for every run, whatever its label: a private run's line shows its own private marks beside whatever public inputs the rule gives it.
- **Latest admitted run (D1186)**, IQ's own definition and used only by IQ: the latest as-of date; on one date, the latest publication time compared as an instant, a run with no readable time after those that have one; then folder name ascending. The Library's own same-date order (`web/src/pages/connected/libraryRows/group.ts:105`, used at `:136`) and its list order (`src/deploy_workflow/credit_os/library_store.py:529`) are not changed and are not relied on.
- Order: (1) a leading Recommendation, the leader's initials, filled; (2) else Research or a Note, the latest author's initials, outline, speech mark; (3) else a Reviewed mark on this run, the latest reviewer's initials, outline; (4) else nothing. Modifiers: a dashed outline where the chosen input was written on an older run than the row's; a triangle where order 1 applies and the directions differ; "+n" for other authors counted on the row. Slice 0 builds orders 2 to 4 with the dashed and "+n" modifiers.
- Shape and word carry the meaning as well as colour; the full name is in the hover text and the accessible label (L1).
- **D1196.** A Reviewed mark belongs to one run: a new run starts unreviewed and the old mark stays on the old run's line.

### 4.3 The filter (spec section 6.4; M13)

- One field, "Analyst view", with two choices that are not opposites.
- **Has analyst view**: the issuer has at least one published public Recommendation, Research or Note, on any run. Reviewed alone does not count.
- **Needs analyst view**, from public inputs only. Where the latest admitted run is public: no public Reviewed mark on that run and no public Recommendation, Research or Note written on it. Where it is private (D1194, the rule for that case only, D1203): the issuer is in this choice until a published public Recommendation, Research or Note exists on it, on any run. Nothing clicked on a private run changes it in either direction.

### 4.4 Agreement with the model (spec section 6.2; H2, D1195)

- An analyst grade's direction: Strong OW and Modest OW are OW; MW is MW; Modest UW and Strong UW are UW.
- The model's side is the run's published CP-6 line beginning "Final Action Bias:", read as delivery reads it (`src/deploy_workflow/markdown_delivery.py:451-460`), and nothing else. It is never the computed proposal of `recommendation.py`. The comparison uses the run being shown, after it ended (D1026).
- The owner confirmed the direction table with Starter Position as MW. OW: Add / Increase, Overweight. MW: Starter Position, Core Hold, Neutral. UW: Reduce / Trim, Exit, Avoid, Underweight. None: Watchlist, Requires More Work, any other text, a "Final Sizing Posture:" line, no line, CP-6 blocked or not in the run. For None the block reads "No model call to compare", and there is no mark and no triangle.
- The table, the comparison and the triangle are built in slice 2, not here. The tenth exception already permits delivery to state the difference, labelled computed, when that slice lands.

## 5. Issuers, topics and labels

- **IQ's issuers.** IQ groups the admitted runs itself, with Credit OS's own `issuer_groups` (`src/deploy_workflow/credit_os/store.py:1806`; key form at `:1855`), handed one entry for each admitted row and no other. It never reads the `issuer_key` column, which the publisher computes over every row (`src/deploy_workflow/credit_os/store.py:2114`). A run that is not admitted is in no issuer and changes no reply. The Library's grouping is not changed.
- **D1204 (replaces D1187).** No automatic binding. A topic holds the one key it was made with, for good. Which topic an issuer has is one lookup: the topic whose key is the issuer's key, or none.
- **D1189.** An issuer under a new key is written on at once and gets its own topic. The older topic waits in the Admin list; its inputs show on no issuer, the new one included, until an Admin moves them. A key that returns (D1204; S0-15) needs no move: a topic whose key is a current issuer's again is that issuer's topic again with no Admin action. It kept its key, so this is the one lookup, not a binding; its inputs are on that issuer's reports again, the topic leaves the Admin list, and no move is recorded. A move carries every input of the source and no key, names its source, its target and both revisions, and is recorded with who, when and why. The server never picks a target.
- **D1188.** Nothing is guessed and the Library is never held up for IQ. The publisher, the scheduler, the serve loop (`react_frontend/__init__.py:1767`) and the start-up publication (`react_frontend/__init__.py:1558-1575`) call nothing of IQ's, and no IQ read writes.
- **A run's label (H3 as amended; D1197, D1198, D1209).** One function gives it, never the client. Public: `case_kind` is exactly `public`, or it is null in a checked publication (D1197: missing is public, which replaces H3 for a missing value). Private: exactly `private`; any other value that is present, an empty string and `unrecognised` included (D1198; H3 stands here); or null in a publication that is not checked (D1209). Every signed-in account sees the same runs; the label limits what may be written and where a mark shows, not who may read a run.
- **The publisher's two changes (D1209, AT-3, AU-2; PD-27).** These are the only edits to the publisher. (1) `admit_run` (`src/deploy_workflow/library_index.py:970`) keeps a `case_kind` that is present and is not text as the text `unrecognised`, where `text_or_none` (`src/deploy_workflow/library_index.py:550-551`, used at `:1000`) made it null; an absent or null value is still none, and text is kept as stated. No run is left out for its `case_kind`. (2) The meta of every publication (`src/deploy_workflow/update_library.py:1515-1520`) gains `case_kind_checked_by`, with the value of `publisher_code_digest` (`src/deploy_workflow/update_library.py:745-753`). The schema version and maker are not changed (`src/deploy_workflow/credit_os/library_store.py:324-329`).
- **The checked publication (PD-29).** A publication is checked when its meta holds `case_kind_checked_by`, not empty, equal to its `publisher_code_digest`, both read with `read_meta` (`src/deploy_workflow/credit_os/library_store.py:452-453`) in the transaction that lists the rows. The test is equality because meta is written by insert-or-replace and an unwritten key stays (`src/deploy_workflow/credit_os/library_store.py:874-875`), and a listing is reused only from a publication with the running publisher's digests (`src/deploy_workflow/update_library.py:1585-1587`). A publication that is not checked, the one served after a failed rebuild included (`tests/test_library_db_bootstrap.py:265`), changes one thing: its nulls are private. No route is refused and no run is left out.
- **Private Reviewed marks.** A Reviewed mark on a private-label run belongs to that run and to no topic. It shows on that run's line and Overview only, while the run is admitted and private. The run is checked before the mark: for any other run the mark is absent to the request, and a withdrawal is the 404 of an unknown id whatever `rev` it sends.
- **IQ off (D1207; PD-30).** A store the service refuses when it opens it does not stop Credit OS. The refusal is logged once; the file is not changed, deleted or rebuilt. `/connected/context` says `iq_inputs: false`, every IQ route replies 409 `iq_unavailable`, an Admin's reply also carries one of four reason codes (`not_this_build`, `unknown_version`, `not_private`, `cannot_open`) and the Admin page shows that reason's sentence. The Library, reports, Start run and runs behave as on a service with no IQ. The store is opened beside the watchlist store (`react_frontend/__init__.py:1468`). Two boundaries (PD-30): (1) only the store's one named refusal, `StoreRefused`, switches IQ off at start-up. Nothing else is caught there, with no retry, no rename and no delete, so any other error still stops start-up, the account store's refusal of its folder included. (2) With IQ off, every IQ path is answered 409 `iq_unavailable` after the session and origin checks and before any other check, role and body included; no reply holds the store's message or a path. An account folder open to others is still the account store's refusal (`src/deploy_workflow/accounts/store.py:428-431`), raised when that store is opened first (`react_frontend/__init__.py:1232-1255`), and still stops start-up.
- **A known limit the owner accepted (D1210, AV-1).** Not fixed, not guarded and not tested. The publisher's digest is of the files on disk (`src/deploy_workflow/update_library.py:713`), not of the code a running process loaded. An older publisher still running after the files were updated in place can publish a `false` as null under the new files' digest; the corrected publisher then reuses that listing and marks the publication checked, and IQ reads the run as public until the publisher admits it again. Spec section 18 gives the sequence.

## 6. Roles slice 0 enforces (M7; checked on the server on every request)

| Action | Reader | Analyst | Admin |
| :--- | :--- | :--- | :--- |
| Read published public inputs on a report they are admitted to, notes included (D1067) | Yes | Yes | Yes |
| Press Reviewed, add a note | No | Yes | Yes |
| Withdraw an input | No | Own | Any, with a reason |
| See the unmatched list and assign an unmatched topic | No | No | Yes |

A disabled account can do nothing, and what it published stays with its name and date. Roles are the account store's `profile_type` (`src/deploy_workflow/accounts/store.py:197`). A session of a disabled account is refused by the session check itself (`src/deploy_workflow/accounts/sessions.py:65`; the 401 at `react_frontend/auth_gate.py:214`).

## 7. Earlier rulings carried (H, M and L of the concept review)

- **H1**: the leading recommendation rule (4.1). **H2**: agreement is compared by direction, through the table (4.4). **H3**: the label rule (section 5), as amended by D1197 for a missing `case_kind`; the author's public tick on a note comes from it.
- **M1, M8**: a note is stored and drawn as plain text, and a note with a digit is labelled "figures not checked". The spec cites the two together and does not separate them.
- **M2**: the only claim made about an analyst's own view is that it was written before IQ showed the model's call. Built in slice 2.
- **M4**: a topic and its key (section 5). **M5**: the run copy on every input (section 2). **M6**: a withdrawn row shows author, date, who withdrew, when and the reason, and never the text; no error reply, log line or exception message carries a note's text or a reason. **M7**: roles are checked on the server on every request (section 6). **M9**: one name per thing, the spec's glossary.
- **M3**: the spec's section 15 lists it inside "M1 to M9" and gives it no clause. The source review (`review-iq.md`, the concept review the spec names as the source of these rulings) records the finding as "Some runs record no starter" and its ruling as "Moot under D1063". It is carried as that: moot, with nothing to build or enforce, and this record adds no clause for it.
- **L1**: the full name in hover text and the accessible label; shape and word as well as colour. **L2**: "an input changed" is said for published inputs only; it is used in slice 3. **L3**: one writer (section 3).

## 8. The tenth exception

Appended to the delivery-boundary bullet of `AGENTS.md`, in the spec's exact words:

> A tenth exception (`docs/rulings/2026-12-14-iq-analyst-inputs.md`): the issuer library may draw analysts' published inputs
> (Reviewed marks, notes, research and recommendations) on Overview, and one analyst mark per row with one filter on the Library.
> Each input is drawn under its author's name and date with the run it was written on, apart from module text and never joined to
> it; a note's figures are labelled not checked. Delivery may state whether the leading recommendation and the run's published
> Committee action bias differ, by the ruled table, labelled computed. Inputs are stored outside the run folder, and no run reads them.

## 9. Plan decisions in force

PD-4, PD-22 and PD-25 are withdrawn (D1204: no issuer has two topics, there is no reconciliation, and there is no `run_ids` record). The rest stand as the plan words them; each line here names the decision and does not replace the plan's detail.

- **PD-1** A disabled account gets the gate's 401 before any route runs.
- **PD-2** `run` in every route is the report folder name.
- **PD-3** Every rule is handed the admitted rows only. One function builds an issuer key: the key `issuer_groups` returns, or `run:<folder>` where it returns none.
- **PD-5** The latest admitted run is IQ's own order (D1186, 4.2), sorted in IQ.
- **PD-6** Two projections, two functions: the issuer row and the run line (4.2), with `needs` as in 4.3.
- **PD-7** No push between tabs: the block reloads after its own write or a conflict, and the Library reads marks when it mounts.
- **PD-8** Initials are the first letter of the first and of the last word of the author's name, upper-cased; the name is `effective_analyst_name` (`src/deploy_workflow/accounts/store.py:490`) or, without one, the display name.
- **PD-9** Check order on `POST inputs`: IQ off (409 `iq_unavailable`, PD-30), role (403), body shape and text (400), library (409 `library_unavailable`), run (404), `private_case` (409), `public_not_confirmed` (400).
- **PD-10** Note text is trimmed, 1 to 2,000 characters, and refused when it holds a character of category Cc other than line feed, Cf or Cs (`src/deploy_workflow/accounts/store.py:33`). A reason is 1 to 500 characters under the same rule. Body limit 16 KiB.
- **PD-11** The mark is the existing `Badge` (`web/src/components/base/badges/badges.tsx:52`), gray, small: not a status shape. "Dashed" is a neutral dashed border, never the gap colours.
- **PD-12** The library read returns a status with its rows: absent, blocked, unreadable or ready. The first three give 409 `library_unavailable` on every route with one log line; ready with no row is served normally. A failure of `iq.db` on a request is not caught and is the service's logged 500.
- **PD-13** Withdrawn notes are listed in the block's history with author, date, who withdrew and the reason. Withdrawn Reviewed marks are not drawn.
- **PD-14** An author id with no account row is a logged 500; no placeholder name is invented.
- **PD-15** This file is a decision record, so `mx-architect` writes it.
- **PD-16** An Admin move names the run, the reason, the source's revision, the target issuer's key and the target topic's id and revision. Checks run in the spec's one order: existence, then revision, then emptiness. A move that succeeds replies 200 (an assign is not `POST inputs`, so PD-9's order and PD-28's 201 are not its rules).
- **PD-17** The topic is looked up, and made where there is none, inside the write transaction.
- **PD-18** One lookup, used by reads, writes and the Admin list: the topic whose key is the issuer's key, or none.
- **PD-19** The store has one read, a snapshot taken in one read transaction that issues no write. It is handed the folders of the admitted private runs and returns no other run's private mark.
- **PD-20** One serializer per state, used by every route; rows are selected before any serializer is called.
- **PD-21** The server adds `iq_inputs` to the context, and in the same PR the web client reads it as a capability and drops it from the issuer context a run summary submits (`web/src/pages/connected/api.ts:45`, `:474-477`), because the context's validator refuses unknown keys (`src/deploy_vii/contracts.py:218`).
- **PD-23** A Reviewed mark on a private-label run is stored apart, keyed by its run and its number within the run, with its own `rev`; its id in replies is `r<n>`.
- **PD-24** The web client tells 409 replies apart by their code. Only `revision_conflict` carries `current` and reloads.
- **PD-26** One label function, called in one place, where the library rows are read.
- **PD-27** The publisher's two changes (section 5).
- **PD-28** `POST inputs` replies 201 when the request stored a row and 200 when it returned an existing Reviewed mark, with the same id and `rev`.
- **PD-29** The checked publication (section 5).
- **PD-30** IQ off (section 5).
- **PD-31** The Admin list returns each issuer with its key, name, a run and its topic's id, `rev` and count of published inputs, or no topic. Private marks are never counted.

## 10. What this record does not do

- It builds no Recommendation or Research write, no leader, no triangle and no comparison with the model (slice 2), no idea or thesis store (D1175), no migration code and no composer.
- It changes nothing in how a run is admitted, grouped, listed or ordered in the Library, and nothing in the Thesis composer clauses of `AGENTS.md`, which stand until the slice 6 grill (D1002).
- It guards nothing against the accepted limit of D1210.

Not verified: nothing was built or run for this record. The texts of rulings H1 to H3, M1 to M9 and L1 to L3 are recorded as the spec carries them; their source review was opened for M3's row only, and M3 has no clause in the spec. D1175 and D1186 are recorded from the spec's decision trace. The cited lines were opened on the base named above and none was executed.
