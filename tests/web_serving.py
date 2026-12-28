"""Plain helpers the auth/front-page gate tests call from thin local fixtures."""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from react_frontend import Server, make_server


def write_web_folder(folder: Path) -> Path:
    """A one-page build under `folder`: index.html (strict CSP) loading assets/app.js."""
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
        '<script src="./assets/app.js"></script></head><body></body></html>',
        encoding="utf-8",
    )
    (folder / "assets" / "app.js").write_text("void 0", encoding="utf-8")
    return folder


def short_root() -> Iterator[Path]:
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as name:  # a short path
        yield Path(name)


@contextmanager
def serving(root: Path, web: Path, **options: Any) -> Iterator[Server]:
    with make_server(root, web=web, environ={}, **options) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
