"""The run intake API and scheduler behind one local address.

The process holds the provider key and can start paid runs at the cap approved at intake.
It has no login in standalone mode and is reachable from other machines, so every request is
hostile input. Plain ``http.server``; no framework. The rules below that are not about one route
are implemented once, in ``deploy_workflow.http_base``; this docstring is their specification.
The React application's server (``react_frontend``) is this one with its own routes added, Signal's
among them, so they pass the same checks. Every request is checked before any body byte is read:

* ``Host`` must be exactly ``<host>:<port>`` as started (and ``localhost:<port>`` when the host is
  ``127.0.0.1``); otherwise 403. On port 80 the port may be left out of ``Host`` and ``Origin``.
* A request target must be a path (it starts with ``/``): an absolute URI is 400.
* Every request other than GET must carry ``Origin: http://<Host>``; otherwise 403 and no change.
  A GET that carries ``Origin`` must carry the same value. Any request whose ``Sec-Fetch-Site`` is
  present and is not ``same-origin`` or ``none`` is 403: a page on another site cannot read the
  library through an analyst's browser. The one exception is a top-level navigation: a GET with
  ``Sec-Fetch-Mode: navigate`` and ``Sec-Fetch-Dest: document`` is served whatever its
  ``Sec-Fetch-Site`` (colleagues open the page from a link in web chat or webmail; the linking
  site cannot read a navigated document, and framing is refused by ``frame-ancestors``). A request
  with neither header (not a browser) is served.
* Every response carries ``Cross-Origin-Resource-Policy: same-origin`` and ``nosniff``.
* At most ``MAX_CONNECTIONS`` connections are open; one beyond that is closed at once.
* A body needs ``Content-Length`` (else 411). JSON bodies are at most 1 MiB (else 413) and must be
  one JSON value (else 400). An upload's length is at most ``submissions.MAX_FILE`` (else 400,
  judged from the header). Every connection serves one request and closes.
* An HTTP/0.9 request line (no version, so no headers) is closed without a reply.

Requests. JSON answers carry ``Content-Type: application/json; charset=utf-8``. A refusal is
``{"error": "<plain sentence>"}`` with 400, an unknown submission or run is 404, an unexpected
failure is 500 ``{"error": "the service failed; see its log"}`` (its cause goes to the log only).

``POST /api/submissions``
    No body. 200 ``{"id": "<32 hex>"}``: a new, empty submission. 400 when too many are open.
``POST /api/submissions/<id>/files?name=<percent-encoded UTF-8 path>``
    The body is the file's raw bytes; ``Content-Length`` is required. 200 ``{"name": "<stored
    name>"}``. The name may hold ``/`` for folders. A name already stored is replaced. 400 for a
    bad or undecodable name, a missing ``name``, a limit, or a submission already submitted.
``DELETE /api/submissions/<id>/files?name=<percent-encoded UTF-8 path>``
    No body. 200 ``{"name": "<name>"}``; 400 when it is not stored or the submission is sealed.
``GET /api/submissions/<id>/reading``
    200 ``{"documents": [...], "ignored": [...], "error": ""}``: what the launcher makes of each
    uploaded file offline. ``error`` is a sentence when the files cannot be read.
``POST /api/submissions/<id>/summary``
    Header ``X-Shown-Cap: <USD>``: the cap the page displays for the answers' pathway; 400 "this
    page is out of date" when it is absent or not the pathway's cap (also on submit).
    Body: the answers object ``{"context", "modules", "max_turns", "level", "submitted_by",
    "model", "effort"}``. ``model`` is "gpt" or "claude", ``effort`` "fast", "balanced" or "high";
    other than "gpt" and "balanced" only at the "advanced" level.
    An optional ``newest_document_date`` in YYYY-MM-DD form overrides the date inferred from the
    uploaded documents and is covered by the digest. A date after the as-of date adds a limit.
    ``submitted_by`` is the analyst's name: a first name, a space, then one or two capital initials
    ("Eric G", "Eric MG"); anything else, an empty name included, is refused with the form to use.
    200 ``{"error": "", "digest", "modules", "items", "documents", "ignored", "omitted",
    "omitted_titles", "model", "effort", "changes", "lookup", "web_lookup", "prior",
    "prior_choice", "prior_history", "overflow_count"}``, the launcher's own
    forecast and the digest to approve (``omitted_titles`` is the reader-facing title of each
    id in ``omitted``, same order; ``changes`` says whether CP-8 will run, against which
    immediate earlier run (its pathway and as-of date), and how many the trajectory covers;
    ``lookup`` is the launcher's own Lookup line and, when present, its SEC line, as the run
    Submit starts will have them; ``web_lookup`` is
    whether the research module will have the lookup tools in that run; ``prior`` is
    ``{"id", "as_of", "pathway"}`` of the immediate earlier run or null when CP-8 compares with
    none; ``prior_history`` lists every earlier run compared, oldest first, each in that shape,
    and ``overflow_count`` the older eligible runs outside the window of 25; ``prior_choice``
    (``history:<sha256>`` of the stored comparison, or ``none`` for a first run) is part of the
    digest: the launcher is started with it as ``--approved-history <prior_choice>`` (a run
    approved before it names a folder, ``--prior <id>``); the modules list holds CP-8 when it
    will);
    or 200 ``{"error": "<sentence>"}`` with no digest when the answers or files are refused
    (Claude Opus without an Anthropic key on the service included). Only the latest digest
    issued is accepted.
``POST /api/submissions/<id>/submit``
    Body: ``{"answers": <the answers object>, "digest": "<digest of the latest summary>"}``.
    200 ``{"run": "<run id>", "status": "queued"}``. Repeating it returns the same run. 400 when
    the digest is not the one issued for exactly the files and answers now held.
``GET /api/runs/<run id>``
    200 ``{"id", "status", "reason", "started_at", "ended_at", "issuer_name", "pathway",
    "cap", "report", "modules"}``. ``modules`` is ``[[module, "done"|"running"|"waiting"], ...]`` in
    plan order, then ``["Report", ...]``; ``stalled`` is added (true) when no event for an hour.
    ``report`` is a path under the library folder, relative to the root, once filed.
``GET /api/runs/<run id>/inputs``
    200 ``prior.inputs``: the earlier run's context (dates blank), file names and sizes (never file
    content), level, modules and turns; ``error`` (relative names only) when the folder's listing
    was refused. 404 for an unknown run.
``GET /api/runs/<run id>/resume``
    200: the resume preview for a stopped, capped or interrupted run with at least one accepted
    module (accepted and remaining modules, remaining estimate, hold, cap, prior,
    ``actor_locked``, ``submitted_by`` and the resume ``digest`` to approve), and records the
    per-actor issued approval. 404 for an unknown run; 400 when the run cannot be resumed.
``POST /api/runs/<run id>/resume``
    Header ``X-Shown-Cap: <USD>``: the resume cap the page displays; 400 when absent or not the
    issued resume cap. Body ``{"approved": true, "digest": "<digest>", "submitted_by": "<name>"}``.
    200 ``{"run", "status", "resumed_from", "retained_modules", "cap"}``. Repeating it with the
    same ``digest`` returns the same run.
``GET /api/issuers/<issuer id>`` (``[a-z0-9-]{1,40}``)
    200 ``prior.issuer``: run count, latest run, issuer name and completed as-of dates.
``POST /api/submissions/<id>/carry``
    Body ``{"run": "<run id>", "leave_out": ["<file name>", ...]}`` (``leave_out`` may be left
    out: none). 200 ``{"carried": [...], "kept": [...]}``: the run's stored files copied into the
    submission, a name already held kept. A ``leave_out`` name (compared as the disk compares
    names) is not copied and does not count toward the file and size limits; a name that is not
    one of the run's files is a 400. An earlier file with the same bytes as a file already in the
    submission under another name is not copied and is reported as ``"same_content": {"<earlier
    name>": "<stored name>"}`` (the key is present only then); an upload made after the carry is
    not compared. 404 for an unknown run or
    submission; 400 for a bad body, a run with no stored documents or any other refusal.
``POST /api/submissions/<id>/reference-portfolio/files?name=<percent-encoded UTF-8 file name>``
    One file of the submission's comparison portfolio (``reference_portfolio``): a reference
    portfolio the analyst supplies for this run, optional in every pathway and never a source
    document (it is not in ``reading``, ``documents`` or the run's files). The body is the file's
    raw bytes, a .csv or .xlsx file of at most ``reference_portfolio.MAX_FILE`` bytes, at most
    ``reference_portfolio.MAX_FILES`` files; the name has no folder. 200 ``{"name": "<stored
    name>"}``; a name already stored is replaced. 400 for a bad name, a limit or a submission
    already submitted.
``DELETE /api/submissions/<id>/reference-portfolio/files?name=<file name>``
    No body. 200 ``{"name": "<name>"}``; 400 when it is not stored.
``POST /api/submissions/<id>/reference-portfolio``
    Body ``{"name": "<the analyst's name for the portfolio>", "holds": "loans" | "bonds" | ""}``
    (``holds`` may be left out: not stated). The name is trimmed, at most 80 printable characters;
    400 otherwise. 200: the reading below.
``GET /api/submissions/<id>/reference-portfolio``
    200 ``{"name", "holds", "files": [<stored names>], "portfolio", "error"}``. ``portfolio`` is
    null with no file, or when the files cannot be read as a portfolio, and then ``error`` is a
    sentence for a reader (the rest of the submission stays usable); otherwise ``{"name", "kind":
    "custom", "as_of": "YYYY-MM-DD" | null, "positions", "unpriced", "limits", "found",
    "not_found", "findings"}``: the counts of positions, of positions with no price and of limits,
    the fields the holdings supplied and did not, and the reader's findings. While a portfolio
    file is stored the summary carries the same object as ``reference_portfolio`` and its digest
    covers the name, ``holds`` and each file; a portfolio that cannot be read makes the summary an
    ``error`` until it is replaced or removed. Submit stores the approved portfolio for the run.
``DELETE /api/submissions/<id>/reference-portfolio``
    No body. 200 ``{"removed": true}``: the files and the name are gone (none is not an error).
``GET /api/reference-portfolios``
    The standing reference portfolios (``standing_portfolios``), read from their store alone: it
    never fetches. 200 ``{"portfolios": [{"key", "name", "kind", "as_of", "stored_at",
    "positions", "failure", "error", "fetchable"}, ...]}``, one per standing key (``clo``,
    ``lvln``, ``jnk``): ``as_of`` (YYYY-MM-DD), ``stored_at`` (ISO time, UTC) and ``positions``
    are the stored set's, null with none; ``failure`` is ``{"message", "at"}`` of the last failed
    fetch since that set was stored, or null; ``error`` says why a stored file cannot be read
    (without the key: it is shown on the portfolio's own line), or null; ``fetchable`` is whether
    the service fetches the key's file (the two funds).
``POST /api/reference-portfolios/<key>/refresh``
    No body. The analyst's "fetch latest": one fetch of the key's holdings file. 200 ``{"key",
    "name", "outcome": "stored" | "kept" | "failed", "as_of", "stored_at", "file_as_of",
    "message", "columns_gained", "columns_lost", "portfolios"}``: the set in the store after the
    fetch, the date the fetched file states, a sentence for a reader on ``kept`` and ``failed``,
    the columns (in a reader's words) the file has and the previous set's had not and the
    reverse, and the listing after the fetch. A failure leaves the previous set as it was. 400
    for a key with no file to fetch (nothing is fetched), 404 for a key that is not a standing
    one, 409 while that key is being fetched or replaced.
``POST /api/reference-portfolios/ensure``
    No body. Fetches each fetchable key with no stored set and no recorded failure (a key being
    fetched is skipped), then 200: the listing. After a failure only ``refresh`` fetches again.
``POST /api/reference-portfolios/<key>/files?name=<percent-encoded UTF-8 file name>``
    One file of a set the analyst supplies for a standing key, staged under the comparison
    portfolio's rules and limits. 200 ``{"name": "<stored name>"}``.
``DELETE /api/reference-portfolios/<key>/files``
    No body. 200 ``{"cleared": true}``: every staged file of the key is removed.
``POST /api/reference-portfolios/<key>``
    No body. Reads the staged files as the key's set and stores it, replacing the one before;
    the staged files are removed whatever the outcome. 200 ``{"portfolio": {...}, "portfolios":
    [...]}``: what was read (the comparison portfolio's ``portfolio`` shape) and the listing. 400
    with a sentence for a reader, the stored set kept, when nothing is staged or the files are
    not a dated portfolio; 409 while the key is being fetched or replaced.
``GET /library/downloads/<path>``
    A read-only file under ``_engine/library/downloads``. The final path (``index.html``
    appended for a folder) must be a regular file inside that folder. Other legacy static-library
    files are not served. The type comes from the file name. This response cannot call the intake
    API.
``GET /activity.js``
    ``_engine/activity.js`` (the library's Run activity, loaded as ``../activity.js``), under the
    same rules and headers as a library file; it must itself be in ``_engine``.

``main`` runs this server in a daemon thread and the scheduler's ``step`` every poll in the main
thread; ``step`` also sweeps stale uploads and, when the environment holds both
``CREDIT_OS_TEAMS_WEBHOOK`` and ``CREDIT_OS_TEAMS_LINK``, posts run cards to Teams
(``deploy_workflow.inbox.teams``). ``--host`` must be this machine's own address: a
wildcard address (``0.0.0.0``, ``::``, or any spelling that resolves to one) can never equal a
``Host`` header and is refused.
"""

from __future__ import annotations

import argparse
import ipaddress
import logging
import re
import sys
import threading
import time
import urllib.parse
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Any, BinaryIO, cast

from deploy_vii.contracts import DEACTIVATED_PATHWAYS, PATHWAY_CAP_USD
from deploy_vii.registry import is_audit_id
from deploy_workflow import http_base
from deploy_workflow.accounts.cost_visibility import without_costs
from deploy_workflow.http_base import Body, Reply, refuse
from deploy_workflow.inbox import activity, runs, teams
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.plain_reason import served_reason
from deploy_workflow.inbox.scheduler import Scheduler, Settings
from deploy_workflow.intel.news_pack import MAX_RUN_LOCAL_ENVELOPE_BYTES
from deploy_workflow.owners.cpos_launch import SOURCE_SUFFIXES
from deploy_workflow.run_start import (
    prior,
    public_sources,
    reference_portfolio,
    standing_portfolios,
    submissions,
)
from deploy_workflow.run_start.submissions import Answers
from deploy_workflow.storage_core.caps import RULED_CAPS_USD, CapResolutionError, new_run_cap

__all__ = ["Handler", "main", "make_server"]

log = logging.getLogger(__name__)

MAX_JSON = 1024 * 1024
SOCKET_TIMEOUT = 60  # seconds a connection may stall; a stalled upload cannot hold a thread
# Each connection holds a thread for up to SOCKET_TIMEOUT. The service is used by a few colleagues,
# so 64 is far above real use and low enough that idle sockets cannot exhaust threads or memory.
MAX_CONNECTIONS = 64
MAX_CONNECTIONS_PER_ADDRESS = 16
_POLICY = (
    "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)
_LIBRARY_POLICY = "connect-src 'none'; form-action 'none'; frame-ancestors 'self'"
_UNKNOWN = "unknown submission"  # the text submissions raises for an id it does not hold
_UNKNOWN_RUN = "unknown run"  # the text prior raises for a run id with no record
_SUBMISSION = re.compile(
    r"/api/submissions/([^/]+)/(files|reading|summary|submit|carry|public-filings)"
)
_NEWS_PACK = re.compile(r"/api/submissions/([^/]+)/news-pack/(preview|selection|run-local)")
_REFERENCE = re.compile(r"/api/submissions/([^/]+)/reference-portfolio(/files)?")
PREPARATION_DENIAL = "only an Analyst or Admin can prepare or submit a run"
PREPARERS = frozenset({"analyst", "admin"})
_STANDING = re.compile(r"/api/reference-portfolios(?:/([a-z0-9_-]{1,64})(/refresh|/files)?)?")
_RUN_ID = r"[0-9A-Za-z._-]{1,80}"
_RUN = re.compile(rf"/api/runs/({_RUN_ID})")
_RUN_INPUTS = re.compile(rf"/api/runs/({_RUN_ID})/inputs")
_RUN_RESUME = re.compile(rf"/api/runs/({_RUN_ID})/resume")
_ISSUER = re.compile(r"/api/issuers/([a-z0-9-]{1,40})")
_PUBLIC = re.compile(r"/api/public-filings/(status|search|filings|documents)")
_NO_FILES = "that run has no stored documents"
_RUN_FIELDS = (
    "id",
    "status",
    "reason",
    "started_at",
    "ended_at",
    "issuer_name",
    "pathway",
    "cap",
    "report",
    "modules",
    "stalled",
)
_DOWNLOADS = "/library/downloads/"
_OFFICE_REFUSAL = "Use the authenticated application for office access. Run Start is local only."
SHOWN_CAP_HEADER = "X-Shown-Cap"  # the cap the page displays, sent with summary and submit
CAP_CHANGED = submissions.CAP_CHANGED
_LIMIT_ERROR = "This run's limit configuration changed and needs review."
# Untyped launcher refusals and stored stop reasons are classed by the shape of a cost figure:
# a money amount ("USD 25", "USD 1,250.50")
# that is not a unit-suffixed name such as "USD 500m Notes.pdf", the launcher's "--cap" flag leading
# a message, or a bare "cap 20.00". A phrase such as "cap of" or "spending cap" proves nothing.
_COST_REFUSAL_PATTERN = r"(?:\bUSD\s+\d[\d,]*(?:\.\d+)?(?!\w|\.\d)|^--cap\b|\bcap\s+\d)"
_COST_REFUSAL = re.compile(_COST_REFUSAL_PATTERN, re.IGNORECASE)
_SOURCE_SUFFIX_PATTERN = "|".join(map(re.escape, sorted(SOURCE_SUFFIXES)))
_LEGACY_FILENAME = rf"[^:\r\n]{{1,512}}?(?:{_SOURCE_SUFFIX_PATTERN})"
_LEGACY_SOURCE_NAME = re.compile(
    rf"^--sources: (?:cannot read {_LEGACY_FILENAME}: "
    rf"|{_LEGACY_FILENAME} (?=has no extractable text\b|changed while it was read\b))",
    re.IGNORECASE,
)

_CP8_HOLD_CLAUSE = re.compile(
    r"\bwould hold up to USD\s+[\d,]+(?:\.\d+)?,\s*over the cap USD\s+[\d,]+(?:\.\d+)?",
    re.IGNORECASE,
)


def visible_cost_error(message: str) -> str:
    """Return a figure-free refusal when ``message`` exposes a cost or cap refusal."""
    if isinstance(message, submissions.PreparationError):
        check = message.cost_check
    else:
        # Only the filename in a known, leading source diagnostic is exempt. Check its detail.
        check = _LEGACY_SOURCE_NAME.sub("", message, count=1)
    return _LIMIT_ERROR if check is None or _COST_REFUSAL.search(check) else message


def visible_changes_note(message: str) -> str:
    """Return a figure-free CP-8 comparison note when ``message`` exposes hold or cap figures."""
    if _CP8_HOLD_CLAUSE.search(message):
        scrubbed = _CP8_HOLD_CLAUSE.sub("exceeds the run limit", message)
        return scrubbed if not _COST_REFUSAL.search(scrubbed) else _LIMIT_ERROR
    return visible_cost_error(message)


def requires_preparer(method: str, path: str) -> bool:
    """Whether this exact run-start route requires an Analyst or Admin."""
    if method == "POST" and path == "/api/submissions":
        return True
    if found := _SUBMISSION.fullmatch(path):
        return (method, found[2]) in {
            ("GET", "reading"),
            ("POST", "files"),
            ("DELETE", "files"),
            ("POST", "summary"),
            ("POST", "submit"),
            ("POST", "carry"),
            ("POST", "public-filings"),
        }
    if news_pack := _NEWS_PACK.fullmatch(path):
        return (method, news_pack[2]) in {
            ("POST", "preview"),
            ("POST", "selection"),
            ("POST", "run-local"),
            ("DELETE", "run-local"),
        }
    if reference := _REFERENCE.fullmatch(path):
        return (method, reference[2] == "/files") in {
            ("GET", False),
            ("POST", False),
            ("POST", True),
            ("DELETE", False),
            ("DELETE", True),
        }
    if (standing := _STANDING.fullmatch(path)) and standing[1]:
        return method == "POST" or (method == "DELETE" and standing[2] == "/files")
    return (_RUN_RESUME.fullmatch(path) is not None and method in ("GET", "POST")) or (
        method == "GET" and _PUBLIC.fullmatch(path) is not None
    )


class _Server(http_base.Server):
    scheduler: Scheduler
    standing: standing_portfolios.Desk  # the standing portfolios' locks and fetch wiring
    public: public_sources.Desk | None = None  # SEC filings: only where Signal is hosted

    def connection_limits(self) -> int:
        return MAX_CONNECTIONS

    def per_address_limit(self) -> int | None:
        if self.origin_scheme == "https":
            return None  # behind an office HTTPS reverse proxy every peer shares loopback
        return MAX_CONNECTIONS_PER_ADDRESS


class Handler(http_base.Handler):
    timeout = SOCKET_TIMEOUT
    server_version = "RunStart"
    logger = log

    def connection_deadline(self) -> float | None:
        return float(2 * SOCKET_TIMEOUT)

    # -- plumbing ---------------------------------------------------------------------------

    def draft_actor(self) -> submissions.DraftActor | None:
        """An authenticated app may bind a draft to its preparing account."""
        return self.run_actor()

    def run_actor(self) -> submissions.RunActor | None:
        """An authenticated app may supply an actor; the standalone service remains unbound."""
        return None

    def may_see_costs(self) -> bool:
        """Whether this request's account may see and approve a cap (rules C2, C5, C8). The
        standalone service has no accounts, so it shows every figure; an authenticated app
        overrides this with ``accounts.cost_visibility.may_see_costs``."""
        return True

    @property
    def _service(self) -> _Server:
        return cast(_Server, self.server)

    @property
    def _layout(self) -> Layout:
        return self._service.scheduler.layout

    def do_GET(self) -> None:
        self.serve_request(self._get)

    def do_POST(self) -> None:
        self.serve_request(self._post)

    def do_DELETE(self) -> None:
        self.serve_request(self._delete)

    def _json_body(self) -> Any:
        return self.json_body(MAX_JSON)  # any one JSON value: each route checks its own shape

    def _name(self, query: str) -> str:
        try:
            found = urllib.parse.parse_qs(query, keep_blank_values=True, errors="strict")
        except UnicodeDecodeError:
            raise refuse(400, "the file name is not valid UTF-8") from None
        names = found.get("name", [])
        if len(names) != 1:
            raise refuse(400, "the request needs exactly one name")
        return names[0]

    def _intake_cap(self, pathway: str) -> Decimal:
        try:
            return new_run_cap(
                pathway,
                host_private_dir=self._service.scheduler.settings.host_private_dir,
                shared_root=self._layout.root,
                fallback_caps=cast("Mapping[str, Decimal]", PATHWAY_CAP_USD),
            )
        except CapResolutionError as error:
            raise refuse(503, str(error)) from None

    def _require_shown_cap(self, answers: Any, sid: str | None = None) -> None:
        """Refuse a summary or submit whose page did not show the pathway's cap.

        The page sends the cap it displays in the ``X-Shown-Cap`` header (ruling
        2026-11-15-pathway-tiers-and-caps): the approved summary is the paid action, so what the
        analyst saw must be what is enforced. A page loaded before a cap changed sends none or
        another figure. Answers with no known pathway, or a deactivated one, are left to the
        summary's and Submit's own refusals.

        A custom run's cap is computed by the launcher, so a summary request shows the ceiling (the
        page has no computed cap yet) and a submit (``sid`` given) shows the cap the latest summary
        issued; a submit with no issued cap shows none and is refused.

        An account that may not see costs sends no header and is sent none (rule C5): the service
        binds the cap itself, see ``_bind_cap``."""
        if not self.may_see_costs():
            self._bind_cap(answers, sid)
            return
        try:
            pathway = answers["context"]["run"]["pathway"]
        except (KeyError, TypeError):
            return
        if (
            not isinstance(pathway, str)
            or pathway in DEACTIVATED_PATHWAYS
            or pathway not in RULED_CAPS_USD
        ):
            return
        taken = self._service.scheduler.record_of_submission(sid) if sid is not None else None
        cap: Decimal | str
        if taken is not None:
            cap = taken.cap
        elif pathway == submissions.CUSTOM and sid is not None:
            self._authorize_draft(sid)
            cap = self._guarded(lambda: submissions.issued_cap(self._layout, sid))
            if not cap:
                raise refuse(400, submissions.NO_SUMMARY_ISSUED)
        else:
            cap = self._intake_cap(pathway)
        if self.headers.get_all(SHOWN_CAP_HEADER) != [str(cap)]:
            raise refuse(
                400,
                f"this page is out of date: it does not show this pathway's cap of USD {cap}. "
                "Reload the page.",
            )

    def _bind_cap(self, answers: Any, sid: str | None) -> None:
        """For an account that sees no cap, refuse a submit whose pathway cap changed since the
        summary issued (the text states no figure). A preset launches at its pathway's ruled cap
        and a custom run at the cap its summary issued, both enforced by the scheduler."""
        try:
            pathway = answers["context"]["run"]["pathway"]
        except (KeyError, TypeError):
            return
        if (
            sid is None
            or not isinstance(pathway, str)
            or pathway == submissions.CUSTOM
            or pathway in DEACTIVATED_PATHWAYS
            or pathway not in RULED_CAPS_USD
        ):
            return
        if self._service.scheduler.record_of_submission(sid) is not None:
            return  # already taken: a repeat Submit returns that run (the folder is released)
        self._authorize_draft(sid)
        cap = self._intake_cap(pathway)
        approval = self._guarded(lambda: submissions.issued_approval(self._layout, sid))
        if approval.digest and approval.cap != str(cap):
            raise refuse(400, CAP_CHANGED)

    # -- routes -----------------------------------------------------------------------------

    def _get(self, url: urllib.parse.SplitResult) -> None:
        path = url.path
        if path.startswith(_DOWNLOADS):
            raise self._file(
                self._layout.engine / "library" / "downloads",
                path[len(_DOWNLOADS) :],
                direct=False,
            )
        if path.startswith("/library/"):
            raise refuse(404, "not found")
        if path == "/activity.js":
            raise self._file(self._layout.engine, "activity.js", direct=True)
        if path == "/api/reference-portfolios":
            raise Reply(200, standing_portfolios.listing(self._layout))
        if public := _PUBLIC.fullmatch(path):
            raise Reply(200, self._public_get(public[1], url.query))
        found = _SUBMISSION.fullmatch(path)
        if found and found[2] == "reading":
            self._authorize_draft(found[1])
            raise Reply(200, self._guarded(lambda: submissions.reading(self._layout, found[1])))
        reference = _REFERENCE.fullmatch(path)
        if reference and not reference[2]:
            sid = reference[1]
            self._authorize_draft(sid)
            raise Reply(200, self._guarded(lambda: reference_portfolio.reading(self._layout, sid)))
        inputs = _RUN_INPUTS.fullmatch(path)
        if inputs:
            raise Reply(200, self._guarded(lambda: prior.inputs(self._layout, inputs[1])))
        issuer = _ISSUER.fullmatch(path)
        if issuer:
            raise Reply(200, prior.issuer(self._layout, issuer[1]))
        if resume := _RUN_RESUME.fullmatch(path):
            raise Reply(200, self._resume_preview(resume[1]))
        run = _RUN.fullmatch(path)
        if run:
            raise Reply(200, self._run(run[1]))

    def _post(self, url: urllib.parse.SplitResult) -> None:
        if url.path == "/api/submissions":
            raise Reply(
                200,
                {"id": self._guarded(lambda: submissions.new(self._layout, self.draft_actor()))},
            )
        if reference := _REFERENCE.fullmatch(url.path):
            self._post_reference(reference[1], url.query if reference[2] else None)
        if (standing := _STANDING.fullmatch(url.path)) and standing[1]:
            self._post_standing(standing[1], standing[2], url.query)
        if resume := _RUN_RESUME.fullmatch(url.path):
            self._resume(resume[1], self._json_body())
        if news_pack := _NEWS_PACK.fullmatch(url.path):
            self._post_news_pack(news_pack[1], news_pack[2], url.query)
        found = _SUBMISSION.fullmatch(url.path)
        if not found:
            return
        sid, action = found[1], found[2]
        if action in ("files", "summary", "carry", "public-filings"):
            self._authorize_draft(sid, bind=True)
        if action == "files":
            self._upload(sid, self._name(url.query))
        if action == "summary":
            answers = self._json_body()
            self._require_shown_cap(answers)
            summary = self._guarded(lambda: self._summary(sid, answers), hide_cost_error=True)
            raise Reply(200, summary)
        if action == "submit":
            body = self._json_body()
            self._require_shown_cap(body.get("answers") if isinstance(body, dict) else None, sid)
            self._submit(sid, body)
        if action == "carry":
            self._carry(sid, self._json_body())
        if action == "public-filings":
            self._public_fetch(sid, self._json_body())

    def _authorize_draft(self, sid: str, *, bind: bool = False) -> None:
        self._guarded(
            lambda: submissions.authorize_draft(self._layout, sid, self.draft_actor(), bind=bind)
        )

    def _post_news_pack(self, sid: str, action: str, query: str) -> None:
        actor = self.draft_actor()
        if action == "preview":
            body = self._json_body()
            raise Reply(
                200,
                self._guarded(
                    lambda: submissions.preview_submission_news_pack(self._layout, sid, body, actor)
                ),
            )
        if action == "selection":
            body = self._json_body()
            raise Reply(
                200,
                self._guarded(
                    lambda: submissions.save_submission_news_pack(self._layout, sid, body, actor)
                ),
            )
        if action == "run-local":
            self._authorize_draft(sid)
            name = self._name(query)
            self._guarded(lambda: submissions.files_folder(self._layout, sid))
            if name.lower().endswith(".msg"):
                raise refuse(
                    400, "Outlook .msg files are not supported; export as .eml or JSON envelope"
                )
            raw = self.sized_body(MAX_RUN_LOCAL_ENVELOPE_BYTES)
            raise Reply(
                200,
                self._guarded(
                    lambda: submissions.add_submission_news_pack_email(
                        self._layout, sid, name, raw, actor
                    )
                ),
            )

    def _post_reference(self, sid: str, query: str | None) -> None:
        """A comparison portfolio file (``query`` holds its name), or its name and what it holds."""
        self._authorize_draft(sid, bind=True)
        if query is not None:
            name, length = self._name(query), self.content_length()
            body = cast(BinaryIO, Body(self.rfile))
            stored = self._guarded(
                lambda: reference_portfolio.add_file(self._layout, sid, name, body, length)
            )
            raise Reply(200, {"name": stored})
        given = self._json_body()
        if not isinstance(given, dict):
            raise refuse(400, "the request needs the portfolio's name")
        raise Reply(
            200,
            self._guarded(
                lambda: reference_portfolio.name_it(
                    self._layout, sid, given.get("name"), given.get("holds", "")
                )
            ),
        )

    def _post_standing(self, key: str, tail: str | None, query: str) -> None:
        """A standing portfolio's action: the first fetches, a fetch, a staged file or the read.
        Times are the scheduler's clock in UTC, as Submit stamps a run's own portfolio."""
        layout, desk = self._layout, self._service.standing
        now = self._service.scheduler.now().astimezone(UTC)
        if key == "ensure" and tail is None:
            listed = self._guarded(lambda: standing_portfolios.ensure_absent(layout, desk, now))
            raise Reply(200, listed)
        if tail == "/refresh":
            done = self._guarded(lambda: standing_portfolios.refresh(layout, desk, key, now))
            raise Reply(200, done)
        if tail == "/files":
            name, length = self._name(query), self.content_length()
            body = cast(BinaryIO, Body(self.rfile))
            stored = self._guarded(
                lambda: standing_portfolios.add_file(layout, key, name, body, length)
            )
            raise Reply(200, {"name": stored})
        read = self._guarded(lambda: standing_portfolios.supply(layout, desk, key, now))
        raise Reply(200, read)

    def _delete_reference(self, sid: str, query: str | None) -> None:
        self._authorize_draft(sid, bind=True)
        if query is None:
            self._guarded(lambda: reference_portfolio.remove(self._layout, sid))
            raise Reply(200, {"removed": True})
        name = self._name(query)
        self._guarded(lambda: reference_portfolio.remove_file(self._layout, sid, name))
        raise Reply(200, {"name": name})

    def _delete(self, url: urllib.parse.SplitResult) -> None:
        if reference := _REFERENCE.fullmatch(url.path):
            self._delete_reference(reference[1], url.query if reference[2] else None)
        standing = _STANDING.fullmatch(url.path)
        if standing and standing[1] and standing[2] == "/files":
            key = standing[1]
            self._guarded(lambda: standing_portfolios.clear(self._layout, key))
            raise Reply(200, {"cleared": True})
        found = _SUBMISSION.fullmatch(url.path)
        if found and found[2] == "files":
            self._authorize_draft(found[1], bind=True)
            name = self._name(url.query)
            self._guarded(lambda: submissions.remove_file(self._layout, found[1], name))
            raise Reply(200, {"name": name})
        if (news_pack := _NEWS_PACK.fullmatch(url.path)) and news_pack[2] == "run-local":
            item_id = self._query_value(url.query, "id")
            raise Reply(
                200,
                self._guarded(
                    lambda: submissions.delete_submission_news_pack_email(
                        self._layout, news_pack[1], item_id, self.draft_actor()
                    )
                ),
            )

    def _visible_refusal(self, refusal: submissions.Refused) -> str:
        """A refusal's text for this account: a typed cost refusal shows its figure-free text."""
        if isinstance(refusal, submissions.CostRefused) and not self.may_see_costs():
            return refusal.public or _LIMIT_ERROR
        if len(refusal.args) == 1 and isinstance(refusal.args[0], submissions.PreparationError):
            return self._visible_error(refusal.args[0])
        return self._visible_error(str(refusal))

    def _visible_error(self, message: str) -> str:
        return message if self.may_see_costs() else visible_cost_error(message)

    def _visible_changes(self, message: str) -> str:
        return message if self.may_see_costs() else visible_changes_note(message)

    def _guarded(self, action: Any, *, hide_cost_error: bool = False) -> Any:
        """The result of ``action``; a ``Refused`` becomes its 400 (404 for an unknown id or
        standing portfolio), a standing portfolio that is busy a 409."""
        try:
            return action()
        except CapResolutionError as error:
            raise refuse(503, str(error)) from None
        except standing_portfolios.Busy as busy:
            raise refuse(409, str(busy)) from None
        except submissions.DraftForbidden as refusal:
            raise refuse(403, str(refusal)) from None
        except submissions.Refused as refusal:
            missing = isinstance(refusal, submissions.NotFound) or str(refusal) in (
                _UNKNOWN,
                _UNKNOWN_RUN,
                standing_portfolios.UNKNOWN,
            )
            message = self._visible_refusal(refusal) if hide_cost_error else str(refusal)
            raise refuse(404 if missing else 400, message) from None

    def _upload(self, sid: str, name: str) -> None:
        length = self.content_length()
        stored = self._guarded(
            lambda: submissions.add_file(
                self._layout, sid, name, cast(BinaryIO, Body(self.rfile)), length
            )
        )
        raise Reply(200, {"name": stored})

    def _carry(self, sid: str, body: Any) -> None:
        run = body.get("run") if isinstance(body, dict) else None
        if not isinstance(run, str) or not re.fullmatch(_RUN_ID, run):
            raise refuse(400, "the request needs the id of an earlier run")
        leave_out = body.get("leave_out", [])
        if not isinstance(leave_out, list) or not all(isinstance(n, str) for n in leave_out):
            raise refuse(400, "leave_out must be a list of file names")

        def copy() -> dict[str, Any]:
            _, folder = prior.source(self._layout, run)
            if folder is None:
                raise submissions.Refused(_NO_FILES)
            stuck = public_sources.uncarried(self._layout, run, folder)
            with public_sources.carrying(sid, stuck):
                copied = submissions.carry(
                    self._layout,
                    sid,
                    folder,
                    leave_out,
                    lambda names: public_sources.carry_records(
                        self._layout, sid, run, names, stuck
                    ),
                )
                public_sources.carried(self._layout, sid, run)
            return copied

        raise Reply(200, self._guarded(copy))

    def _summary(self, sid: str, answers: Any) -> dict[str, Any]:
        actor = self.run_actor()
        result = self._service.scheduler.issue_summary(sid, answers, actor)
        if isinstance(result.get("error"), str) and result["error"]:
            result["error"] = self._visible_error(result["error"])
        if isinstance(result.get("changes"), str) and result["changes"]:
            result["changes"] = self._visible_changes(result["changes"])
        if result.get("digest"):
            result["copilot_verified"] = self._service.scheduler.model_available(
                result["model"], result["effort"]
            )
            result["public_sources"] = public_sources.listed(self._layout, sid)
        return result if self.may_see_costs() else without_costs(result)

    def _public_get(self, action: str, query: str) -> dict[str, Any]:
        """A public-filings lookup: whether filings can be fetched here, a registrant search, a
        registrant's filings or one filing's documents. None fetches into a submission."""
        desk = self._service.public
        if action == "status":
            return public_sources.status(desk)
        if desk is None:
            raise refuse(400, public_sources.NOT_HOSTED)
        if action == "search":
            text = self._query_value(query, "q")
            return cast(dict[str, Any], self._guarded(lambda: public_sources.search(desk, text)))
        cik = self._query_value(query, "cik")
        as_of = self._guarded(lambda: public_sources.as_of_date(self._query_value(query, "as_of")))
        if action == "filings":
            return cast(
                dict[str, Any],
                self._guarded(lambda: public_sources.filings_of(desk, cik, as_of)),
            )
        accession = self._query_value(query, "accession")
        return cast(
            dict[str, Any],
            self._guarded(lambda: public_sources.documents(desk, cik, accession, as_of)),
        )

    def _query_value(self, query: str, key: str) -> str:
        """The one value of ``key`` in the query string; 400 when it is absent or repeated."""
        try:
            found = urllib.parse.parse_qs(query, keep_blank_values=True, errors="strict")
        except UnicodeDecodeError:
            raise refuse(400, "the query is not valid UTF-8") from None
        values = found.get(key, [])
        if len(values) != 1:
            raise refuse(400, f"the request needs exactly one {key}")
        return values[0]

    def _public_fetch(self, sid: str, body: Any) -> None:
        """One document of a listed SEC filing, fetched into the submission."""
        desk = self._service.public
        if desk is None:
            raise refuse(400, public_sources.NOT_HOSTED)
        ask = self._guarded(lambda: public_sources.ask_of(body))
        fetched = self._guarded(lambda: public_sources.fetch_into(desk, self._layout, sid, ask))
        raise Reply(200, fetched)

    def _submit(self, sid: str, body: Any) -> None:
        if not isinstance(body, dict) or not isinstance(body.get("digest"), str):
            raise refuse(400, "the request needs the answers and the digest of the summary")
        actor = self.run_actor()

        def submit() -> Any:
            try:
                return self._service.scheduler.submit(
                    sid,
                    cast(Answers, body.get("answers")),
                    body["digest"],  # checked by submit
                    actor=actor,
                )
            except submissions.CapChanged as changed:
                if not self.may_see_costs():
                    raise
                # An account that sees costs is told the figure now ruled (rule C3).
                raise submissions.Refused(
                    f"the run's cap is now USD {changed.cap}, not the one the summary showed; "
                    "review the summary again"
                ) from None

        record = self._guarded(submit, hide_cost_error=True)
        raise Reply(200, {"run": record.id, "status": record.status})

    def _require_resume_shown_cap(
        self, run_id: str, digest: str, actor: submissions.RunActor | None
    ) -> None:
        """Refuse a resume whose page did not show the issued resume spending cap."""
        approval = self._guarded(
            lambda: submissions.issued_resume_approval(self._layout, run_id, actor)
        )
        if approval.digest and approval.cap:
            expected_cap = approval.cap
        else:
            taken = self._guarded(
                lambda: self._service.scheduler.record_of_resume(run_id, digest, actor)
            )
            if taken is None:
                raise refuse(400, submissions.NO_SUMMARY_ISSUED)
            expected_cap = taken.cap
        if self.headers.get_all(SHOWN_CAP_HEADER) != [expected_cap]:
            raise refuse(
                400,
                f"this page is out of date: it does not show the resume spending cap of USD "
                f"{expected_cap}. Review the resume summary again.",
            )

    def _resume_preview(self, run_id: str) -> dict[str, Any]:
        sites = self.headers.get_all("Sec-Fetch-Site") or []
        if any(site.strip().lower() not in ("", "same-origin", "none") for site in sites):
            raise refuse(403, "cross-site request refused")
        preview = cast(
            dict[str, Any],
            self._guarded(
                lambda: self._service.scheduler.issue_resume_preview(run_id, self.run_actor()),
                hide_cost_error=True,
            ),
        )
        if isinstance(preview.get("reason"), str):
            preview["reason"] = self._visible_error(served_reason(self._layout, preview["reason"]))
        if self.may_see_costs():
            return preview
        stripped = without_costs(preview)
        note = stripped.get("estimate_note")
        if isinstance(note, str) and note and not note.startswith("Delivery only:"):
            stripped["estimate_note"] = ""
        return stripped

    def _resume(self, run_id: str, body: Any) -> None:
        if not isinstance(body, dict) or body.get("approved") is not True:
            raise refuse(400, "the request needs explicit approval and the resume preview digest")
        digest = body.get("digest")
        submitted_by = body.get("submitted_by", "")
        if not isinstance(digest, str) or not digest or not isinstance(submitted_by, str):
            raise refuse(400, "the request needs explicit approval and the resume preview digest")
        actor = self.run_actor()
        if self.may_see_costs():
            self._require_resume_shown_cap(run_id, digest, actor)
        record = self._guarded(
            lambda: self._service.scheduler.resume(
                run_id,
                digest,
                actor=actor,
                submitted_by=submitted_by,
            ),
            hide_cost_error=True,
        )
        answer = {
            "run": record.id,
            "status": record.status,
            "resumed_from": record.resumed_from,
            "retained_modules": [m for m in record.retained_modules if not is_audit_id(m)],
            "cap": record.cap,
        }
        raise Reply(200, answer if self.may_see_costs() else without_costs(answer))

    def _run(self, run_id: str) -> dict[str, Any]:
        records, unreadable = runs.load_readable(self._layout)
        if f"{run_id}.json" in unreadable:  # fail closed: only this run's own bad file refuses it
            raise ValueError("that run's record cannot be read")
        record = next((r for r in records if r.id == run_id), None)
        if record is None:
            raise refuse(404, "unknown run")
        shown = activity.snapshot(self._layout, [record], now=datetime.now(UTC))["runs"][0]
        # A run with no folder yet has no events: every module waits.
        shown.setdefault(
            "modules",
            activity.module_states(
                record.pathway, [], record.modules, pinned=record.preset_modules
            ),
        )
        answer = {key: shown[key] for key in _RUN_FIELDS if key in shown}
        if isinstance(answer.get("reason"), str):  # the stored text keeps the server's paths
            answer["reason"] = self._visible_error(served_reason(self._layout, answer["reason"]))
        if record.status == "finished":
            answer["library_report"] = self._library_report(record.id)
        return answer if self.may_see_costs() else without_costs(answer)

    def _library_report(self, run_id: str) -> str:
        """The connected report route for this finished run."""
        return f"/report/{urllib.parse.quote(run_id, safe='')}"

    def _file(
        self,
        base: Path,
        relative: str,
        *,
        direct: bool,
        cache_control: str | None = "no-store",
    ) -> Reply:
        """A library file's reply: its page may not call this API and is framed only by itself."""
        headers = {"Content-Security-Policy": _LIBRARY_POLICY, "X-Frame-Options": "SAMEORIGIN"}
        if cache_control is not None:
            headers["Cache-Control"] = cache_control
        return http_base.contained_file(base, relative, direct=direct, headers=headers, logger=log)


def make_server(scheduler: Scheduler, host: str, port: int) -> ThreadingHTTPServer:
    """A server bound to ``host:port`` (port 0 picks one); not yet serving."""
    if http_base.wildcard(host):
        raise ValueError(http_base.WILDCARD_MESSAGE)
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError(_OFFICE_REFUSAL)
    server = _Server((host, port), Handler)
    bound = ipaddress.ip_address(str(server.server_address[0]).partition("%")[0])
    if not bound.is_loopback:
        server.server_close()
        raise ValueError(_OFFICE_REFUSAL)
    server.scheduler = scheduler
    server.standing = standing_portfolios.Desk()
    return server


def _parser() -> argparse.ArgumentParser:
    defaults = Settings(Path("."))
    parser = argparse.ArgumentParser(prog="python -m deploy_workflow.run_start")
    parser.add_argument("--root", type=Path, required=True, help="the shared folder")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--max-running", type=int, default=defaults.max_running)
    parser.add_argument("--max-per-day", type=int, default=defaults.max_per_day)
    return parser


def _loop(scheduler: Scheduler) -> None:
    while True:
        scheduler.step()  # which also sweeps the stale uploads, keeping the queued ones
        time.sleep(scheduler.settings.poll_seconds)


def _refusal(args: argparse.Namespace) -> str | None:
    if not 0 <= args.port <= 65535:
        return "--port must be from 0 to 65535"
    if args.max_running < 1 or args.max_per_day < 1:
        return "--max-running and --max-per-day must be at least 1"
    if http_base.wildcard(args.host):
        return http_base.WILDCARD_MESSAGE
    if args.host not in ("127.0.0.1", "localhost"):
        return _OFFICE_REFUSAL
    return None


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    refusal = _refusal(args)
    if refusal:
        print(refusal, file=sys.stderr)
        return 2
    try:
        settings = Settings(
            args.root,
            max_running=args.max_running,
            max_per_day=args.max_per_day,
            teams=teams.config_from_environment(teams.LIBRARY_PAGES),
        )
        scheduler = Scheduler(settings)
    except (ValueError, OSError) as error:  # StartupRefused, a long root
        print(error, file=sys.stderr)
        return 2
    try:
        server = make_server(scheduler, "127.0.0.1", args.port)
    except (OSError, OverflowError) as error:  # the address is taken or is not one
        scheduler.close()
        print(f"cannot listen on {args.host}:{args.port}: {error}", file=sys.stderr)
        return 2
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:  # the line is inside it: a stop sent the moment it is read is still a clean stop
        print(f"serving http://{args.host}:{server.server_address[1]}/", file=sys.stderr)
        _loop(scheduler)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        scheduler.close()
    return 0
