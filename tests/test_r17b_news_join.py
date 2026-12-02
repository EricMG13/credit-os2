"""R17b: the Coverage reply's `news` (R17-5) and the automatic Signal link in the market
identities (R17-6). Expected values are written by hand from the R17 brief."""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_coverage_service import _desk, _publication

from deploy_workflow.signal import issuers, store
from deploy_workflow.signal.issuers import Form
from react_frontend import coverage, market


def _signal(root: Path, name: str, *aliases: str, library_key: str | None = None) -> int:
    with closing(store.open_db(root)) as db:
        return issuers.add_issuer(db, Form(name, aliases, library_key=library_key), "Mara L")


def _story(root: Path, issuer: int, title: str, at: datetime) -> None:
    with closing(store.open_db(root)) as db, db:
        db.execute(
            "INSERT INTO sources(name, kind, url, state, proposed_by, created_at)"
            " VALUES('S', 'news', 'https://n.example/', 'approved', 'x', ?)",
            (at.isoformat(),),
        )
        source = int(db.execute("SELECT max(id) FROM sources").fetchone()[0])
        cur = db.execute(
            "INSERT INTO stories(source_id, title, link, link_key, title_key, published_at,"
            " fetched_at, summary) VALUES(?, ?, ?, ?, ?, ?, ?, '')",
            (
                source,
                title,
                f"https://x.example/{title}",
                title,
                title,
                at.isoformat(),
                at.isoformat(),
            ),
        )
        db.execute(
            "INSERT INTO issuer_stories(issuer_id, story_id) VALUES(?, ?)",
            (issuer, int(cur.lastrowid or 0)),
        )


def test_news_joins_by_the_automatic_link_and_unlinked_issuers_are_absent(tmp_path: Path) -> None:
    one = _signal(tmp_path, "Northbridge Synthetic Group")  # links by exact name, no explicit key
    _story(tmp_path, one, "inside", datetime.now(UTC) - timedelta(days=2))
    reply = coverage.coverage(
        _publication(), desk=_desk(tmp_path, read=False), signal_root=tmp_path
    )
    assert reply is not None
    news = reply["news"]
    assert list(news) == ["id:northbridge"]  # VIASAT has no linked Signal issuer: absent, not 0
    assert news["id:northbridge"]["count7d"] == 1
    assert news["id:northbridge"]["latest"]["headline"] == "inside"
    assert news["id:northbridge"]["channel"] == f"#/signal/main/issuer/{one}"
    assert "recent" not in news["id:northbridge"]


def test_a_linked_issuer_with_no_story_reads_zero_and_unlink_removes_it(tmp_path: Path) -> None:
    one = _signal(tmp_path, "VIASAT INC")
    reply = coverage.coverage(
        _publication(), desk=_desk(tmp_path, read=False), signal_root=tmp_path
    )
    assert reply is not None and reply["news"]["id:vsat"]["count7d"] == 0
    with closing(store.open_db(tmp_path)) as db:
        issuers.unlink(db, one)
    reply = coverage.coverage(
        _publication(), desk=_desk(tmp_path, read=False), signal_root=tmp_path
    )
    assert reply is not None and "id:vsat" not in reply["news"]


def test_no_signal_store_means_no_news_key(tmp_path: Path) -> None:
    reply = coverage.coverage(
        _publication(), desk=_desk(tmp_path, read=False), signal_root=tmp_path
    )
    assert reply is not None and "news" not in reply
    assert "news" not in (coverage.coverage(_publication()) or {})


def test_an_automatic_link_never_feeds_market_identities(tmp_path: Path) -> None:
    """R17-15: automatic links feed News only; the market uses the Library's own identities."""
    _signal(tmp_path, "VIASAT INC", "VSAT-ALIAS")  # links to id:vsat by exact name
    found = market.issuer_identities(_publication(), tmp_path)
    assert found == market.issuer_identities(_publication(), None)
    assert not any("VSAT-ALIAS" in i.aliases for i in found)


def test_explicit_key_still_links(tmp_path: Path) -> None:
    _signal(tmp_path, "Some Other Name", library_key="id:northbridge")
    found = market.issuer_identities(_publication(), tmp_path)
    assert sorted(i.name for i in found if i.key == "id:northbridge") == [
        "Northbridge Synthetic Group",
        "Some Other Name",
    ]


def test_the_evaluator_reads_coverage_with_the_desk_and_signal_root(tmp_path: Path) -> None:
    from react_frontend import screens

    seen: dict[str, object] = {}

    def read(scope: object, **kwargs: object) -> dict[str, object]:
        seen.update(kwargs)
        return {"issuers": []}

    desk = _desk(tmp_path, read=False)
    sources = screens.Sources(
        scope=lambda: "scope",
        library=list,
        coverage=read,
        desk=desk,
        read_at=lambda: None,
        signal_root=tmp_path,
        publication=tmp_path / "data.js",
    )
    reply, news = screens.inputs(sources)
    assert reply == {"issuers": []} and news is None  # no Signal store under tmp_path
    assert seen == {"desk": desk, "signal_root": tmp_path}


def _real_reply() -> dict[str, object]:
    """The real Coverage reply of test_react_coverage's publication with a CP-1 Period table:
    alpha has FY2023 and FY2024 groups; gross leverage 5.1 then 4.8; net leverage 4.6 then a gap."""
    import test_react_coverage as base

    snapshot = base._snapshot()
    snapshot["workspace"]["handoffs"]["1" * 64].append(
        {
            "heading": "Period table",
            "level": 3,
            "line": 40,
            "blocks": [
                {
                    "type": "table",
                    "line": 41,
                    "headers": ["Period", "Start", "End"],
                    "rows": [
                        {"line": 42, "cells": ["FY2023", "2023-01-01", "2023-12-31"]},
                        {"line": 43, "cells": ["FY2024", "2024-01-01", "2024-12-31"]},
                    ],
                }
            ],
        }
    )
    reply = coverage.coverage(snapshot)
    assert reply is not None
    return reply


def _screen(**filters: object) -> dict[str, object]:
    base: dict[str, object] = {
        "rating": None, "sector": [], "tenor": [], "ranges": {}, "trend": None,
        "pathway": [], "state": [], "news7d": False,
    }  # fmt: skip
    return {"periodGroup": None, "filters": {**base, **filters}}


def test_trend_and_range_filters_on_the_real_coverage_reply() -> None:
    from react_frontend import screens

    reply = _real_reply()
    gross = "cp-1/coverage-data/gross-leverage"
    net = "cp-1/coverage-data/net-leverage"

    def trend(field: str, word: str) -> dict[str, object]:
        return {"field": field, "span": "YoY", "word": word}

    # Gross leverage 5.1 -> 4.8 (FY2023 -> FY2024, a year apart): lower is better; beta has none.
    assert screens.members(_screen(trend=trend(gross, "better")), reply, None) == {"alpha"}
    assert screens.members(_screen(trend=trend(gross, "worse")), reply, None) == set()
    # Net leverage FY2024 is a stated gap, so it has no figure and no trend.
    assert screens.members(_screen(trend=trend(net, "better")), reply, None) == set()
    # Range on the opening group (FY/2024-Q4, 4.8): inclusive bounds, exact decimals.
    inside = {gross: {"min": "4.80", "max": "5.0"}}
    assert screens.members(_screen(ranges=inside), reply, None) == {"alpha"}
    assert (
        screens.members(_screen(ranges={gross: {"min": "4.9", "max": None}}), reply, None) == set()
    )
    assert screens.members(_screen(ranges={net: {"min": None, "max": "9"}}), reply, None) == set()
    # The earlier group reads its own figure: FY2023 gross leverage 5.1.
    earlier = _screen(ranges={gross: {"min": "5.0", "max": "5.1"}})
    earlier["periodGroup"] = "FY/2023-Q4"
    assert screens.members(earlier, reply, None) == {"alpha"}


def _two_issuer_publication() -> dict[str, object]:
    def run(folder: str, key: str, terms: list[str]) -> dict[str, object]:
        return {"folder": folder, "issuerKey": key, "issuerTerms": terms}

    return {
        "catalogue": {
            "real": [
                {"id": "p1", "name": "Parent Group Inc", "ticker": "PGI"},
                {"id": "o1", "name": "Parent Opco LLC", "cik": "0000000777"},
            ]
        },
        "workspace": {
            "runs": {
                "p1": run("p1", "id:pgi", ["Parent Group Inc"]),
                "o1": run("o1", "id:opco", ["Parent Opco LLC"]),
            }
        },
    }


def test_an_explicit_link_cannot_take_another_library_issuers_identifiers(tmp_path: Path) -> None:
    """R17-15: a Signal name, alias or SEC number that is another Library issuer's own identifier
    is not added; the rest of the link still is."""
    with closing(store.open_db(tmp_path)) as db:
        issuers.add_issuer(
            db,
            Form(
                "parent opco llc",
                ("Parent Opco LLC", "PGI Holdings"),
                cik="0000000777",
                library_key="id:pgi",
            ),
            "Mara L",
        )
    found = market.issuer_identities(_two_issuer_publication(), tmp_path)
    added = [i for i in found if i.key == "id:pgi"][1]
    assert (added.name, added.cik, added.aliases) == ("", "", ("PGI Holdings",))
    own = market.issuer_identities(_two_issuer_publication(), None)
    assert [i for i in found if i.key == "id:opco"] == [i for i in own if i.key == "id:opco"]


def test_news_unavailable_is_logged_and_leaves_the_rest_of_the_reply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    import sqlite3

    from react_frontend import screens

    def broken(*_: object) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(screens, "signal_news", broken)
    with caplog.at_level("ERROR"):
        reply = coverage.coverage(_publication(), signal_root=tmp_path)
    assert reply is not None
    assert "news" not in reply and reply["newsError"] == "news unavailable"
    assert reply["issuers"]
    assert "Signal store could not be read for News" in caplog.text


def test_link_choices_tell_two_issuers_of_one_name_apart() -> None:
    from deploy_workflow.signal.issuers import LibraryIssuer
    from react_frontend import screens

    held = [
        LibraryIssuer(
            "id:tdg", "TransDigm Group Incorporated", detail="credit_snapshot, as of 2026-11-01"
        ),
        LibraryIssuer(
            "id:transdigm", "TransDigm Group Incorporated", detail="custom, as of 2026-10-01"
        ),
        LibraryIssuer("id:alpha", "Alpha", detail="custom, as of 2026-09-01"),
    ]
    assert screens.library_choices(held) == [
        {"key": "id:alpha", "name": "Alpha"},
        {
            "key": "id:tdg",
            "name": "TransDigm Group Incorporated",
            "detail": "id:tdg, credit_snapshot, as of 2026-11-01",
        },
        {
            "key": "id:transdigm",
            "name": "TransDigm Group Incorporated",
            "detail": "id:transdigm, custom, as of 2026-10-01",
        },
    ]


def test_library_details_name_the_latest_run_of_each_key() -> None:
    from react_frontend import screens

    publication = {
        "catalogue": {
            "real": [
                {"id": "a", "name": "A", "date": "2026-10-01"},
                {"id": "b", "name": "A", "date": "2026-11-01"},
            ]
        },
        "workspace": {
            "runs": {
                "a": {"folder": "a", "issuerKey": "id:a", "pathway": "custom"},
                "b": {"folder": "b", "issuerKey": "id:a", "pathway": "credit_snapshot"},
            }
        },
    }
    assert screens.library_details(publication) == {"id:a": "credit_snapshot, as of 2026-11-01"}
    assert screens.library_details(None) == {}


def test_a_signal_identity_is_checked_against_library_identifiers_only(tmp_path: Path) -> None:
    """L1: two explicit Admin links whose names fold equal ("Straße"/"STRASSE") each keep the
    name: the check reads the Library's identifiers, not the Signal identities added before it, so
    a market row of that name reaches both and stays unmatched (ambiguity, D-17)."""
    from deploy_workflow.rv_book import RvRow, RvValue
    from deploy_workflow.rv_matching import match_issuers

    with closing(store.open_db(tmp_path)) as db:
        issuers.add_issuer(db, Form("Straße Holdings", (), None, "id:pgi"), "Admin")
        issuers.add_issuer(db, Form("STRASSE HOLDINGS", (), None, "id:opco"), "Admin")
    found = market.issuer_identities(_two_issuer_publication(), tmp_path)
    added = sorted((i.key, i.name) for i in found if i.name.casefold() == "strasse holdings")
    assert added == [("id:opco", "STRASSE HOLDINGS"), ("id:pgi", "Straße Holdings")]
    # G-22: the RV matching (Borrower Name) replaces the flat name match; the book row stays
    # unmatched for both issuers (ambiguity, D-17).
    row = RvRow("software", 2, {"Borrower Name": RvValue("Strasse Holdings")})
    result = match_issuers([row], market.rv_issuers(found), (), {})
    assert [result.issuers[key].matched_by for key in ("id:pgi", "id:opco")] == [None, None]
    assert result.unmatched_borrowers == ("Strasse Holdings",)
