"""Offline SEC submissions and pinpoint evidence from locally supplied archives."""

import json
import re
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from typing import Literal
from urllib.parse import urlsplit

from deploy_workflow.iq.connectors import ConnectorError, ConnectorRights

TIME_BASIS = "Accepted by SEC (UTC)"
type FilingUse = Literal["display", "cache", "add_to"]
type _Refusal = Literal["unavailable", "sec_refused", "redirect_refused"]

_ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
_CIK = re.compile(r"[0-9]{1,10}")
_INSTANT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")
_ARCHIVE = re.compile(r"/Archives/edgar/data/[0-9]{1,10}/([0-9]{18})/.+")
_DOCUMENT = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9._-]*/)*[A-Za-z0-9][A-Za-z0-9._-]*")
_HOSTS = frozenset({"www.sec.gov", "sec.gov", "data.sec.gov"})
_ACCEPTED = "acceptanceDateTime"


class SecSubmissionsError(ValueError):
    """The retained index or archive failed validation."""


class SecAccessError(LookupError):
    def __init__(self, code: _Refusal = "unavailable") -> None:
        self.code = code
        self.status = 404 if code == "unavailable" else 422
        super().__init__(code)


@dataclass(frozen=True)
class SecFiling:
    cik: str
    accession: str
    form: str
    filing_date: date
    report_date: str
    accepted_utc: datetime | None
    items: tuple[str, ...]
    primary_document: str
    description: str

    def _archive_path(self, document: str) -> str:
        folder = self.accession.replace("-", "")
        return f"/Archives/edgar/data/{int(self.cik)}/{folder}/{document}"


@dataclass(frozen=True)
class SecView:
    cutoff_utc: datetime
    now_utc: datetime
    # Trusted local resolver. Recheck the viewer's grants using this request's clock.
    rights_for: Callable[[SecFiling, datetime], ConnectorRights]

    def __post_init__(self) -> None:
        for instant in (self.cutoff_utc, self.now_utc):
            if instant.utcoffset() != timedelta(0):
                raise ValueError("utc_instant_required")


@dataclass(frozen=True)
class ArchivedBody:
    """Locally supplied bytes and a trusted manifest's digest, linkage and byte range."""

    accession: str
    body: bytes
    sha256: str
    locator: str
    byte_range: tuple[int, int]
    original_accession: str | None = None


@dataclass(frozen=True)
class FilingPassage:
    accession: str
    sha256: str
    citation: str
    locator: str
    text: str


@dataclass(frozen=True)
class AmendmentComparison:
    status: Literal[
        "changed", "unchanged", "amendment_bodies_unavailable", "amendment_link_unverified"
    ]
    passages: tuple[FilingPassage, FilingPassage] | None = None


def _recent(submissions: object) -> tuple[str, dict[str, list[object]]]:
    doc = submissions if isinstance(submissions, dict) else {}
    filings = doc.get("filings")
    recent = filings.get("recent") if isinstance(filings, dict) else None
    cik = str(doc.get("cik", ""))
    if not _CIK.fullmatch(cik) or int(cik) == 0 or not isinstance(recent, dict):
        raise SecSubmissionsError("invalid_submissions")
    accessions, accepted = recent.get("accessionNumber"), recent.get(_ACCEPTED)
    if not isinstance(accessions, list):
        raise SecSubmissionsError("invalid_submissions")
    if not isinstance(accepted, list) or len(accepted) != len(accessions):
        raise SecSubmissionsError("misaligned_acceptance_column")
    columns: dict[str, list[object]] = {}
    for key, values in recent.items():
        if not isinstance(values, list) or len(values) != len(accessions):
            raise SecSubmissionsError("misaligned_submissions_column")
        columns[key] = values
    return cik.zfill(10), columns


def _text(row: dict[str, object], key: str, *, default: str | None = None) -> str:
    value = row.get(key, default)
    if not isinstance(value, str):
        raise SecSubmissionsError("invalid_filing_metadata")
    return value


def _accepted(row: dict[str, object]) -> datetime | None:
    value = _text(row, _ACCEPTED)
    if not value:
        return None
    if not _INSTANT.fullmatch(value):
        raise SecSubmissionsError("invalid_acceptance_time")
    try:
        return datetime.fromisoformat(value).astimezone(UTC)
    except ValueError:
        raise SecSubmissionsError("invalid_acceptance_time") from None


def _indexed_rows(columns: dict[str, list[object]]) -> dict[str, dict[str, object]]:
    rows: dict[str, dict[str, object]] = {}
    for values in zip(*columns.values(), strict=True):
        row = dict(zip(columns, values, strict=True))
        accession = _text(row, "accessionNumber")
        if not _ACCESSION.fullmatch(accession):
            raise SecSubmissionsError("invalid_accession")
        existing = rows.setdefault(accession, row)
        # Python equality conflates JSON booleans and numbers, including in nested metadata.
        if (
            existing is not row
            and json.dumps(existing, sort_keys=True) != json.dumps(row, sort_keys=True)
        ):
            raise SecSubmissionsError("conflicting_accession")
    return rows


def _filing(cik: str, accession: str, row: dict[str, object]) -> SecFiling:
    try:
        filed = date.fromisoformat(_text(row, "filingDate"))
    except ValueError:
        raise SecSubmissionsError("invalid_filing_date") from None
    items = _text(row, "items", default="")
    return SecFiling(
        cik,
        accession,
        _text(row, "form"),
        filed,
        _text(row, "reportDate", default=""),
        _accepted(row),
        tuple(item for raw in items.split(",") if (item := raw.strip())),
        _text(row, "primaryDocument", default=""),
        _text(row, "primaryDocDescription", default=""),
    )


def _visible(filing: SecFiling, view: SecView, use: FilingUse) -> bool:
    accepted = filing.accepted_utc
    if accepted is None or accepted > view.cutoff_utc or accepted > view.now_utc:
        return False
    try:
        rights = view.rights_for(filing, view.now_utc)
    except ConnectorError:
        return False
    if not isinstance(rights, ConnectorRights) or not rights.display:
        return False
    if use == "display":
        return True
    return rights.retention and (use == "cache" or (use == "add_to" and rights.quote))


def _link_target(url: str) -> tuple[str, str]:
    if any(char.isspace() or not char.isprintable() for char in url):
        raise SecAccessError("sec_refused")
    try:
        parts = urlsplit(url)
    except ValueError:
        raise SecAccessError("sec_refused") from None
    if parts.scheme != "https" or parts.netloc.lower() not in _HOSTS or parts.query:
        raise SecAccessError("sec_refused")
    match = _ARCHIVE.fullmatch(parts.path)
    if match is None:
        raise SecAccessError()
    compact = match[1]
    return f"{compact[:10]}-{compact[10:12]}-{compact[12:]}", parts.path


def _verified_passage(filing: SecFiling, archive: ArchivedBody) -> FilingPassage:
    start, stop = archive.byte_range
    if (
        not _DOCUMENT.fullmatch(filing.primary_document)
        or type(archive.body) is not bytes
        or sha256(archive.body).hexdigest() != archive.sha256
        or not archive.locator.strip()
        or not 0 <= start < stop <= len(archive.body)
    ):
        raise SecSubmissionsError("invalid_archived_body")
    try:
        text = archive.body[start:stop].decode("utf-8")
    except UnicodeDecodeError:
        raise SecSubmissionsError("invalid_archived_body") from None
    path = filing._archive_path(filing.primary_document)
    citation = f"https://www.sec.gov{path}#bytes={start}-{stop - 1}"
    return FilingPassage(filing.accession, archive.sha256, citation, archive.locator, text)


class SecFilings:
    """A single registrant's offline index. Cache callers retain the accession as their handle."""

    time_basis = TIME_BASIS

    def __init__(self, submissions: object) -> None:
        self.cik, columns = _recent(submissions)
        self._index = {
            accession: _filing(self.cik, accession, row)
            for accession, row in _indexed_rows(columns).items()
        }
        self._archive: dict[str, tuple[FilingPassage, str | None]] = {}

    def list_filings(
        self, view: SecView, *, accessions: Collection[str] | None = None, search: str = ""
    ) -> tuple[SecFiling, ...]:
        """List or search the authorized filings in SEC acceptance order."""
        query = search.casefold().strip()
        scope = self._index if accessions is None else accessions
        visible = (
            row
            for row in self._index.values()
            if row.accession in scope and _visible(row, view, "display")
        )
        matches = (
            row
            for row in visible
            if any(
                query in field.casefold()
                for field in (row.accession, row.form, row.description, *row.items)
            )
        )
        # Rows with no acceptance instant cannot pass _visible.
        return tuple(
            sorted(matches, key=lambda row: (row.accepted_utc or view.now_utc, row.accession))
        )

    def open_accession(
        self, accession: str, view: SecView, *, use: FilingUse = "display"
    ) -> SecFiling:
        """Open, reopen a cached accession, or check before retaining it via Add-to."""
        row = self._index.get(accession)
        if row is None or not _visible(row, view, use):
            raise SecAccessError()
        return row

    def open_link(
        self, url: str, view: SecView, *, archived_status: int = 200, fetch: bool = False
    ) -> SecFiling:
        """Resolve a pasted archive link against the index using only retained metadata."""
        if fetch:
            raise SecAccessError("sec_refused")
        if 300 <= archived_status < 400:
            raise SecAccessError("redirect_refused")
        if archived_status != 200:
            raise SecAccessError("sec_refused")
        accession, path = _link_target(url)
        row = self.open_accession(accession, view)
        if path == row._archive_path(f"{accession}-index.htm"):
            return row
        if not _DOCUMENT.fullmatch(row.primary_document) or path != row._archive_path(
            row.primary_document
        ):
            raise SecAccessError()
        return row

    def ingest_archived_body(self, archive: ArchivedBody) -> None:
        """Seal a locally verified passage in the index without recording a terms replacement."""
        filing = self._index.get(archive.accession)
        if filing is None:
            raise SecAccessError()
        entry = (_verified_passage(filing, archive), archive.original_accession)
        if self._archive.setdefault(filing.accession, entry) != entry:
            raise SecSubmissionsError("conflicting_archived_body")

    def compare_amendment(
        self, original: str, amendment: str, view: SecView
    ) -> AmendmentComparison:
        base = self.open_accession(original, view)
        revised = self.open_accession(amendment, view)
        before, after = self._archive.get(original), self._archive.get(amendment)
        if before is None or after is None:
            return AmendmentComparison("amendment_bodies_unavailable")
        if (
            after[1] != original
            or revised.form != f"{base.form}/A"
            or base.accepted_utc is None
            or revised.accepted_utc is None
            or base.accepted_utc >= revised.accepted_utc
        ):
            return AmendmentComparison("amendment_link_unverified")
        old, new = before[0], after[0]
        return AmendmentComparison("unchanged" if old.text == new.text else "changed", (old, new))
