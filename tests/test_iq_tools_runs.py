"""Task 28 acceptance examples: run_findings, run_figures, search_evidence and run_tools."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast

import pytest

import proof.iq_scripted_runtime as scripted
from deploy_workflow import update_library
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.store import issuer_groups, visual_catalogue
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, labels, runner, runtime
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat import Cite, Label, Labelled, Pin
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runner import ToolContext
from deploy_workflow.iq.spend import Sent, Spend
from deploy_workflow.iq.store import Store
from proof import iq_seed
from react_frontend import admission, iq_tools
from tests.library_fixtures import FINDING_ROW, make_run

NOW = datetime(2026, 12, 17, 10, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"
SYSTEM = "Answer from the pinned run evidence."
FIGURE_VALUE = "4.250"
FIGURE_SOURCE = "Q3 2025 10-Q p. 12"


def _coverage_table(value: str, basis: str, period: str = "LTM 2025-09-30") -> str:
    return (
        "\n### Coverage data\n\n| Field | Period | Value | Unit | Basis |\n"
        "| --- | --- | --- | --- | --- |\n"
        f"| gross leverage | {period} | {value} | x | {basis} |\n\n"
    )


COVERAGE_DATA_TABLE = _coverage_table(FIGURE_VALUE, FIGURE_SOURCE)


@dataclass(frozen=True)
class _RunSpec:
    folder: str
    issuer_id: str | None
    name: str
    as_of: str = iq_seed.SEPTEMBER
    case_kind: str | None = "public"
    cp1_finding: str = FINDING_ROW
    cp1_findings: str = ""
    cp1_extra: str = ""
    supplied: tuple[str, ...] = ()
    published_at: str | None = iq_seed.OCTOBER


def _make_deps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> iq_tools.ToolDeps:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path.resolve()
    accounts, files = root / "accounts", root / "files"
    for directory in (accounts, files):
        directory.mkdir(parents=True, exist_ok=True)
        directory.chmod(0o700)
    return iq_tools.ToolDeps(
        layout=Layout(root / "library"),
        accounts=accounts,
        watchlists=WatchlistStore(accounts),
        inputs=iq_store.Store(accounts),
        chats=ChatStore(accounts),
        files=files,
    )


def _tools(deps: iq_tools.ToolDeps) -> dict[str, runner.Tool]:
    listed = iq_tools.run_tools(deps)
    names = ["find_issuer", "run_findings", "run_figures", "search_evidence"]
    assert [tool.name for tool in listed] == names
    assert all(tool.inbound for tool in listed)
    return {tool.name: tool for tool in listed}


def _build_run_write(
    spec: _RunSpec,
    key: str,
    heading: str,
    real: tuple[dict[str, Any], dict[str, Any]],
    *,
    latest: bool,
) -> library_store.RunWrite:
    run = iq_seed._Run(
        spec.folder, spec.issuer_id, spec.name, spec.as_of, spec.published_at, spec.case_kind
    )
    base = iq_seed._write(run, key, heading, real, latest=latest)
    stamp = json.dumps(
        [spec.folder, spec.case_kind, spec.cp1_finding, spec.cp1_findings, *spec.supplied]
    )
    row = cast(
        library_store.RunRow,
        {**base.row, "delivery_sha256": hashlib.sha256(stamp.encode()).hexdigest()},
    )
    docs = update_library._evidence_documents(real[1]["run"])
    return library_store.RunWrite(row, base.payload, docs)


def _publish_specs(layout: Layout, specs: tuple[_RunSpec, ...]) -> dict[str, str]:
    with TemporaryDirectory() as name:
        scratch = Path(name).resolve()
        for spec in specs:
            make_run(
                scratch,
                spec.folder,
                issuer_id=f"t{spec.folder.lower()}",
                issuer_name=spec.name,
                as_of=spec.as_of,
                cp1_finding=spec.cp1_finding,
                cp1_findings=spec.cp1_findings,
                cp1_extra=spec.cp1_extra,
                supplied=spec.supplied,
            )
        assert not update_library.update_library(scratch).excluded
        real: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
        with closing(library_store.open_db(scratch / "library", read_only=True)) as db:
            for spec in specs:
                payload = library_store.get_run_payload(db, spec.folder)
                row = library_store.get_run_row(db, spec.folder)
                assert payload is not None and row is not None
                real[spec.folder] = json.loads(row["catalogue_json"]), payload
    groups, _ = issuer_groups({s.folder: (s.name, s.issuer_id) for s in specs})
    latest: dict[str, str] = {}
    for spec in specs:
        key = str(groups[spec.folder]["issuerKey"])
        latest[key] = max(latest.get(key, ""), spec.as_of)
    writes = tuple(
        _build_run_write(
            spec,
            str(groups[spec.folder]["issuerKey"]),
            str(groups[spec.folder]["issuerHeading"] or spec.name),
            real[spec.folder],
            latest=spec.as_of == latest[str(groups[spec.folder]["issuerKey"])],
        )
        for spec in specs
    )
    digests = update_library._build_digests(update_library._method_inputs(), visual_catalogue())
    meta = {
        **digests,
        "runs_digest": update_library._runs_digest(layout.engine),
        "case_kind_checked_by": digests["publisher_code_digest"],
    }
    directory = layout.engine / "library"
    directory.mkdir(parents=True, exist_ok=True)
    with closing(library_store.open_db(directory, create=True)) as db:
        library_store.rebuild_atomic(db, runs=writes, meta_updates=meta)
    return {write.row["folder"]: write.row["delivery_sha256"] for write in writes}


def _base_specs(
    *,
    p2_findings: str = COVERAGE_DATA_TABLE,
    p2_case_kind: str = "public",
    p2_supplied: tuple[str, ...] = ("p2_q3_2025_10q.pdf",),
) -> tuple[_RunSpec, ...]:
    p2_extra = "".join(f"- {name}\n" for name in p2_supplied)
    return (
        _RunSpec("P1", "XP", "Example P", as_of=iq_seed.JUNE, published_at=iq_seed.JULY),
        _RunSpec(
            "P2",
            "XP",
            "Example P",
            case_kind=p2_case_kind,
            cp1_findings=p2_findings,
            cp1_extra=p2_extra,
            supplied=p2_supplied,
        ),
        _RunSpec("Q1", "XQ", "Example Q", case_kind="private"),
        _RunSpec("N1", "XN", "Example N", case_kind=None),
        _RunSpec("U1", "XU", "Example U", case_kind="synthetic"),
    )


def _pin_ctx(pins: tuple[Pin, ...], *, label: Label = "public") -> ToolContext:
    return ToolContext(account_id=1, session_id="s1", label=label, pinned=pins)


class _RunnerRig:
    def __init__(self, deps: iq_tools.ToolDeps, scripts: dict[str, scripted.Script]) -> None:
        self.clients: list[scripted.ScriptedClient] = []
        inner = scripted.factory(lambda text: scripts.get(text, scripted.Script([])))

        def make(request: runtime.ClientRequest) -> scripted.ScriptedClient:
            self.clients.append(client := inner(request))
            return client

        Store(deps.accounts)
        self.store = ChatStore(deps.accounts)
        self.spend = Spend(call=lambda _model: Decimal("1.00"))
        self.waiters = chat.Waiters()
        self.host = runtime.Runtime(make, deps.accounts, {}, idle_s=600.0)
        self.runner = runner.Runner(
            self.store,
            self.host,
            self.spend,
            self.waiters,
            system=SYSTEM,
            clock=lambda: NOW,
            tools=iq_tools.run_tools(deps),
        )
        with self.store.write() as db:
            self.spend.set_budget(db, 1, Decimal("100.00"), MODEL, actor_id=7, now=NOW)

    def send_and_wait(self, question: str, pins: tuple[Pin, ...]) -> chat.Message:
        with self.store.write() as db:
            session = chat.new_session(db, 1, MODEL, context_bytes=self.runner.base_bytes, now=NOW)
            sent = self.spend.send(
                db,
                session,
                rev=session.rev,
                text=question,
                pins=pins,
                private_pick=False,
                accept_private=False,
                seat_tokens=None,
                now=NOW,
            )
        assert isinstance(sent, Sent)
        sid, mid = sent.answer.session_id, sent.answer.id
        self.runner.start(sid, mid)
        deadline = time.monotonic() + 10.0
        while True:
            seen = self.waiters.generation(sid)
            with self.store.read() as db:
                (found,) = [m for m in chat.transcript(db, sid) if m.id == mid]
            if found.state not in chat.RUNNING:
                return found
            assert time.monotonic() < deadline, "the message did not end"
            self.waiters.wait(sid, seen, 0.05)


def _run_p2_script(
    deps: iq_tools.ToolDeps, pin: Pin, question: str, delta: str
) -> tuple[chat.Message, chat.Session, scripted.ScriptedSession]:
    script = scripted.Script(
        [
            scripted.TurnStart("t1"),
            scripted.Call("c1", "run_figures", {"folder": "P2"}),
            scripted.Delta(delta),
            scripted.Idle(),
        ]
    )
    rig = _RunnerRig(deps, {question: script})
    try:
        done = rig.send_and_wait(question, (pin,))
        with rig.store.read() as db:
            session = chat.session(db, done.session_id)
    finally:
        rig.host.close()
    return done, session, rig.clients[0].sessions[0]


def test_1a_11_the_figure_is_the_runs_character_for_character(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    digests = _publish_specs(deps.layout, _base_specs())
    tools = _tools(deps)
    ctx = _pin_ctx((Pin("id:xp", "P2", digests["P2"], "public"),))

    fig_res = tools["run_figures"].run({"folder": "P2"}, ctx)
    assert fig_res.label == "public"
    for expected in (FIGURE_VALUE, FIGURE_SOURCE, "P2", iq_seed.SEPTEMBER):
        assert expected in fig_res.text
    payload = json.loads(fig_res.text)
    assert (payload["folder"], payload["asOf"], payload["digest"]) == (
        "P2",
        iq_seed.SEPTEMBER,
        digests["P2"],
    )
    assert len(payload["figures"]) == 1
    figure = payload["figures"][0]
    assert (figure["text"], figure["basis"], figure["module"]) == (
        FIGURE_VALUE,
        FIGURE_SOURCE,
        "CP-1",
    )
    assert (figure["group"], figure["label"]) == ("Coverage data", "gross leverage")
    assert (figure["period"], figure["unit"]) == ("LTM 2025-09-30", "x")
    assert "at" not in figure
    assert fig_res.cites == (Cite(FIGURE_SOURCE, "P2", iq_seed.SEPTEMBER),)

    ev_res = tools["search_evidence"].run({"folder": "P2"}, ctx)
    assert ev_res.label == "public"
    docs = json.loads(ev_res.text)["documents"]
    assert [d["documentName"] for d in docs] == ["p2_q3_2025_10q.pdf"]
    assert ev_res.cites == (Cite("p2_q3_2025_10q.pdf", "P2", iq_seed.SEPTEMBER),)

    base_deps = _make_deps(tmp_path / "base_only", monkeypatch)
    iq_seed.publish(base_deps.layout, "base")
    with closing(library_store.open_db(base_deps.layout.engine / "library", read_only=True)) as db:
        p2_row = library_store.get_run_row(db, "P2")
    assert p2_row is not None
    find_res = _tools(base_deps)["run_findings"].run(
        {"folder": "P2"}, _pin_ctx((Pin("id:xp", "P2", str(p2_row["delivery_sha256"]), "public"),))
    )
    assert find_res.label == "public"
    findings = json.loads(find_res.text)["findings"]
    assert findings and all("at" not in item for item in findings)
    assert len(find_res.cites) == len(findings)


def test_1a_11_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    digests = _publish_specs(deps.layout, _base_specs())
    pin = Pin("id:xp", "P2", digests["P2"], "public")
    done, _session, scripted_session = _run_p2_script(
        deps,
        pin,
        "What is P2's gross leverage?",
        f"Gross leverage is {FIGURE_VALUE} ({FIGURE_SOURCE}, P2).",
    )
    assert done.state == "complete" and FIGURE_VALUE in done.body
    assert done.cites == (Cite(FIGURE_SOURCE, "P2", iq_seed.SEPTEMBER),)
    answered = json.loads(scripted_session.answered["c1"])
    assert answered["figures"][0]["text"] == FIGURE_VALUE


def test_a_tool_reads_pinned_runs_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "base")
    iq_seed.hide(deps.layout, "N1")
    tools = _tools(deps)
    ctx = _pin_ctx((Pin("id:xp", "P2", "d" * 64, "public"),))
    for name in ("run_findings", "run_figures", "search_evidence"):
        for args in ({"folder": "P1"}, {"folder": "UNKNOWN"}, {"folder": "N1"}, {"folder": ""}, {}):
            assert tools[name].run(args, ctx) == Labelled(iq_tools.NOT_PINNED, "public", ())
        assert tools[name].run(cast(Any, "bad"), ctx) == Labelled(iq_tools.NOT_PINNED, "public", ())


def test_a_private_runs_result_is_labelled_private(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    digests = _publish_specs(deps.layout, _base_specs())
    tools = _tools(deps)
    pins = tuple(Pin(f"id:{f.lower()}", f, digests[f], "private") for f in ("Q1", "U1"))
    ctx = _pin_ctx(pins, label="private")
    for folder in ("Q1", "U1"):
        for name in ("run_findings", "run_figures", "search_evidence"):
            assert tools[name].run({"folder": folder}, ctx).label == "private"


def test_a_republish_between_pinning_and_release(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    old_pin = Pin("id:xp", "P2", _publish_specs(deps.layout, _base_specs())["P2"], "public")
    new_digest = _publish_specs(deps.layout, _base_specs(p2_case_kind="private"))["P2"]
    assert new_digest != old_pin.digest

    tools = _tools(deps)
    for name in ("run_findings", "run_figures", "search_evidence"):
        res = tools[name].run({"folder": "P2"}, _pin_ctx((old_pin,)))
        assert res.label == "private" and json.loads(res.text)["digest"] == new_digest

    done, session, scripted_session = _run_p2_script(deps, old_pin, "Check P2", "Never")
    assert (done.state, done.cause, session.label) == ("stopped", labels.LABEL_CAUSE, "public")
    assert "c1" not in scripted_session.answered


def test_a_same_folder_replacement_that_stays_public_is_released_with_the_new_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    old_pin = Pin("id:xp", "P2", _publish_specs(deps.layout, _base_specs())["P2"], "public")
    updated = COVERAGE_DATA_TABLE.replace(FIGURE_VALUE, "5.100")
    new_digest = _publish_specs(deps.layout, _base_specs(p2_findings=updated))["P2"]
    assert new_digest != old_pin.digest

    tools = _tools(deps)
    for name in ("run_findings", "run_figures", "search_evidence"):
        res = tools[name].run({"folder": "P2"}, _pin_ctx((old_pin,)))
        assert res.label == "public" and json.loads(res.text)["digest"] == new_digest

    done, _session, scripted_session = _run_p2_script(deps, old_pin, "Check P2", "Updated 5.100.")
    assert done.state == "complete"
    answered = json.loads(scripted_session.answered["c1"])
    assert (answered["digest"], answered["figures"][0]["text"]) == (new_digest, "5.100")


def test_a_hidden_run_is_not_pinned_any_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    digests = _publish_specs(deps.layout, _base_specs())
    tools = _tools(deps)
    ctx = _pin_ctx((Pin("id:xp", "P2", digests["P2"], "public"),))
    assert tools["run_figures"].run({"folder": "P2"}, ctx).label == "public"
    iq_seed.hide(deps.layout, "P2")
    for name in ("run_findings", "run_figures", "search_evidence"):
        assert tools[name].run({"folder": "P2"}, ctx) == Labelled(iq_tools.NOT_PINNED, "public", ())


def test_one_read_transaction_per_tool_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    digests = _publish_specs(deps.layout, _base_specs())
    tools = _tools(deps)
    ctx = _pin_ctx((Pin("id:xp", "P2", digests["P2"], "public"),))
    statements: list[str] = []
    opens: list[int] = []
    real_open = admission.open_library_ro

    def traced_open(target: Layout) -> sqlite3.Connection:
        opens.append(1)
        db = real_open(target)
        db.set_trace_callback(statements.append)
        return db

    with monkeypatch.context() as patch:
        patch.setattr(admission, "open_library_ro", traced_open)
        for name in ("run_findings", "run_figures", "search_evidence"):
            statements.clear()
            opens.clear()
            assert tools[name].run({"folder": "P2"}, ctx).label == "public"
            begins = [s for s in statements if s.strip().upper().startswith("BEGIN")]
            ends = [s for s in statements if s.strip().upper() in ("COMMIT", "ROLLBACK")]
            assert len(opens) == 1 and len(begins) == 1 and len(ends) == 1
            assert statements[0] == begins[0] and statements[-1] == ends[0]


def _doc_spec(
    folder: str, issuer_id: str, name: str, doc: str, *, case_kind: str = "public"
) -> _RunSpec:
    p1 = folder == "P1"
    return _RunSpec(
        folder,
        issuer_id,
        name,
        as_of=iq_seed.JUNE if p1 else iq_seed.SEPTEMBER,
        case_kind=case_kind,
        cp1_finding=f"| MARKER_{folder}_FINDING. | None assessed. | Low |",
        cp1_findings=_coverage_table(
            {"P1": "9.991", "P2": FIGURE_VALUE, "Q1": "8.882"}[folder],
            {"P1": "P1_BASIS", "P2": FIGURE_SOURCE, "Q1": "Q1_BASIS"}[folder],
            period="LTM 2025-06-30" if p1 else "LTM 2025-09-30",
        ),
        cp1_extra=f"- {doc}\n",
        supplied=(doc,),
        published_at=iq_seed.JULY if p1 else iq_seed.OCTOBER,
    )


def test_evidence_holds_no_facet_related_run_or_issuer_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    specs = (
        _doc_spec("P1", "XP", "Example P", "p1_filing.pdf"),
        _doc_spec("P2", "XP", "Example P", "p2_filing.pdf"),
        _doc_spec("Q1", "XQ", "Example Q", "q1_filing.pdf", case_kind="private"),
    )
    digests = _publish_specs(deps.layout, specs)
    ctx = _pin_ctx((Pin("id:xp", "P2", digests["P2"], "public"),))
    res = _tools(deps)["search_evidence"].run({"folder": "P2"}, ctx)
    assert res.label == "public"
    body = json.loads(res.text)
    assert set(body) == {"folder", "asOf", "digest", "documents"}
    for forbidden in ("facets", "P1", "Q1", "issuerKey", "issuerName", "Example P", "Example Q"):
        assert forbidden not in res.text
    assert "id:" not in res.text.casefold()
    assert [doc["documentName"] for doc in body["documents"]] == ["p2_filing.pdf"]
    assert body["documents"][0]["runFolder"] == "P2"


def test_no_result_holds_another_runs_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    specs = (
        _doc_spec("P1", "XP", "Example P", "p1_marker_doc.pdf"),
        _doc_spec("P2", "XP", "Example P", "p2_marker_doc.pdf"),
        _doc_spec("Q1", "XQ", "Example Q", "q1_marker_doc.pdf", case_kind="private"),
    )
    digests = _publish_specs(deps.layout, specs)
    tools = _tools(deps)
    ctx = _pin_ctx((Pin("id:xp", "P2", digests["P2"], "public"),))
    findings_res = tools["run_findings"].run({"folder": "P2"}, ctx)
    figures_res = tools["run_figures"].run({"folder": "P2"}, ctx)
    evidence_res = tools["search_evidence"].run({"folder": "P2"}, ctx)
    assert "MARKER_P2_FINDING" in findings_res.text
    assert FIGURE_VALUE in figures_res.text
    assert "p2_marker_doc.pdf" in evidence_res.text
    p1_markers = ("P1_BASIS", "MARKER_P1_FINDING", "9.991", "p1_marker_doc", "P1", "id:xp")
    q1_markers = ("Q1_BASIS", "MARKER_Q1_FINDING", "8.882", "q1_marker_doc", "Q1", "id:xq")
    for res in (findings_res, figures_res, evidence_res):
        cites_text = " ".join(f"{c.source} {c.run} {c.as_of}" for c in res.cites)
        for marker in (*p1_markers, *q1_markers):
            assert marker not in res.text and marker not in cites_text


def test_no_tool_opens_a_connection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    digests = _publish_specs(deps.layout, _base_specs())
    tools = _tools(deps)
    ctx = _pin_ctx((Pin("id:xp", "P2", digests["P2"], "public"),))

    def _forbid_socket(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("network forbidden")

    monkeypatch.setattr(socket, "socket", _forbid_socket)
    assert tools["find_issuer"].run({}, ctx).label == "public"
    assert tools["run_findings"].run({"folder": "P2"}, ctx).label == "public"
    assert FIGURE_VALUE in tools["run_figures"].run({"folder": "P2"}, ctx).text
    assert "p2_q3_2025_10q.pdf" in tools["search_evidence"].run({"folder": "P2"}, ctx).text


def test_search_evidence_query_never_matches_issuer_key_or_private_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    p1 = _RunSpec("P1", "SECRET42", "Alpha Confidential", as_of=iq_seed.JUNE, case_kind="private")
    p2_doc = "p2_q3_2025_10q.pdf"
    p2 = _RunSpec("P2", "SECRET42", "Example P", cp1_extra=f"- {p2_doc}\n", supplied=(p2_doc,))
    digests = _publish_specs(deps.layout, (p1, p2))
    tool = _tools(deps)["search_evidence"]
    ctx = _pin_ctx((Pin("id:secret42", "P2", digests["P2"], "public"),))
    for hidden in ("secret42", "alpha confidential"):
        res = tool.run({"folder": "P2", "query": hidden}, ctx)
        assert (res.label, json.loads(res.text)["documents"], res.cites) == ("public", [], ())
    bad = tool.run({"folder": "P2", "query": "a\x00b"}, ctx)
    assert bad.label == "public" and bad.cites == () and "invalid" in bad.text.casefold()
    hit = tool.run({"folder": "P2", "query": "p2_q3_2025"}, ctx)
    docs = json.loads(hit.text)["documents"]
    assert [d["documentName"] for d in docs] == [p2_doc]


def test_run_figures_preserves_adjusted_heading_direction_and_quote_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    digests = _publish_specs(deps.layout, _base_specs())
    field = {"module": "CP-1", "group": "Lev", "label": "Total debt / EBITDA", "kind": "number"}
    expected = {
        "heading": "Total debt / adjusted EBITDA",
        "direction": "Passes below",
        "quoteDate": "2025-09-30",
        "mappedFrom": "cp-1/leverage/total-debt-ebitda",
    }
    fact = {"period": "LTM 2025-09-30", "text": FIGURE_VALUE, "at": 4.25, "basis": FIGURE_SOURCE}
    fact |= {"line": 12, "output": "out-1", "sha256": "a" * 64, **expected}
    monkeypatch.setattr(iq_tools, "_extract_run_facts", lambda _row, _payload: [(field, fact)])
    ctx = _pin_ctx((Pin("id:xp", "P2", digests["P2"], "public"),))
    figure = json.loads(_tools(deps)["run_figures"].run({"folder": "P2"}, ctx).text)["figures"][0]
    assert {k: figure[k] for k in expected} == expected and "at" not in figure
