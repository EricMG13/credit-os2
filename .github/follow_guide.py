"""Run the Work PC guide's CMD blocks against actual base and candidate releases."""
import asyncio
import json
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.windows_release_rehearsal import Evidence, Rehearsal, sha, tree

BASE = "b58fdcf7d07dc98874fba7ced1b8b8cd6e682355"
GUIDE = Path("docs/windows-release.md").read_text(encoding="utf-8")


def blocks(heading):
    section = re.search(rf"(?ms)^#+ {re.escape(heading)}\n(.*?)(?=^#|\Z)", GUIDE)[1]
    return re.findall(r"(?ms)^```bat\n(.*?)^```$", section)


def run_cmd(scratch, label, lines, values=None, reject=None, private=False):
    commands = []
    for line in lines.splitlines():
        if values and line.startswith('set "'):
            name = line.partition("=")[0][5:]
            if name in values:
                line = f'set "{name}={values[name]}"'
        if line:
            commands.extend((line, "if errorlevel 1 exit /b 1"))
    script = scratch / f"{label}.cmd"
    script.write_text("@echo off\nchcp 65001 >nul\n" + "\n".join(commands) + "\n", encoding="utf-8")
    if private:
        result = subprocess.run(
            [os.environ["ComSpec"], "/d", "/v:off", "/q", "/c", str(script)],
            creationflags=subprocess.CREATE_NEW_CONSOLE, timeout=120,
            env={k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"}},
        )
        assert result.returncode == 0, "admin invite failed"
        print(f"{label}: exit 0", flush=True)
        return ""
    result = subprocess.run(
        [os.environ["ComSpec"], "/d", "/v:off", "/q", "/c", str(script)],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=700,
        env={k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"}},
    )
    output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
    print(f"{label}: exit {result.returncode}", flush=True)
    if reject:
        assert result.returncode != 0 and reject in output, output[-4000:]
    else:
        assert result.returncode == 0, output[-4000:]
    return output


async def main():
    with TemporaryDirectory(prefix="co-cmd-", dir=os.environ["RUNNER_TEMP"]) as temp:
        scratch = Path(temp)
        appdata = Path(os.environ["LOCALAPPDATA"])
        home = appdata / "Credit OS"
        accounts = appdata / "Credit Accounts"
        workspace = appdata / "Credit Data"
        evidence = scratch / "evidence"
        evidence.mkdir()
        check = Rehearsal(Evidence(evidence), scratch, home)
        check.accounts, check.workspace = accounts, workspace
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        # Package the previous release using the retained release rehearsal's wheelhouse.
        print("Preparing the locked wheelhouse", flush=True)
        manifest = await check.wheels(revision)
        print("Packaging the approved base release", flush=True)
        previous = await check.package("previous", BASE, manifest)
        new_archive = Path("delivery/credit-os2-react.zip").resolve()
        print("Building the candidate with the guide commands", flush=True)
        run_cmd(scratch, "build", "\n".join(blocks("Build and approve a release")), {
            "REVISION": revision, "WHEELHOUSE": scratch / "wheels",
        })
        requirements = Path("requirements.txt").resolve()
        managed = appdata / "Credit OS Python"
        check.python = str(managed / "Scripts/python.exe")
        offline = blocks("Prepare the managed Python offline")[0]
        inputs = {
            "BASE": sys._base_executable, "WHEELHOUSE": scratch / "wheels",
            "REQUIREMENTS": requirements, "MANAGED": managed,
        }
        run_cmd(scratch, "requirements-rejected", offline, inputs | {
            "SETUP": scratch / "wrong requirements", "REQUIREMENTS_DIGEST": "0" * 64,
        }, reject="Requirements SHA-256 mismatch")
        assert not managed.exists()
        run_cmd(scratch, "offline", offline, inputs | {
            "SETUP": scratch / "approved requirements", "REQUIREMENTS_DIGEST": sha(requirements),
        })
        settings = blocks("Create the folders and settings")[0]
        inputs = {"PYTHON": check.python}
        run_cmd(scratch, "setup", settings, inputs)
        settings_json = json.loads((home / "settings.json").read_text(encoding="utf-8"))
        assert settings_json["copilot_preflight"] is False
        assert Path(settings_json["accounts_directory"]) == accounts
        verify = blocks("Check the approved ZIP")[0]
        prefix = f'set "PYTHON={check.python}"\nset "INSTALL={home}"\nset "ACCOUNTS={accounts}"\n'
        old = {"DELIVERED_ZIP": previous.archive, "DIGEST": previous.digest, "REVISION": BASE}
        run_cmd(scratch, "archive-rejected", prefix + verify, old | {
            "STAGE": scratch / "bad", "DIGEST": "0" * 64,
        }, reject="Check the approved ZIP digest and full revision.")
        assert not (home / "active-pair.json").exists()
        first = blocks("Extract and apply")[0]
        blocked = run_cmd(scratch, "extraction-blocked", prefix + 'set "ARCHIVE="\n' + first)
        assert "Complete the approved ZIP check first." in blocked
        assert not (home / "active-pair.json").exists()
        stage = scratch / "old"
        run_cmd(scratch, "install", prefix + verify + first, old | {"STAGE": stage})
        check.active(previous)
        admin_source, invite = blocks("Create an Admin and sign in")
        run_cmd(scratch, "admin", prefix + f'set "EXTRACTED={stage / "release"}"\n' + admin_source + invite, private=True)
        async with check.service():
            print("installed CMD launcher answered locally", flush=True)
        before = tree(accounts)
        find_release = blocks("Find the active release")[0]
        select_release, apply, rollback = find_release.splitlines()
        folder = check.active_pair()[0].name
        active = select_release + "\n" + apply.replace("ACTIVE_FOLDER", folder) + "\n" + rollback + "\n"
        update, go_back = blocks("Find the active release")[1:]
        run_cmd(scratch, "update", prefix + active + verify + update, {
            "STAGE": scratch / "new", "DELIVERED_ZIP": new_archive,
            "DIGEST": sha(new_archive), "REVISION": revision,
        })
        assert check.active_pair()[1]["source_revision"] == revision
        folder = check.active_pair()[0].name
        active = select_release + "\n" + apply.replace("ACTIVE_FOLDER", folder) + "\n" + rollback + "\n"
        run_cmd(scratch, "rollback", prefix + active + go_back)
        check.active(previous)
        assert tree(accounts) == before
        with sqlite3.connect(accounts / "accounts.db") as db:
            assert db.execute("SELECT email FROM accounts").fetchone() == ("first.last@example.com",)
        print(f"CMD install, startup, update and rollback passed for {revision}", flush=True)


asyncio.run(main())
