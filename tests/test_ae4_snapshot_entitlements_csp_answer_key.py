"""Independent answer key for AE-4: private Snapshot access, editions and the two HTML modes.

SYNTHETIC. Passing now: the landed C4 host store and C7 publication contracts. Sealed until built:
P2-14b (the revision API) and P2-19 (the authoring shell and the portable download).

The wire contract is the landed client's, `web/src/pages/connected/api/deliverablesApi.ts`:
`GET` and `POST /connected/deliverables/snapshot/<id>`, `POST .../<id>/publish`, `base_version`,
`analyst_state`, `X-CSRF-Token` and `{"error": <code>}`. The two HTML modes are that client's
`snapshotHref`: `credit-snapshot.html` and the same address with `?download=1`.

The state is the landed `AnalystState` (`web/src/snapshot/types.ts`). The Capex override is the
number in `manualOverrides["Cash flow|Capex and intangibles:FY2025"]` (`rowId:periodId`), never
text in `inputs`. A saved revision keeps `initialMode` `edit`; only the download holds `reader`, as
`web/src/snapshot/engines/saveFinalizedHtml.ts` writes it.

No landed contract states these, so this key fixes them:
- the host store is the one in the scheduler's `Settings.host_private_dir`, read at request time or
  given to `make_server(host_private_dir=...)`;
- the CSRF transport is the `X-CSRF-Token` response header on an authenticated GET of a revision,
  which carries the session's token;
- the edition stamp and `Verify` are in the served markup, not drawn later by the bundle.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime
from html.parser import HTMLParser
from http.client import HTTPConnection
from inspect import signature
from pathlib import Path
from typing import Any

import credit_snapshot_case as cs
import pytest
from account_fixtures import make_account
from web_serving import serving, short_root, write_web_folder

from deploy_workflow import library_index
from deploy_workflow.accounts import sessions, store
from deploy_workflow.accounts.store import Account
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.publications import (
    Clearance,
    CoverageOwnerDto,
    DealEntitlementDto,
    DelivRevisionDto,
    UserFeatureGrantDto,
    can_read_private,
    can_write_private,
)
from react_frontend import Server, deliverables, make_server

CLIENT = Path(__file__).resolve().parents[1] / "web" / "src" / "snapshot"
SNAPSHOTS = "/connected/deliverables/snapshot"
ISSUER, OTHER = "issuer-priv", "issuer-other"
OWNER_A, USER_B, USER_C = 11, 12, 13
STAMP = "2026-12-23T09:30:00Z"
SHA = "0123456789abcdef" * 4
AUTHOR = "Avery Owner"
THESIS = "Private thesis sentinel for the covenant reset"
CAPEX = "Cash flow|Capex and intangibles:FY2025"  # `rowId:periodId`; the model's own figure is 45
NAMES = {
    "owner": AUTHOR,
    "writer": "Blair Writer",
    "reader": "Robin Reader",
    "outsider": "Casey Outsider",
}
GRANTS: tuple[tuple[str, str, Clearance], ...] = (
    ("writer", ISSUER, "private_write"),
    ("reader", ISSUER, "private_read"),
    ("outsider", OTHER, "owner"),
)
FORGERIES: tuple[dict[str, str | None], ...] = (
    {"X-CSRF-Token": None},
    {"X-CSRF-Token": "forged"},
    {"Origin": None},
    {"Origin": "https://attacker.example"},
    {"Sec-Fetch-Site": None},
    {"Sec-Fetch-Site": "none"},
    {"Sec-Fetch-Site": "same-site"},
    {"Sec-Fetch-Site": "cross-site"},
)
BASELINE = re.compile(r"Analyst override — Model baseline: 45(?:\.0+)?(?!\.?\d)")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "wbr"}
COLUMNS = ", ".join(field.name for field in fields(DelivRevisionDto))
Reply = tuple[int, str, dict[str, str]]
People = dict[str, tuple[Account, str]]


def _state(capex: int | None = None) -> dict[str, Any]:
    """A whole `credit-snapshot-analyst/1` state whose only model override is `capex`."""
    case = {"deltas": {}, "cashSweep": False}
    return {
        "schema": "credit-snapshot-analyst/1",
        "initialMode": "edit",
        "thesis": THESIS,
        "analystName": AUTHOR,
        "reviewDate": "",
        "portfolios": {},
        "inputs": {},
        "evMultiple": None,
        "equityValue": None,
        "assumptions": {"base": case, "downside": case},
        "manualOverrides": {} if capex is None else {CAPEX: capex},
    }


DRAFT = DelivRevisionDto(
    id="1",
    issuer_id=ISSUER,
    run_folder="run-priv",
    run_digest=SHA,
    owner_id=OWNER_A,
    mnpi_label="private",
    entitlement_scope="deal",
    state="draft",
    base_version=0,
    version=1,
    supersedes_id=None,
    analyst_state_json=json.dumps(_state()),
    html_sha256="",
    created_at=STAMP,
)
EDITION = replace(
    DRAFT,
    id="2",
    state="published",
    base_version=1,
    version=2,
    supersedes_id="1",
    analyst_state_json=json.dumps(_state(60)),
    html_sha256=SHA,
)


def _insert(db: sqlite3.Connection, table: str, row: Mapping[str, object]) -> None:
    names, places = ", ".join(row), ", ".join(f":{name}" for name in row)
    db.execute(f"INSERT INTO {table} ({names}) VALUES ({places})", dict(row))


def _access(actor: int, grant: DealEntitlementDto | None) -> tuple[bool, bool]:
    """Whether `actor` may read, and may write, owner A's private Snapshot on ISSUER."""
    read = can_read_private(
        mnpi_label="private", issuer_id=ISSUER, owner_id=OWNER_A, actor_id=actor, entitlement=grant
    )
    write = can_write_private(
        mnpi_label="private", issuer_id=ISSUER, owner_id=OWNER_A, actor_id=actor, entitlement=grant
    )
    return read, write


class _Client:
    """One signed-in tab; `csrf` is the token that came with the revision it last opened."""

    def __init__(self, server: Server, token: str) -> None:
        self.port = server.server_address[1]
        self.token = token
        self.csrf = ""

    def send(
        self,
        method: str,
        path: str,
        body: object = None,
        changed: Mapping[str, str | None] | None = None,
    ) -> Reply:
        """One same-origin request; `changed` replaces a header, or drops it when None."""
        headers: dict[str, str | None] = {
            "Cookie": f"credit_os_session={self.token}",
            "Sec-Fetch-Site": "same-origin",
        }
        if method == "POST":
            headers |= {
                "Content-Type": "application/json",
                "Origin": f"http://127.0.0.1:{self.port}",
                "X-CSRF-Token": self.csrf,
            }
        headers |= changed or {}
        sent = {name: value for name, value in headers.items() if value is not None}
        data = None if body is None else json.dumps(body).encode("utf-8")
        with closing(HTTPConnection("127.0.0.1", self.port, timeout=30)) as connection:
            connection.request(method, path, data, sent)
            reply = connection.getresponse()
            text = reply.read().decode("utf-8")
            return reply.status, text, {name.lower(): value for name, value in reply.getheaders()}

    def load(self, revision: object) -> dict[str, Any]:
        """Open a revision and keep its token for this tab's writes."""
        status, text, headers = self.send("GET", f"{SNAPSHOTS}/{revision}")
        assert status == 200, text
        self.csrf = headers.get("x-csrf-token", "")
        assert self.csrf, "the revision reply carries no X-CSRF-Token"
        return dict(json.loads(text))

    def write(self, path: str, body: object) -> dict[str, Any]:
        status, text, _ = self.send("POST", path, body)
        assert status in (200, 201), text
        return dict(json.loads(text))


@dataclass(frozen=True)
class _World:
    server: Server
    host: Path
    people: People
    private: DelivRevisionDto  # the owner's draft on ISSUER
    other: DelivRevisionDto  # the outsider's own draft on OTHER

    @property
    def path(self) -> str:
        return f"{SNAPSHOTS}/{self.private.id}"

    @property
    def page(self) -> str:
        return f"/connected/deliverables/{self.private.run_folder}/credit-snapshot.html"

    def client(self, who: str) -> _Client:
        return _Client(self.server, self.people[who][1])

    def rows(self, sql: str) -> list[dict[str, Any]]:
        with closing(open_host_private(self.host)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(sql, (ISSUER,))]

    def revisions(self) -> list[DelivRevisionDto]:
        sql = f"SELECT {COLUMNS} FROM deliv_revisions WHERE issuer_id = ? ORDER BY version"
        return [DelivRevisionDto.from_dict(row) for row in self.rows(sql)]

    def publish_override(self, author: _Client) -> dict[str, Any]:
        """Save Capex 60 over the model's 45 as version 2, then publish that version."""
        author.load(self.private.id)
        saved = author.write(self.path, _edit(60))
        author.load(saved["id"])
        return author.write(f"{SNAPSHOTS}/{saved['id']}/publish", {"base_version": 2})


def _edit(capex: int, *, base: int = 1) -> dict[str, Any]:
    return {"base_version": base, "analyst_state": _state(capex)}


def _assert_refused(reply: Reply, status: int, error: str) -> None:
    assert reply[0] == status, reply[1]
    assert json.loads(reply[1])["error"] == error


def _capex_case(folder: Path, issuer: str) -> cs.Case:
    """The interim case for `issuer`, whose CP-1 states Capex of 45 a year and 11.25 a quarter."""
    case = cs.MODEL_CASES["interim"]
    text = case.handoffs["CP-1"].read_text(encoding="utf-8").replace('"65.0"', '"45"')
    (row,) = [line for line in text.splitlines() if line.startswith("| Capital expenditures |")]
    cells = cs.pipe_cells(row)
    cells[1:14] = ["11.25"] * 8 + ["33.75"] * 2 + ["45"] * 3
    edited = folder / f"CP-1-{issuer}.md"
    edited.write_text(text.replace(row, f"| {' | '.join(cells)} |"), encoding="utf-8")
    return replace(case, issuer_id=issuer, handoffs={"CP-1": edited})


def _publish_runs(
    layout: Layout, handoffs: Path, owners: Mapping[str, int]
) -> list[DelivRevisionDto]:
    """List one finished run per issuer and return its owner's private first draft."""
    listed: dict[str, dict[str, str]] = {}
    drafts: list[DelivRevisionDto] = []
    for number, (issuer, owner) in enumerate(owners.items(), start=1):
        case = _capex_case(handoffs, issuer)
        built = cs.build_case(layout.engine, case)
        record = runs.Record(
            id=case.run_id,
            pathway=case.pathway,
            folder=case.run_id,
            status="finished",
            claimed_at="",
            issuer_id=issuer,
            issuer_name=case.issuer_name,
            as_of=case.as_of,
            account_id=owner,
        )
        runs.save(layout, record)
        listed[issuer] = {"folder": case.run_id, "issuerKey": issuer, "pathway": case.pathway}
        draft = replace(
            DRAFT,
            id=str(number),
            issuer_id=issuer,
            run_folder=case.run_id,
            run_digest=library_index.report_completion(built.folder)["delivery_sha256"],
            owner_id=owner,
        )
        drafts.append(draft)
    catalogue: dict[str, list[object]] = {"real": []}
    published = {"catalogue": catalogue, "workspace": {"runs": listed}, "activity": {}, "chips": {}}
    library = layout.engine / "library"
    library.mkdir(parents=True, exist_ok=True)
    text = f"window.CREDIT_OS_DATA={json.dumps(published)};"
    (library / "data.js").write_text(text, encoding="utf-8")
    return drafts


def _people(accounts: Path) -> People:
    """Four analysts, each with a live session."""
    now = datetime.now(UTC)
    people: People = {}
    with closing(store.open_db(accounts)) as db:
        for label, name in NAMES.items():
            given, family = name.split()
            email = f"{label}@example.org"
            account = make_account(
                db, name, email, "analyst", now=now, given_name=given, family_name=family
            )
            people[label] = (account, sessions.mint_session(db, account.id, now=now))
    return people


def _seed_host(host: Path, people: People, drafts: list[DelivRevisionDto]) -> None:
    ids = {label: account.id for label, (account, _) in people.items()}
    with closing(open_host_private(host)) as db, db:
        for draft in drafts:
            _insert(db, "deliv_revisions", draft.to_dict())
        for label, issuer, clearance in GRANTS:
            grant = DealEntitlementDto(issuer, ids[label], clearance, None, STAMP)
            _insert(db, "deal_entitlements", grant.to_dict())
        for user in ids.values():
            feature = UserFeatureGrantDto(user, "deliverables_publish", True, None, STAMP)
            _insert(db, "user_feature_grants", feature.to_dict())
        coverage = CoverageOwnerDto(ISSUER, ids["owner"], None, STAMP)
        _insert(db, "coverage_owners", coverage.to_dict())


@pytest.fixture
def host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path / "host"


@pytest.fixture
def world(tmp_path: Path, host: Path) -> Iterator[_World]:
    web, accounts = write_web_folder(tmp_path / "web"), tmp_path / "accounts"
    bundle = web / "snapshot-assets"
    bundle.mkdir()
    (bundle / "snapshot.js").write_text("void 0;\n", encoding="utf-8")
    shutil.copy(CLIENT / "snapshot.css", bundle)  # so a print rule may live in the client's CSS
    options: dict[str, Any] = {"sign_in": True, "accounts_dir": accounts}
    if "host_private_dir" in signature(make_server).parameters:
        options["host_private_dir"] = host
    open_host_private(host).close()
    with contextmanager(short_root)() as root, serving(root, web, **options) as server:
        server.scheduler.settings = replace(server.scheduler.settings, host_private_dir=host)
        people = _people(accounts)
        owners = {ISSUER: people["owner"][0].id, OTHER: people["outsider"][0].id}
        private, other = _publish_runs(Layout(root), tmp_path, owners)
        _seed_host(host, people, [private, other])
        yield _World(server, host, people, private, other)


@dataclass(frozen=True)
class _Element:
    tag: str
    attrs: dict[str, str]
    chain: tuple[int, ...]  # places of the elements around it, outermost first, then its own
    text: list[str]

    @property
    def said(self) -> str:
        return " ".join(" ".join(self.text).split())


class _Page(HTMLParser):
    """The served elements in document order; script and style text stays with its own element."""

    def __init__(self, document: str) -> None:
        super().__init__()
        self.elements: list[_Element] = []
        self._open: list[int] = []
        self.feed(document)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        place = len(self.elements)
        held = {name: value or "" for name, value in attrs}
        self.elements.append(_Element(tag, held, (*self._open, place), []))
        if tag not in VOID:
            self._open.append(place)

    def handle_endtag(self, tag: str) -> None:
        found = [at for at, place in enumerate(self._open) if self.elements[place].tag == tag]
        if found:
            del self._open[found[-1] :]

    def handle_data(self, data: str) -> None:
        raw = bool(self._open) and self.elements[self._open[-1]].tag in ("script", "style")
        for place in self._open[-1:] if raw else self._open:
            self.elements[place].text.append(data)

    def data(self, element_id: str) -> Any:
        (block,) = [e for e in self.elements if e.attrs.get("id") == element_id]
        return json.loads("".join(block.text))


def _policy(text: str) -> dict[str, str]:
    parts = (part.strip().partition(" ") for part in text.split(";") if part.strip())
    return {name.lower(): value.strip() for name, _, value in parts}


def _agreed_policy(headers: Mapping[str, str], page: _Page) -> dict[str, str]:
    """The header's policy, which one meta tag must repeat (it cannot carry `frame-ancestors`)."""
    sent = _policy(headers["content-security-policy"])
    assert sent.pop("frame-ancestors", None) == "'none'"
    metas = [e.attrs for e in page.elements if e.tag == "meta"]
    stated = [m for m in metas if m.get("http-equiv", "").lower() == "content-security-policy"]
    assert [_policy(meta["content"]) for meta in stated] == [sent]
    return sent


def _print_hidden(page: _Page) -> set[str]:
    """The classes and ids an `@media print` rule sets to `display: none`."""
    css = "".join("".join(e.text) for e in page.elements if e.tag == "style")
    hidden: set[str] = set()
    for block in re.findall(r"@media\s+print\s*\{((?:[^{}]*\{[^{}]*\})*)\s*\}", css):
        for selectors, rules in re.findall(r"([^{}]*)\{([^{}]*)\}", block):
            if re.search(r"display\s*:\s*none", rules):
                hidden.update(re.findall(r"[.#]([\w:-]+)", selectors.replace("\\", "")))
    return hidden


def _assert_stamp(page: _Page, saved_at: str) -> None:
    """The file names its edition, author and date in text that needs no server and no script."""
    shown = page.elements[0].said
    assert re.search(r"(?i)\b(?:v|edition|version)\s*:?\s*2\b", shown)
    assert AUTHOR in shown
    days = {datetime.fromisoformat(saved_at).date(), datetime.now(UTC).date()}
    dates = {f"{d.day} {d:%b} {d.year}" for d in days} | {f"{d.day} {d:%B} {d.year}" for d in days}
    assert any(text in shown for text in dates | {d.isoformat() for d in days})


def _assert_verify_chrome(page: _Page) -> None:
    """Read-only `Verify` states the override against the model, outside `<main>` and off paper."""
    drawn = [e for e in page.elements if e.tag not in ("script", "style")]
    stated = [e for e in drawn if BASELINE.search(e.said)]
    assert stated, "no markup states the override against the model baseline"
    chain = [page.elements[place] for place in stated[-1].chain]
    assert all(e.tag != "main" for e in chain)
    hidden = _print_hidden(page)
    names = [{e.attrs.get("id", ""), *e.attrs.get("class", "").split()} for e in chain]
    chrome = [e for e, held in zip(chain, names, strict=True) if hidden & held]
    assert chrome, "Verify would print"
    assert "Verify" in chrome[0].said
    inside = [e for e in page.elements if chrome[0].chain[-1] in e.chain]
    assert not [e for e in inside if e.tag in ("input", "select", "textarea")]
    assert not [e for e in inside if "contenteditable" in e.attrs]


# --- Landed: C4 host store and C7 publication contracts -------------------------------------------


@pytest.mark.parametrize(
    ("actor", "grant", "access"),
    [
        (OWNER_A, None, (True, True)),
        (USER_B, (ISSUER, USER_B, "private_write"), (True, True)),
        (USER_B, (ISSUER, USER_B, "private_read"), (True, False)),
        (USER_C, None, (False, False)),
        (USER_C, (OTHER, USER_C, "owner"), (False, False)),
        (USER_C, (ISSUER, USER_B, "private_write"), (False, False)),
    ],
)
def test_private_access_needs_ownership_or_a_grant_on_this_issuer(
    actor: int, grant: tuple[str, int, Clearance] | None, access: tuple[bool, bool]
) -> None:
    held = None if grant is None else DealEntitlementDto(*grant, OWNER_A, STAMP)
    assert _access(actor, held) == access


def test_stored_grants_decide_access_by_issuer_and_user(host: Path) -> None:
    write = DealEntitlementDto(ISSUER, USER_B, "private_write", OWNER_A, STAMP)
    elsewhere = DealEntitlementDto(OTHER, USER_C, "owner", OWNER_A, STAMP)
    sql = "SELECT * FROM deal_entitlements WHERE issuer_id = ? AND user_id = ?"
    with closing(open_host_private(host)) as db:
        db.row_factory = sqlite3.Row
        for grant in (write, elsewhere):
            _insert(db, "deal_entitlements", grant.to_dict())
        with pytest.raises(sqlite3.IntegrityError):
            _insert(db, "deal_entitlements", {**write.to_dict(), "user_id": 99, "clearance": "all"})
        granted = db.execute(sql, (ISSUER, USER_B)).fetchone()
        assert db.execute(sql, (ISSUER, USER_C)).fetchone() is None
    assert DealEntitlementDto.from_dict(dict(granted)) == write
    assert _access(USER_B, DealEntitlementDto.from_dict(dict(granted))) == (True, True)


def test_host_store_holds_edition_two_over_one_with_its_hash_and_label(host: Path) -> None:
    third = {**EDITION.to_dict(), "id": "3", "version": 3, "base_version": 2, "supersedes_id": "2"}
    broken: tuple[dict[str, object], ...] = (
        {"version": 2},
        {"base_version": -1},
        {"supersedes_id": "missing"},
        {"html_sha256": None},
        {"mnpi_label": "restricted"},
    )
    with closing(open_host_private(host)) as db:
        db.row_factory = sqlite3.Row
        for edition in (DRAFT, EDITION):
            assert DelivRevisionDto.from_dict(json.loads(json.dumps(edition.to_dict()))) == edition
            _insert(db, "deliv_revisions", edition.to_dict())
        rows = db.execute(f"SELECT {COLUMNS} FROM deliv_revisions ORDER BY version").fetchall()
        assert [DelivRevisionDto.from_dict(dict(row)) for row in rows] == [DRAFT, EDITION]
        for change in broken:
            with pytest.raises(sqlite3.IntegrityError):
                _insert(db, "deliv_revisions", {**third, **change})
        _insert(db, "deliv_revisions", third)  # the same row unbroken is accepted
    with pytest.raises(ValueError, match="html_sha256"):
        replace(EDITION, html_sha256="")


def test_the_seeded_run_is_served_and_its_own_capex_is_45(world: _World) -> None:
    """Guards the sealed tests: a fault in their setup fails here, not silently as an xfail."""
    status, document, _ = world.client("owner").send("GET", world.page)
    assert status == 200, document
    sections = _Page(document).data("credit-snapshot-data")["model"]["sections"]
    cells = {row["id"]: row["cells"] for section in sections for row in section["rows"]}
    row_id, period_id = CAPEX.split(":")
    assert cells[row_id][period_id]["value"] == "45"
    assert world.revisions() == [world.private]


# --- Sealed: P2-14b, the revision API -------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="AE-4 awaits P2-14b")
def test_a_stale_tab_cannot_overwrite_the_saved_override(world: _World) -> None:
    tab_a, tab_b = world.client("owner"), world.client("owner")
    opened = tab_a.load(world.private.id)
    tab_b.load(world.private.id)
    assert (opened["version"], opened["analyst_state"]["manualOverrides"]) == (1, {})

    saved = tab_a.write(world.path, _edit(60))
    assert (saved["version"], saved["state"]) == (2, "draft")
    reloaded = world.client("owner").load(saved["id"])
    assert (reloaded["version"], reloaded["analyst_state"]) == (2, _state(60))

    kept = world.revisions()
    assert kept[-1].version == 2
    assert json.loads(kept[-1].analyst_state_json) == _state(60)
    _assert_refused(tab_b.send("POST", world.path, _edit(75)), 409, "version_conflict")
    late = tab_b.send("POST", f"{world.path}/publish", {"base_version": 1})
    _assert_refused(late, 409, "version_conflict")
    assert world.revisions() == kept


@pytest.mark.xfail(strict=True, reason="AE-4 awaits P2-14b")
def test_an_analyst_without_a_grant_here_is_forbidden(world: _World) -> None:
    writer, reader, outsider = (world.client(who) for who in ("writer", "reader", "outsider"))
    assert reader.load(world.private.id)["version"] == 1
    outsider.load(world.other.id)  # so only the missing grant can refuse this token
    for client in (reader, outsider):
        for path, body in (
            (world.path, _edit(99)),
            (f"{world.path}/publish", {"base_version": 1}),
        ):
            _assert_refused(client.send("POST", path, body), 403, "forbidden")
    denied = outsider.send("GET", world.path)
    _assert_refused(denied, 403, "forbidden")
    assert THESIS not in denied[1] and world.private.run_folder not in denied[1]
    assert world.revisions() == [world.private]

    writer.load(world.private.id)
    assert writer.write(world.path, _edit(60))["version"] == 2


@pytest.mark.xfail(strict=True, reason="AE-4 awaits P2-14b")
def test_publishing_freezes_edition_two_for_the_coverage_owner(world: _World) -> None:
    author = world.client("owner")
    edition = world.publish_override(author)
    stored = world.revisions()[-1]
    assert (edition["version"], edition["state"]) == (2, "published")
    assert (stored.version, stored.state) == (2, "published")
    assert edition["html_sha256"] == stored.html_sha256 != ""
    assert json.loads(stored.analyst_state_json) == _state(60)
    pinned = (stored.owner_id, stored.mnpi_label, stored.run_digest)
    assert pinned == (world.private.owner_id, "private", world.private.run_digest)
    house_view = world.rows(
        "SELECT r.id FROM deliv_revisions r JOIN coverage_owners c ON c.issuer_id = r.issuer_id "
        "AND c.owner_user_id = r.owner_id WHERE r.issuer_id = ? AND r.state = 'published'"
    )
    assert house_view == [{"id": stored.id}]

    author.load(edition["id"])
    frozen, path = world.revisions(), f"{SNAPSHOTS}/{edition['id']}"
    for target, body in (
        (path, _edit(75, base=2)),
        (f"{path}/publish", {"base_version": 2}),
    ):
        assert author.send("POST", target, body)[0] in (403, 409)
        assert world.revisions() == frozen


@pytest.mark.xfail(strict=True, reason="AE-4 awaits P2-14b")
def test_writes_need_this_sessions_token_and_a_same_origin_request(world: _World) -> None:
    author, writer = world.client("owner"), world.client("writer")
    author.load(world.private.id)
    writer.load(world.private.id)
    writes = ((world.path, _edit(60)), (f"{world.path}/publish", {"base_version": 1}))
    for changed in (*FORGERIES, {"X-CSRF-Token": writer.csrf}):
        for path, body in writes:
            assert author.send("POST", path, body, changed)[0] == 403, (path, changed)
    assert world.revisions() == [world.private]
    assert author.write(*writes[0])["version"] == 2


# --- Sealed: P2-19, the two HTML modes ------------------------------------------------------------


@pytest.mark.xfail(strict=True, reason="AE-4 awaits P2-19")
def test_the_authoring_shell_has_a_fresh_nonce_and_is_never_cached(world: _World) -> None:
    author = world.client("owner")
    deliverables.clear_cache()
    nonces: list[str] = []
    for _ in range(2):
        status, document, headers = author.send("GET", world.page)
        assert (status, headers["cache-control"]) == (200, "no-store")
        page = _Page(document)
        policy = _agreed_policy(headers, page)
        assert "'unsafe-inline'" not in " ".join(policy.values())
        assert policy["connect-src"] == "'self'"
        nonce = re.search(r"'nonce-([A-Za-z0-9+/_-]{22,}={0,2})'", policy["script-src"])
        assert nonce is not None
        scripts = [e.attrs for e in page.elements if e.tag == "script"]
        run = [attrs for attrs in scripts if attrs.get("type") != "application/json"]
        assert run and all(attrs.get("nonce") == nonce[1] for attrs in run)
        nonces.append(nonce[1])
    assert nonces[0] != nonces[1]
    cached = b"".join(deliverables._CACHE.values())
    assert not [text for text in (*nonces, THESIS) if text.encode("utf-8") in cached]


@pytest.mark.xfail(strict=True, reason="AE-4 awaits P2-19")
def test_the_download_is_offline_stamped_and_carries_verify(world: _World) -> None:
    author = world.client("owner")
    edition = world.publish_override(author)
    status, document, headers = author.send("GET", f"{world.page}?download=1")
    assert status == 200, document
    assert headers["content-disposition"].startswith("attachment")
    assert hashlib.sha256(document.encode("utf-8")).hexdigest() == edition["html_sha256"]

    page = _Page(document)
    policy = _agreed_policy(headers, page)
    assert policy["connect-src"] == "'none'"
    assert "nonce-" not in " ".join(policy.values())
    assert not [e for e in page.elements if "nonce" in e.attrs]
    for connected in ("/connected/", "X-CSRF-Token", author.csrf, author.token):
        assert connected not in document
    assert page.data("credit-snapshot-analyst") == {**_state(60), "initialMode": "reader"}

    _assert_stamp(page, world.revisions()[-1].created_at)
    _assert_verify_chrome(page)
    sources = [path for path in CLIENT.rglob("*.ts*") if ".test." not in path.name]
    texts = (document, *(path.read_text(encoding="utf-8") for path in sources))
    assert any("Modified copy" in text for text in texts)

    outsider = world.client("outsider")
    for address in (world.page, f"{world.page}?download=1"):
        assert THESIS not in outsider.send("GET", address)[1]
