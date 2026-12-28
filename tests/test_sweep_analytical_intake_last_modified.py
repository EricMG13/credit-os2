"""Q-059: a Last-Modified header neither dates nor refuses an intake source (ruling
docs/rulings/2026-11-13-cpdr-web-lookup.md:235); only a date the body states can refuse."""

from datetime import date
from pathlib import Path

from deploy_workflow.research import intake, webfetch

BODY = b"Revenue was 5 in 2019.\n"


def _fetcher(located: str | None, source: str | None):  # type: ignore[no-untyped-def]
    def fetch(url, hosts):  # type: ignore[no-untyped-def]
        record = webfetch.FetchRecord(
            url, "1.2.3.4", 200, len(BODY), "0" * 64, located, source, 0, None, None
        )
        return record, BODY, "text/plain"

    return fetch


def _run(located: str | None, source: str | None) -> tuple[list[str], list[str]]:
    rows = intake.parse_rows(
        [
            {
                "url": "https://www.sec.gov/x",
                "family": "press",
                "published": "2019-03-01",
                "locator": "p1",
                "tag": "research",
            }
        ]
    )
    result = intake.intake(
        rows,
        base_dir=Path("/tmp"),
        dest_dir=None,
        as_of=date(2025, 6, 30),
        cutoff=date(2025, 6, 30),
        today=date(2026, 12, 18),
        fetch=_fetcher(located, source),
    )
    return [a.item_id for a in result.accepted], [x.reason for x in result.refused]


def test_a_later_last_modified_header_does_not_refuse() -> None:
    accepted, refused = _run("2026-01-05", webfetch.SOURCE_HEADER)
    assert len(accepted) == 1
    assert refused == []


def test_a_later_body_stated_date_still_refuses() -> None:
    accepted, refused = _run("2026-01-05", webfetch.SOURCE_BODY)
    assert accepted == []
    assert len(refused) == 1
    assert "after the cutoff" in refused[0]


def test_an_on_time_body_stated_date_is_accepted() -> None:
    accepted, refused = _run("2025-05-01", webfetch.SOURCE_BODY)
    assert len(accepted) == 1
    assert refused == []
