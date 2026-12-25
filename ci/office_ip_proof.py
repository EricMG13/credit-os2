"""Proof only: run the app on the runner's own IP address behind an encrypted front."""

from __future__ import annotations

import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from deploy_workflow.accounts import cli, store


def main() -> None:
    evidence = Path(sys.argv[1])
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))  # chooses the local address; sends nothing
        address = probe.getsockname()[0]
    work = Path(tempfile.mkdtemp())
    key, cert = work / "key.pem", work / "cert.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj",
         "/CN=proof", "-addext", f"subjectAltName=IP:{address}", "-keyout", key, "-out", cert],
        check=True, capture_output=True, env={**os.environ, "MSYS_NO_PATHCONV": "1"},
    )
    summary = {}
    for index, suffix in enumerate(("", ":8443")):
        origin, folder = f"https://{address}{suffix}", evidence / f"case-{index}"
        folder.mkdir(parents=True)
        accounts = Path(os.environ["LOCALAPPDATA"]) / f"proof-accounts-{index}"
        email = "admin@example.org"
        with closing(store.open_db(accounts)) as db:
            made = cli._invite_in(db, email, "Ana Lane", name_given=True, email_key=email)
            assert made is not None
        root = work / f"root{index}"
        root.mkdir()
        with (folder / "service.log").open("wb") as log:
            service = subprocess.Popen(
                [sys.executable, "-m", "react_frontend", "--root", str(root), "--port",
                 str(8765 + index), "--accounts-dir", str(accounts)],
                env={**os.environ, "CREDIT_OS_HTTPS_ORIGIN": origin, "PYTHONUNBUFFERED": "1"},
                stdout=subprocess.PIPE, stderr=log, text=True,
            )
            try:
                assert service.stdout is not None
                line = next(item for item in service.stdout if "://" in item).strip()
                assert re.fullmatch(re.escape(origin) + "/?", line), line.replace(address, "<ip>")
                done = subprocess.run(
                    ["node", str(Path(__file__).with_name("office-ip-proof.mjs")),
                     origin, str(8765 + index), str(key), str(cert), str(folder), email,
                     secrets.token_urlsafe(24)],
                    env={**os.environ, "PROOF_INVITE": made[1].code},
                    capture_output=True, text=True, check=False, timeout=240,
                )
                (folder / "browser.txt").write_text(done.stdout + done.stderr, encoding="utf-8")
                print(done.stdout + done.stderr)
                assert done.returncode == 0, "browser proof failed"
                summary[suffix or "443"] = json.loads(done.stdout)
            finally:
                service.kill()
                service.wait()
    (evidence / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
