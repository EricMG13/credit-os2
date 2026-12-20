# Spec: one shared installer for IQ table families, `iq/install.py` (D1481)

**Date:** 2026-12-18. **Author:** `mx-architect`. **Base:** `origin/iq/all` at `ca432ea71`; every `path:line` below was opened on that commit.
**Status:** draft, revision 2 (fix round 1). It applies the plan review's findings M2 to M5, M7 and L1 to L6 (`mx-advisor`; no High) and records five controller rulings (section 8); the batched review's eight Lows are applied on top. Awaiting the owner's approval. Nothing here is built.
**Implements:** D1481 (the owner decided it on 2026-12-18 in the coordinator's chat; this spec is the decision's written record): "One shared iq/install.py (named backup, create, version in meta, check scoped to its own tables); chat store switched to it; slice 1a builds it first."
**Carries out:** the sentence of the IQ spec, section 5 (`2026-12-14-iq.md:186-187`): "Migrations are forward-only. Before a migration runs, the store is copied and the copy verified." This spec covers additive table families only (IN-7).
**Plans:** no plan file is edited here. Section 6 gives the task blocks the slice 1a plan owner pastes in; section 7 says what later slices supply.

## 1. Outcome

`iq.db` holds slice 0's tables and, beside them, table families that later slices add: chat (slice 1a, installed today), the slice 1b tables, the thesis tables and slice 5's monitors and alerts. Today only chat has an installer, and it is written for chat alone: the backup name is a constant, and its check refuses any trigger or view anywhere in the file (F3). Slices 1b and 5 create triggers on their own tables (F5), so the first of them to install would make `ChatStore` refuse the file as `not_this_build`, and IQ would go off.

After this spec there is one module, `src/deploy_workflow/iq/install.py`, that installs or accepts one family at a time. It makes a named, verified backup; creates the family's objects and writes its two `meta` keys in one transaction; and its check looks at the family's own objects and keys. `ChatStore` and `chat_backup.verified_copy` become thin calls into it, with every chat constant byte-identical, so files already installed are accepted.

Nothing analyst-visible changes. No provider call, no paid run.

## 2. Facts read at `ca432ea71`

| # | Fact | Where |
| :--- | :--- | :--- |
| F1 | The backup code is general except for one constant: `BACKUP = "iq.db.before-chat-1"` is used for the target (`live.with_name(BACKUP)`) and for the staged file's prefix (`.{BACKUP}-`, suffix `.tmp`). `table_digests` fingerprints `sqlite_master`, and per table its foreign key list and its rows in primary-key order (`sqlite_sequence` by name and seq). `_verify` requires a separate regular file, private (`0o077` clear), no sidecar, a rollback-mode SQLite header, a read-write open that is truly writable, `integrity_check` "ok", journal mode `delete`, digests equal to the live file's. | `iq/chat_backup.py:18, 59-70, 114-136, 165-194, 197-217` |
| F2 | An existing backup is verified against the live file and kept; one that differs is `CopyFailed`, never overwritten. `CopyFailed` is a `StoreError`, not a `StoreRefused`. A failure is logged once at WARNING with the exception type and a code, no path. | `iq/chat_backup.py:23-24, 204-216` |
| F3 | `ChatStore._installed` puts in scope every row whose name is a chat name, every row whose `tbl_name` is a chat table, and every trigger and every view in the file (`kind in ("trigger", "view")`). The expected rows are built at import by running the DDL on an in-memory database. | `iq/chat_store.py:22-32, 35-59` |
| F4 | `ChatStore.__init__` checks on a first connection (read-only beside a `-wal`, `-shm` or `-journal`, `NO_CKPT_ON_CLOSE` set), then `_install` opens a second one, `BEGIN IMMEDIATE`, rechecks, calls `chat_backup.verified_copy(self._path)`, runs each DDL statement by `db.execute`, and writes both keys by one `db.executemany("INSERT INTO meta ...")`. `_db` runs slice 0's folder and privacy checks. A `sqlite3.Error` during the install becomes a plain `StoreError` with no log line. | `iq/chat_store.py:65-120` |
| F5 | Chat: `CHAT_VERSION = "1"`, 16 statements (12 tables, 4 named indexes, no trigger), `DDL_SHA256` is the sha256 of `"\n".join(DDL)` and equals `ff118d2715b25c229a4202f49efc71c3a8d949b428e70a4e1683fd3bc00e829b`. Slice 5: 29 statements (7 tables, 1 index, 21 triggers, every trigger on one of its own tables). Slice 1b: 41 statements (8 tables, 1 index, 32 triggers, likewise). Thesis: two `CREATE TABLE` statements written inline in `create_tables`, no constant. None of `alerts_schema.create_tables`, `schema_1b.create_all`, `thesis.create_tables` has a caller. | `iq/chat_schema.py:5, 15, 198`; `iq/alerts_schema.py:23-325`; `iq/schema_1b.py:7-299`; `iq/thesis.py:63-88` |
| F6 | Slice 0: `FILE = "iq.db"`, `SCHEMA_VERSION = 1`, keys `schema_version` and `schema_hash`; `_verify` returns `False` for a file with no `meta` table and raises `StoreRefused` `unknown_version` or `not_this_build`. Reasons are `not_this_build`, `unknown_version`, `not_private`, `cannot_open`. | `iq/store.py:17-18, 56-65, 163-177` |
| F7 | PD-1a-51 fixes the order this spec copies; PD-1a-32 says a failed copy or install is a plain `StoreError`, start-up stops, nothing is retried. | slice 1a plan `:108, :127` |
| F8 | Slice 5's tables use `AUTOINCREMENT`, so its DDL run alone also creates SQLite's own `sqlite_sequence` table; `iq.db` already has that table from slice 0's `inputs`. | `iq/alerts_schema.py:25`; `iq/store.py:34` |
| F9 | The existing chat tests reach these names: `chat_backup.verified_copy` (patched as a module attribute in five `ChatStore` tests, `tests/test_iq_chat_store.py:159, 179, 216, 414, 457`, two of which assert it is called once with the live path, `:161` and `:422`), `chat_backup.BACKUP`, `CopyFailed`, `table_digests`, `_verify`, `_read_write`, `_identifier`, `_require_writable`, `chat_backup.platform_io.fsync_directory`, `chat_backup.sqlite3.connect`, `chat_store._CHAT_SCHEMA`; and they patch `sqlite3.connect`, `os.link`, `os.fsync` and `Path.unlink` globally. One test fails the install at the statement starting `CREATE TABLE iq_settings`, another after the `executemany` starting `INSERT INTO meta`. | `tests/test_iq_chat_backup.py`, `tests/test_iq_chat_store.py` |
| F10 | Two existing chat cases require a refusal for an object that is not on a chat table: a trigger on `meta` planted before the install (refused before any backup), and a view over slice 0's `inputs`. | `tests/test_iq_chat_store.py:320-347` |
| F11 | Start-up opens the IQ store in `_open_iq`: `Store(accounts)` inside a `try` whose `except` takes `StoreRefused` and nothing else, and turns it into `Off(reason)`. That is D1207's catch; a plain `StoreError` leaves it. `ChatStore` has no caller in `src/` or `react_frontend/`. | `react_frontend/__init__.py:1565-1574` |
| F12 | Slice 0's file is in WAL mode, and the installer's connections never checkpoint on close. Seen with the base's `Store` and `ChatStore` on scratch folders (a scratch script, SQLite 3.53.1): an open that writes nothing, accepted or refused, leaves `iq.db-shm` and leaves `iq.db-wal` with the bytes it had, or at 0 bytes if there was none; a committed install sits in `iq.db-wal` and the bytes of `iq.db` itself do not change until a later checkpoint; with an outside connection holding `BEGIN IMMEDIATE` and every timeout forced to 0, `ChatStore` raises the plain `StoreError` and SQLite's error name is `SQLITE_BUSY`. | scratch run, not a repository test |

An in-memory probe on the base's real DDL (chat, slice 5, slice 1b together with a stand-in `meta`, an unknown table and a trigger on it) confirmed that IN-3's rule accepts each family beside the others, and refuses on a `meta` trigger and on a view. It was a scratch script, not a test of this repository.

## 3. Reuse search

Done by the controller and recorded here as reported; the author ran none of it.

- This repository: `chat_backup.verified_copy` and `ChatStore._install` already implement the named verified backup, the `BEGIN IMMEDIATE` recheck and the version and sha256 `meta` keys for one family. Decision: repurpose them into `iq/install.py`, parameterised by family.
- Public GitHub (`gh api search/code` "sqlite backup schema_version BEGIN IMMEDIATE language:python"; "sqlite3 additive migration verified backup schema hash meta table"; `search/repositories` "sqlite schema migration backup python"): only small personal projects (one MIT "sqlite-rehearsal", 0 stars); none matches the per-family, lock-held verified-backup contract. Decision: no external code.
- The owner's other repositories: not searched (cloud scope is this repository).

## 4. Decisions

### IN-1 Public surface: one frozen `Family`, one entry point taking a folder

```python
# src/deploy_workflow/iq/install.py
@dataclass(frozen=True, eq=False)
class Family:
    name: str                  # "chat"; ^[a-z][a-z0-9]*$
    version: int               # 1 or more; stored in meta as str(version)
    ddl: tuple[str, ...]       # one statement each, in execution order; the text the hash is taken over
    # Derived once when the family is built; never passed in. Each is field(init=False),
    # set in __post_init__ through object.__setattr__:
    backup: str                # f"{store.FILE}.before-{name}-{version}"    "iq.db.before-chat-1"
    version_key: str           # f"{name}_schema_version"                   "chat_schema_version"
    hash_key: str              # f"{name}_schema_sha256"                    "chat_schema_sha256"
    sha256: str                # hashlib.sha256("\n".join(ddl).encode()).hexdigest()
    schema: Mapping[tuple[str, str], tuple[str, str | None]]   # (type, name) -> (tbl_name, sql)
    tables: frozenset[str]     # the names of schema's rows of type "table"
    names: frozenset[str]      # every name in schema

class CopyFailed(StoreError): ...                                   # moved from chat_backup; never a StoreRefused
def table_digests(db: sqlite3.Connection) -> dict[str, str]         # moved unchanged
def verified_copy(live: Path, backup_name: str) -> Path             # the body of chat_backup.verified_copy, the name an argument
def connect(path: Path, mode: Literal["ro", "rw"] = "rw", *, preserve_wal: bool = False) -> AbstractContextManager[sqlite3.Connection]
def installed(db: sqlite3.Connection, live: Path, family: Family) -> bool   # the check: True accepted, False not installed; StoreRefused
def ensure(folder: Path, family: Family, *, copy: Callable[[Path], Path] | None = None) -> None
```

- **How the class is declared.** `@dataclass(frozen=True, eq=False)`. `name`, `version` and `ddl` are the only constructor arguments; the seven derived fields are `field(init=False)` and are set once in `__post_init__` through `object.__setattr__`, the only way a frozen dataclass can set its own fields. `eq=False` keeps identity equality and identity hashing: with the default `eq=True` a frozen dataclass gets a generated `__hash__` over its fields, and hashing `schema`, a `Mapping`, would raise. A family is a module constant, so identity is the right comparison.
- **One name gives the backup file, both keys and the log word.** The brief lists them as separate fields; they are derived so two of them can never disagree and two families can never share a backup file or a key (two names give two files and two key pairs). Chat's values come out byte-identical (IN-6).
- **The object names are read from the DDL, not typed beside it.** `schema` is what SQLite stores after the family's statements run alone on an empty in-memory database: the tables, the named indexes, the automatic indexes of `PRIMARY KEY` and `UNIQUE` constraints, and the triggers. This is what chat does today (F3). Rows of type `table` whose name starts with `sqlite_` are SQLite's own (`sqlite_sequence`, F8) and are left out, there and in the file.
- **A family that cannot be checked cannot be built.** Building raises `ValueError` (a programming error, at import of the module that defines the family) when: the name or version is out of form; `ddl` is empty; a statement, leading whitespace removed, does not start with `CREATE TABLE `, `CREATE INDEX `, `CREATE UNIQUE INDEX ` or `CREATE TRIGGER ` (so no view, no data statement, no drop); the statements do not run alone on an empty database (which rules out an index or a trigger on `meta` or on another family's table, and a family with no table, since an index or a trigger needs one); a resulting name is not lower case; or a resulting name is a name of slice 0's schema (`meta`, `topics`, `topic_moves`, `inputs`, `run_marks`, `inputs_by_topic`, `one_review`, `one_run_mark` and their automatic indexes). Slice 0's names are read once, at import of `install`, by running `store._SCHEMA` on an in-memory database; they are not typed into `install.py`. Without this rule such a family would build and then be refused on every file.
- **Families are built at import, and `ensure` opens no in-memory database.** The chat tests trace every statement during an open and fail on any `CREATE` (F9).
- **`ensure` takes the folder, not a connection.** (a) The installer has to own both connections: the first is opened read-only beside a journal and never checkpoints on close, which is what lets a refusal leave the file as it was; the second must issue `BEGIN IMMEDIATE` itself, before any statement. A caller's connection may already be inside a transaction with writes the backup's separate reader cannot see, and then the backup would not be the file as it was. (b) The backup needs the path in any case. (c) The folder and privacy checks and the error mapping are then the same for every family. (d) It is how `ChatStore(folder)` opens today (F4), so the switch-over is a move. `ensure` is called when a store is opened, never inside a transaction on the same file (it would wait on its caller's lock until the timeout).
- **`connect`** is `ChatStore._db` moved unchanged (`chat_store.py:98-120`): slice 0's folder check, the symlink and `is_file` refusals, the privacy check, `OSError` as `cannot_open`, URI mode, a 30 second timeout, `NO_CKPT_ON_CLOSE` when asked, `sqlite3.Row`, `foreign_keys = ON`.
- **`installed`** is the check of IN-3 and IN-4 on a connection the caller has opened through `connect` and on which it has begun a transaction. It writes nothing. `ensure` calls it at steps 1 and 4. It is public so that the check can land and be tested before the order exists (section 6, Task 49a); it installs nothing, and `ensure` stays the one entry point that does.
- **`copy`** exists for one caller (controller ruling R-Q3, D1500). Five chat-store tests patch `chat_backup.verified_copy`, and two of them assert the install calls it once with the live path (F9), so `ChatStore` passes it. No other caller passes `copy`; a test holds that (section 6, Task 50). It is called once, with the live path, after the recheck and before any DDL, while the lock is held. Its result must be the family's backup path and that path must be a regular file, or `ensure` raises `CopyFailed` and installs nothing. Left out, the step is `verified_copy(live, family.backup)`, looked up in `install` when it is called.
- **What `install.py` consumes from slice 0 is a contract.** Public: `store.FILE`, `store.StoreRefused`, `accounts.store.StoreError`. Private, read and never edited: `store._verify` (called inside a read transaction, sometimes on a read-only connection, so it must stay free of side effects), `store._check_folder`, `store._check_private`, `store._OPEN_ERRORS`, `store._SCHEMA` (for the names above) and `accounts.store._IS_WINDOWS`. A change to the meaning of any of them is a change to `install.py`; section 7 binds slice 3's store migration to this. **Two functions are named `_verify`.** `install.py` holds its own, moved from `chat_backup.py`: `_verify(path, live, expected)`, which checks a backup file. Slice 0's is `store._verify(db, path)`, which checks the live store. `install.py` imports the module (`from deploy_workflow.iq import store`) and always writes slice 0's as `store._verify`; it never writes `from deploy_workflow.iq.store import _verify`, which would replace its own function of that name. The same holds for `store._check_private` beside `accounts.store._check_private`. In this spec an unqualified `_verify` is the backup's and `store._verify` is slice 0's.
- `install.py` reaches `sqlite3.connect`, `os.link`, `os.fsync`, `tempfile.mkstemp` and `platform_io.fsync_directory` through their modules at call time, as `chat_backup.py` does, because the chat tests patch them there (F9).

### IN-2 Order (PD-1a-51, unchanged)

`ensure(folder, family)`, with `live = folder / store.FILE`:

1. **Fast path.** Open `live` through `connect` with `preserve_wal=True`, read-only if a `-wal`, `-shm` or `-journal` sits beside it and read-write otherwise; `BEGIN`; run the check of IN-3 and IN-4. Accepted: return. Nothing is written, no `BEGIN IMMEDIATE` is issued, and the backup file is not opened or required. Refused: IN-4. Not installed: close this connection and go on.
2. Open `live` read-write through `connect` with `preserve_wal=True`.
3. `BEGIN IMMEDIATE`.
4. **Recheck** on this connection. Accepted (another opener installed meanwhile): return, no second backup. Refused: IN-4.
5. **Backup**, while the write lock is held and this connection has written nothing: `verified_copy(live, family.backup)`. It opens the live file through separate read-only connections only and takes no write lock. A new backup is `sqlite3`'s `backup` into a staged file that `mkstemp` makes `O_EXCL` at `0o600` in the same folder, set to journal mode `DELETE`, then verified (F1: `integrity_check`, and a content digest per table equal to the live file's read in one transaction, foreign key lists and `sqlite_sequence` included), synced, hard-linked to the backup name (the link fails if the name exists), the folder synced, the staged file removed. An existing backup is verified the same way against the live file and kept. The backup is of the whole file; only the check is scoped.
6. **Create**, in the same transaction: each statement of `family.ddl` by `db.execute(statement)`, in order, the text unchanged; then one `db.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", ...)` with `(version_key, str(version))` and `(hash_key, sha256)`.
7. Commit.

A slice 0 write, or another family's install, attempted during steps 3 to 7 waits for the lock and lands after the commit.

Errors. `StoreRefused` and `CopyFailed` pass through unchanged. A `sqlite3.Error` in step 1 whose primary code is in `store._OPEN_ERRORS` is `StoreRefused("cannot_open")`; any other `sqlite3.Error` in step 1 is a plain `StoreError("The IQ store could not be inspected.")`; a `sqlite3.Error` in steps 2 to 7 is a plain `StoreError(f"The IQ {name} schema could not be installed.")`, the transaction rolled back. These are today's (F4) with the family name in place of "chat". **One addition:** each of the two plain-`StoreError` translations logs one WARNING holding the family name, the exception's type and `getattr(error, "sqlite_errorname", None)`, taken as `chat_backup.py:213` takes it (an error that carries no name logs `None`), and no path, file name, SQL or message text. Today those two drop the cause with no log line, which the standing rule on hidden failures does not allow. No other `except` is added, and none catches more than `sqlite3.Error` or `OSError`.

### IN-3 What a family's check looks at

The check reads, in one transaction, the family's two `meta` keys and the rows `(type, name, tbl_name, sql)` of `main.sqlite_master`. A row is **in the family's scope** when any of these holds:

- (a) its `name`, lower-cased, is in `family.names`: a family object, or a foreign object sitting on a family name;
- (b) its `tbl_name`, lower-cased, is in `family.tables`: any index or trigger on a family table, the family's own or an extra one;
- (c) it is a trigger whose `tbl_name` is `meta`;
- (d) it is a view.

Every other row is out of scope and is never read into the verdict: slice 0's tables and indexes, another family's tables, indexes and triggers, an unknown table with its indexes and triggers, SQLite's own tables. Of `meta` the check reads exactly `family.version_key` and `family.hash_key`; any other key, another family's or one that shares the prefix (chat's `chat_unkeyed_unattributed`, `iq/spend.py:28`), is ignored.

Rules (c) and (d) are the two places the check looks beyond the family's own objects, and they are deliberate:

- (c) The only statement the installer runs outside the family's objects is the `INSERT INTO meta`. A trigger on `meta` would run inside the install transaction with the installer's lock. No family can declare one (IN-1), so a trigger there is nobody's.
- (d) No family can declare a view (IN-1), so a view has no owner to be scoped to. The rule is kept from today's check because the chat answer key has the case (F10) and that key is not edited. Both rules are kept by controller ruling R-Q1, D1498 (section 8).

The precondition is slice 0's, not the family's: `store._verify(db, live)` must accept the file, by slice 0's unedited function. A file with no `meta` table is `not_this_build`; slice 0's own refusals pass through. The family's check adds no opinion on slice 0's tables.

**The hash** is `sha256("\n".join(ddl))` over the statements as written, as chat computes it today (F5). Triggers are statements of `ddl`, so they are in the hash, and their rows are in `schema`, so they are in the comparison: slice 5's guards (S5-D6, D1406) are covered both ways. The two checks answer different questions. The hash says the DDL text this build would install is the text that was installed. The row comparison says the file still holds exactly those objects: none missing, none altered, none added on a family table.

### IN-4 Refusals

Evaluated in this order, the same at step 1 and step 4:

| # | Condition | Outcome |
| :--- | :--- | :--- |
| 1 | Slice 0's check does not accept the file | `StoreRefused`: `not_this_build` for a file with no `meta` table, else slice 0's own reason |
| 2 | The version key is present and is not `str(family.version)` | `StoreRefused("unknown_version", f"The IQ {name} schema version is unknown.")` |
| 3 | Neither key is present and no row is in scope | Not installed: go on to install |
| 4 | Otherwise, if the version key is absent, or the hash key is not `family.sha256`, or the in-scope rows are not equal to `family.schema` | `StoreRefused("not_this_build", f"The IQ store does not have this build's {name} schema.")` |
| 5 | Otherwise | Accepted |

Row 4 covers a partial family (a family table with no key; a key with no table; an installed family with an index or trigger dropped or added), another hash, and rules (c) and (d). The in-scope rows are compared as a mapping `(type, name) -> (tbl_name, sql)`, names as stored, so an object of the right name with other SQL is a difference.

**What a refusal leaves.** A refusal is decided in a read transaction (step 1) or straight after `BEGIN IMMEDIATE`, before any write and before the backup step (step 4). So: no row is written and the transaction is rolled back; the bytes and inode of `iq.db` are as they were; no backup file and no staged file is made by a refused attempt; a backup that already existed is not opened and keeps its inode and bytes. The WAL sidecars are as chat leaves them today (F12), on a refusal and on an accept alike: `iq.db-shm` is left beside the file, and `iq.db-wal` keeps the bytes it had, or is left at 0 bytes if there was none. Because a committed write can sit in `iq.db-wal` with `iq.db` itself unchanged, the bytes of `iq.db` alone do not show that nothing was written; INK-9 pins both files.

**An existing backup of other content** is not a refusal. `verified_copy` raises `CopyFailed` (F2): a plain `StoreError`, which D1207 does not catch, so start-up stops (PD-1a-32). Nothing is overwritten or deleted, no DDL runs, the lock is released, both files are as they were, and one WARNING is logged.

**A failure after the backup** (a statement of step 6 raising, or the process dying before step 7) rolls the transaction back and leaves the backup in place; it is a verified copy of the file as it still is, and the next attempt verifies it and reuses it. The limit this carries is stated here and not removed: if the file changes before that next attempt (a slice 0 write, or another family installing), the left-over backup no longer equals the live file and that family's install is `CopyFailed` until an operator moves the file aside. The backup is never overwritten or deleted by code (R-18). Controller ruling R-Q2, D1499 (section 8): this is a documented limit and the operator's move is the remedy.

### IN-5 Two families at once

There is one lock: SQLite's write lock on `iq.db`, taken by `BEGIN IMMEDIATE`. The backup step takes no write lock, each family's backup is its own file under its own name, and staged files have unique names. With a single lock there is no lock order between families and no deadlock.

Two openers of different families, in two threads or two processes: both pass step 1 as not installed; one gets the lock. The other waits inside its `BEGIN IMMEDIATE`, up to its connection's 30 seconds. When the first commits, the second gets the lock, rechecks its own keys (not installed: the first family's objects are out of its scope), makes its own backup, creates, commits. The second's backup therefore holds the first family's tables and keys; the first's backup holds neither family. Two openers of the same family: the second's recheck accepts and makes no second backup (today's behaviour).

If the wait outlasts the timeout, the loser raises the plain `StoreError` of IN-2 with nothing written and no backup of its own made, since the backup comes after the lock. A later call starts again from step 1. INK-17 pins this with a zero timeout.

### IN-6 The chat store switches over

- `iq/chat_backup.py` keeps `BACKUP = "iq.db.before-chat-1"` as a literal and `verified_copy(live)`, which returns `install.verified_copy(live, BACKUP)`. `CopyFailed`, `table_digests`, `_verify`, `_read_write`, `_identifier` and `_require_writable` are imported from `install`, so they are the same objects, and `sqlite3` and `platform_io` stay imported so they remain module attributes. One mechanism keeps these imports: `chat_backup.__all__` lists every name the module exposes, namely the two it defines (`BACKUP`, `verified_copy`) and the eight it re-exports (the six from `install`, `sqlite3`, `platform_io`). No redundant alias and no `noqa` is used. No backup logic remains in the file.
- `iq/chat_store.py` gains `CHAT = install.Family(name="chat", version=int(CHAT_VERSION), ddl=DDL)`, built at import with those three arguments and no other (the rest is derived, IN-1), and keeps `_CHAT_SCHEMA = CHAT.schema`. `ChatStore.__init__` sets its path and calls `install.ensure(folder, CHAT, copy=chat_backup.verified_copy)`, the attribute read when `__init__` runs, not at import. `ChatStore._db` returns `install.connect(...)`. `read` and `write` are unchanged. `_installed`, `_install`, `_expected_schema` and the key and message constants go.
- **Byte-identical for installed files:** backup name `iq.db.before-chat-1`; keys `chat_schema_version` = `"1"` and `chat_schema_sha256` = `ff118d2715b25c229a4202f49efc71c3a8d949b428e70a4e1683fd3bc00e829b`; the same expected rows. The hash literal is pinned in a test (INK-10), so an edit to one character of the chat DDL fails a test instead of refusing every installed file.
- **The existing chat tests are the answer key for behaviour and are not edited:** `tests/test_iq_chat_backup.py`, `tests/test_iq_chat_store.py` and every other `tests/test_iq_chat*.py` and `tests/test_iq_spend_*.py` pass as they are.
- **One existing test keeps passing but stops isolating its cause (controller ruling R-M1, D1502).** `test_a_copy_opened_read_only_is_refused` (`tests/test_iq_chat_backup.py:351-361`) patches `chat_backup._read_write`; after the move the code that runs reads `install._read_write`, so the patch no longer reaches it and the test's `CopyFailed` comes from `integrity_check` on the CHECK violation its fixture plants. The read-only refusal is proven instead by a new test that patches `install._read_write` on a copy with no violation and matches the "for writing" message; it lands in the same PR as the move (Task 48), so the cause is never unpinned. Threading an opener argument through `install` to keep the old patch effective was rejected: a parameter no caller needs.
- **The one intended change in chat's behaviour:** a trigger on a table that is neither a chat table nor `meta` no longer makes `ChatStore` refuse. That is D1481. No existing chat test has that case (F10 lists the two neighbours, both kept).

### IN-7 Out of scope

- **Upgrades.** There is no migration chain. A file whose family version key is any value but this build's is `unknown_version`, a lower version included; another hash is `not_this_build`. So once any file has a family installed, that family's `version` and `ddl` are frozen: changing either, even by whitespace, refuses every installed file. A future version n+1 needs its own spec. It must accept exactly version n with n's hash kept as a literal, take its own backup `iq.db.before-<name>-<n+1>` in IN-2's order, and change the objects and both keys in one transaction. This spec builds none of it.
- **Slice 0's store.** `iq/store.py` and `tests/test_iq_store.py` are not edited; its version stays 1 (PD-1a-51). Its own migration to version 2 (slice 3, PD-14) is not a family and does not go through `ensure`; it must leave every installed family's rows of `sqlite_master` and `meta` keys as they are, or that family refuses. Section 7 gives the full list of what it owes.
- **Deleting or replacing a family**, restoring from a backup, removing or rotating backup files, and any operator tooling.
- **Adopting the installer in slices 1b, 2, 3 and 5.** Section 7 says what each supplies; their plans change later.
- **Order between families.** `ensure` checks slice 0 only and knows no other family. The order is one call site's (section 7).

## 5. Answer key

The implementer does not edit this table, and no test of it is loosened. Expected values are typed from this spec, never read from `install.py`.

Fixtures. **Slice 0 file:** `Store(folder)` on a `0o700` folder, with one note and one run mark. **`probe`:** name `probe`, version 1; tables `probe_items` (`id INTEGER PRIMARY KEY AUTOINCREMENT`, `code TEXT NOT NULL UNIQUE`) and `probe_notes` (`item_id INTEGER NOT NULL REFERENCES probe_items(id)`, `body TEXT NOT NULL`); index `probe_notes_by_item`; trigger `probe_items_keep_rows BEFORE DELETE ON probe_items` that aborts. Its expected values: backup `iq.db.before-probe-1`, keys `probe_schema_version` = `"1"` and `probe_schema_sha256` = the sha256 the test computes over its own statements joined by `"\n"`. **`other`:** name `other`, version 1; table `other_rows`; trigger `other_rows_keep_rows` on it; backup `iq.db.before-other-1`. Families are built before any patch of `sqlite3.connect`. "Unchanged" for a file means same inode and same bytes. **Installed** means either of two ways, and the rows that say "installed" (INK-3, 4, 5, 7, 11) hold for both: by hand, the family's statements and its two keys written by raw SQL with no call into `install` (Task 49a, against `installed`), and by `ensure` (Task 49b). **A WAL that holds a committed write** (INK-9) is made one way: on a file with no sidecar, a writer opened by plain `sqlite3.connect(live)` sets `SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE`, makes the case's change, commits and closes. The commit then sits in `iq.db-wal` (more than 0 bytes) with `iq.db` itself untouched, and no connection is left open. This is the method the scratch run behind F12 used. From then until the call under test, the test reads the file only as bytes or through `mode=ro` connections, because a plain read-write connection that closes last would checkpoint the WAL and remove it. The fixtures live in one helper file, `tests/iq_install_fixtures.py` (section 6).

| # | Case | Expected |
| :--- | :--- | :--- |
| INK-1 | Fresh: the slice 0 file, `ensure(folder, probe)`, then `ensure` again | The two tables, the index, the trigger and the automatic index of `code` exist; both keys hold the values above; `iq.db.before-probe-1` exists at `0o600`, journal mode `delete`, no sidecar, its `table_digests` equal to the live file's read before the call, and it holds no `probe` table and no `probe` key; slice 0's two keys and its rows are unchanged. The second call accepts although the file had `sqlite_sequence` before the install (F8) |
| INK-2 | Already installed: `ensure` again under a statement trace; and again after the backup file is deleted by hand | No statement starts with `INSERT`, `UPDATE`, `CREATE`, `REPLACE`, `DELETE`, `DROP` or `ALTER`; no `BEGIN IMMEDIATE`; `iq.db`, `iq.db-wal` and the backup unchanged. With the backup deleted: accepted, and no backup is made |
| INK-3 | Partial family: (a) a table named `probe_items` with other columns, no key; (b) the version key `"1"`, no object; (c) both keys right, no object; (d) installed, then `DROP INDEX probe_notes_by_item`; (e) installed, then `DROP TRIGGER probe_items_keep_rows`; (f) installed, then an extra index on `probe_notes`; (g) installed, then an extra trigger on `probe_items` | `StoreRefused` `not_this_build`, each |
| INK-4 | Other version: (a) installed, version key set to `"2"`; (b) set to `"0"`; (c) version key `"2"` on a file with no `probe` object | `StoreRefused` `unknown_version`, each |
| INK-5 | Other hash: (a) installed, hash key set to `other-hash`; (b) installed, hash key row deleted | `StoreRefused` `not_this_build`, each |
| INK-6 | Foreign family present: `ensure(other)`, then `ensure(probe)`, then both again; and the two in the reverse order on a second folder | All four calls return; each family's objects and keys exist once; the later calls write nothing. In the first order `iq.db.before-other-1` holds no `probe` and no `other` table, and `iq.db.before-probe-1` holds `other_rows` and `other_schema_version` and no `probe` table; in the reverse order the mirror image |
| INK-7 | Unknown extras: a table `elsewhere`, an index on it, a trigger on it that writes to `elsewhere`, a trigger `AFTER INSERT` on slice 0's `inputs` that only selects, a `meta` key `elsewhere_schema_version` = `"9"`, and a `meta` key `probe_unkeyed` = `"x"`. (a) Present before the install; (b) on a second folder, added after it | (a) `ensure(probe)` installs and a second call accepts. (b) The family is accepted, by `installed` after a hand-install (Task 49a) and by the next `ensure` after an `ensure` install (Task 49b). In both the extras are unchanged, and `probe_unkeyed` is neither read nor written |
| INK-8 | Concurrent second family. (a) `probe`'s copy step held open while a second thread calls `ensure(other)`; (b) both started together from a barrier, 100 rounds on fresh folders; (c) two child interpreters started together, one per family, 3 rounds | (a) The second issues `BEGIN IMMEDIATE` and has not returned while the copy is held; after release both return; `iq.db.before-other-1` holds the `probe` tables, `iq.db.before-probe-1` holds no `other` table. (b), (c) Both return (exit status 0); each family's objects and keys exist once; exactly two backup files; exactly one of them holds the other family's tables, never both and never neither |
| INK-9 | A refused attempt, for every case of INK-3, INK-4, INK-5 and INK-11, each once on a file with no sidecar and once beside an `iq.db-wal` that holds a committed write, made as the fixtures paragraph says, the case's own change being that write | `iq.db` unchanged; `iq.db-wal` has the bytes it had before the call, or exists at 0 bytes if there was none; `iq.db-shm` exists; the folder holds those three and the backup files that were there, and nothing else: where no backup existed, no file whose name starts with `iq.db.before-` or `.iq.db.before-`; where one existed, it is unchanged; a `BEGIN IMMEDIATE` with a zero timeout on a new connection succeeds afterwards |
| INK-10 | Chat installed by the old code: the slice 0 file, then by raw SQL each statement of `chat_schema.DDL` and the keys `chat_schema_version` = `"1"`, `chat_schema_sha256` = `ff118d2715b25c229a4202f49efc71c3a8d949b428e70a4e1683fd3bc00e829b`; then `ChatStore(folder)` under a statement trace | Accepted; no write statement, no `BEGIN IMMEDIATE`, no backup file made. And the constants: `CHAT.backup == chat_backup.BACKUP == "iq.db.before-chat-1"`, `CHAT.version_key == "chat_schema_version"`, `CHAT.hash_key == "chat_schema_sha256"`, `CHAT.sha256 ==` that literal `== chat_schema.DDL_SHA256` |
| INK-11 | Shared ground: (a) a trigger `AFTER INSERT ON meta` that updates slice 0's `inputs`, before the install; (b) the same after the install; (c) a view over slice 0's `inputs`, before; (d) the same after | `StoreRefused` `not_this_build`, each; in (a) slice 0's rows are as they were |
| INK-12 | Failures that are not refusals: (a) an existing `iq.db.before-probe-1` equal to the live file but for one text value; (b) the first DDL statement raises a `sqlite3.OperationalError` made by the test, which carries no `sqlite_errorname`; (c) the `executemany` on `meta` raises after it ran; (d) `copy` returns a path that is not the family's backup | (a) `CopyFailed`, not a `StoreRefused`; both files unchanged. (b) A `StoreError` that is neither `StoreRefused` nor `CopyFailed`; the backup exists and its digests equal the live file's; one WARNING holding `probe`, `OperationalError` and `None`, with no path and no `iq.db` (INK-17 has a real SQLite error name). (c) The same error class. (d) `CopyFailed`. In all four: no `probe` object, no `probe` key, the write lock free. After (b) with the fault removed, `ensure` installs and the backup's inode is the one (b) left |
| INK-13 | The stated limit of IN-4: (b) of INK-12, then `ensure(other)` succeeds, then `ensure(probe)` with the fault removed | `CopyFailed`; `iq.db` and `iq.db.before-probe-1` unchanged by that call; no `probe` object. This row records a limit, not a goal (ruling R-Q2, D1499); it changes only by a later ruling |
| INK-14 | Chat beside a family with triggers (D1481): `ChatStore(folder)`, then `ensure(folder, probe)`, then `ChatStore(folder)` under a statement trace, then `ensure(folder, probe)` | Both later calls accept and write nothing. On the base the third call raises `StoreRefused` `not_this_build` |
| INK-15 | No accepted slice 0 store: (a) no file; (b) a private file holding one unrelated table and no `meta`; (c) the slice 0 file with slice 0's `schema_version` set to `"3"` | (a) `StoreRefused` `cannot_open`, and no file is made. (b) `StoreRefused` `not_this_build`, file unchanged. (c) `StoreRefused` `unknown_version` with slice 0's own message (it ends "has an unknown version."), not the family's; file unchanged |
| INK-16 | Building a family, each a separate case: name `Chat`, `a-b`, empty; version 0; no statement; a `CREATE VIEW`; an `INSERT`; a `DROP TABLE`; a trigger on `meta`; an index on a table the family does not create; one `CREATE INDEX` and no table (refused by the run-alone rule; there is no separate "no table" rule); a table named `Probe_Items`; a table named `inputs`; an index named `one_review` on a table of the family's own | `ValueError`, each. And for `probe`: `tables == {"probe_items", "probe_notes"}`; `names` holds those two, `probe_notes_by_item`, `probe_items_keep_rows` and one automatic index name; `schema` has no key named `sqlite_sequence` |
| INK-17 | The lock is held: an outside connection holds `BEGIN IMMEDIATE` on the slice 0 file; `sqlite3.connect` is wrapped to force `timeout=0`; `ensure(folder, probe)` | A `StoreError` that is neither `StoreRefused` nor `CopyFailed`; one WARNING holding `probe`, `OperationalError` and `SQLITE_BUSY`, with no path and no `iq.db`; no backup file and no staged file; `iq.db` unchanged; no `probe` object and no `probe` key. After the outside connection rolls back, `ensure(folder, probe)` installs |

## 6. Slice 1a plan change

For the slice 1a plan owner to paste; this spec edits no plan. Four PRs (controller ruling R-Q4, D1501, section 8): each stays under the 760-line split rule, and no commit holds two copies of the backup code. Tasks 48, 49a and 49b are the installer; Task 50 is the chat store's switch-over and comes after them. **The ids are provisional.** On the base the plan's last task is 47 and its last decision PD-1a-59; Tasks 48, 49a, 49b and 50 and PD-1a-60 are the next free there, and the coordinator reconciles them with the slice 1a plan revision in flight. If that revision already has a switch-over task, Task 50's block replaces its content.

**One sub-session.** The four tasks each end in their own PR, but they share `install.py` and each consumes the one before, so they are not separate sub-sessions: one sub-session runs them in order, 48, 49a, 49b, 50.

Decision to add under "Plan decisions":

> - **PD-1a-60** (shared installer; D1481) PD-1a-51's order is carried out by `iq/install.py` (`docs/superpowers/specs/2026-12-18-iq-install.md`, IN-1 to IN-7), which installs or accepts one table family at a time; `ChatStore` and `chat_backup.verified_copy` call it with chat's constants, byte-identical (IN-6). A family's check reads its own objects and its two `meta` keys, plus any trigger on `meta` and any view (IN-3, ruling R-Q1, D1498). PD-1a-51's refusals and PD-1a-32 are unchanged. The spec's rows INK-1 to INK-17 are the answer key; `tests/test_iq_chat_backup.py` and `tests/test_iq_chat_store.py` are not edited. Ruling R-M1, D1502: `test_a_copy_opened_read_only_is_refused` (`tests/test_iq_chat_backup.py:351-361`) stays as it is although its patch of `chat_backup._read_write` no longer reaches the code that runs; its cause is pinned again by `test_a_copy_opened_read_only_is_refused` in `tests/test_iq_install_copy.py`, which patches `install._read_write` and lands in the same PR (1a-48).

Rows to add to the PR table (the "Rev 2" column is the plan owner's):

| PR | Branch `iq/s1a-…` | PR base | Joins | When | Lines | Reviewers |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1a-48 | `48-install-copy` | the head that holds 1a-8 (`iq/all`, D1370) | none | now | 600 | A, I, S |
| 1a-49a | `49a-install-family` | 1a-48 | none | now | 540 | A, I, S |
| 1a-49b | `49b-install-order` | 1a-49a | none | now | 540 | A, I, S |
| 1a-50 | `50-chat-on-install` | 1a-49b | none | now | 230 | A, I, S |

Standing text for the four briefs, beside the plan's own: no stub or fake value stands in for real behaviour; no catch-all hides a failure unless documented and logged (IN-2 names the only two translations and their log line); the answer key (INK-1 to INK-17 and the unedited chat tests) is not edited and no comparison is weakened; a failing test is never made to pass by loosening it; suppressions (`noqa`, `type: ignore`) may only fall; no real issuer, person or desk name; every report ends with `Not verified:`. Red and green as PD-1a-36: a tests-only commit, then the implementation commit; each new test imports `deploy_workflow.iq.install` inside its body or through one module-level fixture kept the same in the candidate, so collection succeeds and each test fails under its own name. The expected cause of each red test is given below. An `interface` red proves that a test runs, not that its assertion catches a wrong behaviour. For the rows whose tests are red by `interface` only (INK-3, 4, 5, 9, 11, 12 and 17, the refusals and the failures), behavioural strength rests on the reviewers' mutation probes: a reviewer breaks the rule in the candidate and sees that row's test fail. This is slice 5's S5-D14, and as there a mutation run has no route (D1215).

**Shared fixtures.** One helper file, `tests/iq_install_fixtures.py`, made in Task 49a and used unedited by `tests/test_iq_install_family.py` (49a), `tests/test_iq_install.py` (49b) and `tests/test_iq_install_chat.py` (50). It holds the `probe` and `other` statements as literals, their expected names and keys typed by hand, the slice 0 file, the hand-install by raw SQL, and a function that builds each `Family` (importing `install` inside it, so collection succeeds on the tests-only commit). It imports nothing from `install` at module level and computes no expected value through it.

### Task 48 (PR 1a-48): the verified copy moves to `iq/install.py`

Writer `mx-scaffold`: a move with one new parameter, and this block is the complete spec. Consumes: Task 6's `chat_backup.py`; `accounts.store.StoreError`; `platform_io`. Files: new `src/deploy_workflow/iq/install.py`; `src/deploy_workflow/iq/chat_backup.py`; new `tests/test_iq_install_copy.py`. Not edited: `tests/test_iq_chat_backup.py`, `tests/test_iq_chat_store.py`, `iq/chat_store.py`, `iq/chat_schema.py`, `iq/store.py`.

Produces, in `install.py`: `CopyFailed`, `table_digests`, `verified_copy(live, backup_name)` and the private helpers of `chat_backup.py`, moved with their messages, log line and order of steps unchanged. The one change: `BACKUP` becomes the argument, used for the target (`live.with_name(backup_name)`) and the staged prefix (`f".{backup_name}-"`). `chat_backup.py` becomes what IN-6's first bullet says.

Steps: (1) tests-only commit; (2) move the code and thin `chat_backup.py` in one implementation commit.

Tests (`tests/test_iq_install_copy.py`; red cause `interface`, the module is absent):
`test_the_copy_takes_the_name_it_is_given` (`verified_copy(live, "iq.db.before-probe-1")` returns that path beside the live file; mode `0o600`; journal mode "delete"; digests equal the live file's; no `iq.db.before-chat-1` is made);
`test_two_names_are_two_files` (`…-probe-1` then `…-other-1`: two inodes, each with digests equal to the live file's, the first unchanged by the second call);
`test_the_staged_file_carries_the_backup_name` (`os.link` recorded: its source's name starts with `.iq.db.before-probe-1-` and ends with `.tmp`; no such file remains);
`test_an_existing_copy_of_other_content_is_copy_failed` (INK-12 a at this level: `CopyFailed`, not a `StoreRefused`; both files unchanged);
`test_a_copy_opened_read_only_is_refused` (`install._read_write` patched to a read-only opener, on a backup with no CHECK violation: `CopyFailed` matching "for writing"; IN-6, ruling R-M1, D1502);
`test_a_copy_failure_log_names_no_file` (`os.link` raising `OSError(ENOSPC)`: one WARNING holding the errno; the message holds neither `iq.db` nor `probe`);
`test_chat_backup_is_installs` (`chat_backup.CopyFailed is install.CopyFailed`, and the same for `table_digests`, `_verify`, `_read_write`, `_identifier`, `_require_writable`; `chat_backup.BACKUP == "iq.db.before-chat-1"`; `chat_backup.verified_copy(live) == live.with_name("iq.db.before-chat-1")`).

Done: Done-py; `tests/test_iq_chat_backup.py` and `tests/test_iq_chat_store.py` pass in the same run, and `git diff --stat <PR base>...HEAD` lists neither.

### Task 49a (PR 1a-49a): `Family`, `connect` and the check

Writer `mx-feature`. Consumes: Task 48; slice 0's `iq.store` (`FILE`, `StoreRefused`, `_verify`, `_check_folder`, `_check_private`, `_OPEN_ERRORS`, `_SCHEMA`) and `accounts.store` (`StoreError`, `_IS_WINDOWS`), read, not edited (IN-1's contract). Files: `src/deploy_workflow/iq/install.py`; new `tests/iq_install_fixtures.py`; new `tests/test_iq_install_family.py`. Not edited: every chat file and test, `iq/store.py`.

Produces: `Family`, `connect` and `installed` as IN-1, IN-3 and IN-4. The check is `chat_store.py:35-59` generalised; `connect` is `chat_store.py:98-120` copied (Task 50 removes the original). No `ensure` yet, and nothing that stands in for it. In this task "installed" means installed by hand: the family's statements and its two keys written by raw SQL, with no call into `install`.

Steps: (1) tests-only commit; (2) implementation commit.

Tests (`tests/test_iq_install_family.py`; red cause `interface`, `install.Family` is absent). Each opens the file through `connect(live, preserve_wal=True)`, issues `BEGIN` and calls `installed`:
`test_a_family_that_cannot_be_checked_cannot_be_built` and `test_the_probe_familys_names` (INK-16);
`test_an_absent_family_is_not_installed` (the slice 0 file: `False`; IN-4 row 3) and `test_a_family_installed_by_hand_is_accepted` (`True`, on a file that had `sqlite_sequence` before; IN-4 row 5);
`test_a_partial_family_is_refused` (INK-3, seven cases); `test_another_version_is_refused` (INK-4, three); `test_another_hash_is_refused` (INK-5, two);
`test_unknown_extras_never_refuse` (INK-7, the family installed by hand: `True`; with no family: `False`);
`test_a_meta_trigger_or_a_view_is_refused` (INK-11, four cases);
`test_the_check_writes_nothing` (INK-9 at the check, over the cases of INK-3, 4, 5 and 11: `iq.db` unchanged; the connection's `total_changes` is 0);
`test_no_slice_0_store_is_refused` (INK-15 a through `connect`, b and c through `installed`);
`test_connect_refuses_what_the_chat_store_refuses` (no file: `cannot_open`, none made; a symlink to the file: `not_private`; rows are `sqlite3.Row`; `PRAGMA foreign_keys` is 1).

Done: Done-py; slice 0's `tests/test_iq_store.py` and the chat tests pass unedited in the same run.

### Task 49b (PR 1a-49b): `ensure`: the order, two families at once, the failures

Writer `mx-feature`. Consumes: Tasks 48 and 49a; `tests/iq_install_fixtures.py`, unedited. Files: `src/deploy_workflow/iq/install.py`; new `tests/test_iq_install.py`. Not edited: every chat file and test, `iq/store.py`, Task 49a's tests.

Produces: `ensure` as IN-2 and IN-5, with the two log lines of IN-2. The order is `chat_store.py:65-96` generalised. `ChatStore` does not use it yet.

Steps: (1) tests-only commit; (2) implementation commit.

Tests (`tests/test_iq_install.py`; red cause `interface`, `install.ensure` is absent):
`test_a_fresh_file_is_backed_up_then_installed` (INK-1);
`test_a_second_ensure_writes_nothing` and `test_an_accepted_family_needs_no_backup_file` (INK-2);
`test_two_families_install_in_either_order` (INK-6); `test_ensure_installs_beside_unknown_extras` (INK-7 a and b, both through `ensure`: (a) the extras are there before `ensure` installs and a second call accepts; (b) on a second folder `ensure` installs, the extras are added, and the next `ensure` accepts and writes nothing);
`test_a_second_family_waits_for_the_first` (INK-8 a, the copy held by patching `install.verified_copy`); `test_two_families_together_install_once_each` (INK-8 b, 100 rounds); `test_two_processes_install_two_families` (INK-8 c, 3 rounds);
`test_a_refusal_leaves_the_file_and_makes_no_backup` (INK-9 in full, through `ensure`, over the cases of INK-3, 4, 5 and 11, the sidecars included);
`test_failures_that_are_not_refusals` (INK-12 a to d) and `test_a_failed_install_is_retried_on_its_own_backup` (INK-12, last sentence);
`test_a_left_over_backup_blocks_after_another_family_installs` (INK-13);
`test_a_held_lock_is_a_plain_store_error` (INK-17);
`test_the_copy_is_made_under_the_lock_before_any_statement` (the copy step patched to record: `BEGIN IMMEDIATE` has been traced, no statement starting `CREATE` or `INSERT` has, a second connection's `BEGIN IMMEDIATE` with a zero timeout raises "database is locked", and it is called once with the live path).

Done: Done-py; slice 0's `tests/test_iq_store.py`, the chat tests and Task 49a's tests pass unedited in the same run.

### Task 50 (PR 1a-50): the chat store uses the installer

Writer `mx-feature`. Consumes: Tasks 48, 49a and 49b; Task 8's `chat_store.py` (the file this task rewrites; its `read` and `write` are kept as they are); Task 7's `chat_schema`; `tests/iq_install_fixtures.py`, unedited. Files: `src/deploy_workflow/iq/chat_store.py`; new `tests/test_iq_install_chat.py`. Not edited: every existing test, `iq/chat_backup.py`, `iq/chat_schema.py`, `iq/store.py`.

Produces: `chat_store.py` as IN-6's second bullet. Nothing else in the repository passes `copy=` to `ensure`.

Steps: (1) tests-only commit; (2) implementation commit.

Tests (`tests/test_iq_install_chat.py`), each with its red cause:
`test_chat_accepts_a_file_holding_another_familys_triggers` (INK-14; red cause `behaviour`: the base's `ChatStore` raises `not_this_build`; this is the failing test for D1481's cause);
`test_the_chat_family_is_byte_identical` (INK-10, the constants; red cause `interface`: `chat_store.CHAT` is absent);
`test_a_chat_file_installed_by_hand_is_accepted` (INK-10, the file; passes on the tests-only commit and after: it pins behaviour that must not change, and is not red evidence);
`test_only_the_chat_store_passes_copy` (an `ast` walk of `src/deploy_workflow`: every call of `ensure` that carries a `copy` keyword is in `iq/chat_store.py`, and there is exactly one; red cause `behaviour`: there is none yet).

Done: Done-py; `tests/test_iq_chat_backup.py`, `tests/test_iq_chat_store.py`, the other `tests/test_iq_chat*.py`, `tests/test_iq_spend_*.py` and `tests/test_iq_store.py` pass unedited in the same run; `chat_store.py` holds no `sqlite_master` query and no `CREATE`.

### Rows to add to the plan's "Answer key to tests"

| # | Python | Web unit | Browser |
| :--- | :--- | :--- | :--- |
| INK-1, INK-2 | `test_a_fresh_file_is_backed_up_then_installed`, `test_a_second_ensure_writes_nothing`, `test_an_accepted_family_needs_no_backup_file`, `test_the_copy_takes_the_name_it_is_given` | - | - |
| INK-3 to INK-5, INK-11 | `test_a_partial_family_is_refused`, `test_another_version_is_refused`, `test_another_hash_is_refused`, `test_a_meta_trigger_or_a_view_is_refused` | - | - |
| INK-6, INK-7 | `test_two_families_install_in_either_order`, `test_unknown_extras_never_refuse`, `test_ensure_installs_beside_unknown_extras` | - | - |
| INK-8 | `test_a_second_family_waits_for_the_first`, `test_two_families_together_install_once_each`, `test_two_processes_install_two_families` | - | - |
| INK-9 | `test_the_check_writes_nothing`, `test_a_refusal_leaves_the_file_and_makes_no_backup` | - | - |
| INK-10, INK-14 | `test_the_chat_family_is_byte_identical`, `test_a_chat_file_installed_by_hand_is_accepted`, `test_chat_accepts_a_file_holding_another_familys_triggers`, and `tests/test_iq_chat_backup.py` and `tests/test_iq_chat_store.py` unedited | - | - |
| INK-12, INK-13 | `test_failures_that_are_not_refusals`, `test_a_failed_install_is_retried_on_its_own_backup`, `test_an_existing_copy_of_other_content_is_copy_failed`, `test_a_left_over_backup_blocks_after_another_family_installs` | - | - |
| INK-15, INK-16 | `test_no_slice_0_store_is_refused`, `test_a_family_that_cannot_be_checked_cannot_be_built`, `test_the_probe_familys_names` | - | - |
| INK-17 | `test_a_held_lock_is_a_plain_store_error` | - | - |

## 7. Later consumers

None of this is changed here; each slice's own plan adopts it later. PR 1b-s7 of the slice 1b plan (`docs/superpowers/plans/2026-12-14-iq-slice-1b.md`, PD-1, "Costs", item 2) adds slice 1b's two later families and the rule for start-up steps that write. It opened every `path:line` of this section again on `origin/iq/all` at `fb36e0d26` and corrected the two that no longer resolved; "the base" in this section is still the header's `ca432ea71`.

**One call site owns the order.** The families are installed at start-up, in one place, after `Store(folder)` has accepted the file and inside D1207's catch: on `iq/all` at `fb36e0d26` that is `_open_iq` (`react_frontend/__init__.py:1571-1580`), whose `except` takes `StoreRefused` and nothing else. The order is chat, then slice 1b's three families `iq1b`, `iq1bfork` and `iq1bqueue`, then thesis, then slice 5, then slice 4, one `ensure(folder, FAMILY)` each. Among the installs that order is a convention only: the installer accepts two families in either order (INK-6, `test_two_families_install_in_either_order`, `tests/test_iq_install.py:219`). Where a start-up step that writes goes is not a convention: after the last `ensure` (the paragraph under the table below that opens with those words). Slice 1b's two later families, `iq1bfork` and `iq1bqueue`, are added by PR 1b-s7 of its plan (PD-1; S1B-O17), on the precedent of coordinator ruling C-1 for slice 4, which follows. Slice 4's place, after slice 5, is the one VS-13 of its plan assumes; it is added under coordinator ruling C-1 (2026-12-18): "slice 4 adds its own family to section 7 of the install spec (order and consumer list) in a small docs PR into `iq/all`." That plan is `docs/superpowers/plans/2026-12-14-iq-slice-4.md` as merged in `iq/all` (revision 7 approved by the owner on 2026-12-18, D1514, and merged at `37e160a38`, #1042); its PD-16 owns slice 4's family contract, and what this section restates from it (PD-16, VS-12, VS-13, 4-1c-4, 4-g2) follows the plan's current revision there. No store or route calls `ensure` for another slice's family on its own. On the base, and still at `fb36e0d26`, `ChatStore` has no caller outside tests; slice 1a's wiring task places it there. Chat's install line is that `ChatStore(folder)`: since 1a-50 its constructor makes the `ensure` call (`iq/chat_store.py:23`).

**What a failure stops, the same for every family at that call site:**

| Family | `StoreRefused` from its `ensure` | Plain `StoreError` (`CopyFailed`, a failed install, a held lock) |
| :--- | :--- | :--- |
| chat | IQ off (D1207) | Start-up of the service stops (PD-1a-32) |
| slice 1b (`iq1b`, `iq1bfork`, `iq1bqueue`) | IQ off | The same for each; its plan rules nothing otherwise (PD-1) |
| thesis | IQ off | The same, unless its plan rules otherwise |
| slice 5 | IQ off, which is what its I10 states ("a refused store leaves slice 5 off with the rest of IQ") | The same. I10 speaks only of a refusal, so slice 5's plan has to say whether it accepts PD-1a-32's stop or asks for a ruling that turns a plain `StoreError` into IQ off |
| slice 4 | IQ off | The same, unless its plan rules otherwise |

This spec does not change PD-1a-32. With seven families, three of them slice 1b's, there are seven chances of a plain `StoreError` at start-up where there was one, and the left-over-backup limit (IN-4, R-Q2, D1499) is the likeliest of them.

**A start-up step that writes runs after the last `ensure`.** A step that writes is any start-up step after `Store(folder)`, other than an install line, that opens a write transaction on `iq.db` or can change the file. `Store(folder)` is not one. It comes before every install (above) and it writes: it can create the file, initialise it inside `BEGIN IMMEDIATE` and switch it to WAL (`iq/store.py:214-243`). Slice 3's PD-14 migration is excluded with it, because its plan runs the migration on that open, inside `Store(folder)` (`docs/superpowers/plans/2026-12-14-iq-slice-3.md:68`; plan-only). An install line is not one either. Each `ensure` writes its own family's objects and keys, and one family installing ahead of another's next attempt is the limit IN-4 already states (INK-13); the rule keeps every other write out from between them. A step that writes runs after every family's install line and never between two of them, so a later slice adds its install line above every such step. There are two reasons, both from IN-4. A failed install leaves its family's backup in place; a write ahead of that family's line changes the file before its next attempt, so that install is `CopyFailed` and start-up stops until an operator moves the backup aside (INK-13; R-Q2, D1499). And a refusal is decided before any write, so a step that writes must not have run on a store that a later family's `ensure` then refuses and turns off. Today there are two such steps after `Store(folder)`, and neither is built. The first is slice 1a's start-up recovery, `runner.recover()`, which writes `iq.db` at the same call site: its plan has `make_server` open `ChatStore` and then call `runner.recover()` once (`docs/superpowers/plans/2026-12-14-iq-slice-1a.md:730`, Task 30), and has recovery commit one transaction and then run a files sweep that takes the store's write lock (Task 26, `:683`). Every family's install line goes before it. That placement is plan-only: 1a-30 is not in `iq/all` at `fb36e0d26`, where `_open_iq` opens `Store` alone and `Runner` (`iq/runner.py:138`) has no `recover`. The second is PR 1b-7's step that fails a pending fork, which sits inside the same `try`, after the last `ensure` (the slice 1b plan, PD-1; R14-M-A, R15-M-A).

**Each creator leaves the caller's transaction.** The installer runs the statements itself, inside its own transaction (IN-1), so each family's hash is of the text that is executed. Today each creator is written to run inside a transaction its caller owns: `schema_1b.py:334` ("Run each schema statement in the caller's transaction"; slice 1b has since adopted `ensure`: 1b-1m built `FAMILY`, and its production install is 1b-8a's line at the call site, which is not built yet), `thesis.py:64` ("during the caller's migration"), slice 5's S5-D1 and I10 ("the transaction comes from the IQ store"). To adopt `ensure`, each plan moves installation out of that transaction to the start-up call site; the store functions that take a caller's connection are not affected. `create_all` and the two `create_tables` may stay for their own unit tests. Slice 4's creator is not on the base: its plan has `skill_verifications.create_tables` run the statements of `DDL` unchanged in the caller's transaction as the unit-test path only, the production install being `ensure` once the installer exists (PD-16 a); it may stay for its unit tests in the same way.

What each supplies:

- **Slice 1b, family `iq1b` (`schema_1b.FAMILY`, owner PR 1b-1m):** the name `iq1b`, version 1, and `ddl` = `schema_1b.DDL`, every statement of `schema_1b._STATEMENTS` in its order, 41 of them (`schema_1b.py:327-330`). It is built and merged, in `iq/all` at `fb36e0d26` (#1085); its install line at the call site is 1b-8a's, which is not built yet. `create_all` runs the same `DDL` and stays for the unit tests.
- **Slice 1b, family `iq1bfork` (the `forks` table, owner PR 1b-7):** the name `iq1bfork`, version 1, and `ddl` = the statements of that block's contract revision, a constant of a module of 1b-7's and never of `schema_1b.py`. No statement is written yet.
- **Slice 1b, family `iq1bqueue` (the `queued_messages` table, owner PR 1b-11a):** the name `iq1bqueue`, version 1, and `ddl` = the statements of that block's contract revision, in the same way. No statement is written yet. Each of the two is a version-1 family of its own because IN-7 freezes `iq1b` at its first install (S1B-O17).
- **Thesis tables (`thesis.create_tables`):** a name, version 1, and `ddl` = its two `CREATE TABLE` statements lifted into a module constant that `create_tables` also runs, so the installed text and the tested text are one.
- **Slice 5 (`alerts_schema.create_tables`):** a name, version 1, and `ddl` = `SCHEMA` split into its 29 statements the way `create_tables` splits it (`sqlite3.complete_statement`), the 21 trigger guards of S5-D6 included in the hash and in the check; its Task 10 (I10) becomes that `ensure` call.
- **Slice 4 (`skill_verifications.create_tables`):** a name, version 1, and `ddl` = the module constant `skill_verifications.DDL` (PD-16 a), which `create_tables` also runs, so the installed text and the tested text are one. The name is not chosen yet: IN-1's rule `^[a-z][a-z0-9]*$` excludes `skill_verifications`, the table's name, and task 4-1c-4 chooses it. The table is `WITHOUT ROWID`, its key is its only uniqueness constraint and no column has a `DEFAULT`; its three guards are `BEFORE INSERT`, `BEFORE UPDATE` and `BEFORE DELETE` triggers that raise `RAISE(ABORT)` (PD-16 c), in the hash and in the check as slice 5's are. Its adoption step, the `Family` and the `ensure` call, is 4-1c-4. IN-7 freezes the family's `ddl` at its first install, so slice 4's grid tables (4-g2), if they come after it, form a second family and do not join this one; whether they join it or form a second family is for 4-1c-4's revision, before either installs.
- **Slice 3 (PD-14, slice 0's store going to version 2):** not a family, and it does not go through `ensure`, but it is bound by IN-1's contract. Its `store.py` migration (a) keeps `_verify` free of side effects, since `ensure` calls it inside a read transaction and sometimes on a read-only connection, so the migration is not triggered from `_verify`; (b) keeps every installed family's rows of `sqlite_master` and its two `meta` keys byte-identical; (c) keeps `_check_folder`, `_check_private`, `_OPEN_ERRORS` and `_SCHEMA` with their present meaning, or changes `install.py` in the same PR; and (d) adds a test that, after the migration, calls `ensure` for every family that exists at that time and sees each accepted with nothing written.

**A risk for those plans, not settled here.** Slice 1b's row 1b-1m puts its tables in "the next forward migration" of `iq/store.py` and records a version and schema hash "as slice 0's contract states"; slice 3's PD-14 says its migration is the single store version bump on `iq/all`. If slice 1b adopts `ensure`, its tables need no store version bump and the two do not meet. If it keeps 1b-1m, there are two bumps of the same number, which PD-14 says must be combined by plan revision. Which of the two happens is for the slice 1b and slice 3 plans. Recorded by PR 1b-s7: the first has happened. From revision 13 of its plan slice 1b installs through `ensure` (PD-1: `iq/store.py` "has no migration chain and is not edited"), and 1b-1m is merged as family `iq1b` with `iq/store.py` untouched, its `SCHEMA_VERSION` still 1 (`iq/store.py:18`). So slice 1b's tables, those of `iq1bfork` and `iq1bqueue` included, need no store version bump and do not meet PD-14's bump.

## 8. Controller rulings

Each is a controller ruling the coordinator accepted on 2026-12-18 with the decision ID shown. They replace the open questions of revision 1.

- **R-Q1 = D1498 (IN-3 c, d).** Keep both wider scope rules: any trigger on `meta`, and any view, are refused by every family. The frozen chat tests (`tests/test_iq_chat_store.py:320-347`) require them, and IN-1 already bans a view in a family. Revisit only when a slice needs a view.
- **R-Q2 = D1499 (IN-4, INK-13).** A stale backup is moved aside by an operator. It is a documented limit, from R-18 (never overwritten or deleted) and PD-1a-32 (start-up stops, no retry), and it is chat's behaviour today. No recovery is built.
- **R-Q3 = D1500 (IN-1, `copy`).** Keep the `copy` keyword. The brief freezes the chat tests, five of which patch `chat_backup.verified_copy` (F9).
- **R-Q4 = D1501 (section 6).** Four PRs (three in revision 1; Task 49 was split in two by the plan review), from the 760-line rule. The ids 48, 49a, 49b, 50 and PD-1a-60 are provisional; the coordinator reconciles them with the slice 1a plan revision in flight.
- **R-M1 = D1502 (IN-6).** `test_a_copy_opened_read_only_is_refused` (`tests/test_iq_chat_backup.py:351-361`) is not edited. After the move it no longer reaches `_read_write`; the replacement test that patches `install._read_write` lands in the same PR (1a-48), and PD-1a-60 names both tests and this ruling. No comparison is weakened, because the cause is pinned again in the same PR.

Not verified: nothing was built or run; no test, gate or mutation run stands behind this spec. Revision 2 applies a plan review the author did not read, only the coordinator's fix-round list of its findings. The batched review of revision 2 (pass, eight Lows) was not read either; its Lows are applied from the coordinator's list, and those last edits have had no review. The five rulings and D1481 are recorded here from the coordinator's relay; the coordinator's own decision record was not read. The reuse search is the controller's report; the author ran none of it, and the owner's other repositories were not searched. The slice 1a plan revision in flight on another branch was not read, so the task ids, PD-1a-60, the PR bases and the line estimates (600, 540, 540, 230) are unchecked against it; slice 1a's wiring task was not read, so where `ChatStore` is opened at start-up is taken from `_open_iq` on the base. Scratch scripts on SQLite 3.53.1 stand behind the probe of section 2, F12 and the shape of INK-17, and none is a repository test: one ran IN-3's rule in memory on the base's real DDL; the others ran the base's `Store` and `ChatStore` on scratch folders, and so show today's chat code, not `install.py`. Not examined: Windows, the sidecar behaviour of F12 included; a refusal at step 4 (reached only in a race), which no INK row exercises; whether the two new log lines of IN-2 meet PD-1a-53's wording; that the existing chat tests pass unedited after the move, which rests on reading them (F9), not on a run.
