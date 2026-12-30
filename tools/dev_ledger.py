"""Small durable local ledger for an approved Credit OS2 development run.

Usage: uv run python tools/dev_ledger.py --db .superpowers/dev.sqlite init
       uv run python tools/dev_ledger.py start RUN SPEC PLAN CAP WORKERS
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
import time
from collections import defaultdict, deque
from collections.abc import Callable, Iterable, Iterator, Mapping
from itertools import pairwise
from pathlib import Path, PurePosixPath
from typing import Any, Literal, NamedTuple, cast

DYNAMIC_MODE = "dynamic_capacity"
FIXED_ACCOUNTS = frozenset({"CXA", "CXB", "CLA", "CLB"})
ACTIVE = "('pending','preflight','running')"
ENABLED = "EXISTS (SELECT 1 FROM c0_guard_state WHERE id=1 AND enabled=1)"
Admission = Callable[[sqlite3.Connection], None]


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    _enable_wal(db)
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, spec TEXT NOT NULL, plan TEXT NOT NULL,
            cap INTEGER NOT NULL CHECK(cap >= 0), workers INTEGER NOT NULL CHECK(workers > 0),
            base_sha TEXT,
            revision INTEGER NOT NULL DEFAULT 1,
            state TEXT NOT NULL DEFAULT 'approved',
            created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS dispatch_policies (
            run TEXT PRIMARY KEY REFERENCES runs(id), policy TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS deadlines (
            run TEXT PRIMARY KEY REFERENCES runs(id), expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS project_limits (
            id INTEGER PRIMARY KEY CHECK(id = 1), cap INTEGER NOT NULL,
            workers INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS decisions (
            run TEXT NOT NULL REFERENCES runs(id), id TEXT NOT NULL,
            revision INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(run, id)
        );
        CREATE TABLE IF NOT EXISTS attempts (
            run TEXT NOT NULL REFERENCES runs(id), id TEXT NOT NULL,
            revision INTEGER NOT NULL, state TEXT NOT NULL, reserved INTEGER NOT NULL,
            settled INTEGER, role TEXT CHECK (role IS NULL OR role IN ('builder','reviewer')),
            PRIMARY KEY(run, id)
        );
        CREATE TABLE IF NOT EXISTS revalidated_attempts (
            run TEXT NOT NULL, attempt TEXT NOT NULL, revision INTEGER NOT NULL,
            PRIMARY KEY(run,attempt), FOREIGN KEY(run,attempt) REFERENCES attempts(run,id)
        );
        CREATE TABLE IF NOT EXISTS reconciliations (
            run TEXT NOT NULL, attempt TEXT NOT NULL, actual INTEGER NOT NULL,
            reason TEXT NOT NULL, PRIMARY KEY(run, attempt),
            FOREIGN KEY(run,attempt) REFERENCES attempts(run,id)
        );
        CREATE TABLE IF NOT EXISTS events (
            run TEXT NOT NULL REFERENCES runs(id), id TEXT NOT NULL,
            kind TEXT NOT NULL, result TEXT NOT NULL, created INTEGER NOT NULL,
            PRIMARY KEY(run, id)
        );
        CREATE TABLE IF NOT EXISTS metered_policies (
            run TEXT NOT NULL REFERENCES runs(id), model TEXT NOT NULL,
            effort TEXT NOT NULL, client TEXT NOT NULL, provider TEXT NOT NULL,
            input_usd_per_million INTEGER NOT NULL CHECK(input_usd_per_million >= 0),
            output_usd_per_million INTEGER NOT NULL CHECK(output_usd_per_million >= 0),
            max_output_tokens INTEGER NOT NULL CHECK(max_output_tokens > 0),
            max_input_tokens INTEGER NOT NULL CHECK(max_input_tokens > 0),
            approved_data TEXT NOT NULL,
            admission TEXT NOT NULL,
            PRIMARY KEY(run, model, effort)
        );
        CREATE TABLE IF NOT EXISTS metered_requests (
            run TEXT NOT NULL, attempt TEXT NOT NULL, request_id TEXT NOT NULL,
            admitted INTEGER NOT NULL, max_cost INTEGER NOT NULL CHECK(max_cost >= 0),
            actual INTEGER, accounted_for INTEGER NOT NULL DEFAULT 0
                CHECK(accounted_for IN (0, 1)),
            PRIMARY KEY(run, attempt, request_id),
            FOREIGN KEY(run, attempt) REFERENCES attempts(run, id)
        );
        CREATE TABLE IF NOT EXISTS attempt_settlements (
            run TEXT NOT NULL, attempt TEXT NOT NULL,
            actual INTEGER NOT NULL CHECK(actual >= 0),
            PRIMARY KEY(run, attempt),
            FOREIGN KEY(run, attempt) REFERENCES attempts(run, id)
        );
        CREATE TABLE IF NOT EXISTS task_records (
            task TEXT, pr INTEGER, context TEXT, ordinal INTEGER NOT NULL,
            agent TEXT, route TEXT, legacy_model TEXT, fix_rounds INTEGER,
            gates_first_pass TEXT,
            corrections INTEGER NOT NULL, first_commit TEXT, last_commit TEXT,
            unparsed INTEGER NOT NULL, ambiguous INTEGER NOT NULL,
            source_line INTEGER, raw_line TEXT
        );
        CREATE TABLE IF NOT EXISTS escapes (
            sha TEXT PRIMARY KEY, status TEXT NOT NULL, target_sha TEXT,
            pr INTEGER, post_merge INTEGER, evidence TEXT
        );
        CREATE TABLE IF NOT EXISTS import_scope (
            revision TEXT NOT NULL, sha TEXT UNIQUE REFERENCES escapes(sha)
        );
        CREATE TABLE IF NOT EXISTS run_dynamic_policies (
            run TEXT PRIMARY KEY REFERENCES runs(id),
            mode TEXT NOT NULL CHECK(mode='dynamic_capacity'),
            approved_decision TEXT NOT NULL CHECK(length(trim(approved_decision))>0),
            created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS dynamic_claims (
            job TEXT PRIMARY KEY NOT NULL CHECK(length(trim(job)) BETWEEN 1 AND 180),
            run TEXT NOT NULL REFERENCES runs(id), revision INTEGER NOT NULL,
            parent_job TEXT REFERENCES dynamic_claims(job),
            session_id TEXT NOT NULL CHECK(length(trim(session_id))>0),
            role TEXT NOT NULL CHECK(role IN ('builder','reviewer')),
            account TEXT NOT NULL CHECK(length(trim(account))>0),
            exclusive_account INTEGER NOT NULL CHECK(exclusive_account IN (0,1)),
            worktree TEXT NOT NULL CHECK(length(trim(worktree))>0), write_scope_lock TEXT,
            phase TEXT NOT NULL DEFAULT 'pending'
                CHECK(phase IN ('pending','preflight','running','closed','cancelled')),
            timeout_seconds INTEGER NOT NULL CHECK(timeout_seconds>0),
            expires_at INTEGER NOT NULL, created INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS dynamic_write_leases (
            path TEXT PRIMARY KEY,
            job TEXT NOT NULL REFERENCES dynamic_claims(job) ON DELETE CASCADE
        );
        CREATE UNIQUE INDEX IF NOT EXISTS dynamic_one_exclusive_account
            ON dynamic_claims(account) WHERE exclusive_account=1
            AND phase IN ('pending','preflight','running');
        CREATE UNIQUE INDEX IF NOT EXISTS dynamic_one_builder_worktree
            ON dynamic_claims(worktree) WHERE role='builder'
            AND phase IN ('pending','preflight','running');
        """
    )
    columns = {row["name"] for row in db.execute("PRAGMA table_info(runs)")}
    if "base_sha" not in columns:
        db.execute("ALTER TABLE runs ADD COLUMN base_sha TEXT")
    migrate_attempt_role(db)
    # A request can use any approved OpenAI model at any approved effort, so a run may hold
    # several rows. Migrate the single-row-per-run shape to one-row-per-(model, effort).
    policy_pk = [
        row["name"] for row in db.execute("PRAGMA table_info(metered_policies)") if row["pk"]
    ]
    if policy_pk == ["run"]:
        db.executescript(
            """
            ALTER TABLE metered_policies RENAME TO metered_policies_legacy;
            CREATE TABLE metered_policies (
                run TEXT NOT NULL REFERENCES runs(id), model TEXT NOT NULL,
                effort TEXT NOT NULL, client TEXT NOT NULL, provider TEXT NOT NULL,
                input_usd_per_million INTEGER NOT NULL CHECK(input_usd_per_million >= 0),
                output_usd_per_million INTEGER NOT NULL CHECK(output_usd_per_million >= 0),
                max_output_tokens INTEGER NOT NULL CHECK(max_output_tokens > 0),
                max_input_tokens INTEGER NOT NULL CHECK(max_input_tokens > 0),
                approved_data TEXT NOT NULL,
                admission TEXT NOT NULL,
                PRIMARY KEY(run, model, effort)
            );
            INSERT OR IGNORE INTO metered_policies
                (run, model, effort, client, provider, input_usd_per_million,
                 output_usd_per_million, max_output_tokens, max_input_tokens,
                 approved_data, admission)
                SELECT run, model, effort, client, provider, input_usd_per_million,
                       output_usd_per_million, max_output_tokens, max_input_tokens,
                       approved_data, admission
                FROM metered_policies_legacy;
            DROP TABLE metered_policies_legacy;
            """
        )
    with db:
        db.execute("BEGIN IMMEDIATE")
        column = "external_table TEXT CHECK(length(trim(external_table))>0)"
        db.execute(f"""CREATE TABLE IF NOT EXISTS c0_guard_state (
            id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
            {column})""")
        if "external_table" not in {r[1] for r in db.execute("PRAGMA table_info(c0_guard_state)")}:
            db.execute(f"ALTER TABLE c0_guard_state ADD COLUMN {column}")
        _reconcile_guard(db)
    return db


def _overlaps(a: str, b: str) -> str:
    return f"""({a}={b} OR substr({a},1,length({b})+1)={b}||'/'
        OR substr({b},1,length({a})+1)={a}||'/')"""


def _legacy_conflict(a: str, d: str) -> str:
    tree = "json_extract(receipt,'$.worktree')"
    return f"""{a}.state IN ('active','charge_held') AND NOT EXISTS (
        SELECT 1 FROM dynamic_claims own WHERE (own.run,own.job,own.revision)=
          ({a}.run,{a}.id,{a}.revision) AND own.phase IN {ACTIVE})
        AND EXISTS (SELECT 1 FROM (SELECT (SELECT CASE WHEN json_valid(result) THEN result END
          FROM events WHERE run={a}.run AND id='route:'||{a}.id AND kind='route-resolved')
          AS receipt) WHERE CASE coalesce(json_extract(receipt,'$.codex_profile_label'),
                                          json_extract(receipt,'$.codex_home_label'))
          WHEN '.codex' THEN {d}.exclusive_account=1 AND {d}.account='CXA'
          WHEN '.codex-b' THEN {d}.exclusive_account=1 AND {d}.account='CXB'
          ELSE coalesce(json_extract(receipt,'$.client'),'codex')='codex'
            AND ({d}.exclusive_account=1 OR {d}.account IN ('CXA','CXB','CLA','CLB')) END
        OR ({a}.role IS NOT 'reviewer' AND {d}.role='builder' AND (
            coalesce(substr({tree},1,1)<>'/',1) OR {tree}='/' OR {d}.worktree='/'
            OR {_overlaps(tree, f"{d}.worktree")})))"""


def _fences(table: str | None, enabled: bool) -> dict[str, str]:
    identity = """job run revision parent_job session_id role account exclusive_account worktree
                  write_scope_lock timeout_seconds expires_at created"""
    changed = " OR ".join(f"NEW.{key} IS NOT OLD.{key}" for key in identity.split())
    enter = "NEW.phase<>OLD.phase AND NEW.phase IN ('preflight','running')"
    live_attempt = """EXISTS (SELECT 1 FROM attempts a WHERE
        (a.run,a.id)=(OLD.run,OLD.job) AND a.state IN ('active','charge_held'))"""
    running_claim = """EXISTS (SELECT 1 FROM dynamic_claims c WHERE
        (c.run,c.job)=(OLD.run,OLD.id) AND c.phase='running')"""
    fences = {
        "dynamic_enforce_invariants_ins": f"""INSERT ON dynamic_claims
            WHEN NEW.phase<>'pending' OR NOT {ENABLED}
              OR EXISTS (SELECT 1 FROM dynamic_claims WHERE job=NEW.job)
              OR EXISTS (SELECT 1 FROM attempts WHERE (run,id)=(NEW.run,NEW.job))
              OR (NEW.account IN ('CXA','CXB','CLA','CLB') AND NEW.exclusive_account<>1)
              OR CASE WHEN NEW.role='reviewer' THEN NEW.write_scope_lock IS NOT NULL
                 WHEN NOT coalesce(json_valid(NEW.write_scope_lock),0) THEN 1
                 ELSE json_type(NEW.write_scope_lock)<>'array'
                   OR json_array_length(NEW.write_scope_lock)=0 OR EXISTS (
                    SELECT 1 FROM json_each(NEW.write_scope_lock) j WHERE j.type<>'text'
                     OR length(trim(j.value))=0 OR substr(j.value,1,1)='/'
                     OR instr(j.value,char(0))>0 OR instr('/'||j.value||'/','/../')>0) END
              OR (NEW.role='builder' AND (substr(NEW.worktree,1,1)<>'/' OR NEW.worktree='/'))
              OR EXISTS (SELECT 1 FROM dynamic_claims d WHERE d.phase IN {ACTIVE} AND (
                (d.account=NEW.account AND (d.exclusive_account=1 OR NEW.exclusive_account=1))
                OR (NEW.role='builder' AND d.role='builder' AND
                    (d.worktree='/' OR {_overlaps("d.worktree", "NEW.worktree")}))))
            BEGIN SELECT RAISE(ABORT,'invalid or conflicting dynamic claim'); END""",
        "dynamic_enforce_invariants_upd": f"""UPDATE ON dynamic_claims WHEN {changed}
            OR NOT ((NEW.phase=OLD.phase AND OLD.phase IN {ACTIVE}) OR OLD.phase||':'||NEW.phase IN
                ('pending:preflight','preflight:running','preflight:pending',
                 'preflight:cancelled','pending:cancelled','running:closed'))
            OR (NEW.phase NOT IN {ACTIVE} AND {live_attempt})
            OR ({enter} AND NOT {ENABLED})
            OR (NEW.phase='running' AND OLD.phase<>'running' AND NEW.role='builder' AND (
              (SELECT count(*) FROM dynamic_write_leases WHERE job=NEW.job)
                  <>json_array_length(NEW.write_scope_lock)
              OR EXISTS (SELECT 1 FROM json_each(NEW.write_scope_lock) j WHERE NOT EXISTS (
                  SELECT 1 FROM dynamic_write_leases WHERE job=NEW.job AND path=j.value))))
            BEGIN SELECT RAISE(ABORT,'invalid dynamic claim transition'); END""",
        "dynamic_claim_delete_fence": f"""DELETE ON dynamic_claims
            WHEN OLD.phase IN {ACTIVE} OR {live_attempt}
            BEGIN SELECT RAISE(ABORT,'cannot delete a live dynamic claim'); END""",
        "dynamic_write_leases_ins": f"""INSERT ON dynamic_write_leases WHEN EXISTS (
            SELECT 1 FROM dynamic_write_leases l WHERE {_overlaps("l.path", "NEW.path")})
            OR NOT EXISTS (SELECT 1 FROM dynamic_claims c, json_each(c.write_scope_lock) j
              WHERE c.job=NEW.job AND c.role='builder' AND c.phase IN ('pending','preflight')
                AND j.value=NEW.path)
            BEGIN SELECT RAISE(ABORT,'invalid or overlapping dynamic write scope'); END""",
        "dynamic_write_leases_upd": """UPDATE ON dynamic_write_leases
            BEGIN SELECT RAISE(ABORT,'dynamic write lease is immutable'); END""",
        "dynamic_write_leases_del": f"""DELETE ON dynamic_write_leases WHEN EXISTS (
            SELECT 1 FROM dynamic_claims c WHERE c.job=OLD.job AND c.phase IN {ACTIVE})
            BEGIN SELECT RAISE(ABORT,'cannot release a live dynamic write lease'); END""",
        "dynamic_attempt_insert_fence": """INSERT ON attempts
            WHEN EXISTS (SELECT 1 FROM dynamic_claims c WHERE (c.run,c.job)=(NEW.run,NEW.id)
              AND (c.phase<>'running' OR NEW.state<>'active' OR NEW.revision<>c.revision
                   OR NEW.role IS NOT c.role OR NEW.reserved<>0
                   OR EXISTS (SELECT 1 FROM attempts WHERE (run,id)=(NEW.run,NEW.id))))
            BEGIN SELECT RAISE(ABORT,'invalid dynamic attempt insertion'); END""",
        "dynamic_attempt_key_fence": """UPDATE OF run,id ON attempts
            WHEN (NEW.run,NEW.id) IS NOT (OLD.run,OLD.id) AND EXISTS (
                SELECT 1 FROM dynamic_claims WHERE (run,job)=(NEW.run,NEW.id))
            BEGIN SELECT RAISE(ABORT,'cannot replace a dynamic attempt key'); END""",
        "dynamic_attempt_delete_fence": f"""DELETE ON attempts WHEN {running_claim}
            BEGIN SELECT RAISE(ABORT,'cannot delete a live dynamic attempt'); END""",
        "dynamic_attempt_settle_fence": f"""UPDATE ON attempts WHEN (
            NEW.state IN ('active','charge_held') AND NEW.state IS NOT OLD.state
            AND EXISTS (SELECT 1 FROM dynamic_claims WHERE (run,job)=(OLD.run,OLD.id))
            ) OR ({running_claim} AND (
            (NEW.run,NEW.id,NEW.revision) IS NOT (OLD.run,OLD.id,OLD.revision)
            OR NEW.role IS NOT OLD.role OR NEW.reserved IS NOT OLD.reserved
            OR (NEW.state IS NOT OLD.state AND NOT (
                OLD.state='active' AND NEW.state='settled' AND EXISTS (
                    SELECT 1 FROM events WHERE run=OLD.run AND id='settle:'||OLD.id AND kind='settle'
                )))))
            BEGIN SELECT RAISE(ABORT,'dynamic attempt requires authorized settlement'); END""",
    }
    if enabled:
        fences.update(_reciprocal_fences(table, enter))
    triggers = {f"iq_{key}": f"CREATE TRIGGER iq_{key} BEFORE {sql}" for key, sql in fences.items()}
    # The attempt becomes terminal before the claim closes, in the same SQLite statement.
    name = "iq_dynamic_attempt_close_claim"
    triggers[name] = f"""CREATE TRIGGER {name} AFTER UPDATE OF state ON attempts
        WHEN OLD.state='active' AND NEW.state='settled' AND {running_claim}
        BEGIN
            UPDATE dynamic_claims SET phase='closed' WHERE run=OLD.run AND job=OLD.id;
            DELETE FROM dynamic_write_leases WHERE job=OLD.id;
        END"""
    return triggers


def _reciprocal_fences(table: str | None, enter: str = "1") -> dict[str, str]:
    fences = {}
    for action, suffix in (("INSERT", "ins"), ("UPDATE", "upd")):
        active = enter if action == "UPDATE" else "NEW.phase='pending'"
        pairs = {
            "attempt_cross_dynamic": f"""attempts WHEN EXISTS (SELECT 1 FROM dynamic_claims d
                WHERE d.phase IN {ACTIVE} AND {_legacy_conflict("NEW", "d")})""",
            "dynamic_cross_attempt": f"""dynamic_claims WHEN {active} AND EXISTS (
                SELECT 1 FROM attempts a WHERE {_legacy_conflict("a", "NEW")})""",
        }
        if table:
            pairs.update(
                dynamic_cross_ext=f"""dynamic_claims WHEN {active} AND NEW.exclusive_account=1
                    AND EXISTS (SELECT 1 FROM "{table}" e
                    WHERE e.account=NEW.account AND e.phase IN {ACTIVE})""",
                ext_cross_dynamic=f""""{table}" WHEN NEW.phase IN {ACTIVE} AND EXISTS (
                    SELECT 1 FROM dynamic_claims d WHERE d.phase IN {ACTIVE}
                      AND d.account=NEW.account AND d.exclusive_account=1)""",
            )
        for name, predicate in pairs.items():
            fences[f"{name}_{suffix}"] = f"""{action} ON {predicate}
                BEGIN SELECT RAISE(ABORT,'{name} reservation conflicts'); END"""
    return fences


def _external_table(db: sqlite3.Connection, table: str | None) -> str | None:
    if table is None:
        return None
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
        raise ValueError("invalid external table identifier")
    core = """runs dispatch_policies deadlines project_limits decisions attempts events
              revalidated_attempts reconciliations metered_policies metered_requests
              attempt_settlements task_records escapes import_scope run_dynamic_policies
              dynamic_claims dynamic_write_leases c0_guard_state"""
    if table.lower() in core.split() or table.lower().startswith("sqlite_"):
        raise ValueError("external table cannot be a ledger table")
    master = "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? COLLATE NOCASE"
    if not _row(db, master, table):
        raise ValueError("configured external reservation table is missing")
    columns = {row["name"] for row in db.execute(f'PRAGMA table_info("{table}")')}
    if not {"account", "phase"} <= columns:
        raise ValueError("external table requires account and phase columns")
    return table


def _reconcile_guard(db: sqlite3.Connection) -> None:
    state = _row(db, "SELECT enabled,external_table FROM c0_guard_state WHERE id=1")
    table = _external_table(db, state[1]) if state and state[0] else None
    installed = dict(db.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'"))
    for name, sql in _fences(table, bool(state and state[0])).items():
        if installed.get(name) != sql:
            db.execute(f"DROP TRIGGER IF EXISTS {name}")
            db.execute(sql)


def _change_guard(db: sqlite3.Connection, enable: bool, table: str | None = None) -> bool:
    with db:
        db.execute("BEGIN IMMEDIATE")
        drained = _row(db, f"SELECT 1 FROM dynamic_claims WHERE phase IN {ACTIVE}") is None
        prior = _row(db, "SELECT external_table FROM c0_guard_state WHERE id=1")
        if not enable:
            table = prior[0] if prior else None
        elif prior and prior[0] != table and not drained:
            raise ValueError("drain dynamic claims before changing the external table")
        db.execute("REPLACE INTO c0_guard_state VALUES(1,?,?)", (int(enable), table))
        if drained:
            for name in _reciprocal_fences("external_table"):
                db.execute(f"DROP TRIGGER IF EXISTS iq_{name}")
        _reconcile_guard(db)
    return drained


def enable_dynamic_guard(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    _change_guard(db, True, args.external_table)
    emit({"enabled": True})


def rollback_dynamic(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    drained = _change_guard(db, False)
    emit({"drained": drained, "triggers_removed": drained})


def _enable_wal(db: sqlite3.Connection) -> None:
    try:
        db.execute("PRAGMA journal_mode=WAL").fetchone()
    except sqlite3.OperationalError as exc:
        if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
            raise
        # ponytail: SQLite skips the busy handler when the WAL pragma upgrades a read lock.
        # Wait for the lock before retrying that pragma once.
        with db:
            db.execute("BEGIN EXCLUSIVE")
            if db.execute("PRAGMA journal_mode").fetchone()[0] == "wal":
                return
            db.execute("PRAGMA locking_mode=EXCLUSIVE")
        # NORMAL keeps the lock until the next database access, so the switch stays protected.
        db.execute("PRAGMA locking_mode=NORMAL")
        db.execute("PRAGMA journal_mode=WAL").fetchone()


def migrate_attempt_role(db: sqlite3.Connection) -> None:
    has_role = "SELECT 1 FROM pragma_table_info('attempts') WHERE name='role'"
    if db.execute(has_role).fetchone() is not None:
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(has_role).fetchone() is None:
            db.execute(
                "ALTER TABLE attempts ADD COLUMN role TEXT "
                "CHECK (role IS NULL OR role IN ('builder','reviewer'))"
            )


def emit(value: object) -> None:
    print(json.dumps(value, sort_keys=True))


def event(
    db: sqlite3.Connection, run: str, ident: str, kind: str, payload: dict[str, object]
) -> None:
    db.execute(
        "INSERT INTO events VALUES (?, ?, ?, ?, ?)",
        (run, ident, kind, json.dumps(payload, sort_keys=True), int(time.time())),
    )


def start_run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if args.cap < 0 or args.workers < 1:
        raise ValueError("cap must be non-negative and workers positive")
    db.execute("BEGIN IMMEDIATE")
    policy = getattr(args, "policy", None)
    decision = getattr(args, "dynamic_decision", None)
    fields = parse_policy_json(policy) if policy is not None else {}
    if ("admission_mode" in fields or decision is not None) and not (
        fields.get("admission_mode") == DYNAMIC_MODE
        and fields.get("unmetered") is True
        and isinstance(decision, str)
        and decision.strip()
    ):
        raise ValueError("dynamic capacity requires unmetered policy and an approved decision")
    previous = db.execute(
        """SELECT spec, plan, cap, workers, expires, policy, base_sha, revision, state,
                  d.approved_decision FROM runs
           LEFT JOIN deadlines ON deadlines.run=runs.id
           LEFT JOIN dispatch_policies ON dispatch_policies.run=runs.id
           LEFT JOIN run_dynamic_policies d ON d.run=runs.id WHERE runs.id=?""",
        (args.run,),
    ).fetchone()
    if previous is not None:
        identity = (
            args.spec,
            args.plan,
            args.cap,
            args.workers,
            getattr(args, "deadline", None),
            policy,
            getattr(args, "base_sha", None),
        )
        if tuple(previous)[:7] != identity or previous["approved_decision"] != decision:
            raise ValueError("run ID already used with different approval")
        dynamic_policy_state(db, args.run)
        db.rollback()
        emit(
            {
                "ok": True,
                "run": args.run,
                "revision": previous["revision"],
                "state": previous["state"],
                "replayed": True,
            }
        )
        return
    limits = db.execute("SELECT * FROM project_limits WHERE id=1").fetchone()
    if limits is None:
        db.execute("INSERT INTO project_limits VALUES(1,?,?)", (args.cap, args.workers))
    elif args.cap > limits["cap"] or args.workers > limits["workers"]:
        raise ValueError("run exceeds approved project-wide limits")
    db.execute(
        "INSERT INTO runs(id,spec,plan,cap,workers,base_sha,created) VALUES(?,?,?,?,?,?,?)",
        (
            args.run,
            args.spec,
            args.plan,
            args.cap,
            args.workers,
            getattr(args, "base_sha", None),
            int(time.time()),
        ),
    )
    if getattr(args, "deadline", None) is not None:
        if args.deadline <= int(time.time()):
            raise ValueError("run deadline must be in the future")
        db.execute("INSERT INTO deadlines VALUES(?,?)", (args.run, args.deadline))
    if policy is not None:
        db.execute("INSERT INTO dispatch_policies VALUES(?,?)", (args.run, policy))
    if decision is not None:
        query = "INSERT INTO run_dynamic_policies VALUES(?,'dynamic_capacity',?,?)"
        db.execute(query, (args.run, decision, int(time.time())))
    event(
        db,
        args.run,
        "start",
        "run",
        {
            "spec": args.spec,
            "plan": args.plan,
            "base_sha": getattr(args, "base_sha", None),
        },
    )
    db.commit()
    emit({"ok": True, "run": args.run, "revision": 1, "state": "approved"})


SUPPORTED_CLIENTS = ("codex", "claude", "gemini")
SUPPORTED_SERVICE_TIERS = ("default", "fast", "ultrafast")
DISPATCH_POLICY_FIELDS = frozenset({"client", "routes", "max_attempt_seconds", "unmetered"})


def _valid_clients_list(policy: Mapping[str, object]) -> tuple[str, ...] | None:
    clients = policy.get("clients")
    if not isinstance(clients, list) or not clients:
        return None
    normalized: list[str] = []
    for item in clients:
        if not isinstance(item, str) or item not in SUPPORTED_CLIENTS:
            return None
        normalized.append(item)
    if len(set(normalized)) != len(normalized):
        return None
    primary = policy.get("client")
    if (
        not isinstance(primary, str)
        or primary not in SUPPORTED_CLIENTS
        or primary not in normalized
    ):
        return None
    return tuple(normalized)


def policy_clients(policy: Mapping[str, object]) -> tuple[str, ...]:
    """Return the distinct supported clients authorized by a dispatch policy."""
    if "clients" in policy:
        explicit = _valid_clients_list(policy)
        return explicit if explicit is not None else ()
    primary = policy.get("client")
    if isinstance(primary, str) and primary in SUPPORTED_CLIENTS:
        return (primary,)
    return ()


def policy_allows_client(policy: Mapping[str, object], client: str) -> bool:
    """Return True iff `client` is authorized by `policy`."""
    return client in policy_clients(policy)


def _validate_cloud_paths(root: object, prefix: object) -> None:
    if not isinstance(root, str) or not re.fullmatch(r"/[A-Za-z0-9._/-]{1,255}", root):
        raise ValueError("invalid cloud remote_root")
    path = PurePosixPath(root)
    if (
        root.startswith("//")
        or path.root != "/"
        or len(path.parts) < 2
        or root != str(path)
        or ".." in path.parts
    ):
        raise ValueError("cloud remote_root must be normalized without parent segments")
    if (
        not isinstance(prefix, str)
        or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*/", prefix)
        or ".." in prefix
        or prefix[:-1].endswith(".lock")
    ):
        raise ValueError("invalid cloud branch_prefix")


def _validated_cloud(value: object) -> dict[str, Any]:
    fields = {"environments", "codespaces", "remote_root", "publish", "branch_prefix"}
    if not isinstance(value, dict) or value.keys() != fields:
        raise ValueError("invalid cloud dispatch policy fields")
    environments = value["environments"]
    if not isinstance(environments, list) or environments != ["gh-codespace"]:
        raise ValueError("cloud environments must contain gh-codespace exactly once")
    codespaces = value["codespaces"]
    if (
        not isinstance(codespaces, list)
        or not codespaces
        or not all(
            isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name)
            for name in codespaces
        )
        or len(set(codespaces)) != len(codespaces)
    ):
        raise ValueError("cloud policy requires valid, distinct Codespace names")
    _validate_cloud_paths(value["remote_root"], value["branch_prefix"])
    publish = value["publish"]
    if not isinstance(publish, str) or publish not in ("bundle_only", "push_branch"):
        raise ValueError("invalid cloud publish mode")
    return value


def policy_allows_cloud(
    policy: Mapping[str, object],
    environment: str,
    codespace: str | None,
    remote_root: str | None,
    publish_mode: str | None,
) -> bool:
    """Check the approved execution location and publication authority."""
    try:
        cloud = _validated_cloud(policy["cloud"]) if "cloud" in policy else None
    except ValueError:
        return False
    if environment == "local":
        return codespace is None and remote_root is None and publish_mode is None
    return (
        cloud is not None
        and environment in cloud["environments"]
        and codespace in cloud["codespaces"]
        and remote_root == cloud["remote_root"]
        and (publish_mode in (None, "bundle_only") or publish_mode == cloud["publish"])
    )


def _route_matches_policy_item(
    item: object,
    default_client: object,
    client: str,
    route: Mapping[str, object],
) -> bool:
    if not isinstance(item, Mapping) or not admissible_route(item):
        return False
    if item.get("model") != route.get("model") or item.get("effort") != route.get("effort"):
        return False
    if item.get("client", default_client) != client:
        return False
    if "service_tier" in route:
        return bool(route["service_tier"] == item.get("service_tier", "default"))
    return True


def policy_allows_route(
    policy: Mapping[str, object], client: str, route: Mapping[str, object]
) -> bool:
    """Return True iff `policy` authorizes `route` for `client`."""
    clients = policy_clients(policy)
    if client not in clients or not admissible_route(route):
        return False
    if "client" in route and route["client"] != client:
        return False
    routes = policy.get("routes")
    if not isinstance(routes, list):
        return False
    default_client = None if len(clients) > 1 else policy.get("client")
    return any(_route_matches_policy_item(item, default_client, client, route) for item in routes)


def _validate_policy_routes(policy: Mapping[str, object]) -> None:
    routes = policy["routes"]
    if (
        not isinstance(routes, list)
        or not routes
        or not all(admissible_route(route) for route in routes)
    ):
        raise ValueError(
            "allowlist valid model and effort pairs: only gpt-6.3-astra at medium or high "
            "for Astra, medium or high for Fable, and only the default service tier"
        )
    allowed_clients = policy_clients(policy)
    if len(allowed_clients) > 1:
        if any(route.get("client") not in allowed_clients for route in routes):
            raise ValueError(
                "multi-client dispatch policies require each route to name an approved client"
            )
    elif any("client" in route and route["client"] != policy["client"] for route in routes):
        raise ValueError("route client must match the approved dispatch policy client")


def approved_policy(args: argparse.Namespace) -> str | None:
    if args.dispatch_policy is None and args.shown_policy is None:
        return None
    if args.dispatch_policy is None or args.shown_policy is None:
        raise ValueError("dispatch policy file and displayed digest are both required")
    raw = args.dispatch_policy.read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.shown_policy:
        raise ValueError("dispatch policy differs from the approved card")
    policy = parse_policy_json(raw)
    if set(policy) - {"clients", "cloud", "admission_mode"} != DISPATCH_POLICY_FIELDS:
        raise ValueError("invalid dispatch policy fields")
    if policy["client"] not in SUPPORTED_CLIENTS or policy["unmetered"] is not True:
        raise ValueError("development dispatch requires a supported subscription client")
    if "clients" in policy and _valid_clients_list(policy) is None:
        raise ValueError(
            "dispatch policy clients must be distinct supported clients including client"
        )
    if type(policy["max_attempt_seconds"]) is not int or policy["max_attempt_seconds"] < 1:
        raise ValueError("max_attempt_seconds must be a positive integer")
    _validate_policy_routes(policy)
    return json.dumps(policy, sort_keys=True)


def _positive_int(name: str, value: object) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


METERED_POLICY_FIELDS = {
    "client",
    "provider",
    "model",
    "effort",
    "input_usd_per_million",
    "output_usd_per_million",
    "max_output_tokens",
    "max_input_tokens",
    "approved_data",
    "admission",
}


UNMETERED_AUTHORISATION = "unmetered_authorised"


def _refuse_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """`object_pairs_hook` that refuses a repeated key: the owner is shown the bytes, a parser
    keeps one value of the two."""
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("policy repeats a key")
    return dict(pairs)


def parse_policy_json(raw: str | bytes) -> dict[str, Any]:
    """Parse a JSON object policy payload, refusing duplicate keys and non-object JSON."""
    parsed = json.loads(raw, object_pairs_hook=_refuse_duplicate_keys)
    if not isinstance(parsed, dict):
        raise TypeError("policy must be a JSON object")
    if "cloud" in parsed:
        _validated_cloud(parsed["cloud"])
    return parsed


def metered_policy_json(args: argparse.Namespace) -> str:
    """Validate a metered route policy and return its canonical JSON."""
    if args.client != "openchamber":
        raise ValueError("metered dispatch requires the OpenChamber client")
    raw = args.policy.read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.shown_policy:
        raise ValueError("metered policy differs from the approved card")
    policy = json.loads(raw, object_pairs_hook=_refuse_duplicate_keys)
    if (
        not isinstance(policy, dict)
        or set(policy) - {UNMETERED_AUTHORISATION} != METERED_POLICY_FIELDS
    ):
        raise ValueError("invalid metered policy fields")
    if not all(
        isinstance(policy[f], str) and policy[f].strip()
        for f in ("provider", "model", "effort", "approved_data", "admission")
    ):
        raise ValueError("metered policy must name provider, model, effort, data and admission")
    if policy["provider"] != "openai":
        raise ValueError("only the verified direct OpenAI Responses route is supported")
    max_output = _positive_int("max_output_tokens", policy["max_output_tokens"])
    max_input = _positive_int("max_input_tokens", policy["max_input_tokens"])
    if max_output == 0 or max_input == 0:
        raise ValueError("token bounds must be strictly positive")
    if policy["admission"] != "responses-v1":
        raise ValueError("admission must bind the Responses transport")
    prices = (
        _positive_int("input_usd_per_million", policy["input_usd_per_million"]),
        _positive_int("output_usd_per_million", policy["output_usd_per_million"]),
    )
    authorised = policy.get(UNMETERED_AUTHORISATION)
    if UNMETERED_AUTHORISATION in policy and authorised is not True:
        raise ValueError(f"{UNMETERED_AUTHORISATION} must be true when present")
    if prices == (0, 0) and authorised is not True:
        raise ValueError(
            "a metered policy priced zero for input and output is unmetered; "
            f"it needs an explicit {UNMETERED_AUTHORISATION}: true"
        )
    if prices != (0, 0) and authorised is True:
        raise ValueError(f"{UNMETERED_AUTHORISATION} applies only to a policy priced zero")
    return json.dumps(policy, sort_keys=True)


def add_metered_policy(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    policy = metered_policy_json(args)
    body: dict[str, object] = json.loads(policy)
    db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT id FROM runs WHERE id=?", (args.run,)).fetchone()
    if row is None:
        raise ValueError("unknown run")
    if dynamic_policy_state(db, args.run) == "dynamic":
        raise ValueError("dynamic capacity is incompatible with metered policy")
    prior = db.execute(
        "SELECT * FROM metered_policies WHERE run=? AND model=? AND effort=?",
        (args.run, body["model"], body["effort"]),
    ).fetchone()
    if prior is not None:
        same = all(
            prior[field] == body[field] for field in METERED_POLICY_FIELDS if field != "admission"
        )
        if not same or prior["admission"] != body["admission"]:
            raise ValueError("run already approved a different policy for this model and effort")
        db.rollback()
        emit(
            {
                "ok": True,
                "run": args.run,
                "model": body["model"],
                "effort": body["effort"],
                "replayed": True,
            }
        )
        return
    route = {"model": body["model"], "effort": body["effort"]}
    if not admissible_route(route) or "sol" in model_name_parts(route["model"]):
        raise ValueError("metered policy requires an admissible default-tier route without Sol")
    db.execute(
        """INSERT INTO metered_policies VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (
            args.run,
            body["model"],
            body["effort"],
            body["client"],
            body["provider"],
            body["input_usd_per_million"],
            body["output_usd_per_million"],
            body["max_output_tokens"],
            body["max_input_tokens"],
            body["approved_data"],
            body["admission"],
        ),
    )
    event(
        db,
        args.run,
        f"metered-policy:{args.run}:{body['model']}:{body['effort']}",
        "metered-policy",
        {"model": body["model"], "effort": body["effort"], "provider": body["provider"]},
    )
    db.commit()
    emit({"ok": True, "run": args.run, "model": body["model"], "effort": body["effort"]})


def change_event_id(db: sqlite3.Connection, run: str, kind: str) -> str:
    """Id of the next `kind` change: `kind:run`, then `kind:run:n` (n = changes so far)."""
    n = db.execute("SELECT count(*) FROM events WHERE run=? AND kind=?", (run, kind)).fetchone()[0]
    return f"{kind}:{run}" if n == 0 else f"{kind}:{run}:{n}"


def set_budget(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    """Set a run's total cap and the shared project cap (neither below committed spend).

    The ledger checks both the run and project caps, so a metered budget must set both.
    Neither cap may drop below what it already covers: the run cap not below that run's
    committed spend, the project cap not below the project-wide committed spend (a shared
    ceiling cannot be silently lowered past other runs). A cap at or above committed may
    still be lowered. Units are the run's cost unit (USD thousandths
    for metered dispatch). The API key stays in the launcher environment, never here.
    """
    if args.cap < 0 or args.project_cap < 0:
        raise ValueError("cap and project cap must be non-negative")
    if args.project_cap < args.cap:
        raise ValueError("project cap must be at least the run cap")
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute("SELECT revision FROM runs WHERE id=?", (args.run,)).fetchone()
        if row is None:
            raise ValueError("unknown run")
        current = db.execute(
            "SELECT r.cap AS run_cap, p.cap AS project_cap FROM runs r, project_limits p "
            "WHERE r.id=? AND p.id=1",
            (args.run,),
        ).fetchone()
        if current is not None and (current["run_cap"], current["project_cap"]) == (
            args.cap,
            args.project_cap,
        ):
            db.rollback()  # replay of the current state: nothing to record
            emit({"ok": True, "run": args.run, "cap": args.cap, "project_cap": args.project_cap})
            return
        for label, cap, run in (("run", args.cap, args.run), ("project", args.project_cap, None)):
            committed = committed_spend(db, run)
            if cap < committed:
                raise ValueError(f"{label} cap {cap} is below the committed spend {committed}")
        if db.execute("SELECT 1 FROM project_limits WHERE id=1").fetchone() is None:
            raise ValueError("no project limits recorded; start a run first")
        db.execute("UPDATE runs SET cap=? WHERE id=?", (args.cap, args.run))
        db.execute("UPDATE project_limits SET cap=? WHERE id=1", (args.project_cap,))
        event(
            db,
            args.run,
            change_event_id(db, args.run, "budget"),
            "budget",
            {"cap": args.cap, "project_cap": args.project_cap},
        )
        db.commit()
    except BaseException:
        db.rollback()
        raise
    emit({"ok": True, "run": args.run, "cap": args.cap, "project_cap": args.project_cap})


def set_deadline(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    """Set (or replace) a run's wall-clock deadline; reject a past deadline."""
    if args.expires <= int(time.time()):
        raise ValueError("deadline must be in the future")
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute("SELECT id FROM runs WHERE id=?", (args.run,)).fetchone()
        if row is None:
            raise ValueError("unknown run")
        current = db.execute("SELECT expires FROM deadlines WHERE run=?", (args.run,)).fetchone()
        if current is not None and current["expires"] == args.expires:
            db.rollback()  # replay of the current deadline: nothing to record
        else:
            db.execute(
                "INSERT INTO deadlines VALUES(?,?) "
                "ON CONFLICT(run) DO UPDATE SET expires=excluded.expires",
                (args.run, args.expires),
            )
            event(
                db,
                args.run,
                change_event_id(db, args.run, "deadline"),
                "deadline",
                {"expires": args.expires},
            )
            db.commit()
    except BaseException:
        db.rollback()
        raise
    emit({"ok": True, "run": args.run, "expires": args.expires})


def _valid_route_fields(route: Mapping[object, object]) -> bool:
    keys = set(route)
    if not ({"model", "effort"} <= keys <= {"model", "effort", "client", "service_tier"}):
        return False
    model, effort = route["model"], route["effort"]
    if not (
        isinstance(model, str)
        and bool(model)
        and model == model.strip()
        and isinstance(effort, str)
        and bool(effort)
        and effort == effort.strip()
    ):
        return False
    if "client" in route and (
        not isinstance(route["client"], str) or route["client"] not in SUPPORTED_CLIENTS
    ):
        return False
    if "service_tier" not in route:
        return True
    tier = route["service_tier"]
    return isinstance(tier, str) and tier in SUPPORTED_SERVICE_TIERS


def model_name_parts(model: object) -> list[str]:
    return re.split(r"[^a-z]+", str(model).lower())


def valid_route(route: object) -> bool:
    if not isinstance(route, Mapping) or not _valid_route_fields(route):
        return False
    model_parts = model_name_parts(route["model"])
    effort = str(route["effort"])
    service_tier = route.get("service_tier", "default")
    capped = "astra" in model_parts or "fable" in model_parts
    if service_tier in ("fast", "ultrafast") and (
        "astra" in model_parts or effort.lower() == "xhigh"
    ):
        # D625: Sol alone may run xhigh, and only on ultrafast; Astra and Fable never do.
        return (
            not capped
            and service_tier == "ultrafast"
            and "sol" in model_parts
            and effort == "xhigh"
        )
    if capped:
        return effort in ("medium", "high")
    return True


def admissible_route(route: object) -> bool:
    """Apply current admission rules while keeping stored routes decodable."""
    if not isinstance(route, Mapping) or not valid_route(route):
        return False
    if route.get("service_tier", "default") != "default":
        return False
    model = route["model"]
    return "astra" not in model_name_parts(model) or model == "gpt-6.3-astra"


def writer_route(client: str, route: object) -> bool:
    if (
        client not in SUPPORTED_CLIENTS
        or not isinstance(route, Mapping)
        or not admissible_route(route)
    ):
        return False
    model = route["model"]
    if "astra" in model_name_parts(model):
        return False
    return client != "codex" or model in ("gpt-6.2-sol", "gpt-6-luna", "gpt-6.1-terra")


def approve_run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    args.spec = hashlib.sha256(Path(args.spec).read_bytes()).hexdigest()
    args.plan = hashlib.sha256(Path(args.plan).read_bytes()).hexdigest()
    if (args.spec, args.plan) != (args.shown_spec, args.shown_plan):
        raise ValueError("documents differ from the spec and plan presented for approval")
    if not re.fullmatch(r"[a-fA-F0-9]{40,64}", args.base):
        raise ValueError("approved base must be a full Git object ID")
    if args.base.lower() != args.shown_base.lower():
        raise ValueError("base differs from the revision presented for approval")
    args.base_sha = args.base.lower()
    args.policy = approved_policy(args)
    start_run(db, args)


def explain_run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    row = db.execute(
        "SELECT revision, payload FROM decisions WHERE run=? AND id=?", (args.run, args.id)
    ).fetchone()
    if row is None:
        raise ValueError("unknown decision for this run")
    emit({"decision": args.id, "revision": row["revision"], "payload": json.loads(row["payload"])})


def eligible_revalidations(db: sqlite3.Connection, args: argparse.Namespace) -> sqlite3.Cursor:
    return db.execute(
        """SELECT a.id,a.role FROM attempts a LEFT JOIN revalidated_attempts r
           ON (r.run,r.attempt)=(a.run,a.id) WHERE a.run=?
           AND a.state IN ('active','settled') AND COALESCE(r.revision,a.revision)<=?
           AND NOT EXISTS (SELECT 1 FROM decisions d JOIN events e
               ON e.run=d.run AND e.id='decision:'||d.id AND e.kind='decision'
               WHERE d.run=a.run AND d.revision>COALESCE(r.revision,a.revision)
               AND d.revision<=? AND NOT (COALESCE(json_extract(d.payload,'$.action'),'')
               IN ('pause','resume') AND json_extract(d.payload,'$.supersedes') IS NULL
               AND json_extract(d.payload,'$.choice') IS NULL))""",
        (args.run, args.expected_revision, args.expected_revision),
    )


def revalidate_attempts(
    db: sqlite3.Connection, args: argparse.Namespace, payload: dict[str, Any]
) -> None:
    """Carry only explicitly reviewed work across this one redirect."""
    attempts = payload["revalidated_attempts"]
    reason = payload.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("record why the listed attempts' assumptions still hold")
    if not isinstance(attempts, list) or not attempts:
        raise ValueError("revalidated_attempts must be a non-empty list of attempt IDs")
    eligible = {row["id"] for row in eligible_revalidations(db, args)}
    for attempt in attempts:
        if not isinstance(attempt, str) or not attempt.strip():
            raise ValueError("supply an attempt ID for each revalidation")
        if attempt not in eligible:
            raise ValueError(f"attempt {attempt!r} is ineligible or duplicated")
        eligible.remove(attempt)
        db.execute(
            """INSERT INTO revalidated_attempts(run,attempt,revision) VALUES(?,?,?)
               ON CONFLICT(run,attempt) DO UPDATE SET revision=excluded.revision""",
            (args.run, attempt, args.expected_revision + 1),
        )


def validate_switch_fields(payload: Mapping[str, object]) -> None:
    ruling = payload.get("ruling")
    if not isinstance(ruling, str) or not ruling.strip():
        raise ValueError("owner route switch requires a ruling")
    for field in ("previous", "selected"):
        route = payload.get(field)
        if not isinstance(route, str) or not re.fullmatch(r"[^/\s]+(?:/[^/\s]+){2,3}", route):
            raise ValueError(f"{field} must be route text in client/model/effort[/tier] form")
    epoch = payload.get("epoch")
    if type(epoch) not in (str, int):
        raise ValueError("owner route switch epoch must be a string or an integer")
    if isinstance(epoch, str) and not epoch.strip():
        raise ValueError("owner route switch epoch must not be blank")
    digest = payload.get("policy_sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("owner route switch requires a lowercase SHA-256 policy digest")


def carry_attempts_across_decision(
    db: sqlite3.Connection, args: argparse.Namespace, kind: str, payload: dict[str, Any]
) -> None:
    action = payload.get("action")
    if action == "owner-route-switch":
        validate_switch_fields(payload)
    if "revalidated_attempts" in payload:
        if kind == "note" or action in ("pause", "resume"):
            raise ValueError("only a redirect can revalidate attempts")
        revalidate_attempts(db, args, payload)
    # Revalidated attempts have moved to the next revision inside this transaction.
    if action == "owner-route-switch" and any(
        row["role"] != "reviewer" for row in eligible_revalidations(db, args)
    ):
        raise ValueError("owner route switch must revalidate every eligible builder attempt")


def validate_progress(db: sqlite3.Connection, run: str, payload: dict[str, Any]) -> None:
    if payload.keys() - {"kind", "summary", "attempt"}:
        raise ValueError("progress accepts only a summary and optional attempt")
    summary = payload.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("progress needs a plain-English summary")
    attempt = payload.get("attempt")
    if attempt is None:
        return
    if (
        not isinstance(attempt, str)
        or db.execute("SELECT 1 FROM attempts WHERE run=? AND id=?", (run, attempt)).fetchone()
        is None
    ):
        raise ValueError("progress must identify an existing attempt in this run")


def supersedes_decision(db: sqlite3.Connection, run: str, target: object) -> bool:
    """True when `target` names a decision event (one that advanced the revision)."""
    if not isinstance(target, str):
        return False
    row = db.execute(
        "SELECT kind FROM events WHERE run=? AND id=?", (run, f"decision:{target}")
    ).fetchone()
    return row is not None and row["kind"] == "decision"


def decision_run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    kind = getattr(args, "command", "decision")
    payload = json.loads(args.payload)
    if not isinstance(payload, dict):
        raise TypeError("decision payload must be an object")
    db.execute("BEGIN IMMEDIATE")
    previous = db.execute(
        "SELECT kind,result FROM events WHERE run=? AND id=?",
        (args.run, f"decision:{args.id}"),
    ).fetchone()
    if previous is not None:
        if previous["kind"] == kind and previous["result"] == json.dumps(payload, sort_keys=True):
            db.rollback()
            emit({"ok": True, "replayed": True, "payload": payload})
            return
        raise ValueError("decision ID already used with different content")
    row = db.execute("SELECT revision FROM runs WHERE id=?", (args.run,)).fetchone()
    if row is None or row["revision"] != args.expected_revision:
        raise ValueError("stale or unknown decision revision")
    if payload.get("kind") == "progress":
        if kind != "note":
            raise ValueError("progress must be recorded as a note")
        validate_progress(db, args.run, payload)
    revision = args.expected_revision if kind == "note" else args.expected_revision + 1
    action = payload.get("action")
    if kind == "note" and action is not None:
        raise ValueError("a milestone note cannot change the run")
    if kind == "note" and supersedes_decision(db, args.run, payload.get("supersedes")):
        raise ValueError(
            "a note cannot supersede a decision, which would leave its work acceptable; "
            "record the redirect with the decision command"
        )
    carry_attempts_across_decision(db, args, kind, payload)
    if action in ("pause", "resume"):
        current, target = ("approved", "paused") if action == "pause" else ("paused", "approved")
        changed = db.execute(
            "UPDATE runs SET state=? WHERE id=? AND state=?", (target, args.run, current)
        )
        if changed.rowcount != 1:
            raise ValueError(f"run must be {current} to {action}")
    db.execute("UPDATE runs SET revision=? WHERE id=?", (revision, args.run))
    db.execute(
        "INSERT INTO decisions VALUES(?,?,?,?)",
        (args.run, args.id, revision, json.dumps(payload, sort_keys=True)),
    )
    event(db, args.run, f"decision:{args.id}", kind, payload)
    db.commit()
    emit({"ok": True, "revision": revision, "decision": args.id, "payload": payload})


def reconcile_run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if not args.reason.strip():
        raise ValueError("reconciliation requires the owner's reason")
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        "SELECT settled,reserved FROM attempts WHERE run=? AND id=?", (args.run, args.id)
    ).fetchone()
    if row is None or row["settled"] != args.actual or args.actual <= row["reserved"]:
        raise ValueError("reconciliation requires an exact settled overrun")
    db.execute(
        "INSERT INTO reconciliations VALUES(?,?,?,?)", (args.run, args.id, args.actual, args.reason)
    )
    event(
        db,
        args.run,
        f"reconcile:{args.id}",
        "reconcile",
        {"attempt": args.id, "actual": args.actual, "reason": args.reason},
    )
    db.commit()
    emit({"ok": True, "reconciled": args.id, "actual": args.actual})


def committed_spend(db: sqlite3.Connection, run: str | None) -> int:
    """Spend already committed: settled where settled, else reserved (all runs when run is None)."""
    row = db.execute(
        "SELECT coalesce(sum(coalesce(settled, reserved)), 0) FROM attempts "
        "WHERE ? IS NULL OR run=?",
        (run, run),
    ).fetchone()
    return int(row[0])


def capacity_available(
    db: sqlite3.Connection, cap: int, workers: int, reserve: int, run: str | None
) -> bool:
    counts = db.execute(
        """SELECT r.id, count(a.id) FROM runs r LEFT JOIN attempts a
           ON a.run=r.id AND a.state='active' WHERE ? IS NULL OR r.id=? GROUP BY r.id""",
        (run, run),
    )
    try:
        active = sum(row[1] for row in counts if dynamic_policy_state(db, row[0]) == "legacy")
    except ValueError:
        return False
    return active < workers and committed_spend(db, run) + reserve <= cap


APPROVAL_MISMATCH = "attempt must use the approved spec and plan"
OVERRUN_REFUSAL = "a worker exceeded its reservation; reconcile before further dispatch"


def unreconciled_overrun(db: sqlite3.Connection) -> bool:
    """True when a settled attempt exceeded its reservation and has no reconciliation."""
    accounting = db.execute(
        """SELECT max(settled > reserved AND r.attempt IS NULL) AS overrun
           FROM attempts a LEFT JOIN reconciliations r ON a.run=r.run AND a.id=r.attempt"""
    ).fetchone()
    return bool(accounting["overrun"])


def _row(db: sqlite3.Connection, query: str, *values: object) -> sqlite3.Row | None:
    return cast(sqlite3.Row | None, db.execute(query, values).fetchone())


def dynamic_policy_state(db: sqlite3.Connection, run: str) -> Literal["legacy", "dynamic"]:
    query = """SELECT p.policy, d.mode, d.approved_decision,
                      EXISTS(SELECT 1 FROM metered_policies WHERE run=r.id) AS metered
               FROM runs r LEFT JOIN dispatch_policies p ON p.run=r.id
               LEFT JOIN run_dynamic_policies d ON d.run=r.id WHERE r.id=?"""
    row = _row(db, query, run)
    if row is None:
        return "legacy"
    try:
        policy = (
            json.loads(row["policy"], object_pairs_hook=_refuse_duplicate_keys)
            if row["policy"] is not None
            else {}
        )
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid dispatch policy") from exc
    if row["mode"] is None and (not isinstance(policy, dict) or "admission_mode" not in policy):
        return "legacy"
    decision = row["approved_decision"]
    if (
        isinstance(policy, dict)
        and row["mode"] == policy.get("admission_mode") == DYNAMIC_MODE
        and isinstance(decision, str)
        and decision.strip()
        and policy.get("unmetered") is True
        and not row["metered"]
    ):
        parse_policy_json(row["policy"])
        return "dynamic"
    raise ValueError("inconsistent dynamic capacity approval")


def _require_dynamic(db: sqlite3.Connection, run: str) -> None:
    state = _row(db, "SELECT external_table FROM c0_guard_state WHERE id=1 AND enabled=1")
    if state is None:
        raise ValueError("dynamic capacity admission is disabled by rollback")
    required = _fences(_external_table(db, state[0]), True)
    installed = dict(db.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger'"))
    if any(installed.get(name) != sql for name, sql in required.items()):
        raise ValueError("required dynamic capacity triggers are missing")
    if dynamic_policy_state(db, run) != "dynamic":
        raise ValueError("run lacks approved dynamic capacity")


def _write_scope(value: str | None) -> list[str]:
    if value is None:
        return []
    raw = json.loads(value) if value.lstrip().startswith("[") else value.split(",")
    if not isinstance(raw, list) or not raw or not all(isinstance(item, str) for item in raw):
        raise ValueError("write scope must be a path list")
    paths = [PurePosixPath(item).as_posix() if item.strip() else item for item in raw]
    if "." in paths or len(set(paths)) != len(paths):
        raise ValueError("invalid or duplicate write scope path")
    return sorted(paths)


def _claim_row(db: sqlite3.Connection, job: str) -> sqlite3.Row | None:
    query = """SELECT c.*, r.revision AS current_revision, r.state AS run_state, d.expires,
                    a.state AS attempt_state
               FROM dynamic_claims c JOIN runs r ON r.id=c.run
               LEFT JOIN deadlines d ON d.run=c.run LEFT JOIN attempts a
                   ON (a.run,a.id,a.revision)=(c.run,c.job,c.revision) WHERE c.job=?"""
    return _row(db, query, job)


def _lineage(db: sqlite3.Connection, row: sqlite3.Row, now: int | None) -> int:
    bound = row["expires_at"]
    visited = set()
    while True:
        if (
            row["job"] in visited
            or row["run_state"] != "approved"
            or (row["revision"] != row["current_revision"])
        ):
            raise ValueError("dynamic claim or ancestor is paused or superseded")
        visited.add(row["job"])
        if now is not None:
            _require_dynamic(db, row["run"])
            bound = min(bound, row["expires_at"], row["expires"] or 0)
            if bound <= now:
                raise ValueError("dynamic reservation or deadline elapsed")
        if row["parent_job"] is None:
            return int(bound)
        parent = _claim_row(db, row["parent_job"])
        if parent is None or not (
            (parent["phase"] == "running" and parent["attempt_state"] == "active")
            or (now is None and parent["phase"] == "closed")
        ):
            raise ValueError("dynamic ancestor no longer has authority")
        row = parent


def ancestors_authorized(db: sqlite3.Connection, run: str, job: str) -> bool:
    try:
        _lineage(db, dynamic_claim(db, run, job, phase="closed"), None)
    except ValueError:
        return False
    return True


def dynamic_claim(
    db: sqlite3.Connection, run: str, job: str, *, phase: str = "pending"
) -> sqlite3.Row:
    row = _claim_row(db, job)
    if not row or (row["run"], row["phase"]) != (run, phase):
        raise ValueError(f"a matching {phase} dynamic claim is required")
    if phase == "pending":
        _lineage(db, row, int(time.time()))
    return row


def active_dynamic_expiry(db: sqlite3.Connection, run: str, job: str, now: int) -> int:
    row = _claim_row(db, job)
    if not row or (row["run"], row["phase"], row["attempt_state"]) != (run, "running", "active"):
        raise ValueError("dynamic attempt is no longer active")
    return _lineage(db, row, now)


def claim_dynamic(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    with db:
        db.execute("BEGIN IMMEDIATE")
        _require_dynamic(db, args.run)
        if unreconciled_overrun(db):
            raise ValueError(OVERRUN_REFUSAL)
        now = int(time.time())
        query = """SELECT expires, policy FROM runs JOIN deadlines d ON d.run=runs.id
                   JOIN dispatch_policies p ON p.run=runs.id
                   WHERE id=? AND revision=? AND state='approved'"""
        row = _row(db, query, args.run, args.expected_revision)
        if row is None:
            raise ValueError("dynamic run is unapproved, superseded, or missing a deadline")
        limit = parse_policy_json(row["policy"]).get("max_attempt_seconds", 0)
        if not 1 <= args.timeout <= limit or row["expires"] <= now:
            raise ValueError("dynamic run deadline or timeout is outside approval")
        used = _row(db, "SELECT 1 FROM attempts WHERE run=? AND id=?", args.run, args.job)
        if used or _claim_row(db, args.job):
            raise ValueError("job ID already used")
        exclusive = args.account in FIXED_ACCOUNTS
        if exclusive and args.exclusive_account == 0:
            raise ValueError("fixed accounts require exclusivity")
        worktree = str(Path(args.worktree).resolve()) if args.worktree.strip() else ""
        paths = _write_scope(args.write_scope)
        expires = _claim_expiry(db, args, now, row["expires"])
        db.execute(
            """INSERT INTO dynamic_claims VALUES(?,?,?,?,?,?,?,?,?,?, 'pending',?,?,?)""",
            (
                args.job,
                args.run,
                args.expected_revision,
                args.parent_job,
                args.session,
                args.role,
                args.account,
                int(exclusive or bool(args.exclusive_account)),
                worktree,
                json.dumps(paths) if args.write_scope is not None else None,
                args.timeout,
                expires,
                now,
            ),
        )
        db.executemany(
            "INSERT INTO dynamic_write_leases VALUES(?,?)", ((p, args.job) for p in paths)
        )
    emit({"ok": True, "job": args.job, "expires_at": expires})


def _claim_expiry(db: sqlite3.Connection, args: argparse.Namespace, now: int, deadline: int) -> int:
    expires = min(now + int(args.timeout), deadline)
    if args.parent_job is None:
        return int(expires)
    parent = _claim_row(db, args.parent_job)
    if parent is None or (parent["phase"], parent["attempt_state"]) != ("running", "active"):
        raise ValueError("dynamic parent must be running with an active attempt")
    return min(expires, _lineage(db, parent, now))


def _release_dynamic(db: sqlite3.Connection, run: str, job: str, current: str, phase: str) -> None:
    sql = "UPDATE dynamic_claims SET phase=? WHERE run=? AND job=? AND phase=?"
    if db.execute(sql, (phase, run, job, current)).rowcount != 1:
        raise ValueError(f"expected a {current} dynamic claim")
    db.execute("DELETE FROM dynamic_write_leases WHERE job=?", (job,))


def cancel_dynamic(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    with db:
        db.execute("BEGIN IMMEDIATE")
        _release_dynamic(db, args.run, args.job, "pending", "cancelled")
    emit({"ok": True, "job": args.job})


def _event_result(db: sqlite3.Connection, run: str, ident: str, kind: str) -> dict[str, Any]:
    row = _row(db, "SELECT result FROM events WHERE run=? AND id=? AND kind=?", run, ident, kind)
    return (_parse_event_dict(row[0]) if row else None) or {}


def _admit_dynamic(
    db: sqlite3.Connection, args: argparse.Namespace, admit: Admission | None
) -> None:
    claim = dynamic_claim(db, args.run, args.id)
    route_id = f"route:{args.id}"
    if (
        admit is None
        or args.reserve
        or _row(db, "SELECT 1 FROM events WHERE run=? AND id=?", args.run, route_id)
    ):
        raise ValueError("dynamic launch requires fresh unmetered dispatcher admission")
    db.execute("UPDATE dynamic_claims SET phase='preflight' WHERE job=?", (args.id,))
    admit(db)
    _lineage(db, claim, int(time.time()))
    receipt = _event_result(db, args.run, route_id, "route-resolved")
    if receipt.get("dynamic_admission") is not True or claim["role"] != args.role:
        raise ValueError("missing dynamic dispatcher admission receipt")
    db.execute("UPDATE dynamic_claims SET phase='running' WHERE job=?", (args.id,))


def launch_run(
    db: sqlite3.Connection,
    args: argparse.Namespace,
    *,
    admit: Admission | None = None,
) -> None:
    with db:
        _launch_run(db, args, admit)
    emit({"ok": True, "attempt": args.id, "reserved": args.reserve})


def _launch_run(db: sqlite3.Connection, args: argparse.Namespace, admit: Admission | None) -> None:
    if args.reserve < 0:
        raise ValueError("reservation must be non-negative")
    if args.role not in ("builder", "reviewer"):
        raise ValueError("attempt role must be builder or reviewer")
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    row = db.execute("SELECT * FROM runs WHERE id=?", (args.run,)).fetchone()
    if unreconciled_overrun(db):
        raise ValueError(OVERRUN_REFUSAL)
    if row is None or row["revision"] != args.expected_revision:
        raise ValueError("stale or unknown run revision")
    deadline = db.execute("SELECT expires FROM deadlines WHERE run=?", (args.run,)).fetchone()
    if row["state"] != "approved" or (deadline and deadline["expires"] <= int(time.time())):
        raise ValueError("run is paused or its approved deadline has elapsed")
    if row["spec"] != args.spec or row["plan"] != args.plan:
        record_launch_rejection(db, args.run, args.id, row["revision"])
        db.commit()
        raise ValueError(APPROVAL_MISMATCH)
    if dynamic_policy_state(db, args.run) == "dynamic":
        _admit_dynamic(db, args, admit)
        _insert_launch(db, args)
        return
    limits = db.execute("SELECT cap, workers FROM project_limits WHERE id=1").fetchone()
    if not capacity_available(db, row["cap"], row["workers"], args.reserve, args.run):
        raise ValueError("run worker or budget limit reached")
    if not capacity_available(db, limits["cap"], limits["workers"], args.reserve, None):
        raise ValueError("worker or budget limit reached")
    if _row(db, "SELECT 1 FROM dynamic_claims WHERE run=? AND job=?", args.run, args.id):
        raise ValueError("job ID already used")
    if admit is not None:
        admit(db)
    _insert_launch(db, args)


def _insert_launch(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    db.execute(
        "INSERT INTO attempts(run,id,revision,state,reserved,role) VALUES(?,?,?,?,?,?)",
        (args.run, args.id, args.expected_revision, "active", args.reserve, args.role),
    )
    event(db, args.run, f"launch:{args.id}", "launch", {"reserve": args.reserve})


def record_launch_rejection(db: sqlite3.Connection, run: str, attempt: str, revision: int) -> None:
    """Record the rejected approval check without reserving a worker or retaining arguments."""
    db.execute(
        """INSERT OR IGNORE INTO events VALUES (?, ?, 'launch-rejected', ?, ?)""",
        (
            run,
            f"launch-rejected:{revision}:{attempt}",
            json.dumps({"attempt": attempt, "revision": revision}),
            int(time.time()),
        ),
    )


def metered_settlement_block(
    db: sqlite3.Connection, run: str, attempt: str, actual: int | None
) -> str | None:
    """Why a metered attempt cannot settle yet: unaccounted holds stay reserved until reconciled."""
    row = db.execute(
        """SELECT count(*) FILTER (WHERE accounted_for=0) AS open_requests,
           coalesce(sum(actual) FILTER (WHERE accounted_for=1), 0) AS accounted
           FROM metered_requests WHERE run=? AND attempt=?""",
        (run, attempt),
    ).fetchone()
    if row["open_requests"]:
        return (
            f"attempt has {row['open_requests']} unaccounted metered requests; "
            "their holds stay reserved until reconciled; the owner may run "
            "charge-held <run> <attempt> <reason> to charge each full hold"
        )
    if actual is not None and actual < row["accounted"]:
        return f"actual {actual} is below the accounted metered spend {row['accounted']}"
    return None


def _parse_event_dict(raw: object) -> dict[str, Any] | None:
    if not isinstance(raw, str):
        return None
    try:
        result = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    return result if isinstance(result, dict) else None


def _attempt_environment(db: sqlite3.Connection, run: str, attempt: str) -> str | None:
    """A missing route is local. An unreadable recorded route has unknown placement."""
    route = db.execute(
        "SELECT result FROM events WHERE run=? AND id=?", (run, f"route:{attempt}")
    ).fetchone()
    if route is None:
        return "local"
    parsed = _parse_event_dict(route["result"])
    if parsed is None:
        return None
    if "environment" not in parsed:
        return "local"
    environment = parsed["environment"]
    if not isinstance(environment, str) or not environment or environment.strip() != environment:
        return None
    return environment


def _is_codespace_attempt(db: sqlite3.Connection, run: str, attempt: str) -> bool:
    return _attempt_environment(db, run, attempt) == "gh-codespace"


def _has_remote_exit_event(db: sqlite3.Connection, run: str, attempt: str) -> bool:
    row = db.execute(
        "SELECT 1 FROM events WHERE run=? AND id=? AND kind='remote-terminated'",
        (run, f"remote-terminated:{attempt}"),
    ).fetchone()
    return row is not None


def remote_termination_block(db: sqlite3.Connection, run: str, attempt: str) -> str | None:
    """Keep a Codespace reservation until there is positive remote exit evidence."""
    environment = _attempt_environment(db, run, attempt)
    if environment is None:
        return "attempt has invalid route evidence; cannot determine execution environment"
    if environment != "gh-codespace" or _has_remote_exit_event(db, run, attempt):
        return None
    observed = db.execute(
        "SELECT result FROM events WHERE run=? AND id=? AND kind='worker-result'",
        (run, f"observed:{attempt}"),
    ).fetchone()
    result = _parse_event_dict(observed["result"]) if observed is not None else None
    if result is not None and result.get("remote_terminated") is True:
        return None
    return "remote gh-codespace attempt lacks confirmed termination; run confirm-remote-exit first"


def _dynamic_exit(result: Mapping[str, object]) -> bool:
    return type(result.get("returncode")) is int and result.get("local_terminated") is True


def _settle_local_claim(
    db: sqlite3.Connection, key: tuple[str, str], result: dict[str, Any], confirmed: bool = False
) -> dict[str, object]:
    if not (confirmed or _dynamic_exit(result)):
        raise ValueError("dynamic attempt lacks confirmed local termination")
    dynamic_claim(db, *key, phase="running")
    return {"completion_authorized": not confirmed and result.get("completion_authorized") is True}


def settle_run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if args.actual < 0:
        raise ValueError("actual cost must be non-negative")
    db.execute("BEGIN IMMEDIATE")
    try:
        blocked = remote_termination_block(db, args.run, args.id) or metered_settlement_block(
            db, args.run, args.id, args.actual
        )
        if blocked:
            raise ValueError(blocked)
        proof: dict[str, object] = {"actual": args.actual}
        dynamic = _row(db, "SELECT 1 FROM dynamic_claims WHERE run=? AND job=?", args.run, args.id)
        if dynamic:
            result = _event_result(db, args.run, f"observed:{args.id}", "worker-result")
            proof.update(_settle_local_claim(db, (args.run, args.id), result))
            event(db, args.run, f"settle:{args.id}", "settle", proof)
        cur = db.execute(
            "UPDATE attempts SET state='settled', settled=? "
            "WHERE run=? AND id=? AND state='active'",
            (args.actual, args.run, args.id),
        )
        if cur.rowcount != 1:
            raise ValueError("unknown or already settled")
        if not dynamic:
            event(db, args.run, f"settle:{args.id}", "settle", proof)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    emit({"ok": True, "attempt": args.id, "actual": args.actual})


def confirm_remote_exit(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    reason = args.reason.strip()
    if not reason:
        raise ValueError("confirm-remote-exit requires a reason")
    event_id = f"remote-terminated:{args.id}"
    payload = {"reason": reason, "remote_exec_id": args.remote_exec_id}
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute(
            "SELECT state FROM attempts WHERE run=? AND id=?", (args.run, args.id)
        ).fetchone()
        if row is None or row["state"] != "active":
            raise ValueError("unknown or not active attempt")
        if not _is_codespace_attempt(db, args.run, args.id):
            raise ValueError("confirm-remote-exit requires a gh-codespace attempt")
        existing = db.execute(
            "SELECT kind, result FROM events WHERE run=? AND id=?", (args.run, event_id)
        ).fetchone()
        if existing is None:
            event(db, args.run, event_id, "remote-terminated", payload)
        elif (
            existing["kind"] != "remote-terminated"
            or _parse_event_dict(existing["result"]) != payload
        ):
            raise ValueError("remote exit already recorded with conflicting evidence")
        db.commit()
    except BaseException:
        if db.in_transaction:
            db.rollback()
        raise
    emit({"ok": True, "run": args.run, "attempt": args.id, "kind": "remote-terminated"})


def record_overrun(
    db: sqlite3.Connection, run: str, attempt: str, request_id: str, reported: int
) -> None:
    """Keep a provider-reported cost above a request's max_cost.

    An open request stays unaccounted: the figure lives in an event, not in
    ``metered_requests.actual``, so every reader of ``actual IS NULL`` still sees a hold
    that cannot be released or settled; ``charge-held`` later books the larger of max_cost
    and this figure. If the owner already charged the request while it was in flight
    (accounted_for=1, booked at its hold), the booked actual is raised to the reported cost,
    and the attempt's settled figure and settlement record by the same difference, so the
    billed cost is never booked below what the provider reported. The event key makes a
    repeat raise ``IntegrityError`` and roll everything back, so the raise happens once.
    """
    db.execute("BEGIN IMMEDIATE")
    try:
        event(
            db,
            run,
            f"overrun:{attempt}:{request_id}",
            "overrun",
            {"request_id": request_id, "reported": reported},
        )
        row = db.execute(
            "SELECT actual, accounted_for FROM metered_requests "
            "WHERE run=? AND attempt=? AND request_id=?",
            (run, attempt, request_id),
        ).fetchone()
        if row is not None and row["accounted_for"] == 1 and int(row["actual"]) < reported:
            delta = reported - int(row["actual"])
            db.execute(
                """UPDATE metered_requests SET actual=?
                   WHERE run=? AND attempt=? AND request_id=? AND accounted_for=1 AND actual<?""",
                (reported, run, attempt, request_id, reported),
            )
            db.execute(
                "UPDATE attempts SET settled = settled + ? "
                "WHERE run=? AND id=? AND state IN ('settled','accepted')",
                (delta, run, attempt),
            )
            db.execute(
                "UPDATE attempt_settlements SET actual = actual + ? WHERE run=? AND attempt=?",
                (delta, run, attempt),
            )
        db.commit()
    except BaseException:
        db.rollback()
        raise


def charged_by_owner(db: sqlite3.Connection, run: str, attempt: str, request_id: str) -> bool:
    """Whether a charge-held event booked this request; read only, caller holds the transaction."""
    return (
        db.execute(
            """SELECT 1 FROM events e, json_each(e.result, '$.requests') j
               WHERE e.run=? AND e.kind='charge-held'
                 AND json_extract(e.result, '$.attempt')=?
                 AND json_extract(j.value, '$.request_id')=?""",
            (run, attempt, request_id),
        ).fetchone()
        is not None
    )


def reported_overrun(db: sqlite3.Connection, run: str, attempt: str, row: sqlite3.Row) -> int:
    found = db.execute(
        "SELECT result FROM events WHERE run=? AND kind='overrun' AND id=?",
        (run, f"overrun:{attempt}:{row['request_id']}"),
    ).fetchone()
    return int(json.loads(found["result"])["reported"]) if found else 0


def charge_held(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    """Owner exit for unknown usage: charge each unaccounted request its full hold.

    A failed or usage-less provider call may still have been billed, so the worst case is
    booked and never lowered later: the larger of max_cost and any provider-reported cost
    kept by an overrun. Each charge gets its own event, so the owner can charge again when
    a later request is left unaccounted. The attempt stays active; the owner then
    runs ``settle`` with an actual at or above the accounted spend to free the worker slot.
    """
    reason = str(args.reason).strip()
    if not reason:
        raise ValueError("charge-held requires the owner's reason")
    db.execute("BEGIN IMMEDIATE")
    try:
        state = db.execute(
            "SELECT state FROM attempts WHERE run=? AND id=?", (args.run, args.id)
        ).fetchone()
        if state is None or state["state"] != "active":
            raise ValueError("unknown or not active attempt")
        open_rows = db.execute(
            """SELECT request_id, max_cost FROM metered_requests
               WHERE run=? AND attempt=? AND accounted_for=0 ORDER BY request_id""",
            (args.run, args.id),
        ).fetchall()
        if not open_rows:
            raise ValueError("attempt has no unaccounted metered request")
        rows = [
            {
                "request_id": r["request_id"],
                "charge": max(int(r["max_cost"]), reported_overrun(db, args.run, args.id, r)),
            }
            for r in open_rows
        ]
        for row in rows:
            db.execute(
                """UPDATE metered_requests SET actual=?, accounted_for=1
                   WHERE run=? AND attempt=? AND request_id=? AND accounted_for=0""",
                (row["charge"], args.run, args.id, row["request_id"]),
            )
        requests = [{"request_id": r["request_id"], "charged": int(r["charge"])} for r in rows]
        total = sum(int(r["charge"]) for r in rows)
        # The first charge of an attempt keeps the plain id; later ones add the first request
        # they cover, which no other charge can share (a request is charged once).
        charge_id = f"charge-held:{args.id}"
        if db.execute(
            "SELECT 1 FROM events WHERE run=? AND id=?", (args.run, charge_id)
        ).fetchone():
            charge_id += f":{rows[0]['request_id']}"
        event(
            db,
            args.run,
            charge_id,
            "charge-held",
            {"attempt": args.id, "requests": requests, "total": total, "reason": reason},
        )
        db.commit()
    except BaseException:
        db.rollback()
        raise
    emit({"ok": True, "attempt": args.id, "charged": total, "requests": requests})


def recover_run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    """Reconcile interrupted settlement from recorded terminal evidence."""
    db.execute("BEGIN IMMEDIATE")
    try:
        confirmed = getattr(args, "confirmed_local_exit", None)
        settled, unresolved = _recover_attempts(db, args.run, confirmed)
        db.commit()
    except BaseException:
        if db.in_transaction:
            db.rollback()
        raise
    emit({"settled": settled, "awaiting_terminal_evidence": unresolved})


def _recover_attempts(
    db: sqlite3.Connection, run_id: str, confirmed: str | None = None
) -> tuple[list[str], list[str]]:
    run = db.execute(
        """SELECT policy FROM runs LEFT JOIN dispatch_policies ON runs.id=dispatch_policies.run
           WHERE runs.id=?""",
        (run_id,),
    ).fetchone()
    if run is None:
        raise ValueError("unknown run")
    unmetered = run["policy"] is not None and json.loads(run["policy"])["unmetered"] is True
    rows = db.execute(
        """SELECT a.id,a.reserved,e.result,c.expires_at AS claim_expiry FROM attempts a
           LEFT JOIN dynamic_claims c ON c.run=a.run AND c.job=a.id LEFT JOIN events e ON
           e.run=a.run AND e.id='observed:'||a.id AND e.kind='worker-result'
           WHERE a.run=? AND a.state='active' ORDER BY a.id""",
        (run_id,),
    ).fetchall()
    settled = []
    unresolved = []
    for row in rows:
        attempt = row["id"]
        result = _parse_event_dict(row["result"]) or {}
        dynamic = row["claim_expiry"] is not None
        confirmed_exit = (
            dynamic and confirmed == attempt and bool(result or row["claim_expiry"] <= time.time())
        )
        if (
            not unmetered
            or (dynamic and not (_dynamic_exit(result) or confirmed_exit))
            or row["reserved"] != 0
            or remote_termination_block(db, run_id, attempt)
            or (
                type(result.get("returncode")) is not int
                and not confirmed_exit
                and not (
                    _has_remote_exit_event(db, run_id, attempt)
                    and _is_codespace_attempt(db, run_id, attempt)
                )
            )
            or metered_settlement_block(db, run_id, attempt, None)
        ):
            unresolved.append(attempt)
            continue
        proof = {}
        if dynamic:
            proof = _settle_local_claim(db, (run_id, attempt), result, confirmed=confirmed_exit)
        event(db, run_id, f"settle:{attempt}", "settle", {"actual": 0, "recovered": True, **proof})
        db.execute(
            "UPDATE attempts SET state='settled',settled=0 WHERE run=? AND id=?",
            (run_id, attempt),
        )
        settled.append(attempt)
    if confirmed is not None and confirmed not in settled:
        raise ValueError("confirmed exit must identify an unsettled dynamic attempt")
    return settled, unresolved


DECISION_LABELS = {
    "owner": "Needs your decision",
    "applied": "Applied",
    "verified": "Verified",
    "resolved": "Resolved",
}


def decision_kind(payload: Mapping[str, object]) -> str:
    kind = str(payload.get("kind", "applied"))
    return kind if kind in DECISION_LABELS else "applied"


def rank_decisions(decisions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rank = {kind: index for index, kind in enumerate(DECISION_LABELS)}
    return sorted(decisions, key=lambda decision: rank[decision_kind(decision["payload"])])


def decision_summary(payload: Mapping[str, object]) -> str:
    summary = payload.get("summary") or payload.get("choice") or payload.get("action")
    return str(summary) if summary else json.dumps(dict(payload), sort_keys=True)


def resolve_decision_history(decisions: list[dict[str, Any]]) -> None:
    latest: dict[str, str] = {}
    for decision in reversed(decisions):
        replacement = latest.get(decision["id"])
        if replacement:
            decision["replaced_by"] = replacement
            decision["payload"]["kind"] = "resolved"
        previous = decision["payload"].get("supersedes")
        if isinstance(previous, str):
            latest.setdefault(previous, replacement or decision["id"])


def run_status(db: sqlite3.Connection, run: str) -> dict[str, Any]:
    row = db.execute("SELECT * FROM runs WHERE id=?", (run,)).fetchone()
    if row is None:
        raise ValueError("unknown run")
    attempts = db.execute(
        "SELECT id, revision, state, reserved, settled FROM attempts WHERE run=? ORDER BY id",
        (run,),
    ).fetchall()
    spend = dict(
        db.execute(
            """SELECT coalesce(sum(settled),0) AS spent,
                   coalesce(sum(CASE WHEN state='active' THEN reserved END),0) AS reserved
                   FROM attempts"""
        ).fetchone()
    )
    choices = [
        {
            "id": item["id"],
            "revision": item["revision"],
            "payload": json.loads(item["payload"]),
        }
        for item in db.execute(
            "SELECT id,revision,payload FROM decisions WHERE run=? "
            "AND coalesce(json_extract(payload,'$.kind'),'') != 'progress' ORDER BY revision",
            (run,),
        )
    ]
    resolve_decision_history(choices)
    return {
        "run": row["id"],
        "revision": row["revision"],
        "state": row["state"],
        "spec": row["spec"],
        "plan": row["plan"],
        "base_sha": row["base_sha"],
        "cap": row["cap"],
        "workers": row["workers"],
        "deadline_unix": db.execute(
            "SELECT (SELECT expires FROM deadlines WHERE run=?)", (run,)
        ).fetchone()[0],
        "project_spend": spend,
        "attempts": [dict(item) for item in attempts],
        "decisions": choices,
    }


def status_run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    report = run_status(db, args.run)
    if not args.text:
        emit(report)
        return
    print(f"{report['run']} · {report['state']} · revision {report['revision']}")
    spend = report["project_spend"]
    print(f"Project usage: {spend['spent']} spent, {spend['reserved']} reserved.")
    for decision in rank_decisions(report["decisions"]):
        payload = decision["payload"]
        label = DECISION_LABELS[decision_kind(payload)]
        print(f"{decision['id']} · {label} · {decision_summary(payload)}")


def commit_tree(sha: str) -> str:
    if re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", sha) is None:
        raise ValueError("candidate and merge must be full Git commit IDs")
    return subprocess.check_output(
        ["git", "rev-parse", "--verify", f"{sha}^{{tree}}"], text=True
    ).strip()


def require_non_reviewer_attempt(db: sqlite3.Connection, run: str, attempt: str) -> None:
    reviewer = db.execute(
        "SELECT 1 FROM attempts WHERE run=? AND id=? AND role='reviewer'", (run, attempt)
    ).fetchone()
    if reviewer is not None:
        raise ValueError("reviewer attempts cannot be accepted or merged")


def merged_run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if not args.target.startswith("refs/remotes/origin/"):
        raise ValueError("supply the freshly fetched origin target ref")
    tree = commit_tree(args.candidate)
    if commit_tree(args.merged_sha) != tree:
        raise ValueError("merged tree differs from the accepted candidate")
    subprocess.run(["git", "check-ref-format", args.target], check=True)
    subprocess.run(["git", "merge-base", "--is-ancestor", args.merged_sha, args.target], check=True)
    db.execute("BEGIN IMMEDIATE")
    require_non_reviewer_attempt(db, args.run, args.id)
    accepted = db.execute(
        "SELECT result FROM events WHERE run=? AND id=?", (args.run, f"accept:{args.id}")
    ).fetchone()
    if accepted is None or json.loads(accepted["result"]).get("candidate_sha") != args.candidate:
        raise ValueError("attempt was not accepted at this candidate SHA")
    payload = {
        "candidate_sha": args.candidate,
        "merged_sha": args.merged_sha,
        "target_ref": args.target,
        "tree": tree,
    }
    ident = f"merged:{args.id}"
    existing = db.execute(
        "SELECT result FROM events WHERE run=? AND id=?", (args.run, ident)
    ).fetchone()
    if existing is not None:
        if json.loads(existing["result"]) != payload:
            raise ValueError("attempt has a different recorded merge")
    else:
        event(db, args.run, ident, "merged", payload)
    db.commit()
    emit(payload)


def _scope_git(cwd: Path, *args: str) -> bytes:
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(cwd), *args],
        timeout=10,
    )


def check_dynamic_write_scope(
    db: sqlite3.Connection,
    run: str,
    job: str,
    cwd: Path,
    base: str,
    *,
    candidate: str | None = None,
) -> None:
    """Check exact reserved file paths against a builder worktree or candidate tree."""
    phase = "closed" if candidate is not None else "running"
    claim = dynamic_claim(db, run, job, phase=phase)
    if claim["role"] != "builder" or not claim["write_scope_lock"]:
        raise ValueError("dynamic write scope requires a builder reservation")
    allowed = {path.encode("utf-8") for path in _write_scope(claim["write_scope_lock"])}
    if candidate is None:
        leases = db.execute("SELECT path FROM dynamic_write_leases WHERE job=?", (job,))
        if cwd != Path(claim["worktree"]) or allowed != {row[0].encode("utf-8") for row in leases}:
            raise ValueError("dynamic write leases do not match the reservation")
    for sha in (base, candidate or base):
        if re.fullmatch(r"(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})", sha) is None:
            raise ValueError("dynamic write scope requires full Git commit IDs")
    tip = candidate or "HEAD"
    _scope_git(cwd, "merge-base", "--is-ancestor", base, tip)
    diff = (
        "diff",
        "--name-only",
        "-z",
        "--no-renames",
        "--no-ext-diff",
        "--ignore-submodules=none",
    )
    paths = _scope_git(cwd, *diff, base, tip, "--")
    if candidate is None:
        entries = _scope_git(cwd, "ls-files", "-v", "-z")
        if any(entry[:1] == b"S" or entry[:1].islower() for entry in entries.split(b"\0")):
            raise ValueError("dynamic builder worktree has hidden index changes")
        paths += _scope_git(cwd, *diff, "--cached", "HEAD", "--")
        paths += _scope_git(cwd, *diff, "--")
        paths += _scope_git(cwd, "ls-files", "--others", "-z")
    if set(paths.split(b"\0")) - allowed - {b""}:
        raise ValueError("dynamic builder changed files outside its reserved write scope")


def accept_run(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    with db:
        db.execute("BEGIN IMMEDIATE")
        _accept_attempt(db, args)
    emit({"ok": True, "attempt": args.id, "revision": args.expected_revision})


def _accept_attempt(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    require_non_reviewer_attempt(db, args.run, args.id)
    observed = db.execute(
        "SELECT result FROM events WHERE run=? AND id=?", (args.run, f"observed:{args.id}")
    ).fetchone()
    candidate = getattr(args, "candidate", None)
    if dynamic_policy_state(db, args.run) == "dynamic":
        if not (
            _event_result(db, args.run, f"settle:{args.id}", "settle").get("completion_authorized")
            is True
            and ancestors_authorized(db, args.run, args.id)
        ):
            raise ValueError("dynamic attempt or ancestor authority was superseded")
        base = _row(db, "SELECT base_sha FROM runs WHERE id=?", args.run)
        if candidate is None or base is None or base[0] is None:
            raise ValueError("dynamic builder acceptance requires a candidate and approved base")
        check_dynamic_write_scope(db, args.run, args.id, Path.cwd(), base[0], candidate=candidate)
    routed = db.execute(
        "SELECT 1 FROM events WHERE run=? AND id=?", (args.run, f"route:{args.id}")
    ).fetchone()
    if routed and observed is None:
        raise ValueError("worker observation is missing")
    if observed is not None and json.loads(observed["result"]).get("returncode") != 0:
        raise ValueError("worker failed or could not confirm its route")
    cursor = db.execute(
        """UPDATE attempts SET state='accepted' WHERE run=? AND id=? AND state='settled'
           AND COALESCE((SELECT r.revision FROM revalidated_attempts r
               WHERE (r.run,r.attempt)=(attempts.run,attempts.id)),revision)=?
           AND ?=(SELECT revision FROM runs WHERE id=? AND state='approved')""",
        (args.run, args.id, args.expected_revision, args.expected_revision, args.run),
    )
    if cursor.rowcount != 1:
        raise ValueError("attempt is unknown, unsettled, already accepted, or superseded")
    receipt: dict[str, object] = {"revision": args.expected_revision}
    if candidate is not None:
        receipt.update(candidate_sha=candidate, tree=commit_tree(candidate))
    event(db, args.run, f"accept:{args.id}", "accept", receipt)


RECORD_KEY = r"(?<![\w=-])(?P<key>task|agent|(?P<route>route)|model|fix-rounds|gates-first-pass)="
UNSTATED_PHRASE = r"not\s+(?:known|recorded)\b"
UNSTATED = r"n/a|unrecorded|" + UNSTATED_PHRASE
RECORD_TOKEN = re.compile(RECORD_KEY + rf"(?P<value>{UNSTATED_PHRASE}|[^\s`;)]+)")
CODE_RECORD_TOKEN = re.compile(
    RECORD_KEY + rf"(?P<value>(?(route)\S+|(?:{UNSTATED_PHRASE}|[^\s`;)]+)))"
)
INLINE_CODE = re.compile(r"(?<!`)(?P<fence>`+)(?!`)(?P<code>.*?)(?<!`)(?P=fence)(?!`)", re.DOTALL)
LIST_ITEM = re.compile(r"^(\s*)(?:[-+*]|\d+[.)])\s+")
HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.+)")
LABEL_SEPARATOR = re.compile(
    r"\([^()]*(?:\([^()]*\)[^()]*)*\)|" + INLINE_CODE.pattern + r"|[;,.]\s+", re.DOTALL
)
LEDGER_LABEL = re.compile(r"^(?:\*\*Ledger(?:\s+\([^)]*\))?:?\*\*:?[ \t]*|Ledger:\s*)")
EXPLICIT_PR = re.compile(r"\bPR\s*#(\d+)", re.IGNORECASE)
REVERT_TRAILER = re.compile(r"^This reverts commit\b[^\n]*", re.MULTILINE)
GIT_SHA = re.compile(r"[a-fA-F0-9]{4,64}")
FULL_GIT_SHA = re.compile(r"(?:[a-fA-F0-9]{40}|[a-fA-F0-9]{64})")


class RecordToken(NamedTuple):
    key: str
    value: str
    start: int
    end: int


class RecordFields(NamedTuple):
    agent: str | None
    route: str | None
    legacy_model: str | None
    fix_rounds: int | None
    gates_first_pass: str | None


class SourceRecord(NamedTuple):
    task: str | None
    pr: int | None
    context: str | None
    fields: RecordFields
    line: int
    raw_line: str
    unreadable: bool = False


RecordKey = tuple[str | None, str | None]


class TaskRecord:
    # A plain class: a dataclass needs sys.modules[__module__], which a file-path load lacks.
    def __init__(
        self,
        source: SourceRecord,
        ordinal: int,
        first_commit: str | None,
        last_commit: str | None,
        *,
        ambiguous: bool = False,
    ) -> None:
        self.source, self.ordinal = source, ordinal
        self.first_commit, self.last_commit = first_commit, last_commit
        self.corrections, self.ambiguous = 0, ambiguous

    def update(self, source: SourceRecord, commit: str | None) -> None:
        self.corrections += self.source.fields != source.fields
        self.source = source
        self.last_commit = commit

    def values(self) -> tuple[object, ...]:
        source = self.source
        unparsed = source.task is None or source.fields.agent is None or source.unreadable
        return (
            source.task,
            source.pr,
            source.context,
            self.ordinal,
            *source.fields,
            self.corrections,
            self.first_commit,
            self.last_commit,
            unparsed,
            self.ambiguous,
            source.line if unparsed else None,
            source.raw_line if unparsed else None,
        )


def ledger_items(content: str) -> Iterator[tuple[str | None, int, list[str]]]:
    heading = None
    lines: list[str] = []
    start, indent = 0, 0
    for number, line in enumerate(content.splitlines(), 1):
        header, marker = HEADING.match(line), LIST_ITEM.match(line)
        continuation = line.startswith((" " * (indent + 2), "\t"))
        if lines and (header or marker or (line.strip() and not continuation)):
            yield heading, start, lines
            lines = []
        if header:
            heading = header[1].strip()
        elif marker:
            lines, start, indent = [line], number, len(marker[1])
        elif lines:
            lines.append(line)
        elif RECORD_TOKEN.search(line):
            yield heading, number, [line]
    if lines:
        yield heading, start, lines


def tokens_between(
    pattern: re.Pattern[str], item: str, start: int, end: int
) -> Iterator[RecordToken]:
    for match in pattern.finditer(item, start, end):
        value = match["value"]
        if not match["route"]:
            value = value.rstrip(".,:!?")
        elif not (pattern is CODE_RECORD_TOKEN or item.startswith("`", match.end())):
            value = value.rstrip(".,")
        yield RecordToken(match["key"], value, match.start(), match.start("value") + len(value))


def record_tokens(item: str) -> Iterator[RecordToken]:
    start = 0
    for code in INLINE_CODE.finditer(item):
        yield from tokens_between(RECORD_TOKEN, item, start, code.start())
        yield from tokens_between(CODE_RECORD_TOKEN, item, *code.span("code"))
        start = code.end()
    yield from tokens_between(RECORD_TOKEN, item, start, len(item))


def record_starts(
    item: str, tokens: Iterable[RecordToken]
) -> Iterator[tuple[int, int, str | None]]:
    awaiting_agent = False
    previous_end = None
    for index, token in enumerate(tokens):
        if token.key == "task":
            awaiting_agent = True
            yield token.start, index, token.value
        elif token.key == "agent":
            if not awaiting_agent:
                start, task = legacy_task(item[: token.start], previous_end)
                yield start, index, task
            awaiting_agent = False
        elif previous_end is None:
            continue
        previous_end = token.end


def legacy_label_start(prefix: str, start: int, previous_end: int | None) -> int:
    # A first label can follow introductory prose. A comma in it is label text.
    boundary = start if previous_end is None else len(prefix)
    comma = None
    for match in LABEL_SEPARATOR.finditer(prefix, start):
        if previous_end is not None and match.start() < previous_end:
            continue
        separator = match[0][0]
        if (
            previous_end is not None
            and separator in ";,."
            and not prefix[previous_end : match.start()].strip(" `")
        ):
            return match.end()
        if separator in ";.":
            if previous_end is not None:
                return match.end()
            boundary = match.end()
        if previous_end is not None and separator == "," and comma is None:
            comma = match.end()
    if boundary == len(prefix) and comma is not None:
        return comma
    return boundary


def legacy_task(prefix: str, previous_end: int | None) -> tuple[int, str | None]:
    marker = LIST_ITEM.match(prefix)
    start = marker.end() if marker else 0
    ledger = LEDGER_LABEL.match(prefix[start:])
    if ledger:
        start += ledger.end()
    start = legacy_label_start(prefix, start, previous_end)
    label = prefix[start:].strip(" \t\n`*:")
    if not label or RECORD_TOKEN.search(label):
        return len(prefix), None
    return start, label


def pr_number(text: str, *, explicit: bool = False) -> int | None:
    matches = EXPLICIT_PR.findall(text)
    if not matches and not explicit:
        matches = re.findall(r"#(\d+)", text)
    if not matches:
        return None
    number = int(matches[-1])
    if number >= 2**63:
        raise ValueError(f"PR number exceeds SQLite INTEGER range: #{matches[-1]}")
    return number


def lead_in_pr(lead: str) -> int | None:
    # A lead-in ends at a colon with label text after it ("Ledger #339 owners (48): `Q-01").
    head, colon, label = lead.partition(":")
    if not colon or not label.strip(" \t\n`*") or re.search(r"[.;]\s", head):
        return None
    return pr_number(head)


def source_records(content: str) -> Iterator[SourceRecord]:
    for heading, line, raw_lines in ledger_items(content):
        item = "\n".join(raw_lines)
        tokens = list(record_tokens(item))
        starts = list(record_starts(item, tokens))
        heading_pr = pr_number(heading or "")
        lead_pr = lead_in_pr(item[: tokens[starts[0][1]].start]) if starts else None
        for (_, first, task), (end, stop, _) in pairwise([*starts, (len(item), len(tokens), None)]):
            anchor = tokens[first].start
            entry = item[anchor:end]
            fields: dict[str, str] = {}
            for token in tokens[first:stop]:
                fields.setdefault(token.key, token.value)
            # K3.2 excludes the prose cross-reference at line 524.
            if fields.keys() == {"agent"} and ", as recorded in their own entries above" in entry:
                continue
            pr = pr_number(task or "") or pr_number(entry, explicit=True) or lead_pr or heading_pr
            offset = item.count("\n", 0, anchor)
            rounds, gate = fields.get("fix-rounds", ""), fields.get("gates-first-pass", "")
            fix_rounds = int(rounds) if rounds.isdecimal() else None
            # A stated outcome that is neither readable nor an unstated marker is kept unparsed.
            unreadable = any(
                value and not re.fullmatch(readable + "|" + UNSTATED, value)
                for value, readable in ((rounds, r"\d+"), (gate, "[yn]"))
            )
            if fix_rounds is not None and fix_rounds >= 2**63:
                raise ValueError(f"fix-rounds exceeds SQLite INTEGER range at line {line + offset}")
            yield SourceRecord(
                task,
                pr,
                f"#{pr}" if pr is not None else heading,
                RecordFields(
                    fields.get("agent"),
                    fields.get("route"),
                    fields.get("model"),
                    fix_rounds,
                    gate if gate in ("y", "n") else None,
                ),
                line + offset,
                raw_lines[offset],
                unreadable,
            )


def match_record_group(
    known: list[TaskRecord],
    active: list[TaskRecord],
    incoming: list[SourceRecord],
    commit: str | None,
) -> list[TaskRecord]:
    active_ids = {row.ordinal for row in active}
    exact: dict[RecordFields, deque[TaskRecord]] = defaultdict(deque)
    for prior in active + [row for row in known if row.ordinal not in active_ids]:
        exact[prior.source.fields].append(prior)
    matched = [
        exact[source.fields].popleft() if exact[source.fields] else None for source in incoming
    ]
    used = {row.ordinal for row in matched if row is not None}
    remaining = deque(row for row in active if row.ordinal not in used)
    # A simultaneous count and field change leaves the unmatched identities uncertain.
    ambiguous = bool(remaining) and None in matched and len(remaining) != matched.count(None)
    if ambiguous:
        for prior in remaining:
            prior.ambiguous = True
    current = []
    for row, source in zip(matched, incoming, strict=True):
        if row is None and remaining and not ambiguous:
            row = remaining.popleft()
        if row is None:
            row = TaskRecord(source, len(known) + 1, commit, commit, ambiguous=ambiguous)
            known.append(row)
        else:
            row.update(source, commit)
        current.append(row)
    return current


def version_sources(content: bytes) -> Iterator[SourceRecord]:
    # A line with bytes that are not UTF-8 becomes a gap row; it never matches a task identity.
    escaped = content.decode("utf-8", errors="surrogateescape").splitlines()
    damaged = {n for n, line in enumerate(escaped, 1) if re.search("[\udc80-\udcff]", line)}
    text = content.decode("utf-8", errors="replace")
    yield from (source for source in source_records(text) if source.line not in damaged)
    lines = text.splitlines()
    empty = RecordFields(None, None, None, None, None)
    for line in sorted(damaged):
        yield SourceRecord(None, None, None, empty, line, lines[line - 1])


def rebuild_task_records(versions: Iterable[tuple[str | None, bytes]]) -> list[TaskRecord]:
    known: dict[RecordKey, list[TaskRecord]] = defaultdict(list)
    active: dict[RecordKey, list[TaskRecord]] = {}
    previous = None
    for commit, content in versions:
        if content == previous:
            continue
        previous = content
        incoming: dict[RecordKey, list[SourceRecord]] = defaultdict(list)
        for source in version_sources(content):
            incoming[source.task, source.context].append(source)
        active = {
            key: match_record_group(known[key], active.get(key, []), sources, commit)
            for key, sources in incoming.items()
        }
    return [row for rows in known.values() for row in rows]


def git_bytes(*command: str) -> bytes:
    return subprocess.check_output(["git", *command])


def git(*command: str) -> str:
    return git_bytes(*command).decode("utf-8", errors="replace").strip()


def resolve_commit(revision: str) -> str | None:
    if revision.startswith("-"):
        return None
    try:
        return git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{revision}^{{commit}}")
    except subprocess.CalledProcessError as exc:
        if exc.returncode != 1:
            raise
        return None


def verification_history(revision: str) -> Iterator[tuple[str, bytes]]:
    changes = git(
        "log",
        "--first-parent",
        "--reverse",
        "--raw",
        "--no-abbrev",
        "--no-renames",
        "--no-notes",
        "--no-show-signature",
        "--diff-merges=first-parent",
        "--format=%H",
        "--end-of-options",
        revision,
        "--",
        ":(top,literal)VERIFICATION.md",
    )
    commit = ""
    for line in changes.splitlines():
        if line.startswith(":"):
            _, mode, _, blob, _ = line.split(maxsplit=4)
            content = git_bytes("cat-file", "blob", blob) if mode != "000000" else b""
            yield commit, content
        elif line:
            commit = line


class HistoryCommit(NamedTuple):
    parents: list[str]
    subject: str
    body: str


def reachable_commits(revision: str) -> dict[str, HistoryCommit]:
    output = git(
        "log",
        "-z",
        "--no-notes",
        "--no-show-signature",
        "--format=%H%x00%P%x00%s%x00%b",
        "--end-of-options",
        revision,
        "--",
    )
    fields = iter(output.removesuffix("\0").split("\0"))
    return {
        sha: HistoryCommit(parents.split(), subject, body)
        for sha, parents, subject, body in zip(fields, fields, fields, fields, strict=True)
    }


def first_parent_introductions(
    revision: str, history: Mapping[str, HistoryCommit]
) -> dict[str, tuple[int, str]]:
    spine = []
    cursor = revision
    while cursor in history:
        spine.append(cursor)
        parents = history[cursor].parents
        if not parents:
            break
        cursor = parents[0]
    introductions: dict[str, tuple[int, str]] = {}
    # Walking oldest to newest assigns each side-branch commit to its first introduction.
    for index, commit in enumerate(reversed(spine)):
        pending = [commit]
        while pending:
            sha = pending.pop()
            if sha in history and sha not in introductions:
                introductions[sha] = (index, commit)
                pending.extend(history[sha].parents)
    return introductions


def main_first_parents(revision: str) -> set[str] | None:
    tips = {
        tip
        for ref in ("refs/remotes/origin/main", "refs/heads/main")
        if (tip := resolve_commit(ref)) is not None
    }
    if not tips:
        return None
    return set(
        git("rev-list", "--first-parent", "--end-of-options", *sorted(tips), "--").splitlines()
    )


class Escape(NamedTuple):
    sha: str
    status: str
    target_sha: str | None = None
    pr: int | None = None
    post_merge: bool | None = None
    evidence: str | None = None


def post_merge_revert(
    revert: str,
    target: str,
    history: Mapping[str, HistoryCommit],
    introductions: Mapping[str, tuple[int, str]],
    *,
    shallow: bool,
) -> bool | None:
    if target not in history:
        return None if shallow else False
    introduced_target, introduced_revert = introductions.get(target), introductions.get(revert)
    if introduced_target is None or introduced_revert is None:
        return None
    revert_index, _ = introduced_revert
    target_index, containing = introduced_target
    parents = history[containing].parents
    if shallow and not parents and target_index != revert_index:
        return None
    return target_index < revert_index


def commit_escape(
    sha: str,
    history: Mapping[str, HistoryCommit],
    introductions: Mapping[str, tuple[int, str]],
    *,
    shallow: bool,
    mainline: set[str] | None,
) -> Escape | None:
    item = history[sha]
    trailer = REVERT_TRAILER.search(item.body)
    if trailer is None and not item.subject.lower().startswith("revert"):
        return None
    pr = pr_number(history[introductions[sha][1]].subject)
    if trailer is None:
        return Escape(sha, "candidate", pr=pr)
    suffix = trailer[0].removeprefix("This reverts commit").split(maxsplit=1)
    hint = suffix[0].rstrip(".,").lower() if suffix else ""
    target = hint if hint in history else resolve_commit(hint) if GIT_SHA.fullmatch(hint) else None
    if target is not None and not target.startswith(hint):
        target = None
    if target is None:
        return Escape(sha, "unresolved-target", pr=pr, evidence=trailer[0])
    post_merge = post_merge_revert(sha, target, history, introductions, shallow=shallow)
    # A divergent tip can have a first-parent container that is still unmerged.
    if post_merge:
        post_merge = None if mainline is None else introductions[target][1] in mainline
    return Escape(sha, "verified-revert", target, pr, post_merge)


def store_escapes(db: sqlite3.Connection, escapes: Iterable[Escape]) -> None:
    db.executemany(
        """INSERT INTO escapes (sha, status, target_sha, pr, post_merge, evidence)
           VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(sha) DO UPDATE SET target_sha=excluded.target_sha, pr=excluded.pr,
             post_merge=excluded.post_merge,
             status=CASE WHEN escapes.status='confirmed-escape' THEN escapes.status
                         ELSE excluded.status END,
             evidence=CASE WHEN escapes.status='confirmed-escape' THEN escapes.evidence
                           ELSE excluded.evidence END""",
        escapes,
    )


def import_records(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    revision = None
    history: dict[str, HistoryCommit] = {}
    escapes: list[Escape] = []
    if args.files:
        records = rebuild_task_records((None, file.read_bytes()) for file in args.files)
    else:
        requested = "origin/main" if args.rev is None else args.rev
        revision = resolve_commit(requested)
        if revision is None:
            raise ValueError(f"unknown import revision: {requested}")
        records = rebuild_task_records(verification_history(revision))
        history = reachable_commits(revision)
        introductions = first_parent_introductions(revision, history)
        shallow = git("rev-parse", "--is-shallow-repository") == "true"
        mainline = main_first_parents(revision)
        escapes = [
            escape
            for sha in history
            if (
                escape := commit_escape(
                    sha, history, introductions, shallow=shallow, mainline=mainline
                )
            )
            is not None
        ]
    db.execute("BEGIN IMMEDIATE")
    db.execute("DELETE FROM task_records")
    db.executemany(
        "INSERT INTO task_records VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (row.values() for row in records),
    )
    if revision is not None:
        db.execute("DELETE FROM import_scope")
        store_escapes(db, escapes)
        known = {
            row["sha"]
            for row in db.execute("SELECT sha FROM escapes WHERE status='confirmed-escape'")
        }
        derived = {escape.sha for escape in escapes}
        confirmed_only = (known & history.keys()) - derived
        store_escapes(
            db,
            (
                Escape(
                    sha, "confirmed-escape", pr=pr_number(history[introductions[sha][1]].subject)
                )
                for sha in confirmed_only
            ),
        )
        db.execute("INSERT INTO import_scope VALUES (?, NULL)", (revision,))
        db.executemany(
            "INSERT INTO import_scope VALUES (?, ?)",
            ((revision, sha) for sha in sorted(derived | confirmed_only)),
        )
    db.commit()
    emit({"ok": True, "revision": revision, "tasks": len(records)})


def imported_revision(db: sqlite3.Connection) -> str | None:
    row = db.execute("SELECT revision FROM import_scope WHERE sha IS NULL").fetchone()
    return str(row["revision"]) if row is not None else None


def escape_is_reachable(sha: str, revision: str) -> bool:
    if FULL_GIT_SHA.fullmatch(revision) is None:
        raise ValueError("stored import revision must be a full Git commit SHA")
    try:
        git_bytes("merge-base", "--is-ancestor", "--end-of-options", sha, revision)
    except subprocess.CalledProcessError as exc:
        if exc.returncode != 1:
            raise
        return False
    return True


def link_escape(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if args.confirm != (args.evidence is not None) or (args.confirm and not args.evidence.strip()):
        raise ValueError("confirming an escape requires --confirm and nonblank --evidence")
    if GIT_SHA.fullmatch(args.sha) is None:
        raise ValueError("link-escape requires a Git commit SHA")
    sha = resolve_commit(args.sha.lower())
    if sha is None or not sha.startswith(args.sha.lower()):
        raise ValueError("unknown escape commit")
    if not args.confirm:
        existing = db.execute("SELECT * FROM escapes WHERE sha=?", (sha,)).fetchone()
        if existing is None:
            raise ValueError("unknown escape")
        emit(dict(existing))
        return

    revision = imported_revision(db)
    reachable = revision is not None and escape_is_reachable(sha, revision)
    db.execute("BEGIN IMMEDIATE")
    if imported_revision(db) != revision:
        raise ValueError("imported revision changed during escape confirmation; retry link-escape")
    db.execute("INSERT OR IGNORE INTO escapes (sha, status) VALUES (?, 'confirmed-escape')", (sha,))
    if reachable:
        db.execute("INSERT OR IGNORE INTO import_scope VALUES (?, ?)", (revision, sha))
    db.execute(
        "UPDATE escapes SET status='confirmed-escape', evidence=? WHERE sha=?", (args.evidence, sha)
    )
    result = dict(db.execute("SELECT * FROM escapes WHERE sha=?", (sha,)).fetchone())
    db.commit()
    if revision is None:
        result["warning"] = (
            "No revision has been imported, so report will not count this escape "
            "until import-records --rev runs."
        )
    emit(result)


def escape_counts(db: sqlite3.Connection) -> dict[str, object]:
    counts = dict.fromkeys(
        ("candidate", "verified-revert", "unresolved-target", "confirmed-escape"), 0
    )
    by_merge = dict.fromkeys(("true", "false", "null"), 0)
    for row in db.execute(
        "SELECT status, post_merge, count(*) AS total FROM escapes JOIN import_scope USING (sha) "
        "GROUP BY status, post_merge"
    ):
        counts[row["status"]] += row["total"]
        if row["status"] == "verified-revert":
            labels = {1: "true", 0: "false", None: "null"}
            by_merge[labels[row["post_merge"]]] = row["total"]
    return {**counts, "verified_by_post_merge": by_merge}


def owner_route_switches(db: sqlite3.Connection) -> Iterator[dict[str, str]]:
    for row in db.execute(
        """SELECT decisions.run, id, policy, json_extract(payload, '$.policy_sha256') AS digest
           FROM decisions LEFT JOIN dispatch_policies USING (run)
           WHERE json_extract(payload, '$.action')='owner-route-switch'
           ORDER BY decisions.run, revision, id"""
    ):
        policy = row["policy"]
        linked = (
            policy is not None
            and hashlib.sha256(policy.encode("utf-8")).hexdigest() == row["digest"]
        )
        yield {"run": row["run"], "id": row["id"], "status": "linked" if linked else "unlinked"}


def record_report(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    db.execute("BEGIN")
    routes = [
        dict(row)
        for row in db.execute(
            """SELECT coalesce(route,'unknown') AS route, count(*) AS tasks,
                  avg(gates_first_pass='y') AS first_pass_rate, avg(fix_rounds) AS mean_fix_rounds,
                  count(CASE WHEN fix_rounds > 2 THEN 1 END) AS above_two
           FROM task_records GROUP BY 1 ORDER BY 1"""
        )
    ]
    quality = dict(
        db.execute(
            "SELECT coalesce(sum(unparsed),0) AS unparsed, coalesce(sum(ambiguous),0) AS ambiguous "
            "FROM task_records"
        ).fetchone()
    )
    revision = imported_revision(db)
    escapes, switches = escape_counts(db), list(owner_route_switches(db))
    db.commit()
    if args.json:
        emit(
            {
                "revision": revision,
                "routes": routes,
                "escapes": escapes,
                **quality,
                "owner_route_switches": switches,
            }
        )
        return
    print("Route | Tasks | First-pass rate | Mean fix rounds | Above 2 rounds")
    for row in routes:
        print(" | ".join("—" if value is None else str(value) for value in row.values()))
    for name, value in {**escapes, **quality}.items():
        print(f"{name}: {value}")
    for switch in switches:
        print(f"{switch['run']} · {switch['id']} · {switch['status']}")


def project_database() -> Path:
    common = subprocess.check_output(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], text=True
    ).strip()
    git_dir = Path(common)
    if git_dir.name != ".git":
        raise ValueError("use --db to choose the coordinator ledger for this repository layout")
    return git_dir.parent / ".superpowers" / "dev.sqlite"


def approval_card(args: argparse.Namespace) -> None:
    """Read current document bytes and Git context without starting a run."""

    def git_text(*command: str) -> str:
        return git_bytes(*command).decode().strip()

    root = Path(git_text("rev-parse", "--show-toplevel")).resolve(strict=True)
    files = {key: Path(getattr(args, key)).resolve(strict=True) for key in ("spec", "plan")}
    if any(not path.is_relative_to(root) for path in files.values()):
        raise ValueError("approval documents must belong to the current project checkout")
    emit(
        {
            "checkout": str(root),
            "ledger": str(args.db or project_database()),
            "candidate": git_text("rev-parse", "HEAD"),
            "base_sha": git_text("rev-parse", "--verify", "origin/main"),
            "branch": git_text("branch", "--show-current"),
            "target": "origin/main",
            "cached_target": git_text("rev-parse", "--verify", "origin/main"),
            "dirty": bool(git_text("status", "--porcelain")),
            "documents": {
                key: {
                    "path": str(path.relative_to(root)),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
                for key, path in files.items()
            },
        }
    )


def add_approval_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    start = argparse.ArgumentParser(add_help=False)
    start.add_argument("run")
    start.add_argument("spec")
    start.add_argument("plan")
    start.add_argument("cap", type=int)
    start.add_argument("workers", type=int)
    sub.add_parser("start", parents=[start])
    approve = sub.add_parser("approve", parents=[start])
    approve.add_argument("--dynamic-decision")
    approve.add_argument("--dispatch-policy", type=Path)
    approve.add_argument("--shown-policy")
    approve.add_argument("--base", required=True)
    approve.add_argument("--shown-base", required=True)
    approve.add_argument("deadline", type=int)
    approve.add_argument("shown_spec", help="SHA-256 in the approved spec and plan card")
    approve.add_argument("shown_plan", help="SHA-256 in the approved spec and plan card")


def add_claim_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    claim = sub.add_parser("claim-dynamic")
    claim.add_argument("run")
    claim.add_argument("job")
    claim.add_argument("--expected-revision", type=int, required=True)
    for name in ("session", "account", "worktree"):
        claim.add_argument(f"--{name}", required=True)
    claim.add_argument("--role", choices=("builder", "reviewer"), required=True)
    claim.add_argument("--timeout", type=int, required=True)
    claim.add_argument("--parent-job")
    claim.add_argument("--exclusive-account", action=argparse.BooleanOptionalAction)
    claim.add_argument("--no-exclusive", dest="exclusive_account", action="store_false")
    claim.add_argument("--write-scope")
    cancel = sub.add_parser("cancel-dynamic")
    cancel.add_argument("run")
    cancel.add_argument("job")


def add_settlement_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    settle = sub.add_parser("settle")
    settle.add_argument("run")
    settle.add_argument("id")
    settle.add_argument("actual", type=int)
    remote_exit = sub.add_parser("confirm-remote-exit")
    remote_exit.add_argument("run")
    remote_exit.add_argument("id", metavar="attempt")
    remote_exit.add_argument("--reason", required=True)
    remote_exit.add_argument("--remote-exec-id")
    charge = sub.add_parser("charge-held")
    charge.add_argument("run")
    charge.add_argument("id")
    charge.add_argument("reason")
    reconcile = sub.add_parser("reconcile")
    reconcile.add_argument("run")
    reconcile.add_argument("id")
    reconcile.add_argument("actual", type=int)
    reconcile.add_argument("reason")
    accept = sub.add_parser("accept")
    accept.add_argument("run")
    accept.add_argument("id")
    accept.add_argument("expected_revision", type=int)
    accept.add_argument("--candidate")
    merged = sub.add_parser("merged")
    for field in ("run", "id", "candidate", "merged_sha", "target"):
        merged.add_argument(field)


def add_record_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    sources = sub.add_parser("import-records").add_mutually_exclusive_group()
    sources.add_argument("--rev")
    sources.add_argument("--files", nargs="+", type=Path)
    link = sub.add_parser("link-escape")
    link.add_argument("sha")
    link.add_argument("--confirm", action="store_true")
    link.add_argument("--evidence")
    sub.add_parser("report").add_argument("--json", action="store_true")


def arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    card = sub.add_parser("card")
    card.add_argument("spec")
    card.add_argument("plan")
    add_approval_commands(sub)
    explain = sub.add_parser("explain")
    explain.add_argument("run")
    explain.add_argument("id")
    decision = argparse.ArgumentParser(add_help=False)
    decision.add_argument("run")
    decision.add_argument("id")
    decision.add_argument("expected_revision", type=int)
    decision.add_argument("payload")
    sub.add_parser("decision", parents=[decision])
    sub.add_parser("note", parents=[decision])
    attempt = sub.add_parser("launch")
    attempt.add_argument("run")
    attempt.add_argument("id")
    attempt.add_argument("expected_revision", type=int)
    attempt.add_argument("reserve", type=int)
    attempt.add_argument("spec")
    attempt.add_argument("plan")
    attempt.add_argument("--role", choices=("builder", "reviewer"), required=True)
    add_claim_commands(sub)
    sub.add_parser("enable-dynamic-guard").add_argument("--external-table")
    sub.add_parser("rollback-dynamic")
    recover = sub.add_parser("recover")
    recover.add_argument("run")
    recover.add_argument("--confirmed-local-exit", help="Confirm local process group exit for JOB")
    status = sub.add_parser("status")
    status.add_argument("run")
    status.add_argument("--text", action="store_true")
    add_settlement_commands(sub)
    add_record_commands(sub)
    metered = sub.add_parser("metered-policy")
    metered.add_argument("run")
    metered.add_argument("policy", type=Path)
    metered.add_argument("--shown-policy", required=True)
    metered.add_argument("--client", default="openchamber")
    budget = sub.add_parser("set-budget")
    budget.add_argument("run")
    budget.add_argument("cap", type=int)
    budget.add_argument("project_cap", type=int)
    deadline = sub.add_parser("set-deadline")
    deadline.add_argument("run")
    deadline.add_argument("expires", type=int)
    return parser.parse_args()


def main() -> int:
    handlers: dict[str, Callable[[sqlite3.Connection, argparse.Namespace], None]] = {
        "start": start_run,
        "approve": approve_run,
        "explain": explain_run,
        "decision": decision_run,
        "note": decision_run,
        "launch": launch_run,
        "claim-dynamic": claim_dynamic,
        "enable-dynamic-guard": enable_dynamic_guard,
        "rollback-dynamic": rollback_dynamic,
        "cancel-dynamic": cancel_dynamic,
        "settle": settle_run,
        "confirm-remote-exit": confirm_remote_exit,
        "charge-held": charge_held,
        "reconcile": reconcile_run,
        "recover": recover_run,
        "status": status_run,
        "accept": accept_run,
        "merged": merged_run,
        "metered-policy": add_metered_policy,
        "set-budget": set_budget,
        "set-deadline": set_deadline,
        "import-records": import_records,
        "link-escape": link_escape,
        "report": record_report,
    }
    try:
        args = arguments()
        if args.command == "card":
            approval_card(args)
            return 0
        args.db = args.db or project_database()
        with connect(args.db) as db:
            if args.command == "init":
                emit({"ok": True, "db": str(args.db)})
            else:
                handlers[args.command](db, args)
    except (OSError, TypeError, ValueError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
