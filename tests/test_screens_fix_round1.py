"""R17a fix round 1: answer keys written by hand from the R17 rulings (R17-7 to R17-11, L1 to L7,
I1, I3, I4). Replies are hand-built; Signal parts use a real Signal store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.accounts.screens import Store
from deploy_workflow.signal import issuer_view, issuers
from deploy_workflow.signal import store as sstore
from deploy_workflow.signal.issuers import Form, LibraryIssuer
from react_frontend import screens

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
LEV = "cp-1/coverage-data/net-leverage"
REV = "cp-1/coverage-data/revenue"
BASE = {
    "rating": None, "sector": [], "tenor": [], "ranges": {}, "trend": None,
    "pathway": [], "state": [], "news7d": False,
}  # fmt: skip
QUIET = {"membership": True, "levels": [], "news": False}


def fact(field: str, issuer: str, text: str, group: str = "FY/2024-Q3") -> dict[str, Any]:
    return {
        "field": field, "issuer": issuer, "period": "FY2024", "row": None, "text": text,
        "gap": False, "group": group,
    }  # fmt: skip


def reply(facts: list[dict[str, Any]], issuers_: dict[str, str] | None = None, **more: Any):
    named = (
        issuers_ if issuers_ is not None else {k: k.upper() for k in {f["issuer"] for f in facts}}
    )
    return {
        "issuers": [
            {"key": k, "name": n, "sector": "Tech", "runs": [{"pathway": "full"}]}
            for k, n in named.items()
        ],
        "fields": [
            {"id": LEV, "label": "net leverage", "typed": True},
            {"id": REV, "label": "revenue", "typed": True},
        ],
        "facts": facts,
        "periodGroups": {"groups": [], "opens": "FY/2024-Q3"},
        **more,
    }


def record(shared: bool = False, ranges=None, notify=None, **filters: Any) -> dict[str, Any]:
    return {
        "name": "S", "view": "grid", "columns": [LEV], "sort": None, "shared": shared,
        "periodGroup": "FY/2024-Q3",
        "filters": {**BASE, "ranges": ranges or {}, **filters},
        "notify": notify or QUIET,
    }  # fmt: skip


def screen(**filters: Any) -> dict[str, Any]:
    return {
        "name": "S", "periodGroup": "FY/2024-Q3", "filters": {**BASE, **filters},
        "notify": QUIET,
    }  # fmt: skip


MAX4 = {LEV: {"min": None, "max": "4.0"}}


# ---- R17-10: a written zero is a figure


@pytest.mark.parametrize("text", ["0", "0.0", "0.5"])
def test_a_written_zero_is_a_figure(text: str) -> None:
    assert screens.members(screen(ranges=MAX4), reply([fact(LEV, "a", text)]), {}) == {"a"}


def test_a_figure_moving_from_minus_two_to_zero_crosses_above_minus_one(tmp_path: Path) -> None:
    one = screen()
    one["notify"] = {
        "membership": False,
        "levels": [{"field": LEV, "op": "above", "level": "-1"}],
        "news": False,
    }
    state, _ = screens.evaluate(one, reply([fact(LEV, "a", "-2")]), {}, None)
    _, notes = screens.evaluate(one, reply([fact(LEV, "a", "0")]), {}, state)
    assert [n["message"] for n in notes] == ["net leverage crossed above -1"]


# ---- R17-9: trend by the written period labels


def _trend_reply(pairs: list[tuple[str, str, str, str]], opens: str) -> dict[str, Any]:
    """pairs: (group id, written period, end, revenue text)."""
    groups = [
        {"id": g, "members": [{"issuer": "a", "period": p, "end": e}]} for g, p, e, _ in pairs
    ]
    facts = [fact(REV, "a", t, g) for g, _, _, t in pairs]
    return {**reply(facts), "periodGroups": {"groups": groups, "opens": opens}}


def _trend(group: str, span: str) -> dict[str, Any]:
    one = screen(trend={"field": REV, "span": span, "word": "better"})
    return {**one, "periodGroup": group}


def test_fy2023_to_fy2024_is_year_on_year() -> None:
    rep = _trend_reply(
        [("FY24", "FY2024", "2024-12-31", "1100"), ("FY23", "FY2023", "2023-12-31", "1000")], "FY24"
    )
    assert screens.members(_trend("FY24", "YoY"), rep, {}) == {"a"}


def test_annual_against_a_quarter_is_no_trend_either_way() -> None:
    rep = _trend_reply(
        [("FY24", "FY2024", "2024-12-31", "1000"), ("Q3", "Q3 2024", "2024-09-30", "250"),
         ("LTM", "LTM Sep-25", "2025-09-30", "4100")], "FY24"
    )  # fmt: skip
    assert screens.members(_trend("FY24", "QoQ"), rep, {}) == set()
    assert screens.members(_trend("FY24", "YoY"), rep, {}) == set()
    assert screens.members(_trend("LTM", "YoY"), rep, {}) == set()


def test_consecutive_quarters_are_quarter_on_quarter() -> None:
    rep = _trend_reply(
        [("Q3", "Q3 2024", "2024-09-30", "260"), ("Q2", "Q2 2024", "2024-06-30", "250")], "Q3"
    )
    assert screens.members(_trend("Q3", "QoQ"), rep, {}) == {"a"}
    assert screens.members(_trend("Q3", "YoY"), rep, {}) == set()


# ---- R17-11 and L5: new stories by id and time against the 7-day window


def _news(*stories: tuple[int, str]) -> dict[str, Any]:
    items = [
        {"id": i, "headline": h, "date": (NOW - timedelta(hours=i)).isoformat(), "kind": "news"}
        for i, h in stories
    ]
    return {"a": {"count7d": len(items), "stories": items[:3], "recent": items}}


def _news_screen() -> dict[str, Any]:
    one = screen()
    one["notify"] = {"membership": False, "levels": [], "news": True}
    return one


def test_a_late_story_outside_the_newest_three_is_new() -> None:
    rep = reply([fact(LEV, "a", "3.0")])
    state, _ = screens.evaluate(
        _news_screen(), rep, _news((1, "r1"), (2, "r2"), (3, "r3")), None, NOW
    )
    news = _news((1, "r1"), (2, "r2"), (3, "r3"), (5, "late filing"))
    _, notes = screens.evaluate(_news_screen(), rep, news, state, NOW)
    assert [n["message"] for n in notes] == ["A has a new Signal story: late filing"]


def test_a_story_older_than_the_baselines_window_is_not_new() -> None:
    rep = reply([fact(LEV, "a", "3.0")])
    state, _ = screens.evaluate(_news_screen(), rep, _news((1, "r1")), None, NOW)
    old = {
        "id": 9,
        "headline": "old",
        "date": (NOW - timedelta(days=10)).isoformat(),
        "kind": "news",
    }
    news = _news((1, "r1"))
    news["a"]["recent"].append(old)  # a relink brought an older issuer's story in
    assert screens.evaluate(_news_screen(), rep, news, state, NOW)[1] == []


def test_news_by_library_key_lists_every_story_in_the_window(tmp_path: Path) -> None:
    db = sstore.open_db(tmp_path)
    one = issuers.add_issuer(db, Form("Alpha Holdings", library_key="a"), "t")
    with db:
        src = db.execute(
            "INSERT INTO sources(name, kind, url, state, proposed_by, created_at)"
            " VALUES('S','news','https://n.example/','approved','x',?)",
            (NOW.isoformat(),),
        ).lastrowid
    for hours in (1, 2, 3, 4):
        with db:
            sid = db.execute(
                "INSERT INTO stories(source_id,title,link,link_key,title_key,published_at,"
                "fetched_at,summary) VALUES(?,?,?,?,?,?,?,'')",
                (
                    src,
                    f"h{hours}",
                    f"https://x/{hours}",
                    f"l{hours}",
                    f"t{hours}",
                    (NOW - timedelta(hours=hours)).isoformat(),
                    NOW.isoformat(),
                ),
            ).lastrowid
            db.execute("INSERT INTO issuer_stories(issuer_id, story_id) VALUES(?,?)", (one, sid))
    got = issuer_view.news_by_library_key(db, NOW)["a"]
    assert len(got["stories"]) == 3
    assert [s["headline"] for s in got["recent"]] == ["h1", "h2", "h3", "h4"]
    assert got["channel"] == f"#/signal/main/issuer/{one}"  # I3: the hash-router path


# ---- L7: a ratings source flags a rating action when the AI pass has not classified it


def test_a_ratings_source_story_flags_a_rating_action_without_an_ai_record(tmp_path: Path) -> None:
    db = sstore.open_db(tmp_path)
    one = issuers.add_issuer(db, Form("Alpha Holdings", library_key="a"), "t")
    with db:
        src = db.execute(
            "INSERT INTO sources(name, kind, url, state, proposed_by, created_at)"
            " VALUES('Agency','ratings','https://r.example/','approved','x',?)",
            (NOW.isoformat(),),
        ).lastrowid
        sid = db.execute(
            "INSERT INTO stories(source_id,title,link,link_key,title_key,published_at,fetched_at,"
            "summary) VALUES(?,?,?,?,?,?,?,'')",
            (
                src,
                "Agency downgrades Alpha",
                "https://r/1",
                "k",
                "t",
                (NOW - timedelta(days=1)).isoformat(),
                NOW.isoformat(),
            ),
        ).lastrowid
        db.execute("INSERT INTO issuer_stories(issuer_id, story_id) VALUES(?,?)", (one, sid))
    assert issuer_view.news_by_library_key(db, NOW)["a"]["flag"] == "rating action"


# ---- L4, L6, I1: names, leavers' crossings, no market read


def test_a_leaver_is_named_by_the_baseline_not_its_key(tmp_path: Path) -> None:
    store = Store(tmp_path)
    store.create(1, admin=False, record=record(ranges=MAX4), now=NOW)
    screens.evaluate_all(
        store, reply([fact(LEV, "thor", "3.9")], {"thor": "Thor Industries Inc"}), {}, NOW
    )
    screens.evaluate_all(store, reply([], {}), {}, NOW)
    got = [(n["issuerName"], n["message"]) for n in store.notifications(1)]
    assert got == [("Thor Industries Inc", "Thor Industries Inc left S")]


def test_a_crossing_is_told_when_the_same_move_takes_the_issuer_out(tmp_path: Path) -> None:
    store = Store(tmp_path)
    notify = {
        "membership": False,
        "levels": [{"field": LEV, "op": "above", "level": "4.0"}],
        "news": False,
    }
    store.create(1, admin=False, record=record(ranges=MAX4, notify=notify), now=NOW)
    screens.evaluate_all(store, reply([fact(LEV, "a", "3.9")]), {}, NOW)
    screens.evaluate_all(store, reply([fact(LEV, "a", "4.1")]), {}, NOW)
    assert [n["message"] for n in store.notifications(1)] == ["net leverage crossed above 4.0"]


def test_a_market_reply_with_no_read_counts_as_no_market() -> None:
    one = {**screen(ranges={"dm": {"min": "300", "max": None}}), "id": "s"}
    no_read = {"readAt": None, "stale": False, "bands": {}, "instruments": [],
               "issuers": {"a": {"composite": "NR", "bucket": "NR", "agencies": []}}}  # fmt: skip
    assert screens.evaluate(one, reply([], {"a": "A"}, market=no_read), {}, None, NOW) is None


# ---- L1, L2, L3: the store


def test_an_admin_desk_toggle_keeps_the_owners_baseline_and_revision(tmp_path: Path) -> None:
    store = Store(tmp_path)
    made = store.create(1, admin=False, record=record(shared=True, ranges=MAX4), now=NOW)
    screens.evaluate_all(store, reply([fact(LEV, "a", "3.9")]), {}, NOW)
    seen = next(s for s in store.listing(2) if s["id"] == made["id"])
    store.update(2, admin=True, screen_id=made["id"], record={**seen, "deskDefault": True}, now=NOW)
    assert store.to_evaluate()[0]["baseline"] is not None
    screens.evaluate_all(store, reply([fact(LEV, "a", "4.1")]), {}, NOW)
    assert [n["message"] for n in store.notifications(1)] == ["A left S"]


def test_the_owner_may_unshare_a_desk_default_and_it_stops_being_one(tmp_path: Path) -> None:
    store = Store(tmp_path)
    made = store.create(1, admin=False, record=record(shared=True), now=NOW)
    store.update(2, admin=True, screen_id=made["id"], record={**made, "deskDefault": True}, now=NOW)
    mine = next(s for s in store.listing(1) if s["id"] == made["id"])
    renamed = store.update(
        1, admin=False, screen_id=made["id"], record={**mine, "name": "R"}, now=NOW
    )
    assert renamed["deskDefault"] is True
    out = store.update(
        1, admin=False, screen_id=made["id"], record={**renamed, "shared": False}, now=NOW
    )
    assert (out["shared"], out["deskDefault"]) == (False, False)


def test_the_cap_drops_read_notifications_before_unread(tmp_path: Path) -> None:
    store = Store(tmp_path)
    made = store.create(1, admin=False, record=record(), now=NOW)
    rev = store.to_evaluate()[0]["revision"]

    def note(i: int) -> dict[str, str]:
        return {"kind": "entered", "issuer": f"k{i}", "issuerName": f"K{i}", "message": f"m{i}"}

    store.record_evaluation(made["id"], rev, {"members": []}, [note(i) for i in range(500)], NOW)
    store.mark_read(1, [n["id"] for n in store.notifications(1)][:10])
    store.record_evaluation(
        made["id"], rev, {"members": []}, [note(i) for i in range(500, 505)], NOW
    )
    held = store.notifications(1)
    assert (len(held), sum(not n["read"] for n in held)) == (500, 495)


def test_with_no_read_notification_left_the_oldest_unread_goes(tmp_path: Path) -> None:
    store = Store(tmp_path)
    made = store.create(1, admin=False, record=record(), now=NOW)
    rev = store.to_evaluate()[0]["revision"]
    notes = [
        {"kind": "entered", "issuer": f"k{i}", "issuerName": "K", "message": f"m{i}"}
        for i in range(502)
    ]
    store.record_evaluation(made["id"], rev, {"members": []}, notes, NOW)
    held = store.notifications(1)
    assert len(held) == 500 and held[-1]["message"] == "m2"


# ---- R17-7: unlinking an automatic link


def test_an_unlinked_automatic_link_stays_unlinked(tmp_path: Path) -> None:
    db = sstore.open_db(tmp_path)
    one = issuers.add_issuer(db, Form("Alpha Holdings", cik="0000123456"), "t")
    library = [LibraryIssuer("lib-a", "Other", cik="0000123456")]
    assert issuers.link_key(issuers.get(db, one), library) == "lib-a"
    issuers.unlink(db, one)
    assert issuers.link_key(issuers.get(db, one), library) is None
    issuers.set_library_key(db, one, "lib-a")  # an explicit link wins again
    assert issuers.link_key(issuers.get(db, one), library) == "lib-a"


# ---- I4: the fingerprint


def test_the_fingerprint_changes_with_links_and_the_hour() -> None:
    a = screens.fingerprint("x", links=[(1, "k")], hour="2026120109")
    assert a != screens.fingerprint("x", links=[(1, None)], hour="2026120109")
    assert a != screens.fingerprint("x", links=[(1, "k")], hour="2026120110")
    assert a == screens.fingerprint("x", links=[(1, "k")], hour="2026120109")


def test_an_admin_unlinks_an_automatic_link_over_http_and_it_stays_unlinked(tmp_path: Path) -> None:
    from types import SimpleNamespace
    from urllib.parse import urlsplit

    class Handler(SimpleNamespace):
        def json_body(self, _limit: int) -> Any:
            return self.body

    root = tmp_path / "r"
    with sstore.open_db(root) as db:
        issuers.add_issuer(db, Form("Alpha Holdings", cik="0000123456"), "t")
    admin = SimpleNamespace(id=1, disabled=False, profile_type="admin")
    library = [LibraryIssuer("lib-a", "Other", cik="0000123456")]

    def call(command: str, body: Any = None) -> Any:
        found = screens.links_reply(
            Handler(command=command, body=body),
            urlsplit("/connected/signal-links"),
            admin,
            root,
            lambda: library,
        )
        assert found is not None
        return found.body

    assert call("GET")["linked"][0]["how"] == "automatic"
    after = call("POST", {"issuer": 1, "libraryKey": None})
    assert after["linked"] == [] and [u["id"] for u in after["unmatched"]] == [1]
    assert call("GET")["linked"] == []


def test_links_reply_says_how_each_link_was_made() -> None:
    from deploy_workflow.signal.issuers import Issuer, LibraryIssuer, link_via

    library = [
        LibraryIssuer("a", "Alpha", cik="0000123456"),
        LibraryIssuer("t", "Thor", ticker="THO"),
    ]

    def issuer(**more: object) -> Issuer:
        base = {
            "id": 1,
            "name": "X",
            "aliases": (),
            "cik": None,
            "library_key": None,
            "source_id": None,
        }
        return Issuer(**{**base, **more})  # type: ignore[arg-type]

    assert link_via(issuer(cik="0000123456"), library) == "CIK"
    assert link_via(issuer(aliases=("tho",)), library) == "ticker"
    assert link_via(issuer(name="Alpha"), library) == "name"
    assert link_via(issuer(library_key="zz"), library) == "explicit"
    assert link_via(issuer(name="Nobody"), library) is None
