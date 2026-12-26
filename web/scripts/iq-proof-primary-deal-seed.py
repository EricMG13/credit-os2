"""Serve ordinary offline packages and change the proof decision in this process."""

import json
import sys
from contextlib import ExitStack, redirect_stdout
from importlib import import_module
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from deploy_workflow import analysis_projection
from deploy_workflow.inbox.layout import Layout
from proof import launcher_command
from react_frontend import make_server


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
    if len(sys.argv) == 3 and sys.argv[1] == "--preview":
        serve_preview(Path(sys.argv[2]))
    else:
        main()
