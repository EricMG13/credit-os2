"""Durable IQ publish operations and their immutable edition projections."""

from deploy_workflow.iq import install

DDL = (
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
FAMILY = install.Family(name="publications", version=1, ddl=DDL)
