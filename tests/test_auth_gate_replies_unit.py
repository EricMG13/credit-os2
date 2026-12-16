"""The gate's own refusals, with the switch off (the only mode on this branch): a 303 says exactly
``Cache-Control: no-store``, and neither it nor a 401 carries a ``Referrer-Policy`` (a mutation
survivor of ``auth_gate.check``). A real localhost server and account store."""

import os
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

from test_auth_deny_by_default import Client

from react_frontend import make_server


def test_the_gate_refusals_say_no_store_and_no_referrer_policy(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
        "</head></html>",
        encoding="utf-8",
    )
    with (
        TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as root,
        make_server(
            Path(root), web=web, environ={}, sign_in=True, accounts_dir=tmp_path / "a"
        ) as server,
    ):
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            client = Client(server, None, host_name="localhost")
            page, data = client.send("/workspace", "GET"), client.send("/connected/reports", "GET")
        finally:
            server.shutdown()
            thread.join()
    assert (page[0], page[2]["Location"], page[2]["Cache-Control"]) == (303, "/sign-in", "no-store")
    assert data[0] == 401
    for headers in (page[2], data[2]):
        assert "referrer-policy" not in {name.lower() for name in headers}
