"""IQ slice 2 workflow schema (`iq2chat` v1): chains, steps, view-first, and run drafts."""

from __future__ import annotations

from deploy_workflow.iq import install


def _hex(c: str, n: int) -> str:
    return (
        f"typeof({c})='text' AND length({c})={n}"
        f" AND {c} NOT GLOB '*[^0-9a-f]*' AND instr({c},char(0))=0"
    )


def _pint(c: str) -> str:
    return f"typeof({c})='integer' AND {c}>0"


def _table(
    name: str, ddl: str, dup: str, *, indexes: tuple[str, ...] = (), upd: str = "1"
) -> tuple[str, ...]:
    return (
        ddl.strip(), *indexes,
        f"CREATE TRIGGER {name}_no_replacement BEFORE INSERT ON {name} BEGIN {dup.strip()} END;",
        f"CREATE TRIGGER {name}_positive_rowid AFTER INSERT ON {name}"
        " WHEN NEW.rowid<=0 BEGIN SELECT RAISE(ABORT,'invalid row id'); END;",
        f"CREATE TRIGGER {name}_guard_update BEFORE UPDATE ON {name}"
        f" WHEN {upd} BEGIN SELECT RAISE(ABORT,'update refused'); END;",
        f"CREATE TRIGGER {name}_no_delete BEFORE DELETE ON {name}"
        " BEGIN SELECT RAISE(ABORT,'delete refused'); END;",
    )


_ST = "'queued','running','needs_you','blocked','stopped','failed','ready'"
_OUT = "'use_run','use_run_with_gap','use_files','draft_run'"
_PT = "'direction','call','order_of_names','what_would_change'"
DDL: tuple[str, ...] = (
    *_table(
        "iq_chains",
        f"CREATE TABLE iq_chains (id TEXT PRIMARY KEY NOT NULL CHECK ({_hex('id', 32)}), session_id"
        f" TEXT NOT NULL REFERENCES sessions(id) CHECK ({_hex('session_id', 32)}), owner_id"
        f" INTEGER NOT NULL CHECK ({_pint('owner_id')}), plan_key TEXT NOT NULL CHECK"
        f" ({_hex('plan_key', 64)}), mode TEXT NOT NULL CHECK (mode IN ('auto','guided','grill')),"
        " thesis_version_id INTEGER REFERENCES thesis_versions(id) CHECK (thesis_version_id IS"
        f" NULL OR ({_pint('thesis_version_id')})), evidence_outcome TEXT NOT NULL CHECK"
        f" (evidence_outcome IN ({_OUT})), state TEXT NOT NULL CHECK (state IN ({_ST})), rev"
        " INTEGER NOT NULL CHECK (typeof(rev)='integer' AND rev>=1), created_at TEXT NOT NULL,"
        " updated_at TEXT NOT NULL)",
        "SELECT RAISE(ABORT,'row already exists') WHERE EXISTS(SELECT 1 FROM iq_chains WHERE"
        " id=NEW.id); SELECT RAISE(ABORT,'invalid initial chain') WHERE NEW.state<>'queued' OR"
        " NEW.rev<>1 OR NOT EXISTS(SELECT 1 FROM sessions WHERE id=NEW.session_id AND"
        " owner_id=NEW.owner_id);",
        indexes=("CREATE UNIQUE INDEX one_active_chain_per_plan ON iq_chains(session_id,plan_key)"
                 " WHERE state IN ('queued','running','needs_you','blocked','stopped');",),
        upd="NOT (NEW.id IS OLD.id AND NEW.session_id IS OLD.session_id AND NEW.owner_id IS OLD."
        "owner_id AND NEW.plan_key IS OLD.plan_key AND NEW.mode IS OLD.mode AND NEW."
        "thesis_version_id IS OLD.thesis_version_id AND NEW.evidence_outcome IS OLD."
        "evidence_outcome AND NEW.created_at IS OLD.created_at AND typeof(NEW.rev)='integer' AND"
        " NEW.rev=OLD.rev+1 AND OLD.state NOT IN ('ready','failed'))",
    ),
    *_table(
        "iq_chain_steps",
        f"CREATE TABLE iq_chain_steps (chain_id TEXT NOT NULL REFERENCES iq_chains(id) CHECK"
        f" ({_hex('chain_id', 32)}), idx INTEGER NOT NULL CHECK (typeof(idx)='integer' AND idx>=0),"
        " skill_id TEXT NOT NULL, topic_key TEXT, depends_on TEXT NOT NULL, required_points TEXT"
        f" NOT NULL, state TEXT NOT NULL CHECK (state IN ({_ST})), message_id INTEGER REFERENCES"
        f" messages(id) CHECK (message_id IS NULL OR ({_pint('message_id')})), hold_id INTEGER"
        f" REFERENCES holds(id) CHECK (hold_id IS NULL OR ({_pint('hold_id')})), cause TEXT,"
        " PRIMARY KEY (chain_id, idx))",
        "SELECT RAISE(ABORT,'row already exists') WHERE EXISTS(SELECT 1 FROM iq_chain_steps WHERE"
        " rowid=NEW.rowid OR (chain_id=NEW.chain_id AND idx=NEW.idx)); SELECT RAISE(ABORT,'invalid"
        " initial step') WHERE NEW.state<>'queued' OR NEW.message_id IS NOT NULL OR NEW.hold_id"
        " IS NOT NULL;",
        upd="NOT (NEW.chain_id IS OLD.chain_id AND NEW.idx IS OLD.idx AND NEW.skill_id IS OLD."
        "skill_id AND NEW.topic_key IS OLD.topic_key AND NEW.depends_on IS OLD.depends_on AND NEW."
        "required_points IS OLD.required_points AND ((OLD.state='queued' AND NEW.state IN"
        " ('running','needs_you','blocked','stopped')) OR (OLD.state='needs_you' AND NEW.state IN"
        " ('queued','running','blocked','stopped')) OR (OLD.state='running' AND NEW.state IN"
        " ('ready','failed','stopped')) OR (OLD.state='stopped' AND NEW.state IN ('queued',"
        "'running','blocked')) OR (OLD.state='blocked' AND NEW.state='blocked')) AND"
        " (OLD.message_id IS NULL OR NEW.message_id IS OLD.message_id OR (OLD.state='stopped' AND"
        " OLD.cause='interrupted' AND NEW.state='running')) AND (OLD.hold_id IS NULL OR"
        " NEW.hold_id IS OLD.hold_id OR (OLD.state='stopped' AND OLD.cause='interrupted' AND"
        " NEW.state='running')) AND NOT (OLD.state='stopped' AND OLD.cause='interrupted' AND"
        " NEW.state='running' AND (NEW.cause IS NOT NULL OR NEW.message_id IS NULL OR NEW.hold_id"
        " IS NULL)) AND (NEW.message_id IS NULL OR EXISTS(SELECT 1 FROM messages WHERE id=NEW."
        "message_id AND session_id=(SELECT session_id FROM iq_chains WHERE id=NEW.chain_id))) AND"
        " (NEW.hold_id IS NULL OR (NEW.message_id IS NOT NULL AND EXISTS(SELECT 1 FROM holds"
        " WHERE id=NEW.hold_id AND message_id=NEW.message_id))))",
    ),
    *_table(
        "iq_view_first",
        f"CREATE TABLE iq_view_first (id INTEGER PRIMARY KEY NOT NULL CHECK ({_pint('id')}),"
        f" owner_id INTEGER NOT NULL CHECK ({_pint('owner_id')}), session_id TEXT REFERENCES"
        f" sessions(id) CHECK (session_id IS NULL OR ({_hex('session_id', 32)})), chain_id TEXT"
        f" REFERENCES iq_chains(id) CHECK (chain_id IS NULL OR ({_hex('chain_id', 32)})),"
        " thesis_version_id INTEGER REFERENCES thesis_versions(id) CHECK (thesis_version_id IS"
        f" NULL OR ({_pint('thesis_version_id')})), subject_key TEXT, point TEXT NOT NULL CHECK"
        f" (point IN ({_PT})), text TEXT NOT NULL CHECK (typeof(text)='text' AND length(trim(text))"
        " BETWEEN 1 AND 2000 AND instr(text,char(0))=0), created_at TEXT NOT NULL)",
        "SELECT RAISE(ABORT,'row already exists') WHERE EXISTS(SELECT 1 FROM iq_view_first WHERE"
        " id=NEW.id); SELECT RAISE(ABORT,'owner mismatch') WHERE (NEW.session_id IS NOT NULL AND"
        " NOT EXISTS(SELECT 1 FROM sessions WHERE id=NEW.session_id AND owner_id=NEW.owner_id)) OR"
        " (NEW.chain_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM iq_chains WHERE id=NEW.chain_id"
        " AND owner_id=NEW.owner_id)) OR (NEW.session_id IS NOT NULL AND NEW.chain_id IS NOT NULL"
        " AND NOT EXISTS(SELECT 1 FROM iq_chains WHERE id=NEW.chain_id AND"
        " session_id=NEW.session_id));",
        indexes=("CREATE INDEX iq_view_first_lookup ON iq_view_first(owner_id,thesis_version_id,"
                 "point);", "CREATE INDEX iq_view_first_session ON iq_view_first(session_id,"
                 "chain_id,point);"),
    ),
    *_table(
        "iq_run_drafts",
        f"CREATE TABLE iq_run_drafts (id TEXT PRIMARY KEY NOT NULL CHECK ({_hex('id', 32)}),"
        f" session_id TEXT NOT NULL REFERENCES sessions(id) CHECK ({_hex('session_id', 32)}),"
        f" owner_id INTEGER NOT NULL CHECK ({_pint('owner_id')}), issuer_key TEXT NOT NULL,"
        " issuer_name TEXT NOT NULL, purpose TEXT NOT NULL, file_ids TEXT NOT NULL, file_marks TEXT"
        " NOT NULL, label TEXT NOT NULL CHECK (label IN ('public','private')), state TEXT NOT NULL"
        " CHECK (state IN ('draft','queued','running','stopped','ready')), queue_reason TEXT,"
        " continue_url TEXT, returned_run_id TEXT, delivery_digest TEXT CHECK (delivery_digest IS"
        f" NULL OR ({_hex('delivery_digest', 64)})), rev INTEGER NOT NULL CHECK (typeof(rev)="
        "'integer' AND rev>=1), created_at TEXT NOT NULL, updated_at TEXT NOT NULL, CHECK"
        " ((returned_run_id IS NULL) = (delivery_digest IS NULL)))",
        "SELECT RAISE(ABORT,'row already exists') WHERE EXISTS(SELECT 1 FROM iq_run_drafts WHERE"
        " id=NEW.id); SELECT RAISE(ABORT,'invalid initial draft') WHERE NEW.state<>'draft' OR"
        " NEW.rev<>1 OR NEW.returned_run_id IS NOT NULL OR NEW.delivery_digest IS NOT NULL OR NOT"
        " EXISTS(SELECT 1 FROM sessions WHERE id=NEW.session_id AND owner_id=NEW.owner_id);",
        indexes=("CREATE UNIQUE INDEX one_open_draft_per_session_issuer_purpose ON iq_run_drafts("
                 "session_id,issuer_key,purpose) WHERE state IN ('draft','queued','running',"
                 "'stopped');",),
        upd="NOT (NEW.id IS OLD.id AND NEW.session_id IS OLD.session_id AND NEW.owner_id IS OLD."
        "owner_id AND NEW.issuer_key IS OLD.issuer_key AND NEW.purpose IS OLD.purpose AND NEW."
        "created_at IS OLD.created_at AND typeof(NEW.rev)='integer' AND NEW.rev=OLD.rev+1 AND NOT ("
        "OLD.label='private' AND NEW.label='public') AND (OLD.returned_run_id IS NULL OR NEW."
        "returned_run_id IS OLD.returned_run_id) AND (OLD.delivery_digest IS NULL OR NEW."
        "delivery_digest IS OLD.delivery_digest) AND OLD.state<>'ready')",
    ),
)

FAMILY = install.Family(name="iq2chat", version=1, ddl=DDL)
