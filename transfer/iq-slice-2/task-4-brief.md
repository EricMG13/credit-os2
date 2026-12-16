# Task 4 brief (PR 2-4): IQ ideas and thesis versions with compare-and-set (D1175) — `iq/thesis.py`

Writer: `mx-feature` (route gap: the owner's Codex writer route cannot launch in a cloud session; this is the writer route's
`claude-sonnet-5-5` fallback). Reviews: slot A no route here (named gap); slot B `mx-precise`; `mx-invariants` yes
(compare-and-set depends on interleaving). Mutation on `iq/thesis.py` (spec section 16 lists compare-and-set).

Repository: the git worktree you were given (a copy of `/home/user/credit-os2` at the coordinator's branch tip). Spec:
`docs/superpowers/specs/2026-12-14-iq.md` revision 9: section 4 (Idea, Thesis version), section 5 (the rules above the table:
nothing is deleted, `rev` rises on every write, a write names the `rev` it read and a mismatch is refused carrying the row's id,
current `rev` and state and nothing else; and the `ideas`, `thesis_versions` row, line 199), D1175 (thesis compare-and-set built
in slice 2, line 1190), D687 (account ids, never names). Plan: `docs/superpowers/plans/2026-12-14-iq-slice-2.md` if present
(Task 4, PD-13). Where the plan's PD-13 names an `idea_topics` table, this brief replaces it: topic ids are a JSON column on the
idea, because replacing a set of rows would delete rows and nothing is deleted (D1008). This brief is complete.

Why a module on a caller's connection: the store file `iq.db` and its migration step belong to slices 0 and 1a, which are not
on `origin/main`. This module holds the DDL their migration will run once and the writes, each run inside the caller's
`BEGIN IMMEDIATE` transaction (the pattern of `src/deploy_workflow/accounts/watchlists.py`, `_write`). It opens no file itself.

Standing rules: no stub or fake value stands in for real behaviour; no catch-all hides a failure unless documented and logged;
the answer key (the expected values below and the spec's rules quoted above) is not yours to edit, and you do not weaken an
assertion to get green; a code fix starts with a test that fails for the reported cause; no `assert` in `src/`; no real name;
no provider call; loops in concurrency tests capped (at most 100 rounds, 2 threads). Do not touch any file not listed.

## Files

- `src/deploy_workflow/iq/__init__.py`: create it EMPTY (zero bytes) if absent.
- `.importlinter`: in contract `deploy-workflow-layers`, the first `layers` line, insert ` : iq` immediately after `accounts`
  (`... : reference_fetch : accounts : iq : market_file : ...`), if not already there. Nothing else in that file.
- `src/deploy_workflow/iq/thesis.py` (new), `tests/test_iq_thesis.py` (new).

## Produces

```python
STATES = ("draft", "published", "archived")
class Forbidden(PermissionError): ...
class RevisionConflict(ValueError):     # attributes .idea_id, .rev (current), .state (current); str() names only those
class InvalidTransition(ValueError): ...
class NoVersion(ValueError): ...
class InvalidValue(ValueError): ...      # a limit or character rule broken; the message names the field, never its text
@dataclass(frozen=True)
class Idea: id: int; owner_id: int; title: str; topic_ids: tuple[int, ...]; state: str; rev: int; created_at: str; updated_at: str
@dataclass(frozen=True)
class ThesisVersion: idea_id: int; n: int; text: str; issuers: tuple[str, ...]; created_at: str
def create_tables(db: sqlite3.Connection) -> None
def create_idea(db: sqlite3.Connection, *, owner_id: int, title: str, topic_ids: Sequence[int], now: datetime) -> Idea
def add_version(db, idea_id: int, *, rev: int, actor_id: int, text: str, issuers: Sequence[str], now: datetime) -> tuple[Idea, ThesisVersion]
def set_title(db, idea_id: int, *, rev: int, actor_id: int, title: str, now: datetime) -> Idea
def set_topics(db, idea_id: int, *, rev: int, actor_id: int, topic_ids: Sequence[int], now: datetime) -> Idea
def publish(db, idea_id: int, *, rev: int, actor_id: int, now: datetime) -> Idea
def archive(db, idea_id: int, *, rev: int, actor_id: int, now: datetime) -> Idea
def idea(db: sqlite3.Connection, idea_id: int) -> Idea              # LookupError for an unknown id
def versions(db: sqlite3.Connection, idea_id: int) -> tuple[ThesisVersion, ...]   # n ascending; LookupError for an unknown idea
```

## Rules

- Schema (`create_tables`, plain `CREATE TABLE`, run once by the future migration): `ideas` (`id INTEGER PRIMARY KEY
  AUTOINCREMENT`, `owner_id INTEGER NOT NULL`, `title TEXT NOT NULL`, `topic_ids TEXT NOT NULL` (a JSON list of integers),
  `state TEXT NOT NULL CHECK (state IN ('draft','published','archived'))`, `rev INTEGER NOT NULL CHECK (rev >= 1)`,
  `created_at TEXT NOT NULL`, `updated_at TEXT NOT NULL`); `thesis_versions` (`idea_id INTEGER NOT NULL REFERENCES ideas(id)`,
  `n INTEGER NOT NULL CHECK (n >= 1)`, `text TEXT NOT NULL`, `issuers TEXT NOT NULL` (a JSON list of strings), `created_at TEXT
  NOT NULL`, `PRIMARY KEY (idea_id, n)`). No other table. Times are `accounts.store.utc_text(now)`.
- Every write function first checks `db.in_transaction` is true, else `ValueError` ("run inside the caller's BEGIN IMMEDIATE
  transaction"). `create_idea` makes rev 1, state draft, `created_at == updated_at`.
- Every other write, in this order: the idea exists (else `LookupError`); `actor_id == owner_id` (else `Forbidden`, nothing
  written); `rev` equals the stored `rev` (else `RevisionConflict(idea_id, <current rev>, <current state>)`, nothing written);
  the state allows it (else `InvalidTransition`); the values pass their limits (else `InvalidValue`); then one `UPDATE ideas` that
  sets `rev = rev + 1` and `updated_at`, with `WHERE id = ? AND rev = ?` (the named rev), checking one row changed; plus, for
  `add_version`, one `INSERT` into `thesis_versions` with `n` one more than the idea's highest (1 for the first).
- Transitions: draft -> published (`publish`, which needs at least one version, else `NoVersion`); draft -> archived and
  published -> archived (`archive`); published -> published and every write on an archived idea (`add_version`, `set_title`,
  `set_topics`, `publish`, `archive`) -> `InvalidTransition`. `add_version`, `set_title` and `set_topics` are allowed in draft
  and published.
- Limits: `title` 1 to 200 characters after `strip()`, stored stripped; version `text` 1 to 20,000 characters after `strip()`,
  stored as given (not stripped inside); `issuers` 1 to 50 strings, each non-empty after `strip()`, unique, stored in the order
  given; `topic_ids` 1 to 50 integers (`bool` refused), each >= 1, unique, stored in the order given. A title or text holding a
  character whose `unicodedata.category` is Cc (other than line feed `\n`), Cf or Cs is `InvalidValue` (the rule of
  `src/deploy_workflow/accounts/store.py:32`); issuers follow the title rule.
- No statement in the module deletes a row of any table or updates `thesis_versions`. Nothing reads or writes any table but these
  two. `RevisionConflict` and `InvalidValue` never carry a title, text or issuer in `str()` or attributes.

## Tests (write first; see them fail with ModuleNotFoundError; then implement)

A helper in the test file opens a file database in `tmp_path` with `isolation_level=None`, WAL, `create_tables`, and a
`write(db)` context manager that runs `BEGIN IMMEDIATE` and commits or rolls back, as `watchlists._write` does. `NOW` is a fixed
aware UTC datetime. Owner id 1, other account id 2. Expected values, by hand from the rules:

- `test_create_idea`: rev 1, state "draft", title stored stripped, topic ids as given, `versions()` empty.
- `test_add_version_numbers_and_revs`: with rev 1 -> version n 1, idea rev 2; with rev 2 -> n 2, rev 3; `versions()` returns
  n 1 then n 2 with their texts and issuers.
- `test_stale_rev_is_refused_and_writes_nothing`: add_version with rev 1 after rev became 2 -> `RevisionConflict` with
  `.idea_id`, `.rev == 2`, `.state == "draft"`; the `ideas` row and the `thesis_versions` rows are equal before and after.
- `test_conflict_holds_no_text`: a title "Confidential title words" and a version text "secret thesis words": neither phrase is
  in `str(error)`, `repr(error)` or any attribute value of a `RevisionConflict` or an `InvalidValue`.
- `test_only_the_owner_writes`: each write as account 2 -> `Forbidden`; nothing changed.
- `test_publish_needs_a_version`: publish on a draft with no version -> `NoVersion`; after one version -> state "published",
  rev up by one.
- `test_transitions`: archive from draft and from published -> "archived"; publish from published -> `InvalidTransition`; every
  write on an archived idea -> `InvalidTransition`; set_title and set_topics allowed in draft and published.
- `test_check_order`: an unknown idea id -> `LookupError` (even with a stale rev); a non-owner with a stale rev -> `Forbidden`;
  the owner with a stale rev on an archived idea -> `RevisionConflict`, not `InvalidTransition`; the owner with the current rev
  and an invalid title -> `InvalidValue`.
- `test_two_writers_one_wins` (at most 100 rounds, two threads, two connections, a `threading.Barrier`): both add a version
  naming the same rev -> in every round exactly one returns and the other raises `RevisionConflict`; never both, never
  `sqlite3.OperationalError`; version numbers have no gap and no repeat.
- `test_nothing_is_deleted_and_versions_never_change`: across a sequence of every write, row counts of both tables never fall and
  every `thesis_versions` row is equal, column for column, before and after each later write.
- `test_write_outside_a_transaction`: each write function with `db.in_transaction` false -> `ValueError`; nothing written.
- `test_limits_at_the_edge`: title of 200 characters accepted, 201 refused, "" and "   " refused; text of 20,000 accepted, 20,001
  refused; 50 issuers accepted, 51 refused, a duplicate refused, "" refused; 50 topic ids accepted, 51 refused, 0 refused, a
  duplicate refused, `True` refused; a title with "\x00", "\u200b" (Cf) or a lone surrogate refused; a version text with "\n"
  accepted and with "\t" refused.
- `test_no_delete_and_no_version_update_in_sql`: the module's source holds no `DELETE` and no `UPDATE thesis_versions`
  (case-insensitive search of the file text).
- `test_unknown_idea_reads`: `idea(db, 999)` and `versions(db, 999)` -> `LookupError`.

## Mutation (after green)

In a scratch copy (`cp -a` of the worktree into the scratchpad, then `uv sync --frozen` there), replace the `[tool.mutmut]` table
of the copy's `pyproject.toml` with `source_paths = ["src/deploy_workflow"]`, `only_mutate = ["src/deploy_workflow/iq/thesis.py"]`,
`pytest_add_cli_args_test_selection = ["tests/test_iq_thesis.py"]` and the committed `also_copy` list; run `timeout 1800 uv run
mutmut run` then `uv run mutmut results`. Nothing from the copy is committed. Zero mutants is a failed gate. Kill survivors that
show a real gap with tests; report every remaining survivor with a reason.

## Commands (run each, report command and exit code; they must exit 0)

```bash
timeout 300 uv run pytest tests/test_iq_thesis.py -q
uv run lint-imports
uv run python tools/quality_gate.py
uv run python tools/quality_gate.py --checks security
```

If the security check needs a network host that is refused, report the exact refusal; do not work around it.

## Done

The tests pass, the commands exit 0, mutation reported, one commit (or two: code, then mutation-killing tests) on your worktree's
branch with message `feat(iq): slice 2 ideas and thesis versions with compare-and-set (D1175)` and:

```
Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_013FcaELxPfEXZ4cjhm4qsas
```

Do not push. Report: commit SHA(s), `git diff --stat` against your starting commit, each command with its exit code, the mutation
configuration, mutants made, killed, and each survivor with its reason; anything in this brief you could not do as written and
why; end with `Not verified:`.
