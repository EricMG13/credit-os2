"""R17 design round (R17-33, R17-36): what the service says to the page. Expected values are the
brief's answer keys written by hand; nothing is derived from the code under test."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from deploy_workflow.signal.issuers import LibraryIssuer
from react_frontend import screens

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
COVER = "cp-1/coverage-data/interest-cover"
LEV = "cp-1/coverage-data/net-leverage"


def _screen(op: str, field: str, level: str) -> dict[str, Any]:
    base = {
        "rating": None, "sector": [], "tenor": [], "ranges": {}, "trend": None,
        "pathway": [], "state": [], "news7d": False,
    }  # fmt: skip
    return {
        "name": "S",
        "periodGroup": "FY/2024-Q3",
        "filters": base,
        "notify": {
            "membership": False,
            "levels": [{"field": field, "op": op, "level": level}],
            "news": False,
        },
    }


def _reply(field: str, text: str, unit: str | None) -> dict[str, Any]:
    fact = {
        "field": field, "issuer": "a", "period": "FY2024", "row": None, "text": text,
        "gap": False, "group": "FY/2024-Q3",
    }  # fmt: skip
    if unit is not None:
        fact["unit"] = unit
    return {
        "issuers": [{"key": "a", "name": "Alpha", "sector": "Tech", "runs": [{"pathway": "full"}]}],
        "fields": [
            {"id": COVER, "label": "interest cover", "typed": True},
            {"id": LEV, "label": "net leverage", "typed": True},
        ],
        "facts": [fact],
        "periodGroups": {"groups": [], "opens": "FY/2024-Q3"},
    }


def _message(op: str, field: str, level: str, moved: tuple[str, str], unit: str | None) -> str:
    before, after = moved
    one = _screen(op, field, level)
    state, _ = screens.evaluate(one, _reply(field, before, unit), {}, None)
    _, notes = screens.evaluate(one, _reply(field, after, unit), {}, state)
    assert [n["kind"] for n in notes] == ["level"]
    return notes[0]["message"]


def test_r17_36_a_level_crossing_names_the_figure_and_the_level() -> None:
    assert (
        _message("below", COVER, "2.00", ("2.10", "1.95"), "x")
        == "interest cover 1.95x, crossed below 2.00x"
    )


def test_r17_36_a_percent_unit_sits_tight_and_other_units_follow_a_space() -> None:
    assert (
        _message(
            "above", LEV, "4.0000000000000001", ("4.0000000000000001", "4.0000000000000002"), "%"
        )
        == "net leverage 4.0000000000000002%, crossed above 4.0000000000000001%"
    )
    assert (
        _message("above", LEV, "4.0", ("3.9", "4.1"), "months")
        == "net leverage 4.1 months, crossed above 4.0 months"
    )


def test_r17_36_a_figure_with_no_stated_unit_has_none_added() -> None:
    assert (
        _message("above", LEV, "-1", ("-2", "0"), None) == "net leverage 0, crossed above -1"
    )  # a written zero is a figure


def test_r17_33_each_link_choice_carries_its_pathway_and_date_apart_from_the_key() -> None:
    held = [
        LibraryIssuer(
            "id:tdg",
            "TransDigm Group Incorporated",
            detail="deep_credit_assessment, as of 2024-09-30",
            pathway="deep_credit_assessment",
            as_of="2024-09-30",
        ),
        LibraryIssuer("id:alpha", "Alpha", detail="custom, as of 2026-09-01"),
    ]
    assert screens.library_choices(held) == [
        {"key": "id:alpha", "name": "Alpha"},
        {
            "key": "id:tdg",
            "name": "TransDigm Group Incorporated",
            "pathway": "deep_credit_assessment",
            "asOf": "2024-09-30",
        },
    ]


def test_r17_33_library_runs_name_the_latest_run_of_each_key() -> None:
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
    assert screens.library_runs(publication) == {"id:a": ("credit_snapshot", "2026-11-01")}
    assert screens.library_runs(None) == {}
    held = screens.library_issuers(
        [_Identity("id:a", "A")],
        screens.library_details(publication),
        screens.library_runs(publication),
    )
    assert (held[0].pathway, held[0].as_of) == ("credit_snapshot", "2026-11-01")


class _Identity:
    def __init__(self, key: str, name: str) -> None:
        self.key, self.name, self.cik, self.ticker, self.aliases = key, name, "", "", []


# ---- R17-34 lows: an unmatched row says why


def _why(*, library: list[LibraryIssuer], key: str | None = None, **form: Any) -> str:
    from deploy_workflow.signal import issuers as signal_issuers

    one = signal_issuers.Issuer(
        id=1,
        name=form.get("name", "Alpha Holdings"),
        aliases=tuple(form.get("aliases", ())),
        cik=form.get("cik"),
        library_key=key,
        source_id=None,
    )
    return signal_issuers.unmatched_reason(one, library)


def test_why_two_library_issuers_have_this_name() -> None:
    held = [LibraryIssuer("a", "Alpha Holdings"), LibraryIssuer("b", "Alpha Holdings")]
    assert _why(library=held) == "Two Library issuers have this name."


def test_why_three_library_issuers_have_this_sec_number() -> None:
    held = [LibraryIssuer(k, f"X{k}", cik="123456") for k in "abc"]
    assert _why(library=held, cik="0000123456") == "3 Library issuers have this SEC number."


def test_why_no_library_issuer_has_it() -> None:
    assert (
        _why(library=[LibraryIssuer("a", "Other")])
        == "No Library issuer has this SEC number, ticker or name."
    )


def test_why_an_admin_unlinked_it() -> None:
    from deploy_workflow.signal import issuers as signal_issuers

    held = [LibraryIssuer("a", "Alpha Holdings")]
    assert _why(library=held, key=signal_issuers.UNLINKED) == "An Admin unlinked it."


def test_why_a_library_issuer_has_this_name_with_another_sec_number() -> None:
    held = [LibraryIssuer("a", "Alpha Holdings", cik="999999")]
    assert (
        _why(library=held, cik="0000123456")
        == "A Library issuer has this name with another SEC number."
    )
