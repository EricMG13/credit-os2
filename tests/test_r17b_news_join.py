"""R17b: the Coverage reply's `news` (R17-5) and the automatic Signal link in the market
identities (R17-6). Expected values are written by hand from the R17 brief."""

from __future__ import annotations

from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from deploy_workflow.signal import issuers, store
from deploy_workflow.signal.issuers import Form
from react_frontend import coverage, market
from test_coverage_service import _desk, _publication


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


def test_identities_include_the_automatic_link_but_not_an_unlinked_one(tmp_path: Path) -> None:
    auto = _signal(tmp_path, "VIASAT INC", "VSAT-ALIAS")
    found = market.issuer_identities(_publication(), tmp_path)
    assert [(i.key, i.name) for i in found if i.key == "id:vsat"] == [
        ("id:vsat", "VIASAT INC"),
        ("id:vsat", "VIASAT INC"),
    ]
    assert any("VSAT-ALIAS" in i.aliases for i in found if i.key == "id:vsat")
    with closing(store.open_db(tmp_path)) as db:
        issuers.unlink(db, auto)
    after = market.issuer_identities(_publication(), tmp_path)
    assert sum(1 for i in after if i.key == "id:vsat") == 1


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
        library=lambda: [],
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
