"""Durable IQ publish operations and their immutable edition projections."""

from deploy_workflow.iq import install

V1_DDL = (
    """CREATE TABLE pub_operations (
        operation_id TEXT PRIMARY KEY NOT NULL,
        note_id INTEGER NOT NULL REFERENCES research_notes(idea_id),
        actor_id INTEGER NOT NULL,
        expected_rev INTEGER NOT NULL CHECK(typeof(expected_rev) = 'integer' AND expected_rev >= 1),
        audience_json TEXT NOT NULL CHECK(json_valid(audience_json)),
        eligible_rows_only INTEGER NOT NULL CHECK(eligible_rows_only IN (0, 1)),
        policy_digest TEXT NOT NULL,
        content_digest TEXT NOT NULL,
        payload_digest TEXT NOT NULL,
        omissions_json TEXT NOT NULL CHECK(json_valid(omissions_json)),
        projection_json TEXT NOT NULL CHECK(json_valid(projection_json)),
        pins_json TEXT NOT NULL CHECK(json_valid(pins_json)),
        status TEXT NOT NULL
            CHECK(status IN ('committed_iq', 'receipt_recorded', 'delivery_withheld')),
        published_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    """CREATE UNIQUE INDEX idx_pub_operations_one_edition ON pub_operations(note_id)
       WHERE status IN ('committed_iq', 'receipt_recorded', 'delivery_withheld')""",
)
V2_STEPS = (
    """CREATE TABLE pub_edition_meta (
        note_id INTEGER PRIMARY KEY NOT NULL REFERENCES research_notes(idea_id),
        author_label TEXT NOT NULL,
        created_at TEXT NOT NULL,
        build_sha TEXT NOT NULL DEFAULT '',
        venue TEXT NOT NULL DEFAULT ''
    )""",
    """CREATE TABLE pub_deliveries (
        delivery_id TEXT PRIMARY KEY NOT NULL,
        operation_id TEXT NOT NULL,
        payload_digest TEXT NOT NULL,
        note_id INTEGER NOT NULL REFERENCES research_notes(idea_id),
        actor_id INTEGER NOT NULL,
        recipient_id INTEGER NOT NULL,
        channel TEXT NOT NULL CHECK(channel IN ('edition_link', 'offline_html')),
        rights_json TEXT NOT NULL CHECK(json_valid(rights_json)),
        status TEXT NOT NULL CHECK(status IN ('delivered', 'withheld')),
        export_sha256 TEXT,
        recall_limit_acknowledged INTEGER NOT NULL CHECK(recall_limit_acknowledged IN (0, 1)),
        delivered_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        CHECK (
            (channel = 'offline_html' AND status = 'delivered' AND export_sha256 IS NOT NULL
             AND length(export_sha256) = 64 AND export_sha256 NOT GLOB '*[^0-9a-f]*')
            OR ((channel != 'offline_html' OR status != 'delivered') AND export_sha256 IS NULL)
        )
    )""",
    """CREATE UNIQUE INDEX idx_pub_deliveries_op_rec
       ON pub_deliveries(actor_id, operation_id, recipient_id, channel)""",
    """CREATE INDEX idx_pub_deliveries_note ON pub_deliveries(note_id, delivered_at)""",
    """CREATE TABLE pub_withdrawals (
        note_id INTEGER PRIMARY KEY NOT NULL REFERENCES research_notes(idea_id),
        actor_id INTEGER NOT NULL,
        reason TEXT NOT NULL,
        successor_note_id INTEGER REFERENCES research_notes(idea_id),
        withdrawn_at TEXT NOT NULL
    )""",
)
V2_DDL = V1_DDL + V2_STEPS
MIGRATION_1_TO_2 = install.Migration(from_version=1, from_ddl=V1_DDL, steps=V2_STEPS)
FAMILY = install.Family(name="publications", version=2, ddl=V2_DDL, migrations=(MIGRATION_1_TO_2,))
