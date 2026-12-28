"""IQ slice 2 workflow schema (`iq2chat` v2): chains, steps, view-first, and run drafts."""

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
    u, p = "no_update" if upd == "1" else "guard_update", f"CREATE TRIGGER {name}_"
    return (
        ddl.strip(),
        *indexes,
        f"{p}no_replacement BEFORE INSERT ON {name} BEGIN {dup.strip()} END;",
        (
            f"{p}positive_rowid AFTER INSERT ON {name}"
            " WHEN NEW.rowid<=0 BEGIN SELECT RAISE(ABORT,'invalid row id'); END;"
        ),
        (
            f"{p}{u} BEFORE UPDATE ON {name}"
            f" WHEN {upd} BEGIN SELECT RAISE(ABORT,'update refused'); END;"
        ),
        f"{p}no_delete BEFORE DELETE ON {name} BEGIN SELECT RAISE(ABORT,'delete refused'); END;",
    )


_ACT = "'queued','running','needs_you','blocked','stopped'"
_DR_ACT = "'draft','queued','running','stopped'"
_ST, _OUT = f"{_ACT},'failed','ready'", "'use_run','use_run_with_gap','use_files','draft_run'"
_PT = "'direction','call','order_of_names','what_would_change'"
_SID = f"session_id TEXT NOT NULL REFERENCES sessions(id) CHECK ({_hex('session_id', 32)})"
_OID = f"owner_id INTEGER NOT NULL CHECK ({_pint('owner_id')})"
_TV_OWN = (
    "(NEW.thesis_version_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM thesis_versions tv JOIN"
    " ideas i ON i.id=tv.idea_id WHERE tv.id=NEW.thesis_version_id AND i.owner_id=NEW.owner_id))"
)
_I = "CREATE UNIQUE INDEX "
_RE = "SELECT RAISE(ABORT,'row already exists')WHERE EXISTS(SELECT 1 FROM "
_SESS = "EXISTS(SELECT 1 FROM sessions WHERE id=NEW.session_id AND owner_id=NEW.owner_id)"
_C_IDX = f"{_I}one_active_chain_per_plan ON iq_chains(session_id,plan_key)WHERE state IN ({_ACT});"
_S_IDX = f"{_I}iq_chain_steps_by_message ON iq_chain_steps(message_id)WHERE message_id IS NOT NULL;"
_D_IDX = (
    f"{_I}one_open_draft_per_session_issuer_purpose ON iq_run_drafts(session_id,issuer_key,"
    f"purpose)WHERE state IN ({_DR_ACT});"
)
DDL: tuple[str, ...] = (
    *_table(
        "iq_chains",
        f"CREATE TABLE iq_chains(id TEXT PRIMARY KEY NOT NULL CHECK({_hex('id', 32)}),{_SID},"
        f"{_OID},plan_key TEXT NOT NULL CHECK({_hex('plan_key', 64)}),mode TEXT NOT NULL CHECK("
        "mode IN('auto','guided','grill')),thesis_version_id INTEGER REFERENCES thesis_versions(id)"
        f" CHECK(thesis_version_id IS NULL OR({_pint('thesis_version_id')})),evidence_outcome TEXT"
        f" NOT NULL CHECK(evidence_outcome IN({_OUT})),state TEXT NOT NULL CHECK(state IN({_ST})),"
        "rev INTEGER NOT NULL CHECK(typeof(rev)='integer' AND rev>=1),created_at TEXT NOT NULL,"
        "updated_at TEXT NOT NULL)",
        f"{_RE}iq_chains WHERE rowid=NEW.rowid OR id=NEW.id OR(session_id=NEW.session_id AND"
        f" plan_key=NEW.plan_key AND state IN({_ACT})));SELECT RAISE(ABORT,'invalid initial chain')"
        f"WHERE NEW.state IS NOT 'queued' OR NEW.rev IS NOT 1 OR NOT {_SESS} OR {_TV_OWN};",
        indexes=(_C_IDX,),
        upd="NOT(NEW.rowid IS OLD.rowid AND NEW.id IS OLD.id AND NEW.session_id IS OLD.session_id"
        " AND NEW.owner_id IS OLD.owner_id AND NEW.plan_key IS OLD.plan_key AND NEW.mode IS"
        " OLD.mode AND NEW.thesis_version_id IS OLD.thesis_version_id AND NEW.evidence_outcome IS"
        " OLD.evidence_outcome AND NEW.created_at IS OLD.created_at AND typeof(NEW.rev)='integer'"
        " AND NEW.rev=OLD.rev+1 AND OLD.state NOT IN('ready','failed'))",
    ),
    *_table(
        "iq_chain_steps",
        f"CREATE TABLE iq_chain_steps(chain_id TEXT NOT NULL REFERENCES iq_chains(id)CHECK("
        f"{_hex('chain_id', 32)}),idx INTEGER NOT NULL CHECK(typeof(idx)='integer' AND idx>=0),"
        "skill_id TEXT NOT NULL,topic_key TEXT,depends_on TEXT NOT NULL,required_points TEXT NOT"
        f" NULL,state TEXT NOT NULL CHECK(state IN({_ST})),message_id INTEGER REFERENCES"
        f" messages(id)CHECK(message_id IS NULL OR({_pint('message_id')})),hold_id INTEGER"
        f" REFERENCES holds(id)CHECK(hold_id IS NULL OR({_pint('hold_id')})),cause TEXT,"
        "PRIMARY KEY(chain_id,idx))",
        f"{_RE}iq_chain_steps WHERE rowid=NEW.rowid OR(chain_id=NEW.chain_id AND idx=NEW.idx));"
        "SELECT RAISE(ABORT,'invalid initial step')WHERE NEW.state IS NOT 'queued' OR NEW."
        "message_id IS NOT NULL OR NEW.hold_id IS NOT NULL;",
        indexes=(_S_IDX,),
        upd="NOT(NEW.rowid IS OLD.rowid AND NEW.chain_id IS OLD.chain_id AND NEW.idx IS OLD.idx AND"
        " NEW.skill_id IS OLD.skill_id AND NEW.topic_key IS OLD.topic_key AND NEW.depends_on IS OLD"
        ".depends_on AND NEW.required_points IS OLD.required_points AND NEW.state IS NOT NULL AND(("
        "OLD.state IS 'queued' AND NEW.state IN('running','needs_you','blocked','stopped'))OR(OLD.s"
        "tate IS 'needs_you' AND NEW.state IN('queued','running','blocked','stopped'))OR(OLD.state "
        "IS 'running' AND NEW.state IN('ready','failed','stopped'))OR(OLD.state IS 'stopped' AND NE"
        "W.state IN('queued','running','blocked'))OR(OLD.state IS 'stopped' AND NEW.state IS 'stop"
        "ped' AND NEW.message_id IS OLD.message_id AND NEW.hold_id IS OLD.hold_id AND OLD.cause I"
        "S NOT 'interrupted' AND NEW.cause IS NOT 'interrupted')OR(OLD.state IS 'blocked' AND NEW."
        "state IS 'blocked'))AND(OLD.message_id IS NULL OR NEW.message_id IS OLD.message_id OR (OLD"
        ".state IS 'stopped' AND OLD.cause IS 'interrupted' AND NEW.state IS 'running'))AND(OLD.ho"
        "ld_id IS NULL OR"
        " NEW.hold_id IS OLD.hold_id OR (OLD.state IS 'stopped' AND OLD.cause IS 'interrupted' AND "
        "NEW.state IS 'running'))AND NOT((OLD.state IS 'stopped' AND OLD.cause IS 'interrupted' AND"
        " NEW.state IS 'running') AND(NEW.cause IS NOT NULL OR NEW.message_id IS NULL OR NEW.hold_i"
        "d IS NULL OR NEW.message_id IS OLD.message_id OR NEW.hold_id IS OLD.hold_id))AND(NEW.messa"
        "ge_id IS NULL OR(EXISTS(SELECT 1 FROM messages WHERE id=NEW.message_id AND session_id=(SEL"
        "ECT session_id FROM iq_chains WHERE id=NEW.chain_id))AND NOT EXISTS(SELECT 1 FROM iq_chain"
        "_steps WHERE message_id=NEW.message_id AND rowid<>OLD.rowid)))AND(NEW.hold_id IS NULL OR(N"
        "EW.message_id IS NOT NULL AND EXISTS(SELECT 1 FROM holds WHERE id=NEW.hold_id AND message_"
        "id=NEW.message_id))))",
    ),
    *_table(
        "iq_view_first",
        f"CREATE TABLE iq_view_first(id INTEGER PRIMARY KEY NOT NULL CHECK({_pint('id')}),{_OID},"
        "session_id TEXT REFERENCES sessions(id)CHECK(session_id IS NULL OR"
        f"({_hex('session_id', 32)})),chain_id TEXT REFERENCES iq_chains(id)CHECK(chain_id IS"
        f" NULL OR({_hex('chain_id', 32)})),thesis_version_id INTEGER REFERENCES"
        f" thesis_versions(id)CHECK(thesis_version_id IS NULL OR({_pint('thesis_version_id')})),"
        f"subject_key TEXT,point TEXT NOT NULL CHECK(point IN({_PT})),text TEXT NOT NULL CHECK("
        "typeof(text)='text' AND length(text)BETWEEN 1 AND 2000 AND length(trim(text,' '||char(9)||"
        "char(10)||char(13)))>=1 AND instr(text,char(0))=0),created_at TEXT NOT NULL)",
        "SELECT RAISE(ABORT,'row already exists')WHERE EXISTS(SELECT 1 FROM iq_view_first WHERE row"
        "id=NEW.rowid OR id=NEW.id);SELECT RAISE(ABORT,'owner mismatch')WHERE(NEW.session_id IS NOT"
        " NULL AND NOT EXISTS(SELECT 1 FROM sessions WHERE id=NEW.session_id AND owner_id=NEW.owner"
        "_id))OR(NEW.chain_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM iq_chains WHERE id=NEW.chain"
        "_id AND owner_id=NEW.owner_id))OR(NEW.session_id IS NOT NULL AND NEW.chain_id IS NOT NULL "
        "AND NOT EXISTS(SELECT 1 FROM iq_chains WHERE id=NEW.chain_id AND session_id=NEW.session_id"
        "))OR(NEW.thesis_version_id IS NOT NULL AND NOT EXISTS(SELECT 1 FROM thesis_versions tv JOI"
        "N ideas i ON i.id=tv.idea_id WHERE tv.id=NEW.thesis_version_id AND i.owner_id=NEW.owner_id"
        "))OR(NEW.chain_id IS NOT NULL AND NEW.thesis_version_id IS NOT NULL AND NOT EXISTS(SELECT "
        "1 FROM iq_chains WHERE id=NEW.chain_id AND thesis_version_id IS NEW.thesis_version_id));",
        indexes=(
            "CREATE INDEX iq_view_first_lookup ON iq_view_first(owner_id,thesis_version_id,point);",
            "CREATE INDEX iq_view_first_session ON iq_view_first(session_id,chain_id,point);",
        ),
    ),
    *_table(
        "iq_run_drafts",
        f"CREATE TABLE iq_run_drafts(id TEXT PRIMARY KEY NOT NULL CHECK({_hex('id', 32)}),{_SID},"
        f"{_OID},issuer_key TEXT NOT NULL,issuer_name TEXT NOT NULL,purpose TEXT NOT NULL,file_ids"
        " TEXT NOT NULL,file_marks TEXT NOT NULL,label TEXT NOT NULL CHECK(label IN('public',"
        f"'private')),state TEXT NOT NULL CHECK(state IN({_DR_ACT},'ready')),queue_reason TEXT,"
        "continue_url TEXT,returned_run_id TEXT,delivery_digest TEXT CHECK(delivery_digest IS NULL"
        f" OR({_hex('delivery_digest', 64)})),rev INTEGER NOT NULL CHECK(typeof(rev)='integer' AND"
        " rev>=1),created_at TEXT NOT NULL,updated_at TEXT NOT NULL,CHECK((returned_run_id IS NULL)"
        "=(delivery_digest IS NULL)))",
        f"{_RE}iq_run_drafts WHERE rowid=NEW.rowid OR id=NEW.id OR(session_id=NEW.session_id AND"
        f" issuer_key=NEW.issuer_key AND purpose=NEW.purpose AND state IN({_DR_ACT})));SELECT RAISE"
        "(ABORT,'invalid initial draft')WHERE NEW.state IS NOT 'draft' OR NEW.rev IS NOT 1 OR NEW."
        f"returned_run_id IS NOT NULL OR NEW.delivery_digest IS NOT NULL OR NOT {_SESS};",
        indexes=(_D_IDX,),
        upd="NOT(NEW.rowid IS OLD.rowid AND NEW.id IS OLD.id AND NEW.session_id IS OLD.session_id"
        " AND NEW.owner_id IS OLD.owner_id AND NEW.issuer_key IS OLD.issuer_key AND NEW.purpose IS"
        " OLD.purpose AND NEW.created_at IS OLD.created_at AND typeof(NEW.rev)='integer' AND"
        " NEW.rev=OLD.rev+1 AND NOT(OLD.label IS 'private' AND NEW.label IS 'public')AND(OLD."
        "returned_run_id IS NULL OR NEW.returned_run_id IS OLD.returned_run_id)AND(OLD."
        "delivery_digest IS NULL OR NEW.delivery_digest IS OLD.delivery_digest)AND OLD.state<>"
        "'ready')",
    ),
)

_V2_STEP_UPDATE_TRIG = next(
    s for s in DDL if s.startswith("CREATE TRIGGER iq_chain_steps_guard_update ")
)
_V1_STEP_UPDATE_TRIG = _V2_STEP_UPDATE_TRIG.replace(
    "OR(OLD.state IS 'stopped' AND NEW.state IS 'stopped' AND NEW.message_id IS OLD.message_id"
    " AND NEW.hold_id IS OLD.hold_id AND OLD.cause IS NOT 'interrupted'"
    " AND NEW.cause IS NOT 'interrupted')",
    "",
)
_V1_DDL = tuple(_V1_STEP_UPDATE_TRIG if s == _V2_STEP_UPDATE_TRIG else s for s in DDL)
FAMILY = install.Family(
    name="iq2chat",
    version=2,
    ddl=DDL,
    migrations=(
        install.Migration(
            from_version=1,
            from_ddl=_V1_DDL,
            steps=("DROP TRIGGER iq_chain_steps_guard_update", _V2_STEP_UPDATE_TRIG),
        ),
    ),
)
