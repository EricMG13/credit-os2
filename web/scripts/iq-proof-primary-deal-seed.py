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
        roots[state] = proof._copy(roots["P"], workspace / state)
        proof._alter(roots[state], state, "secondary")
    preview_root = proof._copy(roots["P"], workspace / "preview").root
    with ExitStack() as stack:
        urls = {}
        for case, layout in roots.items():
            server = stack.enter_context(
                make_server(layout.root, launcher=launcher_command(), synthetic=True, environ={})
            )
            Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            urls[case] = f"http://127.0.0.1:{server.server_address[1]}"
        preview = stack.enter_context(make_server(preview_root, read_only=True, environ={}))
        Thread(target=preview.serve_forever, daemon=True).start()
        stack.callback(preview.shutdown)
        urls["preview"] = f"http://127.0.0.1:{preview.server_address[1]}"
        print(json.dumps(urls), flush=True)
        if sys.stdin.buffer.read(1):
            with patch.object(analysis_projection, "RELEASE_PRIMARY_DEALS", True, create=True):
                print("ready", flush=True)
                sys.stdin.buffer.read(1)


if __name__ == "__main__":
    main()
