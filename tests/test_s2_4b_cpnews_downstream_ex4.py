"""EX-4 offline integration. Only the Copilot runtime's replies are scripted."""

from __future__ import annotations

import json
import os
import sys
from contextlib import ExitStack, closing
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from library_fixtures import make_run
from test_cp8_comparison import ALL_DIMENSIONS, RUN, answer
from test_cp_news_registration import ROOT
from test_cpos_signal_history_and_comparison import _sha
from test_cpos_signal_provenance_purge import _manifest, _md, _snapshot
from test_run_start_news_pack import AS_OF, ENT, P_IN, VE, _eml, _seed

from deploy_vii.registry import modules
from deploy_workflow import handoff_contract as hc
from deploy_workflow.changes import find_viable_priors
from deploy_workflow.credit_os.evidence import news_pack_evidence
from deploy_workflow.handoff_delivery import HandoffInput, comparison_files, with_receipt
from deploy_workflow.intel import news_pack as np
from deploy_workflow.model.copilot_adapter import CopilotAdapter, real_client
from deploy_workflow.model.handoff import HandoffExecutor
from deploy_workflow.owners import cpos, cpos_history, cpos_launch
from deploy_workflow.signal import store
from deploy_workflow.signal.feeds import Entry
from tests.model.test_copilot_adapter import SPEC, TOKEN

DOWNSTREAM = ("CP-2", "CP-2H", "CP-3C", "CP-5", "CP-6", "CP-8")
PORTAL = "https://www.creditsights.com/articles/42?docid=42"
LENDER = "Project Falcon lender-only memo"
AMENDMENT = "Project Falcon bilateral amendment draft"
SENDER = "sender@falcon.example"
SUBJECT = "Falcon lender distribution"
PRIVATE_MAIL = "private_note.eml"
CP_NEWS = ("CP-NEWS", "CP-2")
FINDINGS = ("The downgrade raises refinancing risk.", "Extensions ease refinancing risk.")
CAP = Decimal(30)
# A local stdio peer records the real SDK's Content-Length-framed JSON-RPC payloads.
RUNTIME = r"""
import json
import sys
from pathlib import Path
from uuid import UUID
counter = 0
model = scripts["model"]
def send(**packet):
    raw = json.dumps(dict(jsonrpc="2.0", **packet)).encode()
    sys.stdout.buffer.write(b"Content-Length: %d\r\n\r\n" % len(raw) + raw)
    sys.stdout.buffer.flush()
def event(kind, data):
    global counter
    counter += 1
    send(method="session.event", params={"sessionId": sid, "event": {
        "type": kind, "data": data, "id": str(UUID(int=counter)),
        "timestamp": "2026-12-01T10:00:00Z"}})
def turn(calls):
    for idx, (name, args) in enumerate(calls):
        call_id = str(counter) + "-" + str(idx)
        data = dict(toolCallId=call_id, toolName=name, arguments=args)
        event("tool.execution_start", data)
        event("external_tool.requested", dict(data, requestId=call_id, sessionId=sid))
    event("assistant.usage", dict(model=scripts["model"], inputTokens=100, outputTokens=20,
                                 numToolCalls=len(calls), finishReason="tool_calls",
                                 copilotUsage=dict(totalNanoAiu=123456)))
while header := sys.stdin.buffer.readline():
    length = int(header.split(b":", 1)[1])
    assert sys.stdin.buffer.readline() == b"\r\n"
    raw = sys.stdin.buffer.read(length)
    with Path(log_path).open("ab") as out:
        out.write(raw + b"\n")
    msg = json.loads(raw)
    ident, method, params = msg["id"], msg["method"], msg.get("params", {})
    if method == "connect":
        send(id=ident, result=dict(ok=True, protocolVersion=3, version="0.0.1"))
    elif method == "models.list":
        send(id=ident, result={"models": [dict(id=model, name=model, capabilities={},
                                               supportedReasoningEfforts=["medium"])]})
    elif method == "session.create":
        sid = params["sessionId"]
        send(id=ident, result=dict(sessionId=sid))
    elif method == "session.send":
        ctx = json.loads(params["prompt"])
        module = ctx["module_id"]
        send(id=ident, result=dict(messageId="m"))
        write = [("write_handoff", dict(markdown=scripts["answers"][module]))]
        calls = [("list_sources", {})] + [
            ("read_pages", dict(source_id=name, first=1, last=10)) for name in ctx["sources"]
        ] if module in scripts["read"] else []
        count = len(calls)
        turn(calls or write)
    elif method == "session.tools.handlePendingToolCall":
        send(id=ident, result=dict(success=True))
        count -= 1
        if count == 0:
            turn(write)
    elif method == "runtime.shutdown":
        send(id=ident, result={})
        break
    elif method in ("session.abort", "session.detach", "session.delete", "session.options.update"):
        send(id=ident, result=dict(success=True))
    else:
        send(id=ident, error=dict(code=-32601, message=method))
"""


def _json(value: object) -> bytes:
    return (json.dumps(value) + "\n").encode()


def _pin(path: Path, name: str, raw: bytes) -> HandoffInput:
    file = path / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(raw)
    return HandoffInput(path=name, sha256=_sha(raw))


@dataclass(frozen=True)
class Pack:
    raw: bytes
    email: bytes
    cite: str
    authority: hc.AdmittedSignalSet
    view: bytes
    as_of: date

    @property
    def handoff(self) -> bytes:
        finding = FINDINGS[self.authority.items[0].source_id - 1]
        ids = ("CP-0", "CP-1")
        rows = "".join(f"| {m} | Current handoff | `{_sha(_module_answer(m))}` |\n" for m in ids)
        return (
            f"## Request\n{ENT.canonical_name} · As-of: {self.as_of}\n\n## Sources\n"
            "| Source ID | Description | SHA-256 |\n|---|---|---|\n"
            f"| `news_pack_view.json` | Approved News Pack ({self.cite}) | {_sha(self.view)} |\n"
            f"{rows}\n## Findings\n### Bottom line\n{finding}\nBasis: {self.cite}.\n\n"
            "### Key findings\nThe assessment rests on a single vendor account.\n"
            f"Basis: {self.cite}.\n\n### Contrary evidence and what would change the view\n"
            "A filing confirming revised maturities would clarify the refinancing outlook.\n\n"
            "### Limitations\nThe assessment covers one approved news item.\n\n"
            "### Credit event timeline\n"
            "| Date | Pillar | Event | Direction | Corroboration | Source |\n"
            "|---|---|---|---|---|---|\n"
            f"| 2026-11-18 | Refinancing | {finding} | "
            f"{'Negative' if self.authority.items[0].source_id == 1 else 'Positive'} "
            f"| Single vendor | {self.cite} |\n\n"
            "### Events: Issuer news catalysts\n"
            "| Event date | Date precision | Published | Event | Status | "
            "Source | Credit relevance |\n|---|---|---|---|---|---|---|\n"
            f"| 2026-11-18 | day | 2026-11-18 | {finding} | Historical — Vendor report | "
            f"{self.cite} | Refinancing outlook |\n\n"
            "### Source coverage and gaps\n"
            "| Lane | Status | Admitted items | Notes |\n|---|---|---|---|\n"
            f"| Approved news pack | Reviewed | {self.cite} | Single vendor account. |\n"
            "| Public web search | Not supplied | None | No independent corroboration. |\n\n"
            "## Calculations\nNone.\n\n"
            "## Gaps\nIndependent corroboration is unavailable.\n\n## Next module\nCP-2.\n"
        ).encode()


@pytest.fixture
def store_root(tmp_path: Path) -> Path:
    root = tmp_path / "signal-root"
    policy = f"|{VE}|vendor-email://{{}}|approved|1|1|{P_IN}|"
    downgrade = "Northbridge ratings downgrade|Downgrade pressures refinancing."
    maturity = "Northbridge refinancing update|Lenders extend maturities."
    first = f"a{policy.format('creditsights.com')}{downgrade}|{PORTAL}"
    second = f"b{policy.format('spglobal.com')}{maturity}|{PORTAL}"
    _seed(root, [first, second])
    return root


def _pack(root: Path, source: int, *, body: str = LENDER, as_of: date = AS_OF) -> Pack:
    preview = np.preview_news_pack(root, ENT, as_of)
    selected = next(item for item in preview.items if item.source_id == source)
    email = _eml(fa=SENDER, subj=SUBJECT, body=body).replace(
        b"Tue, 01 Dec 2026", b"Mon, 30 Nov 2026"
    )
    omit = [item.id for item in preview.items if item.id != selected.id]
    local = [np.parse_run_local_email(email, filename=PRIVATE_MAIL)]
    raw = np.build_sealed_news_pack(preview, deselected_item_ids=omit, run_local_attachments=local)
    view = np.build_news_pack_model_view(raw, signal_root=root)
    admitted = view.admitted_signal
    assert [item.source_id for item in admitted.items] == [source]
    assert admitted.items[0].used_excerpt
    assert PORTAL.encode() in raw and body.encode() in raw
    return Pack(raw, email, f"news_pack:{selected.id}", admitted, view.view_bytes, as_of)


def _toggle(root: Path, column: str, value: int, source: int = 1) -> None:
    with closing(store.open_db(root)) as db:
        row = store.set_source_policy(db, source, **{column: bool(value)})
    assert row[column] == value


def _clean(*parts: str | bytes, source_ids=()) -> None:
    assert not any(np.is_news_pack_reserved(name) for name in source_ids)
    forbidden = [PRIVATE_MAIL, SENDER, SUBJECT, LENDER, AMENDMENT, PORTAL]
    forbidden += ["receipt notes marker", "receipt sources marker", "From:", "Subject:"]
    forbidden += ["display_only_url", "displayonlyurl", "run_local_email", np.NEWS_PACK_VIEW_SCHEMA]
    forbidden += [np.NEWS_PACK_FILENAME, np.NEWS_PACK_SEALED_NAME]
    for part in parts:
        data = part.encode() if isinstance(part, str) else part
        for token in forbidden:
            assert token.lower().encode() not in data.lower(), token


def _evidence(folder: Path, pack: Pack) -> None:
    issues: list[str] = []
    evidence = news_pack_evidence(folder, issues)
    assert not issues and evidence is not None
    link = evidence["links"][pack.cite]
    assert link["displayOnlyUrl"] == PORTAL and link["badge"] == "Vendor login"
    assert link["fetchEligible"] is False


@dataclass(frozen=True)
class Recording:
    root: Path

    def executor(
        self,
        out: Path,
        signal_root: Path | None,
        expected: dict[str, bytes],
        read: tuple[str, ...] = (),
    ) -> HandoffExecutor:
        inputs = self.root / f"transport-{out.name}"
        inputs.mkdir(exist_ok=True)
        answers = {k: v.decode() for k, v in expected.items()}
        scripts = {"model": SPEC.model, "read": read, "answers": answers}
        runtime = inputs / "runtime"
        wire = str(inputs / "wire.jsonl")
        runtime.write_text(f"#!{sys.executable}\n{scripts=!r}\nlog_path={wire!r}\n{RUNTIME}")
        runtime.chmod(0o700)

        def check(task: hc.HandoffTask, raw: bytes) -> tuple[str, ...]:
            if task.module_id in DOWNSTREAM:
                _clean(*task.sources.values(), source_ids=task.sources)
            if task.module_id == "CP-NEWS":
                plan = cpos.HandoffPlan.model_validate_json((out / "workflow.json").read_bytes())
                return cpos_launch.checker(plan.layout)(task, raw)
            return () if raw == expected[task.module_id] else ("Handoff differs from the fixture.",)

        return HandoffExecutor(
            out / "live",
            adapter=CopilotAdapter(
                SPEC,
                ROOT / "docs/rulings/2026-11-16-tdg-subset-copilot-sol.md",
                environ={"COPILOT_GITHUB_TOKEN": TOKEN, "COPILOT_CLI_PATH": str(runtime)},
                overall_s=10,
                idle_s=5,
                client_factory=lambda options: real_client(options),
            ),
            cap_usd=CAP,
            check=check,
            signal_authority_verifier=cpos.make_signal_authority_verifier(signal_root),
            max_turns=2,
        )

    def packets(self, out: Path) -> list[bytes]:
        wire = self.root / f"transport-{out.name}" / "wire.jsonl"
        return wire.read_bytes().splitlines() if wire.exists() else []


@pytest.fixture
def recording(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Recording:
    monkeypatch.chdir(tmp_path)
    return Recording(tmp_path)


def _sent_modules(packets: list[bytes]) -> list[str]:
    sends = (msg["params"] for msg in map(json.loads, packets) if msg["method"] == "session.send")
    return [json.loads(params["prompt"])["module_id"] for params in sends]


def _round_trip(recording: Recording, out: Path, module: str) -> tuple[dict, dict[str, str]]:
    packets = recording.packets(out)
    requests = [json.loads(raw) for raw in packets]
    sends = (msg["params"] for msg in requests if msg["method"] == "session.send")
    (send,) = (p for p in sends if json.loads(p["prompt"])["module_id"] == module)
    sid = send["sessionId"]
    pairs = zip(packets, requests, strict=True)
    traffic = [raw for raw, msg in pairs if msg.get("params", {}).get("sessionId") == sid]
    ctx, retained = json.loads(send["prompt"]), out / "live" / "modules" / sid
    turns = ((retained / f"{i}.request.json").read_bytes() for i in (0, 1))
    _clean(*traffic, *turns, source_ids=ctx["sources"])
    replies = map(json.loads, traffic)
    tools = (msg for msg in replies if msg["method"] == "session.tools.handlePendingToolCall")
    results = [msg["params"]["result"]["textResultForLlm"] for msg in tools]
    (listing,) = (result for result in results if not result.startswith("<<<SOURCE "))
    listings = [line.split(": sha256 ", 1) for line in listing.splitlines()]
    assert {name for name, _ in listings} == set(ctx["sources"])
    assert len(results) == len(ctx["sources"]) + 1
    bodies = {}
    for name, details in listings:
        (data,) = [result for result in results if result.startswith(f"<<<SOURCE id={name} ")]
        count = int(details.split()[2])
        assert data.count("<<<END>>>") == count
        assert all(f"page={page}>>>" in data for page in range(1, count + 1))
        bodies[name] = data
    return ctx, bodies


def _workflow(folder: Path, targets: tuple[str, ...], pack: Pack | None, *, custom=False):
    manifest = _manifest(folder, targets)
    raw = json.loads(manifest.read_bytes())
    run = raw["run"]
    run["run_id"], run["as_of"] = folder.name, (pack.as_of if pack else AS_OF).isoformat()
    run["issuer_id"], run["issuer_name"] = ENT.issuer_id, ENT.canonical_name
    run["pathway"] = "custom" if custom else "credit_snapshot"
    raw.update(execution="live-provider", provider_cap_usd=str(CAP))
    issuer = folder / "issuer"
    if pack is not None:
        _pin(issuer, "_news_pack.json", pack.raw)
        _pin(issuer, PRIVATE_MAIL, pack.email)
    issuer.mkdir(exist_ok=True)
    (folder / "s.txt").replace(issuer / "s.txt")
    pins, converted, ignored, _ = cpos_launch._issuer_files(issuer, manifest, folder)
    assert ignored == ((PRIVATE_MAIL,) if pack else ())
    for name, data in converted.items():
        _pin(folder, name, data)
    raw["sources"] = {name: pin.model_dump() for name, pin in pins.items()}
    manifest.write_bytes(_json(raw))
    return manifest


def _module_answer(module: str) -> bytes:
    return _md(f"{ENT.canonical_name} review for {module}.")


def _answers(manifest: Path, pack: Pack | None) -> dict[str, bytes]:
    selected = cpos.HandoffPlan.model_validate_json(manifest.read_bytes()).instructions
    return {m: pack.handoff if m == "CP-NEWS" and pack else _module_answer(m) for m in selected}


def _run(manifest, out, executor, *, run=cpos.run_handoffs, **kwargs):
    try:
        return run(manifest, out, execute=executor, check=executor.check, **kwargs)
    finally:
        executor.adapter.close()


@pytest.mark.parametrize("include_news", [True, False])
def test_downstream_registry_and_dispatch(tmp_path, store_root, recording, include_news):
    registry = {row.module_id: row.optional for row in modules()}
    assert all("CP-NEWS" in registry[module] for module in DOWNSTREAM)
    pack = _pack(store_root, 1)
    targets = (*(("CP-NEWS",) if include_news else ()), *DOWNSTREAM[:-1])
    manifest = _workflow(tmp_path / "run", targets, pack, custom=not include_news)
    out = manifest.parent
    executor = recording.executor(out, store_root, _answers(manifest, pack), read=DOWNSTREAM[:-1])
    assert _run(manifest, out, executor).is_file()
    for module in DOWNSTREAM[:-1]:
        ctx, pages = _round_trip(recording, out, module)
        assert "s.txt" in pages
        assert ("CP-NEWS" in ctx["handoffs"]) is include_news
        news = ctx["handoffs"].get("CP-NEWS", {})
        assert news.get("sha256") == (_sha(pack.handoff) if include_news else None)
        if module == "CP-2" and include_news:
            assert news["markdown"] == pack.handoff.decode()
    if include_news:
        _evidence(out, pack)


@pytest.mark.parametrize(
    ("permission", "reason"),
    [("ai_permitted", "signal_ai_revoked"), ("shared_excerpt_permitted", "signal_excerpt_revoked")],
)
def test_cp2_revocation_and_resume(tmp_path, store_root, recording, permission, reason):
    pack = _pack(store_root, 1)
    manifest = _workflow(tmp_path / "revoked", CP_NEWS, pack)
    out = manifest.parent
    expected = _answers(manifest, pack)
    request = json.loads(manifest.read_bytes())

    def revoke(task, raw):
        if task.module_id != "CP-NEWS":
            return
        (response,) = (out / "requests" / "CP-NEWS").rglob("1.response.md")
        assert response.read_bytes() == raw == pack.handoff
        pins = {"provenance_schema": "signal_authority/1"}
        for key, suffix in (("response", "md"), ("review", "json"), ("signal_authority", "json")):
            file = response.with_name(f"1.{key}.{suffix}")
            pins[key] = _pin(out, f"resume/{file.name}", file.read_bytes()).model_dump()
        origin = response.with_name("1.request.json")
        pins["origin_request"] = _pin(
            out, f"resume/{origin.name}", origin.read_bytes()
        ).model_dump()
        source_hashes = {name: ref["sha256"] for name, ref in request["sources"].items()}
        upstream = {name: _sha(data) for name, data in task.handoffs.items()}
        pins.update(source_hashes=source_hashes, upstream=upstream)
        request["retained_handoffs"] = {"CP-NEWS": {**pins.pop("response"), **pins}}
        _toggle(store_root, permission, 0)

    with pytest.raises(hc.SignalAuthorityRevoked, match=reason):
        _run(manifest, out, recording.executor(out, store_root, expected), on_handoff=revoke)
    packets = recording.packets(out)
    assert _sent_modules(packets)[-1] == "CP-NEWS" and "CP-2" not in _sent_modules(packets)
    manifest.write_bytes(_json(request))
    for restore in (False, True):
        if restore:
            _toggle(store_root, permission, 1)
        with pytest.raises(hc.SignalAuthorityRevoked, match=reason):
            _run(manifest, out, recording.executor(out, store_root, expected))
        assert recording.packets(out) == packets
        rebuilt = np.build_news_pack_model_view(pack.raw, signal_root=store_root)
        assert pack.authority.items[0] not in rebuilt.admitted_signal.items
        assert b"Downgrade pressures refinancing." not in rebuilt.view_bytes
    now = datetime.fromisoformat("2026-12-01T12:00:00+00:00")
    excerpt = "New excerpt."
    story = Entry("Northbridge", "", now, excerpt, None, "fresh", PORTAL, fetch_eligible=False)
    with closing(store.open_db(store_root)) as db:
        assert store.add_story(db, 1, story, now) == "new"
    fresh = _pack(store_root, 1)
    epoch = "ai_epoch" if permission == "ai_permitted" else "excerpt_epoch"
    assert getattr(pack.authority.items[0], epoch) == 1
    assert getattr(fresh.authority.items[0], epoch) == 2
    clean = _workflow(tmp_path / "clean", CP_NEWS, fresh)
    exe = recording.executor(clean.parent, store_root, _answers(clean, fresh))
    assert _run(clean, clean.parent, exe).is_file()
    (note,) = (clean.parent / "requests" / "CP-2").rglob("1.signal_authority.json")
    (item,) = hc.AdmittedSignalSet.from_bytes(note.read_bytes()).items
    assert item == fresh.authority.items[0] and item.used_excerpt and getattr(item, epoch) == 2


@pytest.mark.parametrize("case", ["eligible", "revoked", "without-news"])
def test_historical_cp8(tmp_path, store_root, recording, case):
    prior_date, targets = date(2026, 11, 30), ("CP-2",) if case == "without-news" else CP_NEWS
    prior_pack = _pack(store_root, 1, as_of=prior_date) if "CP-NEWS" in targets else None
    current_pack = _pack(store_root, 2) if prior_pack else None
    runs = tmp_path / "runs"
    issuer = {"issuer_id": ENT.issuer_id, "issuer_name": ENT.canonical_name}
    core = ("CP-0", "CP-1", "CP-2")
    if prior_pack:
        prior = runs / "prior"
        prior_manifest = _workflow(prior, targets, prior_pack)
        exe = recording.executor(prior, store_root, _answers(prior_manifest, prior_pack))
        assert _run(prior_manifest, prior, exe).is_file()
    else:
        prior = make_run(tmp_path, "prior", **issuer, as_of=prior_date.isoformat(), modules=core)
    frozen = _snapshot(prior)
    found, overflow = find_viable_priors(
        tmp_path,
        folder="current",
        **issuer,
        case_kind="public",
        pathway="credit_snapshot",
        as_of=AS_OF.isoformat(),
    )
    ((prior_run, handoffs),) = found
    assert prior_run.folder == "prior"
    if prior_pack:
        assert handoffs["CP-NEWS"] == prior_pack.handoff
    else:
        assert set(handoffs) == set(core)
    earlier = cpos_history.selected(found, overflow, "Pinned prior run")
    authority = prior_pack.authority if prior_pack else hc.AdmittedSignalSet()
    assert cpos_history.historical_signal_authority(runs, earlier.prior, earlier.runs) == authority
    current = runs / "current"
    manifest = _workflow(current, (*targets, "CP-8"), current_pack)
    request = json.loads(manifest.read_bytes())
    request["prior"] = earlier.prior.model_dump(mode="json")
    request["prior_runs"] = [pin.model_dump(mode="json") for pin in earlier.runs]
    pins = {n: _pin(current, n, data).model_dump() for n, data in earlier.handoffs.items()}
    request["sources"].update(pins)
    manifest.write_bytes(_json(request))
    exe = recording.executor(current, store_root, _answers(manifest, current_pack), read=("CP-8",))
    if case == "revoked":
        _toggle(store_root, "ai_permitted", 0)
        with pytest.raises(hc.SignalAuthorityRevoked, match="signal_ai_revoked"):
            _run(manifest, current, exe)
        assert recording.packets(current) == []
    else:
        assert _run(manifest, current, exe).is_file()
        ctx, pages = _round_trip(recording, current, "CP-8")
        if prior_pack and current_pack:
            assert prior_pack.handoff.decode() in pages["prior/CP-NEWS.md"]
            assert ctx["handoffs"]["CP-NEWS"]["markdown"] == current_pack.handoff.decode()
            _evidence(current, current_pack)
        else:
            assert "prior/CP-2.md" in pages
            assert "prior/CP-NEWS.md" not in pages and "CP-NEWS" not in ctx["handoffs"]
    assert _snapshot(prior) == frozen


def _bundle(folder, run, pack, *, missing=None):
    files = comparison_files(run, answer(ALL_DIMENSIONS), {})
    receipt = json.loads(files.pop("delivery.json"))
    if missing:
        files[missing] = pack.view if missing.endswith("news_pack_view.json") else pack.raw
    else:
        files["CP-NEWS.md"], files[PRIVATE_MAIL] = pack.handoff, pack.email
        for name in np.NEWS_PACK_RESERVED_NAMES:
            files[f"inputs/{name}"] = pack.view if name == np.NEWS_PACK_VIEW_NAME else pack.raw
        urls = {"Display_Only_Url": PORTAL, "displayOnlyUrl": PORTAL}
        files["trace.json"] = _json({"citation": pack.cite, **urls})
        files["portal-only.json"] = _json({"displayOnlyUrl": PORTAL, "story_id": "42"})
        receipt.update(notes="receipt notes marker", sources={"label": "receipt sources marker"})
        receipt["trace"] = {"item_kind": "run_local_email", "body": AMENDMENT}
        receipt["signal_authority_schema"] = "signal_authority/1"
        receipt["signal_authority"] = {**pack.authority.to_dict(), "notes": "LEAK_IN_AUTHORITY"}
        receipt["cp_forecast_published"] = {"notes": "nested forecast metadata"}
    bundled = with_receipt(files, receipt)
    for name, raw in bundled.items():
        _pin(folder, name, raw)
    return HandoffInput(path=f"{folder.name}/delivery.json", sha256=_sha(bundled["delivery.json"]))


@pytest.mark.skipif(os.open not in os.supports_dir_fd, reason="requires descriptor-relative open")
def test_comparison_bundle_directory_walk(tmp_path, store_root, monkeypatch):
    parent = tmp_path / "outer"
    spec = _bundle(parent / "inner", RUN, _pack(store_root, 1))
    spec = spec.model_copy(update={"path": f"outer/{spec.path}"})
    opened, real_open = [], os.open

    def traced_open(path, flags, *, dir_fd=None):
        opened.append((path, os.fstat(dir_fd).st_ino if dir_fd is not None else None))
        return real_open(path, flags, dir_fd=dir_fd)

    monkeypatch.setattr(os, "open", traced_open)
    monkeypatch.setattr(os, "supports_dir_fd", os.supports_dir_fd | {traced_open})
    cpos._comparison_bundle(tmp_path, spec)
    assert opened[:3] == [
        (tmp_path.resolve(), None),
        ("outer", tmp_path.stat().st_ino),
        ("inner", parent.stat().st_ino),
    ]


@pytest.mark.skipif(os.name == "nt", reason="POSIX requires descriptor-relative access")
@pytest.mark.parametrize("disabled", ["supports_fd", "supports_dir_fd"])
def test_comparison_bundle_refuses_posix_fallback(tmp_path, store_root, monkeypatch, disabled):
    spec = _bundle(tmp_path / "outer" / "inner", RUN, _pack(store_root, 1))
    spec = spec.model_copy(update={"path": f"outer/{spec.path}"})
    calls: list[str] = []
    real_open, real_listdir = os.open, os.listdir

    def traced_open(*args, **kwargs):
        calls.append("open")
        return real_open(*args, **kwargs)

    def traced_listdir(*args, **kwargs):
        calls.append("listdir")
        return real_listdir(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "open", traced_open)
        patch.setattr(os, "listdir", traced_listdir)
        disabled_open = {traced_open} if disabled != "supports_dir_fd" else set()
        disabled_listdir = {traced_listdir} if disabled != "supports_fd" else set()
        patch.setattr(os, "supports_dir_fd", (os.supports_dir_fd - {real_open}) | disabled_open)
        patch.setattr(os, "supports_fd", (os.supports_fd - {real_listdir}) | disabled_listdir)
        with pytest.raises(ValueError, match=r"^cp8_bundle_files:"):
            cpos._comparison_bundle(tmp_path, spec)
    assert calls == []


def test_comparison_directory_rejects_windows_intermediate_junction(tmp_path, monkeypatch):
    outer = tmp_path / "outer"
    (outer / "inner").mkdir(parents=True)
    listdir = Mock(return_value=[])
    monkeypatch.setattr(cpos, "os", SimpleNamespace(name="nt", listdir=listdir))
    monkeypatch.setattr(type(tmp_path), "is_junction", lambda path: path == outer)
    with ExitStack() as stack, pytest.raises(ValueError, match=r"^cp8_bundle_files:"):
        cpos._comparison_directory(tmp_path, Path("outer/inner"), stack)
    listdir.assert_not_called()


AUTHORITY_MISSING = (hc.SignalAuthorityRevoked, "signal_authority_missing")
COMPARISON_FAILURES = {
    "prior-revoked": (hc.SignalAuthorityRevoked, "signal_ai_revoked"),
    "current-revoked": (hc.SignalAuthorityRevoked, "signal_ai_revoked"),
    **dict.fromkeys(np.NEWS_PACK_RESERVED_NAMES, AUTHORITY_MISSING),
    **({"fifo-receipt": (ValueError, "cp8_bundle_files")} if hasattr(os, "mkfifo") else {}),
}


@pytest.mark.parametrize("case", [*COMPARISON_FAILURES, "eligible"])
def test_direct_comparison(tmp_path, store_root, recording, case):
    prior_day = date(2026, 11, 30)
    prior_pack = _pack(store_root, 1, as_of=prior_day, body=AMENDMENT)
    current_pack = _pack(store_root, 2, body=AMENDMENT)
    update = {
        "run_id": "current",
        "issuer_id": ENT.issuer_id,
        "issuer_name": ENT.canonical_name,
        "as_of": AS_OF,
        "requested_modules": ("CP-8",),
    }
    run = RUN.model_copy(update=update)
    prior_dir, current_dir = tmp_path / "prior", tmp_path / "current"
    prior_run = run.model_copy(update={"run_id": "prior", "as_of": prior_day})
    prior = _bundle(prior_dir, prior_run, prior_pack)
    missing = f"inputs/{case}" if case in np.NEWS_PACK_RESERVED_NAMES else None
    current = _bundle(current_dir, run, current_pack, missing=missing)
    if case == "fifo-receipt":
        fifo = current_dir / "delivery.json"
        fifo.unlink()
        os.mkfifo(fifo)
    frozen = _snapshot(prior_dir), _snapshot(current_dir)
    plan = cpos.ComparisonPlan(
        run=run.model_copy(update={"run_id": "comparison"}),
        prior=prior,
        current=current,
        instructions=_pin(tmp_path, "compare.md", b"Compare the two supplied deliveries.\n"),
        execution="live-provider",
        provider_cap_usd=CAP,
        max_attempts=1,
    )
    manifest = tmp_path / "compare.json"
    manifest.write_text(plan.model_dump_json())
    if case in ("prior-revoked", "current-revoked"):
        _toggle(store_root, "ai_permitted", 0, 1 if case == "prior-revoked" else 2)
    out = tmp_path / "comparison"
    exe = recording.executor(out, store_root, {"CP-8": answer(ALL_DIMENSIONS)}, read=("CP-8",))
    if case in COMPARISON_FAILURES:
        error, reason = COMPARISON_FAILURES[case]
        with pytest.raises(error, match=reason):
            _run(manifest, out, exe, run=cpos.run_comparison)
        assert recording.packets(out) == []
    else:
        receipt = _run(manifest, out, exe, run=cpos.run_comparison)
        _, pages = _round_trip(recording, out, "CP-8")
        for prefix, pack in (("prior", prior_pack), ("current", current_pack)):
            _check_comparison_pages(pages, prefix, pack)
        authority = prior_pack.authority.union(current_pack.authority)
        assert json.loads(receipt.read_bytes())["signal_authority"] == authority.to_dict()
    assert (_snapshot(prior_dir), _snapshot(current_dir)) == frozen


def _check_comparison_pages(pages, prefix, pack):
    assert pack.handoff.decode() in pages[f"{prefix}/CP-NEWS.md"]
    assert f"{prefix}/portal-only.json" not in pages
    assert pack.cite in pages[f"{prefix}/trace.json"]
    _, _, receipt_page = pages[f"{prefix}/delivery.json"].partition("\n")
    receipt = json.loads(receipt_page.removesuffix("\n<<<END>>>"))
    assert receipt["signal_authority"] == pack.authority.to_dict()
    fields = {"kind", "scope", "analytical_runtime_executed", "files"}
    assert set(receipt) == fields | {"signal_authority_schema", "signal_authority"}
    names = {name.removeprefix(f"{prefix}/") for name in pages if name.startswith(f"{prefix}/")}
    assert names - {"delivery.json"} == receipt["files"].keys()
