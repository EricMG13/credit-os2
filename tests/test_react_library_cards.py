"""C1-008: compact cards preserve designated module prose and its exact provenance."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from typing import Any

import pytest
from signal_app import Live

from deploy_workflow.inbox.layout import Layout
from deploy_workflow.signal import store as signal_store
from react_frontend import _library_index, library_cards
from tests.test_react_frontend_signal import call


def publication(
    tmp_path: Any,
    candidates: list[tuple[str, str]],
    pathway: str = "credit_snapshot",
    requested: list[str] | None = None,
) -> Layout:
    layout = Layout(tmp_path)
    workspace: dict[str, Any] = {"runs": {}, "outputs": {}, "handoffs": {}}
    modules = {}
    for index, (code, text) in enumerate(candidates):
        output = f"case/{code}.md"
        sha = str(index + 1) * 64
        modules[code] = {"outputs": [output], "default": output}
        workspace["outputs"][output] = {
            "id": output,
            "module": code,
            "run": "case-key",
            "sha256": sha,
        }
        workspace["handoffs"][sha] = [
            {"heading": "Findings", "level": 2, "line": 1, "blocks": []},
            {
                "heading": "Bottom line",
                "level": 3,
                "line": 2,
                "blocks": [
                    {"type": "text", "line": 3, "end": 4, "text": text},
                ],
            },
            {
                "heading": "Key findings",
                "level": 3,
                "line": 5,
                "blocks": [
                    {"type": "text", "line": 6, "end": 6, "text": "X" * 100_000},
                ],
            },
        ]
    workspace["runs"]["case-key"] = {
        "folder": "case",
        "issuerKey": "issuer",
        "pathway": pathway,
        "publicationVerified": True,
        "modules": modules,
        **({} if requested is None else {"requested": requested}),
    }
    snapshot = {"catalogue": {"real": []}, "workspace": workspace, "chips": {}, "activity": {}}
    library = layout.engine / "library"
    library.mkdir(parents=True)
    (library / "data.js").write_text(
        f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8"
    )
    return layout


def test_card_lead_keeps_exact_paragraph_basis_and_source_identity(tmp_path: Any) -> None:
    text = "Debt is USD 3,105m; cover is 2.67x.\nBasis: filing.txt, p. 2."
    reply = _library_index(publication(tmp_path, [("CP-2", text)]))
    assert reply.body["workspace"]["runs"]["case-key"]["lead"] == {
        "module": "CP-2",
        "output": "case/CP-2.md",
        "sha256": "1" * 64,
        "line": 3,
        "text": text,
    }
    assert len(json.dumps(reply.body)) < 2000
    assert "X" * 100 not in json.dumps(reply.body)


@pytest.mark.parametrize(
    ("candidates", "pathway", "expected"),
    [
        ([("CP-2", "Fundamental view."), ("CP-6", "Committee view.")], "credit_snapshot", "CP-2"),
        (
            [("CP-6", "Not assessable: no inputs."), ("CP-2", "Credit view.")],
            "credit_snapshot",
            "CP-2",
        ),
        ([("CP-L10", "Snapshot view."), ("CP-2", "Credit view.")], "short_snapshot", "CP-L10"),
        ([("CP-1B", "Earnings view.")], "earnings_update", "CP-1B"),
        (
            [("CP-L10", "Screening view."), ("CP-2", "Credit view.")],
            "credit_screening",
            "CP-L10",
        ),
    ],
)
def test_card_lead_uses_the_pathways_verified_analytical_owner(
    tmp_path: Any,
    candidates: list[tuple[str, str]],
    pathway: str,
    expected: str,
) -> None:
    reply = _library_index(publication(tmp_path, candidates, pathway))
    assert reply.body["workspace"]["runs"]["case-key"]["lead"]["module"] == expected


@pytest.mark.parametrize(
    ("requested", "candidates", "expected"),
    [
        # Covenant Capacity: the last planned module with a usable Bottom line.
        (["CP-0", "CP-1", "CP-4", "CP-8"], [("CP-1", "Base."), ("CP-4", "Covenant view.")], "CP-4"),
        # Governance and ESG: CP-2E is last in planned order; CP-1A leads when CP-2E has none.
        (
            ["CP-0", "CP-1", "CP-1A", "CP-2E"],
            [("CP-1A", "Business view."), ("CP-2E", "Rates view.")],
            "CP-2E",
        ),
        (["CP-0", "CP-1", "CP-1A", "CP-2E"], [("CP-1A", "Business view.")], "CP-1A"),
        (
            ["CP-0", "CP-1", "CP-1A", "CP-2E"],
            [("CP-2E", "Not assessable: no inputs."), ("CP-1A", "Business view.")],
            "CP-1A",
        ),
        # CP-2 leads whenever it delivered a usable entry.
        (
            ["CP-0", "CP-1", "CP-1A", "CP-2", "CP-3", "CP-5", "CP-6"],
            [("CP-6", "Committee view."), ("CP-2", "Credit view.")],
            "CP-2",
        ),
        # CP-0 and CP-5 never lead; a decision module's passage is never a card's lead.
        (
            ["CP-0", "CP-1", "CP-5", "CP-6"],
            [
                ("CP-0", "Sources."),
                ("CP-1", "Base."),
                ("CP-5", "Evidence."),
                ("CP-6", "Committee."),
            ],
            "CP-1",
        ),
    ],
)
def test_card_lead_of_a_custom_run_is_cp2_else_the_last_planned_module_with_a_usable_view(
    tmp_path: Any, requested: list[str], candidates: list[tuple[str, str]], expected: str
) -> None:
    layout = publication(tmp_path, candidates, "custom", requested)
    assert (
        _library_index(layout).body["workspace"]["runs"]["case-key"]["lead"]["module"] == expected
    )


def test_card_lead_of_a_custom_run_with_only_excluded_modules_is_none(tmp_path: Any) -> None:
    held = [("CP-0", "Sources."), ("CP-5", "Evidence."), ("CP-6", "Committee view.")]
    layout = publication(tmp_path, held, "custom", ["CP-0", "CP-5", "CP-6"])
    assert _library_index(layout).body["workspace"]["runs"]["case-key"]["lead"] is None


def test_earnings_output_does_not_lead_another_pathway(tmp_path: Any) -> None:
    reply = _library_index(publication(tmp_path, [("CP-1B", "Earnings view.")]))
    assert reply.body["workspace"]["runs"]["case-key"].get("lead") is None


def test_report_metadata_marks_declared_not_assessable_without_changing_delivery(
    tmp_path: Any,
) -> None:
    from react_frontend import _report_entries

    layout = publication(
        tmp_path, [("CP-2", "Credit view."), ("CP-6", "Not assessable: no inputs.")]
    )
    raw = (layout.engine / "library" / "data.js").read_text()
    snapshot = json.loads(raw.removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    snapshot["catalogue"]["real"] = [{"id": "case", "name": "Issuer", "date": "2026-03-31"}]
    metadata = _report_entries(snapshot)["case"]
    assert metadata["not_assessable"] == ["CP-6"]
    assert metadata["id"] == "case"
    assert metadata["pathway"] == "credit_snapshot"
    assert _report_entries(None) == {}


def test_card_never_uses_another_runs_or_unselected_output(tmp_path: Any) -> None:
    layout = publication(tmp_path, [("CP-6", "Committee view."), ("CP-2", "Current credit view.")])
    path = layout.engine / "library" / "data.js"
    snapshot = json.loads(path.read_text().removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    output = snapshot["workspace"]["outputs"]["case/CP-2.md"]
    output["run"] = "other-key"
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8")
    assert _library_index(layout).body["workspace"]["runs"]["case-key"]["lead"] is None
    output["run"] = "case-key"
    snapshot["workspace"]["runs"]["case-key"]["modules"]["CP-2"]["default"] = None
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8")
    assert _library_index(layout).body["workspace"]["runs"]["case-key"]["lead"] is None


def test_card_does_not_draw_a_bottom_line_from_an_audit_section(tmp_path: Any) -> None:
    layout = publication(tmp_path, [("CP-2", "Audit words only.")])
    path = layout.engine / "library" / "data.js"
    snapshot = json.loads(path.read_text().removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    snapshot["workspace"]["handoffs"]["1" * 64][0]["heading"] = "Request"
    path.write_text(f"window.CREDIT_OS_DATA={json.dumps(snapshot)};", encoding="utf-8")
    assert _library_index(layout).body["workspace"]["runs"]["case-key"].get("lead") is None


def test_blocked_metadata_follows_the_readers_first_nonempty_level_three_rule(
    tmp_path: Any,
) -> None:
    from react_frontend import _report_entries

    layout = publication(tmp_path, [("CP-6", "Not assessable: no inputs.")])
    path = layout.engine / "library" / "data.js"
    snapshot = json.loads(path.read_text().removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    snapshot["catalogue"]["real"] = [{"id": "case", "name": "Issuer", "date": "2026-03-31"}]
    snapshot["workspace"]["handoffs"]["1" * 64][:0] = [
        {"heading": "Request", "level": 2, "line": 1, "blocks": []},
        {
            "heading": "Inputs",
            "level": 3,
            "line": 2,
            "blocks": [
                {"type": "text", "line": 3, "end": 3, "text": "Source inputs."},
            ],
        },
    ]
    assert "not_assessable" not in _report_entries(snapshot)["case"]
    snapshot["workspace"]["outputs"]["case/CP-6.md"]["state"] = {"established": False}
    assert _report_entries(snapshot)["case"]["not_assessable"] == ["CP-6"]


def test_reader_visible_uses_bounded_pure_string_cache_without_changing_rules() -> None:
    cache_fn = library_cards._reader_visible_text
    assert hasattr(cache_fn, "cache_info")
    assert cache_fn.cache_info().maxsize == 2048
    cache_fn.cache_clear()

    cases = [
        ("Leverage is stable at 3.2x.", True),
        ("Debt is USD 3,105m; cover is 2.67x.\nBasis: filing.txt, p. 2.", True),
        ("Leverage is stable at 3.2x. [CP-1, p. 2]", True),
        ("Module status: skipped due to missing inputs.", False),
        ("Run SKILL check before accepting output.", False),
        ("Cash flow is missing (G1) across Q4.", False),
        ("2.5x (G1) remains well above the covenant floor.", True),
        ("Debt schedule reported on p. 14.", False),
        ("Coverage improved over 4 pp year-on-year.", True),
        ("Summary appears on the front page.", True),
    ]
    for _ in range(2):
        for text, expected in cases:
            assert library_cards._reader_visible({"text": text}) is expected

    info = cache_fn.cache_info()
    assert info.misses == len(cases)
    assert info.hits >= len(cases)


@pytest.mark.parametrize(
    "state",
    [
        {"declared": "Blocked"},
        {"declared": "Blocked", "established": None},
        {"declared": "Blocked", "established": True},
        {"established": False},
    ],
)
def test_blocked_state_marks_output_blocked_even_when_bottom_line_is_not_prefixed(
    tmp_path: Any, state: dict[str, object]
) -> None:
    from react_frontend.library_cards import _blocked

    layout = publication(tmp_path, [("CP-2", "Revenue grew 5%.")])
    raw = (layout.engine / "library" / "data.js").read_text(encoding="utf-8")
    snapshot = json.loads(raw.removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    output = snapshot["workspace"]["outputs"]["case/CP-2.md"]
    output["state"] = state
    sections = snapshot["workspace"]["handoffs"][output["sha256"]]
    assert _blocked(output, sections) is True


def test_lead_summary_handles_null_state_without_attribute_error(tmp_path: Any) -> None:
    from react_frontend.library_cards import lead_summary

    layout = publication(tmp_path, [("CP-2", "Revenue grew 5%.")])
    raw = (layout.engine / "library" / "data.js").read_text(encoding="utf-8")
    snapshot = json.loads(raw.removeprefix("window.CREDIT_OS_DATA=").removesuffix(";"))
    snapshot["workspace"]["outputs"]["case/CP-2.md"]["state"] = None
    lead = lead_summary(
        snapshot["workspace"], snapshot["workspace"]["runs"]["case-key"], "case-key"
    )
    assert lead is not None
    assert lead["module"] == "CP-2"
    assert lead["text"] == "Revenue grew 5%."


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("From /Users/analyst/secret/report", False),
        ("From \\\\fileserver\\share\\draft", False),
        ("From C:\\work\\credit\\memo", False),
        ("See https://internal.corp/admin/run/123", False),
        ("See www.internal.example/filing", False),
        ("From ../filings/draft", False),
        ("From /archive/quarter/report", False),
        ("From C:/work/credit/memo", False),
        ("Debt/EBITDA was 4.20x.", True),
        ("CP-backed liquidity remains solid.", True),
    ],
)
def test_reader_visible_filters_addresses_but_keeps_cp_backed_prose(
    text: str, expected: bool
) -> None:
    library_cards._reader_visible_text.cache_clear()
    assert library_cards._reader_visible_text(text) is expected


def test_lead_summary_and_not_assessable_handle_missing_sha256() -> None:
    plain_workspace: dict[str, Any] = {
        "outputs": {
            "out1": {"module": "CP-2", "id": "out1"},
        },
        "handoffs": {},
    }
    record: dict[str, Any] = {
        "pathway": "credit_snapshot",
        "modules": {"CP-2": {"outputs": ["out1"], "default": "out1"}},
    }
    assert library_cards.lead_summary(plain_workspace, record, "case-key") is None

    error_workspace: dict[str, Any] = {
        "outputs": {
            "out1": {"module": "CP-2", "id": "out1", "parseError": "bad"},
        },
        "handoffs": {},
    }
    assert library_cards.lead_summary(error_workspace, record, "case-key") is None
    assert library_cards.not_assessable_modules(error_workspace, record, "case-key") == ["CP-2"]


# R18: the shelf's news per issuer (answer key: a known count is that count; an issuer with no
# linked Signal issuer is absent, never 0; another issuer's news is not carried; no Signal,
# no news).
SIGNAL_NEWS: dict[str, Any] = {
    "transdigm-group-incorporated": {
        "count7d": 3,
        "flag": "filing",
        "latest": {"headline": "TransDigm files 10-Q", "date": "2026-11-28T10:00:00+00:00"},
        "stories": [{"headline": "x", "date": "d", "kind": "filing", "id": 1}],
        "channel": "/signal/main/issuer/4",
    },
    "northbridge-synthetic-group": {
        "count7d": 0,
        "flag": None,
        "latest": None,
        "stories": [],
        "channel": "/signal/main/issuer/9",
    },
    "unrelated-issuer": {"count7d": 5, "flag": None, "latest": None, "stories": [], "channel": "c"},
}
SHELF_RUNS = {
    "k1": {"folder": "20261125-162721-01", "issuerKey": "transdigm-group-incorporated"},
    "k2": {"folder": "20261130-205230-01", "issuerKey": "northbridge-synthetic-group"},
    "k3": {"folder": "20260101-000000-01"},
}


def test_shelf_news_carries_exact_counts_only_for_issuers_on_the_shelf() -> None:
    news = library_cards.shelf_news(SIGNAL_NEWS, SHELF_RUNS)
    assert news == {
        "transdigm-group-incorporated": {
            "count7d": 3,
            "flag": "filing",
            "latest": {"headline": "TransDigm files 10-Q", "date": "2026-11-28T10:00:00+00:00"},
        },
        "northbridge-synthetic-group": {"count7d": 0, "flag": None, "latest": None},
    }


def test_shelf_news_leaves_an_unlinked_issuer_absent_not_zero() -> None:
    news = library_cards.shelf_news(SIGNAL_NEWS, SHELF_RUNS)
    assert news is not None
    assert "20260101-000000-01" not in news
    assert "unrelated-issuer" not in news


def test_shelf_news_is_absent_without_signal() -> None:
    assert library_cards.shelf_news(None, SHELF_RUNS) is None


def test_shelf_news_drops_a_malformed_count_instead_of_reading_it_as_zero() -> None:
    bad = {"transdigm-group-incorporated": {"count7d": "3", "flag": None, "latest": None}}
    assert library_cards.shelf_news(bad, SHELF_RUNS) == {}
    flag = {"transdigm-group-incorporated": {"count7d": True, "flag": None, "latest": None}}
    assert library_cards.shelf_news(flag, SHELF_RUNS) == {}


def test_with_news_adds_the_key_only_when_signal_answered() -> None:
    payload = {"catalogue": {"real": []}, "workspace": {"runs": SHELF_RUNS}, "preview": None}
    assert "news" not in library_cards.with_news(payload, None)
    answered = library_cards.with_news(payload, SIGNAL_NEWS)
    assert answered["news"]["transdigm-group-incorporated"]["count7d"] == 3
    assert "news" not in payload


# R18-3: the `/connected/library` reply carries Signal's news where a Signal store links an issuer.
def _signal_store(root: Any, linked_key: str | None, stories: int) -> None:
    from contextlib import closing
    from datetime import UTC, datetime, timedelta

    from deploy_workflow.signal import issuers, store

    with closing(store.open_db(root)) as db:
        issuer = issuers.add_issuer(
            db, issuers.Form("Signal Name Differs", (), library_key=linked_key), "Mara L"
        )
        with db:
            source = db.execute(
                "INSERT INTO sources(name, kind, url, state, proposed_by, created_at)"
                " VALUES('S', 'news', 'https://n.example/', 'approved', 'x', ?)",
                (datetime.now(UTC).isoformat(),),
            ).lastrowid
            for number in range(stories):
                at = (datetime.now(UTC) - timedelta(days=1, minutes=number)).isoformat()
                story = db.execute(
                    "INSERT INTO stories(source_id, title, link, link_key, title_key,"
                    " published_at, fetched_at, summary) VALUES(?, ?, ?, ?, ?, ?, ?, '')",
                    (
                        source,
                        f"t{number}",
                        f"https://n.example/{number}",
                        f"l{number}",
                        f"t{number}",
                        at,
                        at,
                    ),
                ).lastrowid
                db.execute(
                    "INSERT INTO issuer_stories(issuer_id, story_id) VALUES(?, ?)",
                    (issuer, story),
                )


def test_library_reply_carries_news_for_an_issuer_a_signal_store_links(tmp_path: Any) -> None:
    layout = publication(tmp_path / "pub", [("CP-2", "Stable.")])
    signal_root = tmp_path / "sig"
    _signal_store(signal_root, "issuer", stories=2)
    body = _library_index(layout, signal_root).body
    assert body["news"] == {
        "issuer": {
            "count7d": 2,
            "flag": None,
            "latest": body["news"]["issuer"]["latest"],
        }
    }
    assert body["news"]["issuer"]["latest"]["headline"] == "t0"


def test_library_reply_has_no_news_for_an_unlinked_issuer_or_without_a_store(
    tmp_path: Any,
) -> None:
    layout = publication(tmp_path / "pub", [("CP-2", "Stable.")])
    signal_root = tmp_path / "sig"
    _signal_store(signal_root, None, stories=2)
    assert _library_index(layout, signal_root).body["news"] == {}
    assert "news" not in _library_index(layout, tmp_path / "no-store").body
    assert "news" not in _library_index(layout).body


# R18 branch fix round: an unreadable Signal store costs the shelf its news counts, not the shelf.
def test_library_reply_survives_a_signal_store_that_is_not_a_database(
    tmp_path: Any, caplog: pytest.LogCaptureFixture
) -> None:
    layout = publication(tmp_path / "pub", [("CP-2", "Stable.")])
    signal_root = tmp_path / "sig"
    (signal_root / "signal").mkdir(parents=True)
    (signal_root / "signal" / "signal.db").write_bytes(b"not a sqlite database" * 64)
    with caplog.at_level("WARNING", logger="react_frontend"):
        reply = _library_index(layout, signal_root)
    assert reply.status == 200
    assert "case-key" in reply.body["workspace"]["runs"]
    assert "news" not in reply.body  # absent, never an empty or zero count
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert "DatabaseError" in caplog.records[0].getMessage()


def test_library_reply_survives_a_signal_store_of_a_later_schema_version(
    tmp_path: Any, caplog: pytest.LogCaptureFixture
) -> None:
    """R18 pre-merge L1: a store a newer build migrated raises ``StoreError``, as for Coverage (R15-31)."""
    layout = publication(tmp_path / "pub", [("CP-2", "Stable.")])
    signal_root = tmp_path / "sig"
    _signal_store(signal_root, "issuer", stories=1)
    with closing(sqlite3.connect(signal_root / "signal" / "signal.db")) as db, db:
        db.execute(
            "UPDATE meta SET value=? WHERE key='schema_version'",
            (str(len(signal_store.MIGRATIONS) + 1),),
        )
    with caplog.at_level("WARNING", logger="react_frontend"):
        reply = _library_index(layout, signal_root)
    assert reply.status == 200
    assert "case-key" in reply.body["workspace"]["runs"]
    assert "news" not in reply.body  # absent, never an empty or zero count
    assert [r.levelname for r in caplog.records] == ["WARNING"]
    assert "StoreError" in caplog.records[0].getMessage()


def test_library_reply_does_not_hide_an_error_that_is_not_a_store_error(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    import react_frontend

    def broken(*_: Any) -> None:
        raise ValueError("a defect, not a store problem")

    monkeypatch.setattr(react_frontend.screens, "signal_news", broken)
    layout = publication(tmp_path / "pub", [("CP-2", "Stable.")])
    signal_root = tmp_path / "sig"
    _signal_store(signal_root, "issuer", stories=1)
    with pytest.raises(ValueError, match="a defect"):
        _library_index(layout, signal_root)


def test_library_route_over_http_carries_news_from_the_signal_store(tmp_path: Any) -> None:
    signal_root = tmp_path / "sig"
    _signal_store(signal_root, "issuer", stories=3)
    with Live(signal_root) as app:
        served = publication(tmp_path / "pub", [("CP-2", "Stable.")])
        target = app.server.scheduler.layout.engine / "library"
        target.mkdir(parents=True, exist_ok=True)
        (target / "data.js").write_bytes((served.engine / "library" / "data.js").read_bytes())
        status, raw, _ = call(app.server, "/connected/library")
    body = json.loads(raw)
    assert status == 200
    assert body["news"]["issuer"]["count7d"] == 3
    assert "case-key" in body["workspace"]["runs"]
