"""Minimal database contracts for the SQLite and PostgreSQL storage adapters."""

from collections.abc import Mapping, Sequence
from typing import Literal, Protocol

DbDialect = Literal["sqlite", "postgres"]
TrustZone = Literal["host_private", "shared_catalog"]


class StoreError(RuntimeError):
    """The store cannot fulfill its contract."""


class TrustZoneViolation(StoreError):
    """A database path is unsuitable for its trust zone."""


class RowMapping(Protocol):
    def __getitem__(self, key: str, /) -> object: ...


class SqlCursor(Protocol):
    def fetchone(self) -> RowMapping | Sequence[object] | None: ...
    def fetchall(self) -> Sequence[RowMapping | Sequence[object]]: ...


class SqlConnection(Protocol):
    def execute(
        self, sql: str, parameters: Sequence[object] | Mapping[str, object] = (), /
    ) -> SqlCursor: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...
    def close(self) -> None: ...


class ReadVerifier(Protocol):
    """Authorize a projection row using live authority, withholding unavailable authority."""

    def __call__(self, row: RowMapping, /) -> bool: ...
