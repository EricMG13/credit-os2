"""EX-4 offline integration. Only the Copilot runtime's replies are scripted."""

from __future__ import annotations

import json
import sys
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from test_cp8_comparison import ALL_DIMENSIONS, answer
from test_cp_news_registration import ROOT
from test_cpos_signal_history_and_comparison import _sha
from test_cpos_signal_provenance_purge import _manifest, _md, _snapshot
from test_run_start_news_pack import AS_OF, ENT, P_IN, VE, _eml, _seed

from deploy_vii.contracts import Run
from deploy_workflow import handoff_contract as hc
from deploy_workflow.changes import find_viable_priors
from deploy_workflow.credit_os.evidence import news_pack_evidence
from deploy_workflow.handoff_delivery import HandoffInput, comparison_files, with_receipt
from deploy_workflow.intel import news_pack as np
from deploy_workflow.model.copilot_adapter import CopilotAdapter, real_client
from deploy_workflow.model.handoff import HandoffExecutor
from deploy_workflow.owners import cpos, cpos_history, cpos_launch
from deploy_workflow.signal import store
from tests.model.test_copilot_adapter import SPEC, TOKEN

DOWNSTREAM = ("CP-2", "CP-2H", "CP-3C", "CP-5", "CP-6", "CP-8")
PORTAL = "https://www.creditsights.com/articles/42?docid=42"
LENDER = "Project Falcon lender-only memo"
AMENDMENT = "Project Falcon bilateral amendment draft"
SENDER = "sender@falcon.example"
SUBJECT = "Falcon lender distribution"
FINDINGS = (
    "The ratings downgrade raises refinancing risk.",
    "Maturity extensions ease refinancing risk.",
)
CAP = Decimal(30)
RULING = ROOT / "docs/rulings/2026-11-16-tdg-subset-copilot-sol.md"

# A local stdio peer records the real SDK's Content-Length-framed JSON-RPC payloads.
# It scripts replies only. SDK serialization, tool dispatch/results, and acceptance run in Python.
RUNTIME = r"""
import json
import sys
from pathlib import Path
from uuid import UUID

scripts = json.loads(Path(sys.argv[1]).read_text())
log = Path(sys.argv[2])
counter = 0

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
    with log.open("ab") as out:
        out.write(raw + b"\n")
    msg = json.loads(raw)
    ident = msg["id"]
    method, params = msg["method"], msg.get("params", {})
    if method == "connect":
        send(id=ident, result=dict(ok=True, protocolVersion=3, version="0.0.1"))
    elif method == "models.list":
        model = scripts["model"]
        send(id=ident, result={"models": [dict(id=model, name=model, capabilities={},
                                               supportedReasoningEfforts=["medium"])]})
    elif method == "session.create":
        sid = params["sessionId"]
        send(id=ident, result=dict(sessionId=sid))
    elif method == "session.send":
        ctx = json.loads(params["prompt"])
        module = ctx["module_id"]
        count = 0
        send(id=ident, result=dict(messageId="m"))
        if module in scripts["read"]:
            calls = [("list_sources", {})] + [
                ("read_pages", dict(source_id=name, first=1, last=10))
                for name in ctx["sources"]]
            count = len(calls)
            turn(calls)
        else:
            turn([("write_handoff", dict(markdown=scripts["answers"][module]))])
    elif method == "session.tools.handlePendingToolCall":
        send(id=ident, result=dict(success=True))
        count -= 1
        if count == 0:
            turn([("write_handoff", dict(markdown=scripts["answers"][module]))])
    elif method == "session.options.update":
        send(id=ident, result=dict(success=True))
    elif method == "runtime.shutdown":
        send(id=ident, result={})
        break
    elif method in ("session.abort", "session.detach", "session.delete"):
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

    @property
    def handoff(self) -> bytes:
        return _md(f"{FINDINGS[self.authority.items[0].source_id - 1]}\n\nBasis: {self.cite}.")


@pytest.fixture
def store_root(tmp_path: Path) -> Path:
    root = tmp_path / "signal-root"
    _seed(
        root,
        [
            (
                f"a|{VE}|vendor-email://creditsights.com|approved|1|1|{P_IN}"
                f"|Northbridge ratings downgrade|Downgrade pressures refinancing.|{PORTAL}"
            ),
            (
                f"b|{VE}|vendor-email://spglobal.com|approved|1|1|{P_IN}"
                f"|Northbridge refinancing update|Lenders extend maturities.|{PORTAL}"
            ),
        ],
    )
    return root


def _pack(root: Path, source: int, *, body: str = LENDER, as_of: date = AS_OF) -> Pack:
    preview = np.preview_news_pack(root, ENT, as_of)
    selected = next(item for item in preview.items if item.source_id == source)
    email = _eml(fa=SENDER, subj=SUBJECT, body=body)
    raw = np.build_sealed_news_pack(
        preview,
        deselected_item_ids=[item.id for item in preview.items if item.id != selected.id],
        run_local_attachments=[np.parse_run_local_email(email, filename="private.eml")],
    )
    admitted = np.build_news_pack_model_view(raw, signal_root=root).admitted_signal
    assert [item.source_id for item in admitted.items] == [source]
    assert admitted.items[0].used_excerpt
    assert PORTAL.encode() in raw and body.encode() in raw
    return Pack(raw, email, f"news_pack:{selected.id}", admitted)


def _toggle(root: Path, column: str, value: int, source: int = 1) -> None:
    with closing(store.open_db(root)) as db:
        row = store.set_source_policy(db, source, **{column: bool(value)})
    assert row[column] == value


def _clean(*parts: str | bytes) -> None:
    forbidden = (
        *np.NEWS_PACK_RESERVED_NAMES,
        "display_only_url",
        "displayOnlyUrl",
        "private.eml",
        "private.json",
        "run_local_email",
        "From:",
        "Subject:",
        SENDER,
        SUBJECT,
        LENDER,
        AMENDMENT,
        PORTAL,
    )
    for part in parts:
        data = part.encode() if isinstance(part, str) else part
        for token in forbidden:
            assert token.encode() not in data, token


def _evidence(folder: Path, pack: Pack) -> dict:
    issues: list[str] = []
    evidence = news_pack_evidence(folder, issues)
    assert not issues and evidence is not None
    link = evidence["links"][pack.cite]
    assert (link["displayOnlyUrl"], link["badge"], link["fetchEligible"]) == (
        PORTAL,
        "Vendor login",
        False,
    )
    return evidence


class Recording:
    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.root = root
        monkeypatch.chdir(root)

    def executor(
        self,
        out: Path,
        signal_root: Path | None,
        expected: dict[str, bytes],
        *,
        read: tuple[str, ...] = (),
        observe=None,
    ) -> HandoffExecutor:
        inputs = self.root / out.name
        inputs.mkdir(exist_ok=True)
        script = inputs / "scripts.json"
        answers = {k: v.decode() for k, v in expected.items()}
        script.write_bytes(_json({"model": SPEC.model, "read": read, "answers": answers}))
        runtime = inputs / "runtime"
        runtime.write_text(
            f"#!{sys.executable}\nimport sys\nsys.argv[1:1] = "
            f"{[str(script), str(inputs / 'wire.jsonl')]!r}\n{RUNTIME}"
        )
        runtime.chmod(0o700)

        def check(task: hc.HandoffTask, raw: bytes) -> tuple[str, ...]:
            if observe is not None:
                observe(task)
            return () if raw == expected[task.module_id] else ("Handoff differs from the fixture.",)

        return HandoffExecutor(
            out / "live",
            adapter=CopilotAdapter(
                SPEC,
                RULING,
                environ={"COPILOT_GITHUB_TOKEN": TOKEN, "COPILOT_CLI_PATH": str(runtime)},
                overall_s=10,
                idle_s=5,
                client_factory=lambda options: real_client(
                    replace(options, runtime=str(runtime), token=TOKEN)
                ),
            ),
            cap_usd=CAP,
            check=check,
            signal_authority_verifier=cpos.make_signal_authority_verifier(signal_root),
            max_turns=2,
        )

    def packets(self, out: Path) -> list[bytes]:
        wire = self.root / out.name / "wire.jsonl"
        return wire.read_bytes().splitlines() if wire.exists() else []


@pytest.fixture
def recording(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Recording:
    root = tmp_path / "transport"
    root.mkdir()
    return Recording(root, monkeypatch)


def _sent_modules(packets: list[bytes]) -> list[str]:
    return [
        json.loads(msg["params"]["prompt"])["module_id"]
        for msg in map(json.loads, packets)
        if msg["method"] == "session.send"
    ]


def _round_trip(recording: Recording, out: Path, module: str) -> tuple[dict, dict[str, str]]:
    packets = recording.packets(out)
    requests = [json.loads(raw) for raw in packets]
    send = next(
        msg["params"]
        for msg in requests
        if msg["method"] == "session.send"
        and json.loads(msg["params"]["prompt"])["module_id"] == module
    )
    sid = send["sessionId"]
    traffic = [
        raw
        for raw, msg in zip(packets, requests, strict=True)
        if msg.get("params", {}).get("sessionId") == sid
    ]
    assert traffic
    turns = sorted((out / "live" / "modules" / sid).glob("[01].request.json"))
    assert [turn.name for turn in turns] == ["0.request.json", "1.request.json"]
    _clean(*traffic, *(turn.read_bytes() for turn in turns))
    ctx = json.loads(send["prompt"])
    results = [
        msg["params"]["result"]["textResultForLlm"]
        for msg in map(json.loads, traffic)
        if msg["method"] == "session.tools.handlePendingToolCall"
    ]
    (listing,) = [result for result in results if not result.startswith("<<<SOURCE ")]
    listings = [line.split(": sha256 ", 1) for line in listing.splitlines()]
    assert {name for name, _ in listings} == set(ctx["sources"])
    pages = {name: int(details.split()[2]) for name, details in listings}
    assert len(results) == len(pages) + 1
    bodies = {}
    for name, count in pages.items():
        data = next(result for result in results if result.startswith(f"<<<SOURCE id={name} "))
        assert data.count("<<<END>>>") == count
        for page in range(1, count + 1):
            assert f"page={page}>>>" in data
        bodies[name] = data
    return ctx, bodies


def _workflow(folder: Path, targets: tuple[str, ...], pack: Pack, *, as_of=AS_OF, custom=False):
    manifest = _manifest(folder, targets)
    raw = json.loads(manifest.read_bytes())
    raw["run"].update(
        run_id=folder.name,
        as_of=as_of.isoformat(),
        issuer_id=ENT.issuer_id,
        issuer_name=ENT.canonical_name,
        pathway="custom" if custom else "credit_snapshot",
    )
    raw.update(execution="live-provider", provider_cap_usd=str(CAP))
    issuer = folder / "issuer"
    _pin(issuer, "_news_pack.json", pack.raw)
    _pin(issuer, "private.eml", pack.email)
    (folder / "s.txt").replace(issuer / "s.txt")
    pins, converted, ignored, _ = cpos_launch._issuer_files(issuer, manifest, folder)
    assert ignored == ("private.eml",)
    for name, data in converted.items():
        _pin(folder, name, data)
    raw["sources"] = {name: pin.model_dump() for name, pin in pins.items()}
    manifest.write_bytes(_json(raw))
    return manifest


def _answers(manifest: Path, pack: Pack) -> dict[str, bytes]:
    return {
        module: pack.handoff
        if module == "CP-NEWS"
        else _md(f"{ENT.canonical_name} review for {module}.")
        for module in cpos.HandoffPlan.model_validate_json(manifest.read_bytes()).instructions
    }


def _run(manifest: Path, out: Path, executor: HandoffExecutor, **kwargs) -> Path:
    try:
        return cpos.run_handoffs(manifest, out, execute=executor, check=executor.check, **kwargs)
    finally:
        executor.adapter.close()


@pytest.mark.parametrize("include_news", [True, False])
def test_downstream_registry_and_dispatch(tmp_path, store_root, recording, include_news):
    methodology = json.loads((ROOT / "src/deploy_vii/methodology.json").read_bytes())
    for module in DOWNSTREAM:
        assert (
            "CP-NEWS" in next(row for row in methodology if row["module_id"] == module)["optional"]
        )
    pack = _pack(store_root, 1)
    targets = (*(("CP-NEWS",) if include_news else ()), *DOWNSTREAM[:-1])
    manifest = _workflow(tmp_path / "run", targets, pack, custom=not include_news)
    out = manifest.parent
    observed = {}

    def observe(task):
        if task.module_id in DOWNSTREAM:
            _clean(*task.sources, *task.sources.values())
            observed[task.module_id] = task.handoffs.get("CP-NEWS")

    executor = recording.executor(
        out, store_root, _answers(manifest, pack), read=("CP-2",), observe=observe
    )
    assert _run(manifest, out, executor).is_file()
    assert observed == dict.fromkeys(DOWNSTREAM[:-1], pack.handoff if include_news else None)
    ctx, pages = _round_trip(recording, out, "CP-2")
    assert "s.txt" in pages
    if include_news:
        assert ctx["handoffs"]["CP-NEWS"]["markdown"] == pack.handoff.decode()
        _evidence(out, pack)
    else:
        assert "CP-NEWS" not in ctx["handoffs"]


@pytest.mark.parametrize(
    ("permission", "reason"),
    [("ai_permitted", "signal_ai_revoked"), ("shared_excerpt_permitted", "signal_excerpt_revoked")],
)
def test_cp2_revocation_and_resume(tmp_path, store_root, recording, permission, reason):
    pack = _pack(store_root, 1)
    manifest = _workflow(tmp_path / "revoked", ("CP-NEWS", "CP-2"), pack)
    out = manifest.parent
    expected = _answers(manifest, pack)
    request = json.loads(manifest.read_bytes())

    def revoke(task, raw):
        if task.module_id == "CP-NEWS":
            assert raw == pack.handoff
            (response,) = (out / "requests" / "CP-NEWS").rglob("1.response.md")
            assert response.read_bytes() == raw
            pins = {
                key: _pin(out, f"resume/{file}", (response.parent / file).read_bytes())
                for key, file in (
                    ("response", response.name),
                    ("review", "1.review.json"),
                    ("signal_authority", "1.signal_authority.json"),
                )
            }
            request["retained_handoffs"] = {
                "CP-NEWS": cpos.RetainedHandoff(
                    **pins.pop("response").model_dump(),
                    **pins,
                    provenance_schema="signal_authority/1",
                    source_hashes={name: ref["sha256"] for name, ref in request["sources"].items()},
                    upstream={name: _sha(data) for name, data in task.handoffs.items()},
                ).model_dump()
            }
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

    clean_pack = _pack(store_root, 2)
    clean = _workflow(tmp_path / "clean", ("CP-NEWS", "CP-2"), clean_pack)
    exe = recording.executor(clean.parent, store_root, _answers(clean, clean_pack))
    assert _run(clean, clean.parent, exe).is_file()
    assert _sent_modules(recording.packets(clean.parent))[-1] == "CP-2"


@pytest.mark.parametrize("revoke_prior", [False, True])
def test_historical_cp8(tmp_path, store_root, recording, revoke_prior):
    prior_date = date(2026, 11, 30)
    prior_pack = _pack(store_root, 1, as_of=prior_date)
    current_pack = _pack(store_root, 2)
    runs = tmp_path / "runs"
    prior = runs / "prior"
    prior_manifest = _workflow(prior, ("CP-NEWS", "CP-2"), prior_pack, as_of=prior_date)
    exe = recording.executor(prior, store_root, _answers(prior_manifest, prior_pack))
    assert _run(prior_manifest, prior, exe).is_file()
    _evidence(prior, prior_pack)
    frozen = _snapshot(prior)

    found, overflow = find_viable_priors(
        tmp_path,
        folder="current",
        issuer_id=ENT.issuer_id,
        issuer_name=ENT.canonical_name,
        case_kind="public",
        pathway="credit_snapshot",
        as_of=AS_OF.isoformat(),
    )
    (selected,) = found
    assert selected[0].folder == "prior" and selected[1]["CP-NEWS"] == prior_pack.handoff
    earlier = cpos_history.selected(found, overflow, "Pinned prior run")
    assert cpos_history.historical_signal_authority(runs, earlier.prior, earlier.runs) == (
        prior_pack.authority
    )
    current = runs / "current"
    manifest = _workflow(current, ("CP-NEWS", "CP-2", "CP-8"), current_pack)
    request = json.loads(manifest.read_bytes())
    request["prior"] = earlier.prior.model_dump(mode="json")
    request["prior_runs"] = [pin.model_dump(mode="json") for pin in earlier.runs]
    request["sources"].update(
        {name: _pin(current, name, raw).model_dump() for name, raw in earlier.handoffs.items()}
    )
    manifest.write_bytes(_json(request))
    expected = _answers(manifest, current_pack)

    def observe(task):
        if task.module_id == "CP-8":
            _clean(*task.sources, *task.sources.values())
            assert task.sources["prior/CP-NEWS.md"] == prior_pack.handoff
            assert task.handoffs["CP-NEWS"] == current_pack.handoff

    exe = recording.executor(current, store_root, expected, read=("CP-8",), observe=observe)
    if revoke_prior:
        _toggle(store_root, "ai_permitted", 0)
        with pytest.raises(hc.SignalAuthorityRevoked, match="signal_ai_revoked"):
            _run(manifest, current, exe)
        assert recording.packets(current) == []
    else:
        assert _run(manifest, current, exe).is_file()
        ctx, pages = _round_trip(recording, current, "CP-8")
        assert prior_pack.handoff.decode() in pages["prior/CP-NEWS.md"]
        assert ctx["handoffs"]["CP-NEWS"]["markdown"] == current_pack.handoff.decode()
        _evidence(current, current_pack)
    assert _snapshot(prior) == frozen
    _evidence(prior, prior_pack)


def _bundle(folder, run, pack, *, missing=False, mixed=False):
    files = comparison_files(run, answer(ALL_DIMENSIONS), {})
    receipt = json.loads(files.pop("delivery.json"))
    receipt.pop("files")
    if not missing:
        receipt.update(
            signal_authority_schema="signal_authority/1",
            signal_authority=(hc.AdmittedSignalSet() if mixed else pack.authority).to_dict(),
        )
    files["inputs/news_pack_sealed.json"] = pack.raw
    if not missing:
        files["CP-NEWS.md"] = pack.handoff
        files["inputs/_news_pack.json"] = pack.raw
    sealed_name = "inputs/news_pack_sealed.json"
    _pin(folder, sealed_name, files[sealed_name])
    files["trace.json"] = _json({"newsPack": _evidence(folder, pack), "display_only_url": PORTAL})
    files["portal-only.json"] = _json({"displayOnlyUrl": PORTAL, "story_id": "42"})
    files["private.eml"] = pack.email
    files["private.json"] = _json({"mail": [{"item_kind": "run_local_email", "body": AMENDMENT}]})
    for name, raw in with_receipt(files, receipt).items():
        _pin(folder, name, raw)
    return HandoffInput(
        path=f"{folder.name}/delivery.json", sha256=_sha((folder / "delivery.json").read_bytes())
    )


COMPARISON_FAILURES = {
    "prior-revoked": (hc.SignalAuthorityRevoked, "signal_ai_revoked"),
    "current-revoked": (hc.SignalAuthorityRevoked, "signal_ai_revoked"),
    "no-verifier": (hc.SignalAuthorityRevoked, "signal_authority_verifier_missing"),
    "missing-nested-seal": (hc.SignalAuthorityRevoked, "signal_authority_missing"),
    "mixed": (ValueError, "cp8_case_kind"),
}


@pytest.mark.parametrize("case", [*COMPARISON_FAILURES, "eligible"])
def test_direct_comparison(tmp_path, store_root, recording, case):
    prior_day = date(2026, 11, 30)
    prior_pack = _pack(store_root, 1, as_of=prior_day, body=AMENDMENT)
    current_pack = _pack(store_root, 2, body=AMENDMENT)
    run = Run(
        run_id="current",
        issuer_id=ENT.issuer_id,
        issuer_name=ENT.canonical_name,
        as_of=AS_OF,
        case_kind="public",
        pathway="credit_snapshot",
        requested_modules=("CP-8",),
    )
    prior_run = run.model_copy(
        update={
            "run_id": "prior",
            "as_of": prior_day,
            "case_kind": "private" if case == "mixed" else "public",
        }
    )
    prior_dir, current_dir = tmp_path / "prior", tmp_path / "current"
    prior = _bundle(prior_dir, prior_run, prior_pack, mixed=case == "mixed")
    current = _bundle(
        current_dir, run, current_pack, missing=case == "missing-nested-seal", mixed=case == "mixed"
    )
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
    expected = answer(ALL_DIMENSIONS)
    exe = recording.executor(
        out, None if case == "no-verifier" else store_root, {"CP-8": expected}, read=("CP-8",)
    )
    try:
        if case in COMPARISON_FAILURES:
            error, reason = COMPARISON_FAILURES[case]
            with pytest.raises(error, match=reason):
                cpos.run_comparison(manifest, out, execute=exe, check=exe.check)
            assert recording.packets(out) == []
        else:
            receipt = cpos.run_comparison(manifest, out, execute=exe, check=exe.check)
            ctx, pages = _round_trip(recording, out, "CP-8")
            for prefix, pack in (("prior", prior_pack), ("current", current_pack)):
                assert pack.handoff.decode() in pages[f"{prefix}/CP-NEWS.md"]
                assert f"{prefix}/portal-only.json" not in pages
                assert pack.cite in pages[f"{prefix}/trace.json"]
                _, _, receipt_page = pages[f"{prefix}/delivery.json"].partition("\n")
                inventory = json.loads(receipt_page.removesuffix("\n<<<END>>>"))["files"]
                assert {f"{prefix}/{name}" for name in inventory} == {
                    name for name in pages if name.startswith(f"{prefix}/")
                } - {f"{prefix}/delivery.json"}
            rec = json.loads(receipt.read_bytes())
            assert rec["signal_authority_schema"] == "signal_authority/1"
            assert (
                rec["signal_authority"]
                == prior_pack.authority.union(current_pack.authority).to_dict()
            )
            assert rec["files"]["CP-8.md"] == _sha(expected)
            assert {
                p.name: _sha(p.read_bytes()) for p in receipt.parent.iterdir() if p != receipt
            } == (rec["files"])
            assert set(ctx["sources"]) == set(pages)
    finally:
        exe.adapter.close()
    assert (_snapshot(prior_dir), _snapshot(current_dir)) == frozen
    _evidence(prior_dir, prior_pack)
    _evidence(current_dir, current_pack)
