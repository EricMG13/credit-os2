"""SEC filings at run start: only the live application holds a desk (`react_frontend`); ruling
docs/rulings/2026-11-30-public-filings-at-run-start.md, rule 4.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from deploy_workflow.run_start import public_sources


def _page(folder: Path) -> Path:
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
        '<script src="./assets/app.js"></script></head><body></body></html>',
        encoding="utf-8",
    )
    (folder / "assets" / "app.js").write_text("void 0", encoding="utf-8")
    return folder


def test_only_the_live_application_holds_a_desk_for_filings(tmp_path):
    """Where Signal is hosted (live) the server holds a desk on the shared root; the read-only
    preview and synthetic mode hold none, so every filings route says why."""
    from react_frontend import make_server

    web = _page(tmp_path / "web")
    # The shared root's path is held short (at most 80 characters, inbox.layout).
    with tempfile.TemporaryDirectory(prefix="pf", dir="/tmp") as short:
        root = Path(short).resolve()
        with make_server(root / "live", web=web, environ={}) as live:
            assert isinstance(live.public, public_sources.Desk)
            assert live.public.root == root / "live"
        with make_server(root / "preview", web=web, read_only=True, environ={}) as preview:
            assert preview.public is None
        launcher = (sys.executable, "-c", "pass")
        with make_server(
            root / "synthetic", web=web, launcher=launcher, synthetic=True, environ={}
        ) as synthetic:
            assert synthetic.public is None
