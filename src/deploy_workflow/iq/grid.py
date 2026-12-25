"""Track document grid trials, file versions and cell attempts."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Literal

TRIAL_ROWS = 3
Label = Literal["public", "private"]
Phase = Literal["trial", "open"]
State = Literal["empty", "queued", "answered", "refused", "failed", "stale"]
Refusal = Literal["budget", "label", "size"]


class ConfirmationNeeded(ValueError):
    """A private file would raise the grid's label."""


class RevisionConflict(ValueError):
    def __init__(self, column: int, rev: int) -> None:
        super().__init__("The question revision changed")
        self.column = column
        self.rev = rev


class TrialNotContinued(ValueError):
    """The requested cell is outside the trial."""


class TrialNotRun(ValueError):
    """The trial has cells that have yet to be tried."""


@dataclass(frozen=True)
class File:
    name: str
    sha256: str
    mark: Label


@dataclass(frozen=True)
class Row:
    n: int
    rev: int
    file: File
    earlier: tuple[File, ...] = ()


@dataclass(frozen=True)
class Column:
    n: int
    rev: int
    question: str
    earlier: tuple[str, ...] = ()


@dataclass(frozen=True)
class Attempt:
    n: int
    row_rev: int
    file_sha256: str
    column_rev: int


@dataclass(frozen=True)
class Answer:
    text: str
    quote: str
    locator: str
    checked: bool = False


@dataclass(frozen=True)
class Reading:
    text: str
    quote: str
    locator: str


@dataclass(frozen=True)
class Result:
    attempt: Attempt
    outcome: Literal["answered", "stale", "refused", "failed"]
    answer: Answer | None = None
    refusal: Refusal | None = None
    late: bool = False


@dataclass(frozen=True)
class Cell:
    state: State = "empty"
    attempt: Attempt | None = None
    result: Result | None = None
    earlier: tuple[Result, ...] = ()


@dataclass(frozen=True)
class Grid:
    session_id: str
    label: Label
    phase: Phase = "trial"
    rows: tuple[Row, ...] = ()
    columns: tuple[Column, ...] = ()
    cells: Mapping[tuple[int, int], Cell] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.label == "public" and any(
            row.file.mark != "public" or any(file.mark != "public" for file in row.earlier)
            for row in self.rows
        ):
            raise ValueError("A public grid cannot contain private files")
        object.__setattr__(self, "cells", MappingProxyType(dict(self.cells)))


def new(session_id: str, label: Label) -> Grid:
    return Grid(session_id, label)


def _at[T](items: tuple[T, ...], n: int, error: type[Exception] = ValueError) -> T:
    if not 1 <= n <= len(items):
        raise error("Unknown row or column")
    return items[n - 1]


def cell(grid: Grid, row: int, column: int) -> Cell:
    _at(grid.rows, row, LookupError)
    _at(grid.columns, column, LookupError)
    return grid.cells.get((row, column), Cell())


def _file_label(grid: Grid, file: File, confirmed: bool) -> Label:
    if file.mark == "public":
        return grid.label
    if grid.label == "public" and not confirmed:
        raise ConfirmationNeeded()
    return "private"


def add_file(grid: Grid, file: File, *, confirmed: bool = False) -> Grid:
    label = _file_label(grid, file, confirmed)
    return replace(grid, label=label, rows=(*grid.rows, Row(len(grid.rows) + 1, 1, file)))


def _stale(grid: Grid, axis: Literal[0, 1], n: int) -> dict[tuple[int, int], Cell]:
    return {
        key: replace(cell, state="stale") if key[axis] == n and cell.state == "answered" else cell
        for key, cell in grid.cells.items()
    }


def replace_file(grid: Grid, row: int, file: File, *, confirmed: bool = False) -> Grid:
    old = _at(grid.rows, row)
    label = _file_label(grid, file, confirmed)
    revised = Row(row, old.rev + 1, file, (*old.earlier, old.file))
    rows = tuple(revised if entry.n == row else entry for entry in grid.rows)
    return replace(grid, label=label, rows=rows, cells=_stale(grid, 0, row))


def add_question(grid: Grid, question: str) -> Grid:
    if not question.strip():
        raise ValueError("Question is blank")
    return replace(grid, columns=(*grid.columns, Column(len(grid.columns) + 1, 1, question)))


def edit_question(grid: Grid, column: int, rev: int, question: str) -> Grid:
    old = _at(grid.columns, column)
    if old.rev != rev:
        raise RevisionConflict(column, old.rev)
    if not question.strip():
        raise ValueError("Question is blank")
    revised = Column(column, rev + 1, question, (*old.earlier, old.question))
    columns = tuple(revised if entry.n == column else entry for entry in grid.columns)
    return replace(grid, columns=columns, cells=_stale(grid, 1, column))


def raise_label(grid: Grid) -> Grid:
    return replace(grid, label="private")


def continue_trial(grid: Grid) -> Grid:
    if grid.phase == "open":
        raise ValueError("The grid is already open")
    if len(grid.rows) < TRIAL_ROWS or not grid.columns:
        raise TrialNotRun()
    if any(
        cell(grid, row.n, column.n).state not in ("answered", "stale", "failed")
        for row in grid.rows[:TRIAL_ROWS]
        for column in grid.columns
    ):
        raise TrialNotRun()
    return replace(grid, phase="open")


def queue(grid: Grid, keys: Iterable[tuple[int, int]] | None, *, covered: int) -> Grid:
    if covered < 0:
        raise ValueError("Budget count is negative")
    rows = grid.rows[:TRIAL_ROWS] if grid.phase == "trial" else grid.rows
    requested = (
        ((row.n, column.n) for row in rows for column in grid.columns)
        if keys is None
        else sorted(set(keys))
    )
    cells = dict(grid.cells)
    for key in requested:
        row, column = key
        if grid.phase == "trial" and not 1 <= row <= TRIAL_ROWS:
            raise TrialNotContinued()
        document, question = _at(grid.rows, row), _at(grid.columns, column)
        current = cells.get(key, Cell())
        if current.state in ("queued", "answered"):
            continue
        number = current.attempt.n + 1 if current.attempt else 1
        attempt = Attempt(number, document.rev, document.file.sha256, question.rev)
        earlier = (*current.earlier, current.result) if current.result else current.earlier
        if covered:
            cells[key] = Cell("queued", attempt, earlier=earlier)
            covered -= 1
        else:
            result = Result(attempt, "refused", refusal="budget")
            cells[key] = Cell("refused", attempt, result, earlier)
    return replace(grid, cells=cells)


def _record(grid: Grid, key: tuple[int, int], number: int, reply: Answer | Refusal | None) -> Grid:
    row, column = key
    document, question = _at(grid.rows, row), _at(grid.columns, column)
    current = grid.cells.get(key, Cell())
    attempt = current.attempt
    if attempt is None or attempt.n != number:
        attempt = next((old.attempt for old in current.earlier if old.attempt.n == number), None)
    if attempt is None:
        raise ValueError("Unknown cell attempt")
    late = attempt != current.attempt or current.state != "queued"
    if isinstance(reply, Answer):
        changed = (attempt.row_rev, attempt.column_rev) != (document.rev, question.rev)
        outcome: Literal["stale", "answered"] = "stale" if changed else "answered"
        result = Result(attempt, outcome, answer=reply, late=late)
    elif reply is not None:
        result = Result(attempt, "refused", refusal=reply, late=late)
    else:
        result = Result(attempt, "failed", late=late)
    if late:
        updated = replace(current, earlier=(*current.earlier, result))
    else:
        updated = replace(current, state=result.outcome, result=result)
    return replace(grid, cells={**grid.cells, key: updated})


def answer(grid: Grid, row: int, column: int, *, attempt: int, reading: Reading) -> Grid:
    if not reading.quote.strip() or not reading.locator.strip():
        raise ValueError("A quote and locator are required")
    recorded = Answer(reading.text, reading.quote, reading.locator)
    return _record(grid, (row, column), attempt, recorded)


def refuse(grid: Grid, row: int, column: int, *, attempt: int, code: Refusal) -> Grid:
    return _record(grid, (row, column), attempt, code)


def fail(grid: Grid, row: int, column: int, *, attempt: int) -> Grid:
    return _record(grid, (row, column), attempt, None)
