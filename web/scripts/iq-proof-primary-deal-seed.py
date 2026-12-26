"""Serve ordinary offline packages and change the proof decision in this process."""

import json
import os
import shutil
import sys
from contextlib import ExitStack, redirect_stdout
from decimal import Decimal
from importlib import import_module
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from deploy_vii.context import load_context
from deploy_workflow import analysis_projection, credit_os_chips, library_index, projection_market
from deploy_workflow.inbox.layout import Layout
from proof import launcher_command, serve
from react_frontend import make_server

FROZEN = Path(__file__).resolve().parents[2] / "proof" / "syn-k3"


def check_handoffs(folder: Path, case: str) -> None:
    from proof.launcher import canned_handoff

    completion = library_index.report_completion(folder)
    delivery = library_index.verified_delivery(folder, completion)
    run = delivery["manifest"]["run"]
    order = ["CP-0", "CP-1", "CP-1A", "CP-2", "CP-4", "CP-3", "CP-5"]
    if case == "N2":
        order = ["CP-0", "CP-1", "CP-1A", "CP-4", "CP-5"]
    pins = delivery["handoffs"]
    assert set(pins) == set(order)
    for module in order:
        pin = pins[module]
        request = library_index.sent_request(
            folder, module, pin["path"], library_index.run_identity(run)
        )
        upstream = request["handoffs"]
        assert set(upstream) <= set(order[: order.index(module)])
        assert all(digest == pins[name]["sha256"] for name, digest in upstream.items())
        request["handoffs"] = {
            name: {"sha256": upstream[name]} for name in order if name in upstream
        }
        assert projection_market.VALUATION_MARKET_FILENAME not in request["sources"]
        text = canned_handoff(request, f"{run['issuer_name']} as of {run['as_of']}.")
        assert library_index.sha256(text.encode()) == pin["sha256"]
        assert library_index.read_pinned(folder, pin["path"], pin["sha256"]) == text.encode()


def check_run(layout: Layout, case: str, folder: Path) -> dict[str, object]:
    _, workflow, run = library_index.workflow_run(folder)
    assert run["case_kind"] == "synthetic"
    calls = library_index.call_records(folder)
    assert calls
    for call in calls:
        assert call["reported_model"] == call["request_id"] == "synthetic"
        assert Decimal(call["settled_usd"]) == 0
    listing = library_index.admit_run(folder, layout.engine, library_index.current_method())
    assert listing["modules"]
    assert all(module["execution"] == "Synthetic test" for module in listing["modules"])
    sources = workflow["sources"]
    digest = sources["context"]["sha256"]
    context = load_context(library_index.read_pinned(folder, f"inputs/{digest}", digest))
    stage = "E" if case == "E" else "P"
    assert context == load_context((FROZEN / f"context-K3-{stage}.json").read_bytes())
    numbers = "02 11 12 13" if case == "E" else "01 02 03" if case == "N" else "01 02 03 04"
    names = {f"SYN-K3-{number}.txt" for number in numbers.split()}
    assert set(sources) == names | {"context"}
    for name in names:
        digest = sources[name]["sha256"]
        assert (
            library_index.read_pinned(folder, f"inputs/{digest}", digest)
            == (FROZEN / name).read_bytes()
        )
    market = workflow["valuation_market"]
    suffix = {"E": "15", "N": "05-no-talk"}.get(case, "05")
    assert (
        library_index.read_pinned(folder, market["path"], market["sha256"])
        == (FROZEN / f"SYN-K3-{suffix}").read_bytes()
    )
    check_handoffs(folder, case)
    delivery = library_index.verified_delivery(folder, library_index.report_completion(folder))
    inputs = analysis_projection.SealedInputs(folder, workflow, delivery, context)
    return analysis_projection.project_analysis(inputs, inputs.handoffs())


def serve_case(workspace: Path, case: str) -> None:
    work = workspace / f"K3-{case}"
    answers = work / "answers"
    answers.mkdir(parents=True)
    for source in FROZEN.glob("CP-*.md"):
        name = "CP-4-structural.md" if source.stem == "CP-4" else source.name
        shutil.copy(source, answers / name)
    edits = json.loads((FROZEN / "package-edits.json").read_bytes())
    overlay = work / "overlay.json"
    overlay.write_text(json.dumps(edits[f"K3-{case}"]), encoding="utf-8")
    os.environ["CREDIT_OS_PROOF_HANDOFFS"] = str(answers)
    os.environ["CREDIT_OS_PROOF_HANDOFF_OVERLAY"] = str(overlay)
    layout = Layout(work / "root")

    def release() -> None:
        folder = sys.stdin.readline().strip()
        if folder:
            analysis_projection.RELEASE_PRIMARY_DEALS = True
            result = {
                "sealed": check_run(layout, case, layout.runs / folder),
                "names": credit_os_chips.module_names("custom"),
            }
            print(json.dumps(result), flush=True)

    Thread(target=release, daemon=True).start()
    serve.main(["--root", str(layout.root)])


def main() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
    proof = import_module("test_primary_deal_release_hold")
    workspace = Path(sys.argv[1])
    with redirect_stdout(sys.stderr):
        roots: dict[str, Layout] = proof.packages(workspace, proof.CASES)
    for state in ("stored", "fallback", "bad_digest", "altered"):
        for claim in ("primary", "secondary", ""):
            name = f"{state}-{claim}"
            roots[name] = proof._copy(roots["P"], workspace / name)
            proof._alter(roots[name], state, claim)
            if state in {"stored", "fallback"}:
                legacy = proof._copy(roots[name], workspace / f"js-{name}")
                roots[f"legacy-{name}"] = legacy
                proof.library_store.db_path(legacy.engine / "library").unlink()
    roots["context"] = proof._copy(roots["P"], workspace / "context")
    proof._context_path(roots["context"]).unlink()
    roots["public-claim"] = proof._copy(roots["PUB"], workspace / "public-claim")
    proof._alter(roots["public-claim"], "public", "primary")
    with ExitStack() as stack:
        urls = {}
        for case, layout in roots.items():
            server = stack.enter_context(
                make_server(layout.root, launcher=launcher_command(), synthetic=True, environ={})
            )
            Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            urls[case] = f"http://127.0.0.1:{server.server_address[1]}"
        preview = proof._copy(roots["P"], workspace / "preview")
        urls["preview"] = str(preview.root)
        print(json.dumps(urls), flush=True)
        if sys.stdin.buffer.read(1):
            with patch.object(analysis_projection, "RELEASE_PRIMARY_DEALS", True, create=True):
                print("ready", flush=True)
                sys.stdin.buffer.read(1)


def serve_preview(root: Path) -> None:
    with make_server(root, read_only=True, environ={}) as server:
        print(f"http://127.0.0.1:{server.server_address[1]}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--k3":
        serve_case(Path(sys.argv[2]), sys.argv[3])
    elif len(sys.argv) == 3 and sys.argv[1] == "--preview":
        serve_preview(Path(sys.argv[2]))
    else:
        main()
