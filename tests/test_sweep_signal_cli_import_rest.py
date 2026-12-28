"""SIGNAL-Q-002: `import` reports the older entries a pass left out."""

import contextlib
import io
from pathlib import Path

from deploy_workflow.signal.cli import main
from deploy_workflow.signal.store import open_db, propose_source, set_source_state


def _feed(count: int) -> bytes:
    items = "".join(
        f"<item><title>T{i}</title><link>https://e.example/u{i}</link>"
        f"<pubDate>Fri, 13 Nov 2026 09:{i % 60:02d}:00 +0000</pubDate></item>"
        for i in range(count)
    )
    return f"<rss version='2.0'><channel>{items}</channel></rss>".encode()


def test_import_of_more_entries_than_one_pass_takes_says_how_many_were_left(
    tmp_path: Path,
) -> None:
    db = open_db(tmp_path)
    sid = propose_source(db, "Big", "news", "https://big.example/f", "x")
    set_source_state(db, sid, "approved")
    db.close()
    feed = tmp_path / "big.xml"
    feed.write_bytes(_feed(700))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(["--root", str(tmp_path), "import", "--source", str(sid), str(feed)])
    assert code == 0
    text = out.getvalue()
    assert "imported 500 new" in text
    assert "200 older entries skipped" in text
    assert "run it again" in text
