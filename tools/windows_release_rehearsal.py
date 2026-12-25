"""Rehearse A1, A2, A3, the A6 service and rollback cases, and A7 on Windows.

The rehearsal leaves A4 to tests/test_windows_entry.py, A5 to the OCR tests,
and the other A6 cases to tests/test_windows_update.py.
"""

import asyncio
import ctypes
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import sys
import tomllib
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, closing, contextmanager
from dataclasses import dataclass
from http.client import HTTPConnection
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

Command = tuple[str, ...]
ROOT = Path(__file__).resolve().parents[1]
PORT = 8765
START = "Start Credit OS.cmd"
LAUNCH = ("cmd.exe", "/d", "/c", "call", START)
ACTIVATED = "Release activated."
ALREADY_ACTIVE = "Already active."
BAD_ARCHIVE = "The release archive failed verification. Obtain the approved archive again."
BUSY = "Credit OS or a run is still open. Let the run finish, then close Credit OS."
WATCHER = "A workflow service still holds the workspace. Close it first."
ADMIN, READER = "ana@example.org", "reader@example.org"
EARLY_EXIT = "Service exited before the rehearsal requested shutdown."

PRESS_CTRL_C = """\
import ctypes, sys, time
kernel = ctypes.windll.kernel32
kernel.FreeConsole()
if not kernel.AttachConsole(int(sys.argv[1])):
    raise OSError("Cannot attach to the service console")
kernel.SetConsoleCtrlHandler(None, True)
if not kernel.GenerateConsoleCtrlEvent(0, 0):
    raise OSError("Cannot send Ctrl+C")
time.sleep(1)
"""
PROBE = """\
import socket, sys
try:
    socket.create_connection((sys.argv[1], 443), timeout=5).close()
except (TimeoutError, PermissionError) as error:
    print(type(error).__name__, error.winerror if hasattr(error, "winerror") else None)
    sys.exit(3)
"""
# Use the account functions because the first Admin command only shows its code in a console.
INVITES = """\
import json, sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "src"))
from deploy_workflow.accounts import cli, invites, store
folder, admin, reader = sys.argv[1:]
with closing(store.open_db(Path(folder))) as db:
    made = cli._invite_in(db, admin, "Ana Lane", name_given=True, email_key=admin)
    if made is None:
        raise RuntimeError("First Admin invite refused")
    _, invite = invites.create_account(
        db, name="Rae Reader", email=reader, profile_type="reader", now=datetime.now(UTC)
    )
    print(json.dumps([made[1].code, invite.code]))
"""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def choose_revisions(event: str, previous: str, new: str, pair_file: Path) -> tuple[str, str]:
    if event == "workflow_dispatch":
        pair = [previous.strip(), new.strip()]
    elif pair_file.exists():
        pair = [line.strip() for line in pair_file.read_text(encoding="utf-8-sig").splitlines()]
    else:
        pair = ["HEAD^1", "HEAD"]
    if len(pair) != 2 or any(len(ref.splitlines()) != 1 for ref in pair):
        raise ValueError("Supply two nonempty revision lines, previous first.")
    return pair[0], pair[1]


class Evidence:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.rows: list[dict[str, object]] = []
        self.secrets: list[str] = []
        self.step = ""

    def redact(self, value: str) -> str:
        for secret in sorted(filter(None, self.secrets), key=len, reverse=True):
            value = value.replace(secret, "[redacted]")
        return value

    @contextmanager
    def record(self, label: str, command: Command = ()) -> Iterator[dict[str, object]]:
        parent = self.step
        if not command:
            self.step = label
        step = f"{parent} / {label}" if parent else label
        row: dict[str, object] = {"step": step, "command": command, "exit_code": None}
        self.rows.append(row)
        start = monotonic()
        try:
            yield row
        except Exception as error:
            row["failure_type"] = type(error).__name__
            row["failure"] = str(error) or type(error).__name__
            raise
        else:
            if row["exit_code"] is None:
                row["exit_code"] = 0
        finally:
            self.step = parent
            row["seconds"] = round(monotonic() - start, 3)
            payload = self.redact(json.dumps(self.rows, indent=2, ensure_ascii=False))
            (self.folder / "rehearsal.json").write_text(payload + "\n", encoding="utf-8")


def sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tree(root: Path) -> dict[str, str]:
    files = (path for path in root.rglob("*") if path.is_file())
    return {path.relative_to(root).as_posix(): sha(path) for path in files}


def listening() -> bool:
    with closing(HTTPConnection("127.0.0.1", PORT, timeout=1)) as client:
        try:
            client.request("GET", "/auth/me", headers={"Host": f"localhost:{PORT}"})
            with client.getresponse() as response:
                return response.status == 200
        except (ConnectionError, TimeoutError):
            return False


@dataclass(frozen=True)
class Release:
    archive: Path
    extracted: Path
    revision: str
    digest: str
    files: dict[str, str]

    def apply_args(self) -> Command:
        return "apply", str(self.archive), self.digest, self.revision


class Rehearsal:
    def __init__(self, evidence: Evidence, scratch: Path, home: Path) -> None:
        self.evidence, self.scratch, self.home = evidence, scratch, home
        self.workspace, self.accounts = scratch / "w", home / "accounts"
        self.env = scratch / "Python é"
        self.python = str(self.env / "Scripts/python.exe")
        self.npm = shutil.which("npm.cmd") or "npm.cmd"
        self.invites: list[str] = []
        self.passcodes = [token_urlsafe(24), token_urlsafe(24)]
        evidence.secrets.extend(self.passcodes)
        self.versions = {"Python": sys.version.split()[0]}
        self.candidates = {label: {"revision": "", "sha256": ""} for label in ("previous", "new")}
        self.rollback = {"result": "Not reached"}

    @asynccontextmanager
    async def process(
        self, command: Command, cwd: Path, console: bool = False, env: dict[str, str] | None = None
    ) -> AsyncIterator[tuple[asyncio.subprocess.Process, dict[str, object]]]:
        label = "Service" if console else Path(command[0]).name
        with self.evidence.record(label, command) as row:
            row["cwd"] = str(cwd)
            pipe = asyncio.subprocess.PIPE
            child = await asyncio.create_subprocess_exec(
                *command,
                cwd=cwd,
                env=env,
                creationflags=0x10 if console else 0,
                stdin=pipe,
                stdout=pipe,
                stderr=asyncio.subprocess.STDOUT if console else pipe,
            )
            row["pid"] = child.pid
            try:
                yield child, row
            finally:
                if child.returncode is None:
                    args = ("taskkill.exe", "/PID", str(child.pid), "/T", "/F")
                    killer = await asyncio.create_subprocess_exec(*args)
                    await asyncio.wait_for(killer.wait(), 15)
                    await asyncio.wait_for(child.wait(), 15)

    async def run(
        self,
        *command: str,
        cwd: Path = ROOT,
        data: bytes | None = None,
        expected: int = 0,
        seconds: int = 120,
        private: bool = False,
    ) -> str:
        async with self.process(command, cwd) as (child, row):
            stdout, stderr = await asyncio.wait_for(child.communicate(data), seconds)
            output = stdout.decode("utf-8", errors="replace").strip()
            errors = stderr.decode("utf-8", errors="replace").strip()
            row["exit_code"] = child.returncode
            if not private:
                row.update(stdout=output, stderr=errors)
            require(child.returncode == expected, f"{command[0]} returned {child.returncode}")
            return errors if expected else output

    async def wheels(self, revision: str) -> Path:
        from tools.windows_runtime import derive_requirements

        project, wheelhouse = self.scratch / "lock", self.scratch / "wheels"
        project.mkdir()
        wheelhouse.mkdir()
        for name in ("pyproject.toml", "uv.lock"):
            content = await self.run("git", "show", f"{revision}:{name}", private=True)
            (project / name).write_text(content + "\n", encoding="utf-8")
        lock = tomllib.loads((project / "uv.lock").read_text(encoding="utf-8"))
        metadata = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
        wheels = (wheel for pkg in lock["package"] for wheel in pkg.get("wheels", []))
        urls = {wheel["hash"]: wheel["url"] for wheel in wheels}
        curl = ("curl.exe", "--fail", "--proto", "=https", "--max-time", "90")
        for pkg in derive_requirements(metadata, lock).packages.values():
            url = urls[f"sha256:{pkg.sha256}"]
            await self.run(*curl, "--output", str(wheelhouse / pkg.wheel), url)
        runtime = (sys.executable, "-m", "tools.windows_runtime", "--project", str(project))
        requirements, manifest = self.scratch / "requirements.txt", self.scratch / "runtime.json"
        for path, args in (
            (requirements, ("--requirements",)),
            (manifest, ("--wheelhouse", str(wheelhouse))),
        ):
            content = await self.run(*runtime, *args, private=True)
            path.write_text(content + "\n", encoding="utf-8", newline="\n")
        await self.run(sys.executable, "-m", "venv", "--without-pip", str(self.env))
        pip = ("uv", "pip", "install", "--python", self.python, "--offline", "--no-index")
        flags = ("--no-deps", "--link-mode", "copy", "--require-hashes", "--find-links")
        await self.run(*pip, *flags, str(wheelhouse), "-r", str(requirements))
        return manifest

    async def package(self, label: str, revision: str, manifest: Path) -> Release:
        archive = self.scratch / f"{label}.zip"
        command = (sys.executable, "-m", "tools.package_react_windows")
        args = ("--revision", revision, "--output", str(archive), "--runtime-manifest")
        await self.run(*command, *args, str(manifest), seconds=480)
        extracted = archive.with_suffix("")
        with ZipFile(archive) as bundle:
            files = {
                name: hashlib.sha256(bundle.read(name)).hexdigest() for name in bundle.namelist()
            }
            bundle.extractall(extracted)
        digest = sha(archive)
        self.candidates[label]["sha256"] = digest
        return Release(archive, extracted, revision, digest, files)

    async def prepare(self) -> tuple[Release, Release]:
        for label, exe in (("Git", "git"), ("uv", "uv"), ("Node", "node"), ("npm", self.npm)):
            self.versions[label] = await self.run(exe, "--version")
        event = os.environ["GITHUB_EVENT_NAME"]
        inputs = [os.environ.get(f"REHEARSAL_{label}", "") for label in ("PREVIOUS", "NEW")]
        refs = choose_revisions(event, inputs[0], inputs[1], ROOT / ".github/windows-rehearsal.txt")
        command = ("git", "rev-parse", "--verify", "--end-of-options")
        previous, new = [await self.run(*command, f"{ref}^{{commit}}") for ref in refs]
        require(previous != new, "The revisions must resolve to different commits.")
        self.candidates["previous"]["revision"] = previous
        self.candidates["new"]["revision"] = new
        await self.run(self.npm, "ci", "--no-audit", "--no-fund", cwd=ROOT / "web")
        manifest = await self.wheels(new)
        old = await self.package("previous", previous, manifest)
        return old, await self.package("new", new, manifest)

    async def powershell(self, script: str) -> None:
        command = ("powershell.exe", "-NoProfile", "-NonInteractive", "-Command")
        await self.run(*command, "$ErrorActionPreference='Stop'\n" + script)

    @asynccontextmanager
    async def offline(self) -> AsyncIterator[None]:
        group = f"CreditOS-rehearsal-{uuid4().hex}"
        try:
            with self.evidence.record("A1 Verify the managed Python offline boundary"):
                python = (self.python, "-I", "-B", "-c")
                base = await self.run(*python, "import sys\nprint(sys._base_executable)")
                probe = (*python, PROBE, socket.gethostbyname("files.pythonhosted.org"))
                await self.run(*probe)
                for index, exe in enumerate(dict.fromkeys((self.python, base))):
                    quoted = exe.replace("'", "''")
                    await self.powershell(
                        f"New-NetFirewallRule -Name '{group}-{index}' -DisplayName '{group}' "
                        f"-Group '{group}' -Direction Outbound -Action Block -Program '{quoted}'"
                    )
                await self.run(*probe, expected=3)
            yield
        finally:
            with self.evidence.record("A1 Remove the managed Python firewall rules"):
                select = f"Get-NetFirewallRule | Where-Object Group -eq '{group}'"
                await self.powershell(f"{select} | Remove-NetFirewallRule")

    def active_pair(self) -> tuple[Path, dict[str, object]]:
        from windows.bootstrap import read_pair

        pair = read_pair(self.home)
        return self.home / "releases" / str(pair["release_folder"]), pair

    async def update(
        self, args: Command, result: tuple[int, str] = (0, ACTIVATED), first: Path | None = None
    ) -> None:
        snapshot = self.installed() if result != (0, ACTIVATED) else None
        root = self.active_pair()[0] if first is None else first
        command = (self.python, "-I", "-B", str(root / "windows/update.py"))
        code, message = result
        text = await self.run(*command, "--home", str(self.home), *args, expected=code)
        require(text == message, message)
        if snapshot is not None:
            require(self.installed() == snapshot, "The updater changed files without activating.")

    def active(self, release: Release) -> None:
        root, pair = self.active_pair()
        require(pair["source_revision"] == release.revision, "Active revision differs.")
        require(pair["archive_sha256"] == release.digest, "Active archive digest differs.")
        require(tree(root) == release.files, "Active files differ from the archive.")

    async def install(self, old: Release) -> None:
        workspace, accounts = self.workspace, self.accounts
        workspace.mkdir()
        accounts.mkdir()
        settings: dict[str, object] = {"version": 1, "port": PORT}
        settings.update(workspace_root=str(workspace), accounts_directory=str(accounts))
        (self.home / "settings.json").write_text(json.dumps(settings) + "\n", encoding="utf-8")
        (self.home / "python-path.txt").write_text(self.python + "\n", encoding="utf-8")
        await self.update(old.apply_args(), first=old.extracted)
        self.active(old)
        command = (self.python, "-I", "-B", "-c", INVITES, str(accounts), ADMIN, READER)
        result = await self.run(*command, cwd=old.extracted, private=True)
        self.invites = json.loads(result)
        self.evidence.secrets.extend(self.invites)

    def settings(self) -> dict[str, str]:
        names = (START, "bootstrap.py", "settings.json", "python-path.txt")
        return {name: sha(self.home / name) for name in names}

    def installed(self) -> dict[str, str]:
        """Hash replaceable files without opening the service lock or account store."""
        files = self.settings() | {"active-pair.json": sha(self.home / "active-pair.json")}
        for path in (self.home / "releases", *self.home.glob(".s5-*"), *self.home.glob(".check")):
            files.update({f"{path.name}/{name}": digest for name, digest in tree(path).items()})
        return files

    @asynccontextmanager
    async def service(self, older: Release | None = None) -> AsyncIterator[None]:
        command: tuple[str, ...] = LAUNCH
        cwd, env = self.home, None
        if older is not None:
            base = (self.python, "-B", "-m", "react_frontend", "--root", str(self.workspace))
            command = (*base, "--accounts-dir", str(self.accounts), "--port", str(PORT))
            cwd = older.extracted
            env = {**os.environ, "PYTHONPATH": str(cwd / "src")}
        async with self.process(command, cwd, console=True, env=env) as (child, row):
            reply = None
            try:
                async with asyncio.timeout(90):
                    while child.returncode is None and not await asyncio.to_thread(listening):
                        await asyncio.sleep(0.2)
                require(child.returncode is None, EARLY_EXIT)
                yield
                require(child.returncode is None, EARLY_EXIT)
                await self.run(sys.executable, "-I", "-B", "-c", PRESS_CTRL_C, str(child.pid))
                reply = b"Y\r\n"  # cmd asks to terminate the batch job after Ctrl+C.
            finally:
                if reply is not None or child.returncode is not None:
                    row["exit_code"] = child.returncode
                    output, _ = await asyncio.wait_for(child.communicate(reply), 30)
                    row["output"] = output.decode("utf-8", errors="replace")
                    row["exit_code"] = child.returncode

    async def browser(self, phase: str, release: Release) -> None:
        paths = (release.revision, str(release.extracted / "proof"), str(self.evidence.folder))
        accounts = (ADMIN, READER), self.invites, self.passcodes
        data = json.dumps((phase, f"http://localhost:{PORT}", *paths, *accounts)).encode()
        script = "web/scripts/windows-release-rehearsal.mjs"
        output = await self.run("node", script, data=data, seconds=150)
        self.versions.update(json.loads(output.splitlines()[0]))

    def databases(self) -> set[Path]:
        paths = set(self.workspace.rglob("*.db")) | set(self.workspace.rglob("*.sqlite"))
        accounts = self.accounts / "accounts.db"
        require(bool(paths), "The workspace has no databases.")
        for path in paths | {accounts}:
            with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
                ok = db.execute("PRAGMA quick_check").fetchone() == ("ok",)
                require(ok, f"Bad DB: {path.name}")
                if path == accounts:
                    identities = db.execute("SELECT email, profile_type FROM accounts").fetchall()
                    require((ADMIN, "admin") in identities, "The original Admin is missing.")
        return paths | {accounts}

    async def altered(self, old: Release, new: Release) -> None:
        _, archive, digest, revision = new.apply_args()
        wrong = ("0" if digest[0] != "0" else "1") + digest[1:]
        rejected = (2, BAD_ARCHIVE)
        with self.evidence.record("A3 Refuse the new archive with a wrong digest"):
            await self.update(("apply", archive, wrong, revision), rejected)
        label = "A3 Refuse a changed web asset with a matching ZIP digest"
        with self.evidence.record(label) as row:
            altered = self.scratch / "altered.zip"
            prefix = "web/dist/connected-assets/"
            asset = next(name for name in new.files if name.startswith(prefix))
            with ZipFile(new.archive) as source, ZipFile(altered, "w", ZIP_DEFLATED) as target:
                for entry in source.infolist():
                    data = source.read(entry)
                    target.writestr(entry, data + b"\n" if entry.filename == asset else data)
            row["altered_asset"] = asset
            await self.update(("apply", str(altered), sha(altered), revision), rejected)
            self.active(old)
            async with self.service():
                self.active(old)

    async def upgrade(self, old: Release, new: Release) -> None:
        with self.evidence.record("A2 Upgrade and repeat") as row:
            names = sorted(old.files.keys() | new.files.keys())
            changed = [name for name in names if old.files.get(name) != new.files.get(name)]
            grouped: dict[str, list[str]] = {}
            for name in changed:
                grouped.setdefault(name.rpartition("/")[0] or ".", []).append(name)
            row.update(
                changed_files=grouped,
                prompts_changed=any(name.startswith("prompts/") for name in changed),
                web_dist_changed=any(name.startswith("web/dist/") for name in changed),
            )
            await self.update(new.apply_args())
            self.active(new)
            await self.update(new.apply_args(), (0, ALREADY_ACTIVE))

    async def journey(self, old: Release, new: Release) -> None:
        from deploy_workflow.inbox import runs
        from deploy_workflow.inbox.layout import Layout

        with self.evidence.record("A1 Install, start and review offline") as row:
            runtime = tree(self.env)
            await self.install(old)
            stable = self.settings()
            async with self.service():
                await self.browser("review", old)
                layout = Layout(self.workspace)
                require(not runs.load_all(layout), "Direct submission left a run record.")
                require(not any(layout.runs.iterdir()), "Direct submission left a run folder.")
                require(not any(layout.drops.iterdir()), "Direct submission left a run drop.")
                row["run_records"] = 0
            databases = self.databases()
        with self.evidence.record("A6 Refuse an update while Credit OS is running"):
            async with self.service():
                await self.update(new.apply_args(), (2, BUSY))
        await self.altered(old, new)
        await self.upgrade(old, new)
        with self.evidence.record("A7 Check Admin and reader diagnostics"):
            require(self.settings() == stable, "Upgrade changed the launcher or settings.")
            async with self.service():
                await self.browser("diagnostics", new)
        with self.evidence.record("A6 Roll back and open the workspace") as row:
            self.rollback = {"result": "Failed"}
            await self.update(("rollback",))
            self.active(old)
            async with self.service():
                await self.browser("rollback", old)
            self.rollback = {"result": ACTIVATED, "restored_revision": old.revision}
            row.update(self.rollback)
        with self.evidence.record("A6 Refuse the older service, then apply"):
            async with self.service(old):
                await self.update(new.apply_args(), (2, WATCHER))
            await self.update(new.apply_args())
            self.active(new)
            require(tree(self.env) == runtime, "The managed Python environment changed.")
            require(self.settings() == stable, "The launcher or settings changed.")
            require(databases <= self.databases(), "A database disappeared.")

    async def rehearse(self) -> None:
        try:
            with self.evidence.record("A1/A2 Prepare and package both releases"):
                old, new = await self.prepare()
            async with self.offline():
                await self.journey(old, new)
        finally:
            self.report()

    def report(self) -> None:
        seconds = {
            str(row["step"]): row["seconds"] for row in self.evidence.rows if not row["command"]
        }
        summary = {"candidates": self.candidates, "tools": self.versions}
        summary.update(seconds=seconds, rollback=self.rollback)
        content = json.dumps(summary, indent=2, ensure_ascii=False)
        (self.evidence.folder / "summary.json").write_text(content + "\n", encoding="utf-8")
        if destination := os.environ.get("GITHUB_STEP_SUMMARY"):
            elapsed = {step: f"{duration} s" for step, duration in seconds.items()}
            labels = self.candidates | {"": self.versions | elapsed, "Rollback": self.rollback}
            lines = (
                f"| {' '.join(filter(None, (prefix, key)))} | {value or '—'} |\n"
                for prefix, values in labels.items()
                for key, value in values.items()
            )
            with Path(destination).open("a", encoding="utf-8") as stream:
                stream.write("| Item | Value |\n| --- | --- |\n")
                stream.writelines(lines)


def main() -> int:
    if sys.platform == "win32":  # the services inherit this, so that Ctrl+C reaches them
        ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
    folder = Path(sys.argv[1]).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    evidence = Evidence(folder)
    try:
        with (
            TemporaryDirectory(prefix="wr-", dir=os.environ["RUNNER_TEMP"]) as scratch,
            TemporaryDirectory(prefix="Credit OS ", dir=os.environ["LOCALAPPDATA"]) as home,
        ):
            asyncio.run(Rehearsal(evidence, Path(scratch), Path(home)).rehearse())
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as error:
        print(evidence.redact(str(error) or type(error).__name__), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
