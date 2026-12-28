"""Resolve publication pins against the currently admitted, sealed fact stores."""

import json
import logging
import re
import sqlite3
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from deploy_workflow import library_index
from deploy_workflow.accounts import entitlements
from deploy_workflow.credit_os import library_store
from deploy_workflow.handoff_contract import SignalAuthorityRevoked
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import claims, cohort_compare, inputs, release
from deploy_workflow.owners import cpos_history
from deploy_workflow.research import peer_basis
from deploy_workflow.storage_core.external_authority import (
    Authority,
    issuer_grant_key,
    read_authority,
)
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.publications import ResearchNoteDto
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog

_LOG = logging.getLogger(__name__)
_READ_ERRORS = (StoreError, sqlite3.DatabaseError, OSError, library_store.LibraryStoreError)
_DIGEST = re.compile(r"[0-9a-f]{64}")
_PERIOD = re.compile(r"^(FY|LTM|MRQ|YTD|Q)(?=\d|\b)", re.IGNORECASE)
_QUARTER = re.compile(r"^\d{4}-?Q[1-4]$", re.IGNORECASE)
_PUBLIC_FACTS = """SELECT issuer_id, metric_key, period, value_exact, unit, currency
    FROM public_lib_facts WHERE run_folder = ? AND run_digest = ? AND source_locator = ?
      AND lifecycle = 'published' AND (NOT ? OR module NOT IN ('CP-2G', 'CP-MODEL'))"""
_PRIVATE_FACTS = """SELECT issuer_id, metric_key, period, value_exact, unit, currency
    FROM private_lib_facts WHERE run_folder = ? AND run_digest = ? AND source_locator = ?
      AND lifecycle = 'published' AND (NOT ? OR module NOT IN ('CP-2G', 'CP-MODEL'))"""


@dataclass(frozen=True)
class EvidenceConfig:
    layout: Layout
    catalog_dir: Path | None
    outside: tuple[Path, ...]
    hidden: Callable[[str], bool]
    owner_of: Callable[[str], int | None]


@dataclass(frozen=True)
class Run:
    issuer: str
    private: bool
    forecast_withheld: bool
    owner_id: int | None
    delivery_digest: str | None


def period_kind(period: str) -> claims.PeriodKind | None:
    if match := _PERIOD.match(period):
        return cast(claims.PeriodKind, match[1].upper())
    return "Q" if _QUARTER.fullmatch(period) else None


def has_issuer_grant(host: sqlite3.Connection, issuer: str, reader: int) -> bool:
    canonical = entitlements.canonical_issuer_id(issuer)
    if canonical is None:
        return False
    key = issuer_grant_key(canonical)
    return (
        entitlements.get_entitlement_for_issuer(host, canonical, reader) is not None
        or entitlements.get_entitlement_for_issuer(host, key, reader) is not None
    )


def private_readers(
    host: sqlite3.Connection,
    authority: Authority,
    issuer: str,
    owner: int | None,
    readers: Sequence[int],
) -> bool:
    canonical = entitlements.canonical_issuer_id(issuer)
    if canonical is None:
        return False
    key = issuer_grant_key(canonical)
    return all(
        key not in authority.revoked_issuers(reader)
        and (reader == owner or has_issuer_grant(host, canonical, reader))
        for reader in readers
    )


def _is_released(path: Path, digest: str) -> bool:
    try:
        return not release.run_sources(path, digest)
    except release.RunWithheld:
        # The release funnel maps both rejected seals and read failures to RunWithheld.
        try:
            cpos_history.run_signal_authority(path, digest)
        except SignalAuthorityRevoked as error:
            cause = error.__cause__
            while cause is not None:
                if isinstance(cause, OSError):
                    raise cause from None
                cause = cause.__cause__
    return False


def _live_run(config: EvidenceConfig, db: sqlite3.Connection, pin: claims.PinnedRun) -> Run | None:
    folder = pin.run_id
    path = config.layout.runs / folder
    if (
        not folder
        or folder.startswith(".")
        or any(c in folder for c in "/\\:\0")
        or path.name != folder
        or path.is_symlink()
        or path.is_junction()
        or config.hidden(folder)
        or not _DIGEST.fullmatch(pin.digest)
    ):
        return None
    record = library_store.get_run_row(db, folder)
    if not record or record["publication_verified"] != 1 or record["manifest_sha256"] != pin.digest:
        return None
    try:
        completion = library_index.report_completion(path)
    except (ValueError, FileNotFoundError):
        return None
    try:
        summary = (
            json.loads(record["run_summary_json"])
            if completion.get("delivery_manifest_sha256") == pin.digest
            and _is_released(path, pin.digest)
            else None
        )
    except ValueError:
        return None
    if not isinstance(summary, dict):
        return None
    meta = library_store.read_meta(db)
    marker = meta.get("case_kind_checked_by")
    checked = bool(marker) and marker == meta.get("publisher_code_digest")
    issuer = str(record["issuer_id"] or record["issuer_key"])
    return Run(
        issuer,
        inputs.label_for(record["case_kind"], checked=checked) == "private",
        bool(summary.get("forecastWithheld")),
        config.owner_of(folder),
        completion.get("delivery_sha256"),
    )


def _comparison_metric(name: str) -> str:
    return "_".join(name.casefold().split())


def _currency_matches(value: object, currency: str | None) -> bool:
    expected = (currency or "").strip().casefold()
    if value is None:
        return not expected
    return isinstance(value, str) and value.strip().casefold() == expected


def _scale_matches(value: object, unit: str, expected_unit: object) -> bool:
    if value is None or isinstance(value, str) and not value.strip():
        return True
    if not isinstance(value, str):
        return False
    scale = peer_basis.scales(value)
    return unit == expected_unit and len(scale) == 1 and peer_basis.scales(unit) == scale


def _exclusion_codes(row: Mapping[str, object]) -> set[str]:
    reason = row.get("exclusionReason")
    codes = row.get("exclusionCodes")
    labels = reason.split(",") if isinstance(reason, str) else []
    if isinstance(codes, str):
        labels.extend(codes.split(","))
    elif isinstance(codes, list | tuple):
        labels.extend(code for code in codes if isinstance(code, str))
    return {
        label.strip().casefold().replace("_", " ").removesuffix(" mismatch") for label in labels
    }


def _matches_excluded_dimensions(
    fact: claims.SourceRow, row: Mapping[str, object], basis: Mapping[str, object]
) -> bool:
    row_currency, row_unit = row.get("currency"), row.get("unit")
    if (
        (row_currency is not None and not _currency_matches(row_currency, fact.currency))
        or (row_unit is not None and row_unit != fact.unit)
        or not _scale_matches(row.get("scale"), fact.unit, fact.unit)
    ):
        return False

    reasons = _exclusion_codes(row)
    currency, scale, unit = basis.get("currency"), basis.get("scale"), basis.get("unit")
    basis_scale = peer_basis.scales(scale) if isinstance(scale, str) else frozenset()
    sealed_scale = peer_basis.scales(fact.unit)
    if "scale" in reasons and (len(basis_scale) > 1 or len(sealed_scale) > 1):
        return False
    dimensions = {
        "currency": (
            currency.strip().casefold() if isinstance(currency, str) else "",
            (fact.currency or "").strip().casefold(),
        ),
        "scale": (basis_scale, sealed_scale),
        "unit": (unit, fact.unit),
    }
    return all(
        not expected or not sealed or expected != sealed
        for name, (expected, sealed) in dimensions.items()
        if name in reasons
    )


def _matches_comparison_row(
    fact: claims.SourceRow, row: Mapping[str, object], basis: Mapping[str, object]
) -> bool:
    metric, value = row.get("metric"), row.get("value")
    if (
        not isinstance(metric, str)
        or not isinstance(value, str)
        or row.get("display") != f"{value}{fact.unit}"
    ):
        return False
    try:
        exact = cohort_compare._exact(fact.value)
        observed = cohort_compare._exact(value)
    except ValueError:
        return False
    if (
        observed != exact
        or fact.period != row.get("period")
        or _comparison_metric(fact.metric) != _comparison_metric(metric)
    ):
        return False
    included = row.get("eligible") is True or row.get("status") == "included"
    if not included and (row.get("eligible") is False or row.get("status") == "excluded"):
        return _matches_excluded_dimensions(fact, row, basis)
    ratio_units = {"x", "%", "bps", "pp", "multiple"}
    normalized_unit = fact.unit.strip().casefold()
    dimensionless_ratio = basis.get("quantityFamily") == "ratio" and normalized_unit in ratio_units
    if (
        fact.unit != row.get("unit")
        or not _currency_matches(row.get("currency"), fact.currency)
        or (not dimensionless_ratio and not _currency_matches(basis.get("currency"), fact.currency))
        or not _scale_matches(basis.get("scale"), fact.unit, basis.get("unit"))
        or not _scale_matches(row.get("scale"), fact.unit, row.get("unit"))
    ):
        return False
    return not included or (
        isinstance(basis_metric := basis.get("metric"), str)
        and _comparison_metric(basis_metric) == _comparison_metric(metric)
        and all(basis.get(key) == row.get(key) for key in ("period", "unit"))
    )


class Resolver:
    def __init__(
        self,
        config: EvidenceConfig,
        host: sqlite3.Connection,
        note: ResearchNoteDto,
        audience: Sequence[int],
        stack: ExitStack,
    ) -> None:
        self.config, self.host, self.note = config, host, note
        self.readers = tuple(sorted({note.owner_id, *audience}))
        self.stack = stack
        self.library: sqlite3.Connection | None = None
        self.catalog: sqlite3.Connection | None = None
        self.authority: Authority | None = None
        self.runs: dict[claims.PinnedRun, Run | None] = {}
        self.issues: dict[str, str] = {}
        self.unavailable = False
        self.snapshot_access_lost = False

    def _library(self) -> sqlite3.Connection:
        if self.library is None:
            self.library = self.stack.enter_context(
                closing(
                    library_store.open_db(self.config.layout.engine / "library", read_only=True)
                )
            )
            self.library.execute("BEGIN")
        return self.library

    def _run(self, pin: claims.PinnedRun) -> Run | None:
        if pin not in self.runs:
            self.runs[pin] = _live_run(self.config, self._library(), pin)
        return self.runs[pin]

    def _fault(self, error: BaseException) -> None:
        self.unavailable = True
        _LOG.warning("Publication evidence unavailable (%s).", type(error).__name__)

    def read_authority(self) -> Authority | None:
        if self.authority is None and not self.unavailable:
            try:
                self.authority = read_authority(outside=self.config.outside)
            except _READ_ERRORS as error:
                self._fault(error)
        return self.authority

    def _allowed(self, issuer: str, owner: int | None) -> bool:
        authority = self.read_authority()
        return authority is not None and private_readers(
            self.host, authority, issuer, owner, self.readers
        )

    def scope(self, issuers: Sequence[str]) -> None:
        if self.note.mnpi_label == "private" and any(
            not self._allowed(issuer, self.note.owner_id) for issuer in issuers
        ):
            self.issues["audience"] = "mnpi_breach"
        if self.note.mnpi_label == "private" and not issuers and len(self.readers) > 1:
            self.issues["audience"] = "mnpi_breach"

    def _facts(
        self, pin: claims.PinnedRun, run: Run, address: str, *, private: bool
    ) -> list[sqlite3.Row]:
        db = self.host
        sql = _PRIVATE_FACTS
        if not private:
            if self.catalog is None:
                if self.config.catalog_dir is None:
                    raise StoreError("No shared catalog configured.")
                self.catalog = self.stack.enter_context(
                    closing(open_shared_catalog(self.config.catalog_dir, read_only=True))
                )
                self.catalog.execute("BEGIN")
            db, sql = self.catalog, _PUBLIC_FACTS
        # Table names are internal constants. Count all rows at the address before
        # validating issuer identity so a contradictory row is never ignored.
        cursor = db.cursor()
        cursor.row_factory = sqlite3.Row
        return cursor.execute(
            sql, (pin.run_id, pin.digest, address, run.forecast_withheld)
        ).fetchall()

    def _row(self, pin: claims.PinnedRun, address: str) -> claims.SourceRow | None:
        run = self._run(pin)
        if run is None:
            return None
        private = self._facts(pin, run, address, private=True)
        if (run.private or private) and (
            self.note.mnpi_label == "public" or not self._allowed(run.issuer, run.owner_id)
        ):
            self.issues[address] = "mnpi_breach"
            return None
        public = [] if run.private else self._facts(pin, run, address, private=False)
        matches = private + public
        if len(matches) > 1:
            self.issues[address] = "ambiguous_source"
        if len(matches) != 1:
            return None
        issuer, metric, period, value, unit, currency = matches[0]
        if not all(isinstance(item, str) for item in (issuer, metric, period, value, unit)):
            return None
        canonical = issuer_grant_key(issuer)
        if canonical != issuer_grant_key(run.issuer) or (
            currency is not None and not isinstance(currency, str)
        ):
            return None
        return claims.SourceRow(
            pin.run_id,
            pin.digest,
            canonical,
            metric,
            period,
            unit,
            value,
            currency=currency,
            period_kind=period_kind(period),
            run_folder=pin.run_id,
        )

    def row(self, run: claims.PinnedRun, address: str) -> claims.SourceRow | None:
        try:
            return self._row(run, address)
        except _READ_ERRORS as error:
            self._fault(error)
            return None

    def comparison_row(
        self,
        pin: claims.PinnedRun | None,
        row: Mapping[str, object],
        basis: Mapping[str, object],
    ) -> None:
        address = row.get("sourceRef")
        if pin is None or not isinstance(address, str) or not address:
            self.issues.setdefault("attachment", "provenance_mismatch")
            return
        fact = self.row(pin, address)
        if fact is None or not _matches_comparison_row(fact, row, basis):
            self.issues.setdefault(address, "provenance_mismatch")

    def _manifest_pin(
        self, folder: str, *, delivery_digest: str | None = None
    ) -> claims.PinnedRun | None:
        record = library_store.get_run_row(self._library(), folder)
        if record and (delivery_digest is None or record["delivery_sha256"] == delivery_digest):
            digest = record["manifest_sha256"]
            if isinstance(digest, str):
                return claims.PinnedRun(folder, digest)
        return None

    def attachment(
        self,
        folder: str,
        digest: str,
        issuer: str,
        *,
        private: bool,
    ) -> claims.PinnedRun | None:
        try:
            # Kept comparisons store the delivery digest. Check that identity before
            # resolving the manifest pin, and preserve the original attachment bytes.
            pin = self._manifest_pin(folder, delivery_digest=digest) or claims.PinnedRun(
                folder, digest
            )
            run = self._run(pin)
            if (
                run is None
                or digest not in (pin.digest, run.delivery_digest)
                or issuer_grant_key(run.issuer) != issuer_grant_key(issuer)
            ):
                self.issues.setdefault("attachment", "provenance_mismatch")
                return None
            if not self.attachment_scope(issuer, run.owner_id, private=run.private or private):
                return None
            return pin
        except _READ_ERRORS as error:
            self._fault(error)
            return None

    def attachment_scope(self, issuer: str, owner: int | None, *, private: bool) -> bool:
        if private and (self.note.mnpi_label == "public" or not self._allowed(issuer, owner)):
            self.issues["attachment"] = "mnpi_breach"
            return False
        return True

    def snapshot(self) -> claims.PinnedRun | None:
        if self.note.snapshot_revision_id is None:
            return None
        try:
            return self._snapshot(self.note.snapshot_revision_id)
        except _READ_ERRORS as error:
            self._fault(error)
            return None
        except (ValueError, TypeError):
            self.issues["snapshot"] = "unverified_snapshot"
            return None

    def _snapshot(self, revision_id: str) -> claims.PinnedRun | None:
        revision = entitlements.get_revision(self.host, revision_id)
        if (
            revision is None
            or revision.state != "published"
            or revision.html_sha256 != self.note.snapshot_html_sha256
        ):
            self.issues["snapshot"] = "unverified_snapshot"
            return None
        if revision.mnpi_label == "private" and self.note.mnpi_label == "public":
            self.issues["snapshot"] = "mnpi_breach"
            return None
        pin = self._manifest_pin(revision.run_folder)
        run = self._run(pin) if pin is not None else None
        if (
            run is None
            or run.delivery_digest != revision.run_digest
            or issuer_grant_key(run.issuer) != issuer_grant_key(revision.issuer_id)
        ):
            self.issues["snapshot"] = "unverified_snapshot"
            return None
        if run.private and self.note.mnpi_label == "public":
            self.issues["snapshot"] = "mnpi_breach"
            return None
        if (run.private or revision.mnpi_label == "private") and not self._allowed(
            revision.issuer_id, revision.owner_id
        ):
            self.snapshot_access_lost = True
            self.issues["snapshot"] = "unverified_snapshot"
            return None
        return pin


@contextmanager
def resolve(
    config: EvidenceConfig,
    host: sqlite3.Connection,
    note: ResearchNoteDto,
    audience: Sequence[int],
) -> Iterator[Resolver]:
    with ExitStack() as stack:
        yield Resolver(config, host, note, audience, stack)
