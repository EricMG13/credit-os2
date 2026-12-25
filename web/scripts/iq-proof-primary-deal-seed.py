"""Serve ordinary offline packages and change the proof decision in this process."""

import json
import sys
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from test_primary_deal_release_hold import CASES, _alter, _copy, packages

from deploy_workflow import analysis_projection
from proof import launcher_command
from react_frontend import make_server


def main() -> None:
    with redirect_stdout(sys.stderr):
        roots = packages(Path(sys.argv[1]), CASES)
    for state in ("stored", "fallback", "bad_digest", "altered"):
        roots[state] = _copy(roots["P"], Path(sys.argv[1]) / state)
        _alter(roots[state], state, "secondary")
    with ExitStack() as stack:
        urls = {}
        for case, layout in roots.items():
            server = stack.enter_context(
                make_server(layout.root, launcher=launcher_command(), synthetic=True, environ={})
            )
            Thread(target=server.serve_forever, daemon=True).start()
            stack.callback(server.shutdown)
            urls[case] = f"http://127.0.0.1:{server.server_address[1]}"
        preview = stack.enter_context(make_server(roots["P"].root, read_only=True, environ={}))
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
