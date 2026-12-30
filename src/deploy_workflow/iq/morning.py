"""Build the IQ morning list from saved issuer keys and current filing checks."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from deploy_workflow.iq.values import InvalidValue, plain_date

State = Literal["new_results", "up_to_date", "could_not_check"]


@dataclass(frozen=True)
class WatchName:
    item: str
    resolved: bool
    last_run_as_of: date | None
    cik: str | None

    def __post_init__(self) -> None:
        if self.last_run_as_of is not None:
            plain_date(self.last_run_as_of, "last_run_as_of")


@dataclass(frozen=True)
class Listed:
    results_filed: tuple[date, ...]

    def __post_init__(self) -> None:
        for day in self.results_filed:
            plain_date(day, "results_filed")


@dataclass(frozen=True)
class CheckFailed:
    code: str


@dataclass(frozen=True)
class MorningRow:
    item: str
    last_run_as_of: date | None
    latest_results_filed: date | None
    state: State
    reason: Literal["unresolved", "no_filer", "fetch_failed", "not_checked", "no_run"] | None

    def __post_init__(self) -> None:
        if self.last_run_as_of is not None:
            plain_date(self.last_run_as_of, "last_run_as_of")
        if self.latest_results_filed is not None:
            plain_date(self.latest_results_filed, "latest_results_filed")


def _morning_row(name: WatchName, checks: Mapping[str, Listed | CheckFailed]) -> MorningRow:
    item, run_date = name.item, name.last_run_as_of
    if not name.resolved:
        return MorningRow(item, run_date, None, "could_not_check", "unresolved")
    if not name.cik:
        return MorningRow(item, run_date, None, "could_not_check", "no_filer")

    check = checks.get(name.cik)
    if check is None or isinstance(check, CheckFailed):
        return MorningRow(
            item,
            run_date,
            None,
            "could_not_check",
            "not_checked" if check is None else "fetch_failed",
        )

    latest = max(check.results_filed, default=None)
    if latest is not None and (run_date is None or latest > run_date):
        return MorningRow(item, run_date, latest, "new_results", None)
    if run_date is None:
        return MorningRow(item, None, None, "could_not_check", "no_run")
    return MorningRow(item, run_date, latest, "up_to_date", None)


def morning_rows(
    names: Sequence[WatchName], checks: Mapping[str, Listed | CheckFailed]
) -> tuple[MorningRow, ...]:
    seen: set[str] = set()
    rows: list[MorningRow] = []
    for name in names:
        if name.item not in seen:
            seen.add(name.item)
            rows.append(_morning_row(name, checks))
    return tuple(rows)


def refresh_requests(rows: Sequence[MorningRow], ticked: Collection[str]) -> tuple[str, ...]:
    selected = set(ticked)
    if selected.difference(row.item for row in rows):
        raise InvalidValue("ticked")
    return tuple(row.item for row in rows if row.item in selected)
