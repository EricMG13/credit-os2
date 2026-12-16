# Brief: write the IQ slice 5 implementation plan

Role: `mx-architect` (document that leads to app development). You write ONE file:
`/home/user/credit-os2/docs/superpowers/plans/2026-12-14-iq-slice-5.md`. Write no code, no other file. Do not commit.

Base: `origin/main` at `a2f974b923971c94be80009493b5caf36841d349`. Working tree: `/home/user/credit-os2`, branch
`claude/happy-keller-s9wkcx` (the one branch this cloud session may push).

## Read first

- Spec: `docs/superpowers/specs/2026-12-14-iq.md` revision 9. Sections 2 (alert inbox row), 3 (slice 5 opens to Admin only),
  4 (glossary: Alert, Cover), 5 (store rules: `iq.db`, forward-only migrations with backup, account ids, nothing deleted,
  `rev` compare-and-set, refusal carries id/rev/state only; the `alerts`, `monitors`, `covers` rows), 12 (Name a cover row),
  14 (slice 5 row), 16 (gates), 17 (Alerts prior art row), 18 (fact 13), out-of-v1 list in 3 (session wake by a monitor, D523).
- Form to copy: `docs/superpowers/plans/2026-12-14-iq-slice-0.md` (header, Global constraints, Review focus, Answers from the code,
  Plan decisions PD-n, File map, Order, Tasks with Agent / review / Consumes / Produces signatures / tests, Answer key to tests,
  Finish per PR, Not verified). Keep it far shorter: slice 5 has no re-review history. Target 250 to 400 lines.
- Code to cite (open each line you cite, on this checkout): `src/deploy_workflow/accounts/screens.py` (notification table,
  `MAX_NOTIFICATIONS = 500` at :37, `_trim` at :878-891 which DELETEs, `record_evaluation` compare-and-set :798-864, `Evaluator`
  thread in `react_frontend/screens.py:915-1014`), `react_frontend/market_history.py` (RV book snapshot history tables :19-36,
  `instrument_series` :375), `src/deploy_workflow/accounts/watchlists.py:200-250` (folder/file privacy pattern),
  `web/src/clean-sheet/NotificationsDrawer.tsx` (inbox pattern), `.importlinter` (layers; `iq` joins the top layer beside
  `accounts`, as the slice 0 plan's PR 0-2a does).

## Facts you must state (do not soften)

1. The decision sources D594, D686, D1022, D523, P10, P14, P16 (`swarm/grill-answers.md`, `skills-and-workflows.md`) are NOT in
   the repository or on any GitHub branch (searched 2026-12-16). Their meaning is taken only from the spec's words. Say so in the
   header and in `Not verified:`. Where the spec is silent, the plan decisions below are the smallest safe reading and are
   redirectable by the owner.
2. Slices 0, 1a and 2 are built in parallel and are not on `main`. Only slice 0 has a plan (its `iq/store.py` interface).
   Slices 1a and 2 have no plan anywhere; slice 5 uses the spec's section 5 contract for them (`ideas`: owner_id, topic_ids,
   title; `thesis_versions`: idea_id, n, text, issuer list, created_at; states draft, published, archived). Every task that needs
   one is marked "awaits slice N". The branch merges `main` in as they land; never rebase or force-push.
3. Open owner item O-1 (fact 13): which feeds are witnessed live. No feed counts as live until the owner witnesses it on the work
   PC. `LIVE_FEEDS` ships empty, so every thesis line shows "unmonitored" and no monitor can be created in production until then.
   A feed joins `LIVE_FEEDS` only by a PR that cites the owner's witness record (date, feed id, what was seen). No Admin toggle.
4. The existing notification store cannot be reused unchanged: `screens.py:37` caps at 500 and `_trim` deletes. Alerts get their
   own tables, append-only, with a database trigger that aborts any DELETE, and no DELETE statement in the module.
5. Route gaps (cloud session): writers are Claude `mx-feature` (Sonnet 5.5 medium), not Codex (the owner asked for Codex
   implementers; cloud cannot launch Codex). Task review slot A (Sol) has no route here; slot B is `mx-precise` (Opus 5.5 high),
   a same-vendor review under D637, flagged in the PR body. `mx-invariants` (Opus) reviews alert ordering and freshness state.
   Plan review: `mx-advisor` (Opus), same-vendor on this Fable-written plan, flagged. Combined passes 1 and 2 (Astra, Neon) have
   no route: named gaps in the PR body. Mutation runs: as slice 0's Global constraints, in this cloud session.
6. One branch: this session may push only `claude/happy-keller-s9wkcx`, so this session's work is ONE PR (plan + tasks 1 to 3).
   State the PR's changed-line count target (code and tests at most 1,300; the plan file is docs) and that the owner may ask for a
   split into one PR per task on other branches (decision S5-D9 below, reversible).
7. No provider call, no paid run, no live feed in tests. Feed data in tests is a recorded fixture, named `recorded_*` and labelled
   in its docstring as recorded, synthetic, scope "unit test only". No real issuer, person or desk name (use `Example P` etc.).

## Plan decisions to write (number them S5-D1 ...; keep these meanings exactly)

- S5-D1 Where the records live. Spec section 5 puts `monitors`, `alerts`, `covers` in `iq.db`, which slice 0's `iq/store.py`
  makes (version 1) and refuses when it did not make it. Slice 5 must never create or open `iq.db` itself before that store
  exists. So `iq/alerts.py` holds slice 5's schema as text (`SCHEMA`), an `apply_schema(db)` function, and `AlertStore`, which
  takes a connection provider (`Callable[[], AbstractContextManager[sqlite3.Connection]]`) and creates no file. Tests give it a
  scratch SQLite file under `tmp_path` holding only slice 5's schema. The migration step that adds these tables to `iq.db`
  (with the backup of spec section 5) is Task 5, "awaits slices 0 and 1a".
- S5-D2 Feeds (`iq/feeds.py`, pure). `Feed(id, label, stale_after: timedelta, no_data_after: timedelta)`; `Observation(feed_id,
  series, as_of: date, value: str (decimal text, compared as Decimal, never float), observed_at: datetime (UTC, when Credit OS
  read it))`. `LIVE_FEEDS: frozenset[str] = frozenset()`; `FEEDS: Mapping[str, Feed]` registers known deterministic feeds (the
  RV book snapshot history, `rv_book_history`, with `stale_after` 1 day 12 hours... choose and state values: stale after 36 hours,
  no data after 96 hours, covering a weekend; redirectable). `is_live(feed_id, live=LIVE_FEEDS)`. `freshness(latest:
  Observation | None, feed, now) -> "fresh" | "stale" | "no_data"`: none, or age (now - observed_at) beyond `no_data_after`, is
  `no_data`; beyond `stale_after` is `stale`; else `fresh`. Ages compare as timedeltas on aware UTC datetimes; a naive datetime is
  refused (ValueError).
- S5-D3 Thesis lines (D594). A line is `LineRef(idea_id: int, version_n: int, line_no: int)`, `line_no` 1-based over the
  version text's non-empty lines in order (slice 2 owns the text; confirm when it lands: "awaits slice 2"). `line_marks(lines,
  monitors, live)` gives each line `monitored` only when it has an active monitor whose feed is in `live`; every other line is
  `unmonitored`. A monitor whose feed leaves `LIVE_FEEDS` is shown unmonitored and is not evaluated.
- S5-D4 Evaluation (`iq/monitors.py`, pure, deterministic). `Monitor(id, owner_id, line, feed_id, series, op: "above"|"below",
  threshold: str, state: "active"|"ended", rev)`. `MonitorState(rev, last_as_of: date|None, last_value: str|None,
  last_condition: bool|None, freshness: str|None)`. `evaluate(monitor, observations, state, feed, now) -> (tuple[NewAlert, ...],
  MonitorState)`. Rules, in this order:
  (a) `no_data`: when freshness is `no_data` and the state's freshness was not already `no_data`, raise one `no_data` alert
      (value null, freshness `no_data`). Repeated ticks while still `no_data` raise nothing more; the state records `no_data`.
      This is the acceptance case: a feed that stops raises "no data", never silence. A monitor created on a feed that has never
      delivered raises `no_data` on its first evaluation.
  (b) `correction`: an observation whose `as_of` equals the state's `last_as_of` but whose value differs (as Decimal) from
      `last_value` raises one `correction` alert carrying both values, `correction` flag set, whatever the threshold says. Only the
      last evaluated observation is compared; a restatement of an older date is not monitored (stated limit).
  (c) `crossed`: on an observation newer than `last_as_of`, condition = value > threshold (`above`) or value < threshold
      (`below`); equal is not crossed. Raise `crossed` when the condition is true and the previous condition was not true
      (false or None). A correction that turns the condition true raises the `correction` alert only, with the condition stored.
  Every alert carries the feed's freshness at evaluation, `stale` flag true when that freshness is `stale`, the observation's
  `as_of` and `observed_at`, and `raised_at = now`. An ended monitor, or one whose feed is not live, is not evaluated (the caller
  skips it; `evaluate` refuses it with ValueError). Observations for other series or feeds are refused (ValueError), not dropped.
- S5-D5 Alert store (`iq/alerts.py`). Tables `monitors`, `monitor_state`, `alerts`, `covers` with the fields of spec section 5
  plus: `alerts(id INTEGER PRIMARY KEY AUTOINCREMENT, monitor_id, kind CHECK IN (crossed,no_data,correction), value, previous_value,
  observation_as_of, observed_at, freshness CHECK IN (fresh,stale,no_data), stale, correction, raised_at, state CHECK IN
  (new,seen), seen_by, seen_at)`. Triggers: BEFORE DELETE on every slice 5 table aborts; BEFORE UPDATE on `alerts` aborts unless
  only `state`, `seen_by`, `seen_at` change and the change is new -> seen. Every actor/owner column is `accounts.id`.
  `record_evaluation(monitor_id, expected_rev, new_state, alerts, now) -> bool`: one write transaction; False and nothing written
  when the monitor is ended or `monitor_state.rev` differs (another evaluator recorded first), as `screens.record_evaluation`
  does; alerts get ids in the order given. Reads: `alerts_for(monitor_ids)` newest first (id descending), no limit, no trim.
  `mark_seen(actor_id, alert_ids, allowed_monitor_ids, now) -> int` changes only `new` alerts of allowed monitors.
  `add_monitor(..., live)` refuses a feed not in `live` (`Unmonitorable`), `end_monitor(id, rev, actor_id, now)` compare-and-set
  (`RevisionConflict` with id, rev, state only). Nothing deleted, ever.
- S5-D6 Covers (D1022, P14; `iq/covers.py`, pure rules + store methods in `iq/alerts.py`). A cover is `(owner_id, cover_id,
  topic_ids, starts, ends, set_by, state active|ended, rev)`. Rules: the owner names a cover for topics among their own ideas'
  topics; an Admin names one for an analyst already away, read as: an Admin-set cover must start at or before the moment it is
  set (`starts <= now`). `cover_id != owner_id`; `ends > starts`; the cover account is an Analyst or Admin and not disabled; a
  Reader never covers. Active when state active and `starts <= now < ends`. While active the cover sees the alerts of the owner's
  monitors whose idea's topics meet the cover's topics, and may mark them seen (`seen_by` is the cover's own id). The cover may
  not create or end the owner's monitors, publish, sign or withdraw in the owner's name: no route accepts a cover as the owner.
  `visible_monitor_ids(viewer, monitors, covers, idea_topics, now)` is the one visibility function. `idea_topics` comes from
  slice 2's `ideas.topic_ids` ("awaits slice 2"); tests pass it as a mapping.
- S5-D7 Morning list (P16; `iq/morning.py`, pure). The smallest reading: for a viewer, every alert in state `new` they may see
  (own and active-cover), plus every active monitor they may see whose feed's current freshness is `stale` or `no_data`. No time
  window, so nothing is hidden by a cutoff. Order: `no_data` first, then `correction`, then `crossed`; within a kind, newest
  `raised_at` first, then alert id descending. Feed rows follow alerts, `no_data` before `stale`, then monitor id. In-app only:
  nothing is sent outside the application (as screens). Redirectable by the owner (P16 not readable).
- S5-D8 What slice 5 adds to no other place: no call from the publisher, the scheduler or the serve loop in this PR; no session
  wake, no model call (D523). The evaluator thread (copy of `react_frontend/screens.py` `Evaluator`) is Task 6, awaits slices 0, 1a.
- S5-D9 One PR from the one branch (fact 6).

## Tasks to write (each with Agent, review slots, mx-invariants yes/no, mx-adversary yes/no, Consumes, Produces signatures,
the failing tests named with what each asserts, and the answer-key rows)

- Task 0: pre-flight `rg` checks on the tip (screens.py :37 and `_trim`; market_history tables; `.importlinter` layer line with
  `accounts`; whether `src/deploy_workflow/iq/` exists on main yet - if slice 0 landed, rebase nothing: merge main and adapt).
- Task 1 (buildable now): `iq/__init__.py`, `iq/feeds.py`, `iq/monitors.py` (S5-D2, D3, D4), `tests/test_iq_feeds.py`,
  `tests/test_iq_monitors.py`, `tests/test_iq_monitors_properties.py` (Hypothesis is a dev dependency? check `pyproject.toml`;
  if not, plain parametrised cases), `.importlinter` (`iq` in the top layer). mx-invariants: yes (freshness state transitions).
- Task 2 (buildable now): `iq/alerts.py` (S5-D1, D5, store half of D6), `tests/test_iq_alerts_store.py`. mx-invariants: yes
  (compare-and-set of evaluation, alert ordering, two evaluators). mx-adversary: yes (store, trust boundary of who sees alerts).
- Task 3 (buildable now): `iq/covers.py`, `iq/morning.py`, `tests/test_iq_covers.py`, `tests/test_iq_morning.py` (S5-D6, D7).
  mx-adversary: yes (who sees what).
- Task 4 (buildable now, not in this session's PR unless size allows): RV book history feed adapter in `react_frontend/iq_feeds.py`
  reading `market_history` instrument rows into `Observation`s, with a recorded snapshot fixture.
- Task 5 (awaits slices 0 and 1a): migration step adding slice 5's tables to `iq.db` with the backup of section 5.
- Task 6 (awaits 0, 1a): evaluator thread and routes (Admin only until slice 6; `iq_unavailable` when IQ is off), 409 codes.
- Task 7 (awaits 1a, 2): web: alert inbox on the `NotificationsDrawer` pattern with feed freshness, stale and correction marks;
  thesis line marks (monitored / unmonitored); cover form; morning list; browser proof with Impeccable; fidelity record.
- Task 8 (awaits O-1): adding the first witnessed feed to `LIVE_FEEDS`, citing the owner's record.
- Ruling `docs/rulings/2026-12-16-iq-monitors-alerts.md`: written with Task 7 or at the owner's word; not in this PR.

## Answer key (write these as the frozen rows, A1..; values by hand from the rules, not from code)

At least: A1 a feed that delivered at T0 then stops: at T0+97h `evaluate` raises exactly one `no_data` alert; at T0+120h nothing
more; when an observation arrives at T0+121h evaluation resumes. A2 a monitor on a feed that never delivered raises `no_data` on its
first evaluation. A3 `above 5.0`: values 4.9, 5.0, 5.1 on three new dates raise one `crossed` (at 5.1); then 5.2 raises nothing;
then 4.0 then 6.0 raises a second `crossed`. A4 `below`: mirror. A5 correction: last 5.1 on D, a new read of D says 5.3: one
`correction` alert, previous 5.1, value 5.3. A6 stale: an observation 40 hours old crossing raises `crossed` with `stale` true and
freshness `stale`. A7 601 alerts recorded for one monitor are all read back, newest first; a DELETE on `alerts` raises. A8 two
evaluators read rev 3; the first records, the second gets False and writes nothing. A9 `line_marks` with `LIVE_FEEDS` empty: every
line `unmonitored`; `add_monitor` refuses. A10 cover: owner O, cover C, topics {1}, active window; C sees O's alerts on an idea
with topics {1,2}, not on an idea with topics {3}; after `ends` C sees none; C marks one seen, `seen_by` is C. A11 an Admin cover
with `starts` after now is refused; a Reader as cover refused; `cover_id == owner_id` refused. A12 morning list ordering as S5-D7.

## Rules for every brief and review (state them in Global constraints)

No stub or fake value standing in for real behaviour; no catch-all hiding a failure unless documented and logged; the answer key
is not edited by the implementer; every report ends with `Not verified:`; a code fix starts with a test that fails for the
reported cause; targeted tests only (`timeout 300`); `uv run python tools/quality_gate.py` and `--checks security`; no `assert`
in `src/`; no new dependency; Decimal, never float, for values.

End the plan with a `Not verified:` paragraph. Report back: the file path, its line count, and anything in this brief you found
false in the code (with the line), plus your own `Not verified:` line.
