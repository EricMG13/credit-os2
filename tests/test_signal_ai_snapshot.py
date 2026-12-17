"""The AI parts of the snapshot, on, off and at the cap, each checked against the real React reader
(``tests/signal_reader_check.py``), and the snapshot's size with every AI field at its limit.
SYNTHETIC: the AI rows are written by hand as the pass would store them; no model is called.
Expected values are written by hand.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import signal_ai_fakes as fakes
from signal_ai_fakes import CONFIG, FakeModel, ok, status_on
from signal_reader_check import react_refusal, reader_part  # noqa: F401 (autouse)

from deploy_workflow.signal import (
    ai_call,
    ai_digest,
    ai_gate,
    ai_ledger,
    digests,
    notif,
    snapshot,
    store,
    topics,
)
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.identity import User

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
WRITER = User("Mara L", "writer")
NO_RULING = (
    "No standing ruling for Signal's model calls is in docs/rulings"
    " (a file named YYYY-MM-DD-signal-ai-pass.md)."
)
READER = User("Tobias O", "reader")


@pytest.fixture
def guard(tmp_path: Path) -> ai_call.Guard:
    """What every call is checked against: a temporary valid ruling, a fake key (SYNTHETIC)."""
    return fakes.guard(tmp_path / "gate", NOW)


@pytest.fixture
def db(tmp_path: Path) -> Any:
    held = store.open_db(tmp_path)
    for name, kind in (
        ("Harbour Wire", "news"),
        ("Regulatory Gazette", "regulator"),
        ("Northgate Ratings", "ratings"),
    ):
        made = store.propose_source(
            held, name, kind, f"https://{name.split()[0].lower()}.example/f", "x"
        )
        store.set_source_state(held, made, "approved")
    yield held
    held.close()


def add(db: sqlite3.Connection, source: int, title: str, hours: float) -> int:
    when = NOW - timedelta(hours=hours)
    store.add_story(db, source, Entry(title, f"https://x.example/{hours}", when, "Summary."), when)
    made = int(db.execute("SELECT MAX(id) FROM stories").fetchone()[0])
    topics.match_story(db, made)  # as the ingest does
    return made


def label(db: sqlite3.Connection, story_id: int, **row: Any) -> None:
    base = {
        "why": "Why it matters.",
        "signal": 2,
        "tags": "[]",
        "kind": "news",
        "stage": None,
        "moves": "[]",
    }
    fields = {**base, **row}
    with db:
        db.execute(
            "INSERT INTO story_ai(story_id, outcome, why, signal, tags, kind, stage, moves,"
            " config_id,"
            " written_at, month) VALUES(?, 'written', ?, ?, ?, ?, ?, ?, ?, ?, '2026-11')",
            (
                story_id,
                fields["why"],
                fields["signal"],
                fields["tags"],
                fields["kind"],
                fields["stage"],
                fields["moves"],
                CONFIG,
                NOW.isoformat(),
            ),
        )


def seed(db: sqlite3.Connection) -> dict[str, int]:
    corvane = add(db, 1, "Corvane Packaging to close two plants", 2)
    tessaly = add(db, 2, "Authority opens in-depth review of Tessaly tower sale", 3)
    halvorsen = add(db, 3, "Northgate downgrades Halvorsen Marine to B+", 4)
    plain = add(db, 1, "Pellant plans a first bond", 1)
    label(
        db,
        corvane,
        why="The charge lands in the covenant step-down quarter.",
        signal=3,
        tags='["Packaging", "Restructuring"]',
    )
    label(
        db,
        tessaly,
        kind="regulatory case",
        stage="in-depth review",
        tags='["Telecoms", "Disposals"]',
    )
    label(
        db,
        halvorsen,
        kind="rating action",
        signal=3,
        moves='[{"from": "Negative", "to": "Stable"}, {"from": "BB-", "to": "B+"}]',
        tags='["Shipping"]',
    )
    with db:
        db.execute(
            "INSERT INTO story_ai(story_id, outcome, config_id, written_at, month)"
            " VALUES(?, 'invalid', ?, ?, '2026-11')",
            (plain, CONFIG, NOW.isoformat()),
        )
    packaging = topics.add_topic(db, "Packaging", ["Corvane", "Pellant"], [], "Mara L")
    topics.follow(db, "Mara L", packaging)
    topics.add_topic(db, "Shipping", ["Halvorsen", "Tessaly"], [], "Mara L")
    return {"corvane": corvane, "tessaly": tessaly, "halvorsen": halvorsen, "plain": plain}


def built(db: sqlite3.Connection, user: User | None, ai: ai_gate.Status | None) -> dict[str, Any]:
    document = snapshot.build(db, user, NOW, service=snapshot.Service(ai=ai))
    assert react_refusal(document) is None, react_refusal(document)
    found: dict[str, Any] = document["scenes"][0]["snapshot"]
    return found


def story_of(snap: dict[str, Any], story_id: int) -> dict[str, Any]:
    return next(s for s in snap["feed"]["stories"] if s["id"] == str(story_id))


def status(
    state: str,
    *,
    missing: tuple[str, ...] = (),
    spent: str = "6.4",
    held: str = "0",
    invalid: int = 0,
) -> ai_gate.Status:
    gate = ai_gate.Gate(Path("r.md"), CONFIG, Decimal(15), missing)
    month = ai_ledger.Month("2026-11", Decimal(spent), Decimal(held), 0, 0)
    return ai_gate.Status(
        gate,
        month,
        invalid,
        None,
        state,  # type: ignore[arg-type]
    )


def test_with_ai_on_a_story_carries_what_the_pass_wrote(db):
    ids = seed(db)
    snap = built(db, WRITER, status_on())
    corvane = story_of(snap, ids["corvane"])
    assert corvane["ai"] == {
        "line": "The charge lands in the covenant step-down quarter.",
        "kind": True,  # the pass said news: the page marks the kind AI
        "tags": ["Packaging", "Restructuring"],  # the pass's tags, which the page marks AI
    }
    assert corvane["strength"] == {"marks": 3, "word": "Strong"}
    assert (corvane["kind"], corvane["kindLabel"]) == ("news", "News")
    assert corvane["tags"] == ["Packaging", "Restructuring"]  # the topic name is not repeated
    tessaly = story_of(snap, ids["tessaly"])
    assert (tessaly["kind"], tessaly["kindLabel"]) == ("regulator", "Regulatory case")
    assert tessaly["stage"] == {
        "current": "In-depth review",
        "label": "Stage 3 of 4",
        "position": 0.75,
        "stages": [
            {"name": "Opened", "current": False},
            {"name": "Initial review", "current": False},
            {"name": "In-depth review", "current": True},
            {"name": "Decision", "current": False},
        ],
    }
    assert tessaly["tags"] == ["Telecoms", "Disposals", "Shipping"]  # the pass's, then its topic
    halvorsen = story_of(snap, ids["halvorsen"])
    assert halvorsen["ratingMoves"] == [
        {"from": "BB-", "to": "B+", "word": "Downgrade, one notch"},
        {"from": "Negative", "to": "Stable", "word": "Outlook"},
    ]
    assert (halvorsen["kind"], halvorsen["kindLabel"]) == ("ratings", "Rating action")
    plain = story_of(snap, ids["plain"])
    assert (plain["ai"], plain["strength"], plain["stage"], plain["ratingMoves"]) == (
        None,
        None,
        None,
        [],
    )


def test_with_ai_on_the_top_order_reads_signal_strength(db):
    ids = seed(db)
    on = built(db, WRITER, status_on())["feed"]["views"]["latest"]
    off = built(db, WRITER, None)["feed"]["views"]["latest"]
    by_age = [str(ids[k]) for k in ("plain", "corvane", "tessaly", "halvorsen")]
    assert off["top"] == by_age
    # log strength - age/24h * log 2: Corvane 3 at 2 h 1.04, Halvorsen 3 at 4 h 0.98, Tessaly 2 at
    # 3 h 0.61, Pellant (its output failed, so 1) at 1 h -0.03
    assert on["top"] == [str(ids[k]) for k in ("corvane", "halvorsen", "tessaly", "plain")]
    assert on["latest"] == by_age


@pytest.mark.parametrize("ai", [None, "off", "capped"])
def test_off_or_at_the_cap_no_story_carries_any_ai_field(db, ai):
    ids = seed(db)
    given = (
        None
        if ai is None
        else status(ai, missing=("The owner has not set a monthly cap.",) if ai == "off" else ())
    )
    snap = built(db, WRITER, given)
    for story in snap["feed"]["stories"]:
        assert (story["ai"], story["strength"], story["stage"], story["ratingMoves"]) == (
            None,
            None,
            None,
            [],
        )
    assert story_of(snap, ids["tessaly"])["kind"] == "regulator"  # the source's kind, as before
    assert story_of(snap, ids["corvane"])["tags"] == ["Packaging"]


def test_settings_say_why_ai_is_off_in_plain_sentences(db):
    off = status(
        "off",
        missing=(
            "The owner has not set a monthly cap.",
            NO_RULING,
        ),
    )
    ai = built(db, WRITER, off)["settings"]["ai"]
    assert ai["state"] == "off"
    assert ai["notice"] == {
        "title": "AI is off",
        "text": "The owner has not enabled the AI pass. No standing ruling for Signal's model"
        " calls is in docs/rulings (a file named YYYY-MM-DD-signal-ai-pass.md). Stories arrive"
        " with no AI line and no signal strength, and digests are paused.",
    }
    assert ai["spend"] is None
    assert ai["statusNote"] is None
    assert "USD" not in json.dumps(ai)
    assert [part["on"] for part in ai["parts"]] == [False, False, False]


def test_settings_with_ai_on_show_status_note_without_spend(db):
    on = replace(
        status("on", spent="6.4", held="0.3585", invalid=2),
        digests_today=50,
        digests_per_day=50,
    )
    ai = built(db, WRITER, on)["settings"]["ai"]
    assert ai == {
        "state": "on",
        "notice": None,
        "spend": None,
        "statusNote": "Digests have made today's 50 model calls, the most a day allows; the others"
        " are written after 00:00 UTC. 2 stories this month had AI output that failed its check"
        " and show no AI line.",
        "parts": [
            {
                "id": "ai-line",
                "label": "AI line on stories",
                "hint": "One line on why a story matters, marked AI.",
                "on": True,
            },
            {
                "id": "strength",
                "label": "Signal strength",
                "hint": "Three marks and a word on each story.",
                "on": True,
            },
            {
                "id": "digests",
                "label": "Digests",
                "hint": "Scheduled briefs. A digest with nothing to report makes no call.",
                "on": True,
            },
        ],
    }
    assert "USD" not in json.dumps(ai)


def test_settings_at_the_cap_say_so_and_when_it_resets(db):
    ai = built(db, WRITER, status("capped", spent="14.9999"))["settings"]["ai"]
    assert ai["notice"] == {
        "title": "AI has reached its monthly limit for November",
        "text": "Stories arrive with no AI line and no signal strength, and digests are paused"
        " until 1 December. Only the owner can adjust the limit.",
    }
    assert ai["spend"] is None
    assert ai["statusNote"] is None
    assert "USD" not in json.dumps(ai)
    assert ai["parts"][2] == {
        "id": "digests",
        "label": "Digests",
        "hint": "Scheduled briefs.",
        "on": True,
    }


def test_a_reader_and_a_viewer_with_no_name_see_no_spend(db):
    owner = User("Olga Owner", "owner")
    assert built(db, owner, status_on())["settings"]["ai"]["spend"] is None
    for user in (READER, None):
        full = replace(status("on", invalid=2), digests_today=50, digests_per_day=50)
        ai = built(db, user, full)["settings"]["ai"]
        assert (ai["state"], ai["notice"], ai["spend"], ai["statusNote"], ai["parts"]) == (
            "on",
            None,
            None,
            None,
            [],
        )


def test_ui_reasons_redact_switch_off_stray_filenames_and_monetary_leaks(db):
    from deploy_workflow.signal import ai_view

    over_hold = (
        "The pass was switched off because a call made at 2026-11-24 12:00 UTC cost more"
        " than it held; only the owner can clear it (signal ai clear)."
    )
    unsettled = (
        "The pass was switched off because a call reserved at 2026-11-24 12:00 UTC was never"
        " settled; only the owner can clear it (signal ai clear)."
    )
    unknown_cost = (
        "The pass was switched off because the cost of a call made at 2026-11-24 12:00 UTC"
        " is not known; only the owner can clear it (signal ai clear)."
    )
    arbitrary_switch_off = (
        "The pass was switched off because USD 99 exceeded $50 cap_usd; only the owner can"
        " clear it (signal ai clear)."
    )
    fallback = "The AI pass configuration requires owner review."
    for reason, expected in (
        (
            over_hold,
            (
                "The pass was switched off because a prior call made at 2026-11-24 12:00 UTC"
                " ended with an unexpected settlement; only the owner can clear it"
                " (signal ai clear)."
            ),
        ),
        (
            unsettled,
            (
                "The pass was switched off because a call reserved at 2026-11-24 12:00 UTC never"
                " settled; only the owner can clear it (signal ai clear)."
            ),
        ),
        (
            unknown_cost,
            (
                "The pass was switched off because the outcome of a call made at 2026-11-24 12:00"
                " UTC is not known; only the owner can clear it (signal ai clear)."
            ),
        ),
        (
            arbitrary_switch_off,
            "The pass was switched off; only the owner can clear it (signal ai clear).",
        ),
        (ai_gate.stray_sentence("USD-50-$50-signal-ai-pass.md"), fallback),
        ("Limit exceeded $25 (50 cents)", fallback),
        ("Stored USD 10 cap_usd problem", fallback),
        (ai_gate.UNREADABLE, ai_gate.UNREADABLE),
    ):
        notice = built(db, WRITER, status("off", missing=(reason,)))["settings"]["ai"]["notice"]
        assert notice == {"title": "AI is off", "text": f"{expected} {ai_view.STOPPED}"}
        if reason != ai_gate.UNREADABLE:
            for forbidden in ("$", "USD", "cents", "cap_usd", "cost", "held"):
                assert forbidden not in notice["text"]


@pytest.mark.parametrize(
    "token",
    ["USD50", "USD_50", "cap_usd_15", "monthly_cap", "spending-cap", "€20", "EUR 20", "£15 GBP"],
)
def test_ui_reason_redacts_non_boundary_and_currency_tokens(db, token):
    ai = built(db, WRITER, status("off", missing=(f"Limit hit {token}",)))["settings"]["ai"]
    assert ai["notice"]["title"] == "AI is off"
    assert ai["notice"]["text"].startswith("The AI pass configuration requires owner review.")
    assert token not in ai["notice"]["text"]


@pytest.mark.parametrize(
    ("problem", "expected"),
    [
        (ai_gate.MISPLACED_CAP, "a required header limit setting is missing or out of order."),
        (ai_gate.NO_RULED_CAP, "a required header limit setting is missing or out of order."),
        (
            ai_gate.MISPLACED_PURPOSES,
            (
                "its purposes: line must sit directly below the required header limit line,"
                " with no blank line between them."
            ),
        ),
    ],
)
def test_ui_reason_distinguishes_ruling_cap_and_purposes_refusals(problem, expected):
    from deploy_workflow.signal import ai_view

    head = "The ruling 2026-11-01-signal-ai-pass.md is not accepted"
    shown = ai_view.settings_ai(
        status("off", missing=(f"{head}: {problem}",)),
        WRITER,
        datetime(2026, 11, 24, 12, 0, tzinfo=UTC),
    )
    text = f"{head}: {expected} {ai_view.STOPPED}"
    assert shown["notice"] == {"title": "AI is off", "text": text}


def test_the_signal_event_marks_a_followed_topics_strong_stories_while_its_switch_is_on(db):
    seed(db)
    on = built(db, WRITER, status_on())["channels"]["topics"]
    assert [(t["name"], t["count"]) for t in on] == [("Packaging", "1 strong"), ("Shipping", "2")]
    notif.set_switch(db, "Mara L", "signal", "inSignal", False)
    off = built(db, WRITER, status_on())["channels"]["topics"]
    assert [(t["name"], t["count"]) for t in off] == [("Packaging", "2"), ("Shipping", "2")]
    notif.set_switch(db, "Mara L", "signal", "inSignal", True)
    stopped = built(db, WRITER, None)["channels"]["topics"]
    assert [(t["name"], t["count"]) for t in stopped] == [("Packaging", "2"), ("Shipping", "2")]


def write_issue(
    db: sqlite3.Connection, guard: ai_call.Guard, ident: int, when: datetime, reply: str
) -> None:
    ai_ledger.set_cap(db, Decimal(15), NOW)
    writer = ai_digest.Writer(db, FakeModel([ok(reply)]), guard, when)
    assert digests.run_now(db, "Mara L", ident, when, writer).outcome == "written"


def _point(lead: str, body: str, *stories: int) -> dict[str, Any]:
    return {"lead": lead, "body": body, "stories": [str(n) for n in stories]}


def test_a_written_issue_is_drawn_with_its_points_while_ai_is_on(db, guard):
    ids = seed(db)
    form = digests.Form(
        "Weekly brief",
        ["Topic: Packaging", "Topic: Shipping"],
        "Weekly, Friday 07:00 UTC",
        "Up to 5 points",
        "",
    )
    ident = digests.create(
        db, "Mara L", digests.spec_from_form(db, "Mara L", form), NOW - timedelta(days=2)
    )
    older = json.dumps({"points": [_point("Older lead", "Older body.", ids["corvane"])]})
    write_issue(db, guard, ident, NOW - timedelta(minutes=30), older)  # its scope: the four stories
    charge = add(db, 1, "Corvane books a charge", 0.1)  # the only story of the next period
    newer = json.dumps(
        {"points": [_point("Packaging cuts capacity", "Corvane books a charge.", charge)]}
    )
    write_issue(db, guard, ident, NOW, newer)
    snap = built(db, WRITER, status_on())
    (record,) = snap["digests"]
    assert record["paused"] is None
    newest, earlier = record["issues"]
    assert (newest["ai"], newest["nothing"]) == (True, None)
    assert newest["summary"] == (
        "Covers 24 November. Written by a model from 1 story in Packaging and Shipping."
    )
    assert newest["points"] == [
        {
            "number": "1",
            "lead": "Packaging cuts capacity",
            "body": "Corvane books a charge.",
            "storiesLine": "1 story behind this point",
            "stories": [
                {
                    "headline": "Corvane books a charge",
                    "url": "https://x.example/0.1",
                    "source": "Harbour Wire",
                    "time": "24 Nov",
                }
            ],
        }
    ]
    assert (earlier["ai"], earlier["summary"], earlier["points"]) == (
        True,
        "1 point from 4 stories",
        [],
    )
    card = next(c for c in snap["feed"]["digests"] if c["issueId"] == newest["id"])
    assert (card["ai"], card["points"], card["summary"], card["nothing"], card["unread"]) == (
        True,
        [{"number": "1", "lead": "Packaging cuts capacity"}],
        "1 point from 1 story",
        None,
        True,
    )
    assert snap["channels"]["digests"] == [
        {"id": str(ident), "name": "Weekly brief", "unread": True, "paused": False}
    ]
    paused = built(db, WRITER, None)["digests"][0]  # off: paused, every issue a row
    assert paused["paused"] is not None and all(issue["points"] == [] for issue in paused["issues"])


# Size: every AI field at its limit, in four-byte characters


BOMB = "\U0001f4a3"


def test_the_worst_state_with_every_ai_field_at_its_limit_stays_under_three_mib(db):
    long_title = BOMB * 2000
    many = []
    for n in range(400):
        when = NOW - timedelta(minutes=n + 1)
        store.add_story(
            db, 1, Entry(f"{long_title} {n}", f"https://x.example/{n}", when, BOMB * 300), when
        )
        many.append(int(db.execute("SELECT MAX(id) FROM stories").fetchone()[0]))
    for story_id in many:
        label(
            db,
            story_id,
            why=BOMB * 240,
            signal=3,
            kind="rating action",
            tags='["Aerospace and defence", "Business services", "Distressed exchange"]',
            moves='[{"from": "CCC+", "to": "CCC-"}, {"from": "Developing", "to": "Negative"}]',
        )
    topic = topics.add_topic(db, "Everything", ["x"], [], "Mara L")
    topics.follow(db, "Mara L", topic)
    with db:
        db.executemany(
            "INSERT INTO topic_stories(topic_id, story_id) VALUES(?, ?)", [(topic, n) for n in many]
        )
    lead, body = BOMB * ai_digest.MAX_LEAD, BOMB * ai_digest.MAX_BODY
    named = json.dumps(many[: ai_digest.MAX_STORIES])
    for d in range(digests.MAX_DIGESTS):
        form = digests.Form(
            f"{BOMB * 50} {d}", ["All stories"], "Daily, 07:00 UTC", "Up to 8 points", ""
        )
        ident = digests.create(db, "Mara L", digests.spec_from_form(db, "Mara L", form), NOW)
        with db:  # as many written issues as a digest keeps, each with 8 points at their limits
            for i in range(digests.KEEP_ISSUES):
                start, end = NOW - timedelta(days=i + 1), NOW - timedelta(days=i)
                cur = db.execute(
                    "INSERT INTO digest_issues(digest_id, kind, period_start, period_end,"
                    " created_at) VALUES(?, 'written', ?, ?, ?)",
                    (ident, start.isoformat(), end.isoformat(), end.isoformat()),
                )
                issue = cur.lastrowid
                db.execute(
                    "INSERT INTO digest_issue_ai VALUES(?, 60, ?, ?)", (issue, CONFIG, "x" * 600)
                )
                db.executemany(
                    "INSERT INTO digest_points VALUES(?, ?, ?, ?, ?)",
                    [(issue, n, lead, body, named) for n in range(1, 9)],
                )
    document = snapshot.build(db, WRITER, NOW, service=snapshot.Service(ai=status_on()))
    size = len(json.dumps(document, ensure_ascii=False).encode("utf-8"))
    assert size < 3 * 1024 * 1024
    assert react_refusal(document) is None


def test_a_story_carries_at_most_six_tags_the_passs_first(db):
    ids = seed(db)
    for n in range(8):
        topics.add_topic(db, f"Corvane watch {n}", ["Corvane"], [], "Mara L")
    on = story_of(built(db, WRITER, status_on()), ids["corvane"])["tags"]
    assert on == [
        "Packaging",
        "Restructuring",
        "Corvane watch 0",
        "Corvane watch 1",
        "Corvane watch 2",
        "Corvane watch 3",
    ]
    off = story_of(built(db, WRITER, None), ids["corvane"])["tags"]
    assert off == ["Packaging", *(f"Corvane watch {n}" for n in range(5))]


def test_the_ai_object_says_which_fields_the_pass_wrote():
    """Spec 5.5: every output field is marked AI. ``ai.kind`` is false when the pass said "other"
    (the source's kind stands); ``ai.tags`` are the pass's own, never a topic name."""
    from deploy_workflow.signal import ai_view

    found = ai_view.StoryAi("Why.", 1, ("Banks",), "other", None, ())
    fields = ai_view.story_fields(found, "research", "Research", ["Bank topic"])
    assert fields["ai"] == {"line": "Why.", "kind": False, "tags": ["Banks"]}
    assert (fields["kind"], fields["kindLabel"], fields["tags"]) == (
        "research",
        "Research",
        ["Banks", "Bank topic"],
    )
