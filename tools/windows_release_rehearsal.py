"""Rehearse A1, A2, A3, the A6 service and rollback cases, and A7 on Windows.

A2 requires a pair with both prompt and built UI changes to count as proof.
The offline checks cover managed Python, browser page requests and WebSocket connections.
Other programs are outside them. Development tools stay installed and are hidden by a clean PATH.
The guide's install commands are skipped, and no live run is started. The A6 rollback check
uses a file placed where a live run would write in the installation's Copilot home.

Updates compare database layouts and read run records without comparing every stored row.
The older-copy refusal covers a service already running when the updater starts.
Restarting an older copy during a first install is outside the rehearsal.

A3 missing, extra EXE, mixed and launcher: tests/test_windows_update.py::test_bad_archive.
A4 Core and requirements/schema: tests/test_windows_entry.py::test_native_core_refuses and
  test_candidate_refusals. Tool counts: tests/model/test_copilot_parse.py::
  test_tool_count_mismatch_is_unparsable and test_tool_calls_without_count_are_unparsable.
  Wrong architecture: tests/test_windows_runtime_contract.py::
  test_interpreter_refuses_wrong_architecture checks the interpreter decision without starting
  32-bit Python.
A5 selected/missing OCR through scan staging: tests/test_handoff_ocr.py::test_selected_ocr.
A6 interruption and second updater: tests/test_windows_update.py::test_interruption.
  Running and queued jobs: tests/test_windows_update_state.py::
  test_queued_and_running_records_refuse_update.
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
ACTIVATED = "Release activated."
ALREADY_ACTIVE = "Already active."
BAD_ARCHIVE = "The release archive failed verification. Obtain the approved archive again."
BUSY = "Credit OS or a run is still open. Let the run finish, then close Credit OS."
WATCHER = "A workflow service still holds the workspace. Close it first."
ADMIN, READER = "ana@example.org", "reader@example.org"
WINDOWS_ENV = (
    "SystemRoot SystemDrive ComSpec PATHEXT TEMP TMP USERPROFILE HOMEDRIVE HOMEPATH "
    "USERNAME APPDATA LOCALAPPDATA ProgramData NUMBER_OF_PROCESSORS PROCESSOR_ARCHITECTURE"
)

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
except OSError as error:
    if error.winerror != 10013:
        raise
    print("WinError 10013")
    sys.exit(3)
"""
# Use the product's account and run APIs in the selected release and managed Python.
HISTORY = """\
import json, sys
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "src"))
from deploy_workflow.accounts import cli, invites, store
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout, ensure_layout
layout = Layout(Path(sys.argv[1]))
if len(sys.argv) > 2:
    folder, admin, reader = sys.argv[2:]
    stamp, issuer = "2025-03-31T12:00:00Z", "Northbridge Synthetic Group"
    record = runs.Record(
        "20250331-120000-01", "credit_snapshot", issuer, "finished", stamp,
        issuer_name=issuer, as_of="2025-03-31", ended_at=stamp, prepared=True,
    )
    runs.save(ensure_layout(layout.root), record)
    with closing(store.open_db(Path(folder))) as db:
        made = cli._invite_in(db, admin, "Ana Lane", name_given=True, email_key=admin)
        if made is None:
            raise RuntimeError("First Admin invite refused")
        _, invite = invites.create_account(
            db, name="Rae Reader", email=reader, profile_type="reader", now=datetime.now(UTC)
        )
        print(json.dumps([made[1].code, invite.code]))
records = runs.load_all(layout)
if len(records) != 1 or any(layout.runs.iterdir()) or any(layout.drops.iterdir()):
    raise RuntimeError("Expected one finished record and no run folders or drops.")
print(json.dumps(asdict(records[0]), sort_keys=True))
"""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


class Evidence:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.rows: list[dict[str, object]] = []
        self.secrets: list[str] = []
        self.step = ""

    def protect_invite(self, code: str) -> None:
        plain = code.replace("-", "")
        self.secrets.extend((code, plain, code.lower(), plain.lower()))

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


def listening(*, ready: bool = False) -> bool:
    with closing(HTTPConnection("127.0.0.1", PORT, timeout=1)) as client:
        try:
            if not ready:
                client.connect()
                return True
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

    def check_folders(self, root: Path) -> None:
        expected = {parent.as_posix() for name in self.files for parent in Path(name).parents[:-1]}
        actual = {path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_dir()}
        require(actual == expected, "Release folders differ from the archive.")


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
        self.candidates: dict[str, dict[str, str]] = {}
        self.rollback = {"result": "Not reached"}
        self.prompts: list[str] = []
        self.ui_changed: bool | None = None
        self.clean_env = {key: os.environ[key] for key in WINDOWS_ENV.split() if key in os.environ}
        self.clean_env["PATH"] = str(Path(os.environ["SystemRoot"]) / "System32")
        self.where = str(Path(self.clean_env["PATH"]) / "where.exe")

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
        env = self.clean_env if command[0] in (self.python, self.where) else None
        async with self.process(command, cwd, env=env) as (child, row):
            stdout, stderr = await asyncio.wait_for(child.communicate(data), seconds)
            output = stdout.decode("utf-8", errors="replace").strip()
            errors = stderr.decode("utf-8", errors="replace").strip()
            row["exit_code"] = child.returncode
            if not private:
                row.update(stdout=output, stderr=errors)
            require(child.returncode == expected, f"{command[0]} returned {child.returncode}")
            return errors if expected else output

    async def wheels(self, revision: str) -> Path:
        from tools.windows_runtime import _requirements, derive_requirements, verify_wheelhouse

        wheelhouse = self.scratch / "wheels"
        wheelhouse.mkdir()
        project, lock = [
            tomllib.loads(await self.run("git", "show", f"{revision}:{name}", private=True))
            for name in ("pyproject.toml", "uv.lock")
        ]
        plan = derive_requirements(project, lock)
        wheels = (wheel for pkg in lock["package"] for wheel in pkg.get("wheels", []))
        urls = {wheel["hash"]: wheel["url"] for wheel in wheels}
        curl = ("curl.exe", "--fail", "--proto", "=https", "--max-time", "90")
        for pkg in plan.packages.values():
            url = urls[f"sha256:{pkg.sha256}"]
            await self.run(*curl, "--output", str(wheelhouse / pkg.wheel), url)
        requirements, manifest = self.scratch / "requirements.txt", self.scratch / "runtime.json"
        verified = verify_wheelhouse(plan, wheelhouse, project, lock)
        manifest.write_bytes(verified.to_json().encode("utf-8"))
        requirements.write_bytes(_requirements(plan).encode("utf-8"))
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
            bundle.extractall(extracted)
        digest, files = sha(archive), tree(extracted)
        self.candidates[label] = {"revision": revision, "sha256": digest}
        inventory = self.evidence.folder / f"{label}-files.json"
        inventory.write_text(json.dumps(files, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return Release(archive, extracted, revision, digest, files)

    async def prepare(self) -> tuple[Release, Release]:
        refs = os.environ["REHEARSAL_PREVIOUS"], os.environ["REHEARSAL_NEW"]
        for label, exe in (("Git", "git"), ("uv", "uv"), ("Node", "node"), ("npm", self.npm)):
            self.versions[label] = await self.run(exe, "--version")
        command = ("git", "rev-parse", "--verify", "--end-of-options")
        previous, new = [await self.run(*command, f"{ref}^{{commit}}") for ref in refs]
        require(previous != new, "The revisions must resolve to different commits.")
        await self.run(self.npm, "ci", "--no-audit", "--no-fund", cwd=ROOT / "web")
        manifest = await self.wheels(new)
        old = await self.package("previous", previous, manifest)
        current = await self.package("new", new, manifest)
        names = sorted(old.files.keys() | current.files.keys())
        changed = [name for name in names if old.files.get(name) != current.files.get(name)]
        self.prompts = [name for name in changed if name.startswith("prompts/")]
        provenance = "web/dist/connected-assets/source-provenance.json"
        self.ui_changed = any(
            name.startswith("web/dist/") and name != provenance for name in changed
        )
        return old, current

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
        self,
        args: Command,
        result: tuple[int, str] = (0, ACTIVATED),
        *,
        first: Path | None = None,
        serving: bool = False,
    ) -> None:
        # The running service locks workspace and account files.
        snapshot = {} if serving else {path: tree(path) for path in (self.workspace, self.accounts)}
        root = self.active_pair()[0] if first is None else first
        command = (self.python, "-I", "-B", str(root / "windows/update.py"))
        code, message = result
        installed = None if message == ACTIVATED else self.installed()
        try:
            text = await self.run(*command, "--home", str(self.home), *args, expected=code)
        finally:
            require(installed is None or self.installed() == installed, "Installation changed.")
            after = {path: tree(path) for path in snapshot}
            require(after == snapshot, "The updater changed workspace or account files.")
        require(text == message, message)

    def active(self, release: Release) -> None:
        root, pair = self.active_pair()
        require(pair["source_revision"] == release.revision, "Active revision differs.")
        require(pair["archive_sha256"] == release.digest, "Active archive digest differs.")
        require(tree(root) == release.files, "Active files differ from the archive.")
        release.check_folders(root)

    def kept(self, release: Release) -> None:
        folder = self.home / "releases" / release.digest[:16]
        require(tree(folder) == release.files, "Retained release files differ from the archive.")
        release.check_folders(folder)

    async def install(self, old: Release) -> str:
        self.workspace.mkdir()
        self.accounts.mkdir()
        settings: dict[str, object] = {"version": 1, "port": PORT}
        settings.update(workspace_root=str(self.workspace), accounts_directory=str(self.accounts))
        (self.home / "settings.json").write_text(json.dumps(settings) + "\n", encoding="utf-8")
        (self.home / "python-path.txt").write_text(self.python + "\n", encoding="utf-8")
        await self.update(old.apply_args(), first=old.extracted)
        self.active(old)
        codes, record = (await self.history(str(self.accounts), ADMIN, READER)).splitlines()
        self.invites = json.loads(codes)
        for code in self.invites:
            self.evidence.protect_invite(code)
        return record

    def settings(self) -> dict[str, str]:
        names = (START, "bootstrap.py", "settings.json", "python-path.txt")
        return {name: sha(self.home / name) for name in names}

    def installed(self) -> dict[str, str]:
        files = self.settings() | {"active-pair.json": sha(self.home / "active-pair.json")}
        glob = self.home.glob
        for root in (*glob("releases"), *glob(".s5-*"), *glob(".check")):
            for path in (root, *root.rglob("*")):
                files[path.relative_to(self.home).as_posix()] = "" if path.is_dir() else sha(path)
        return files

    @asynccontextmanager
    async def service(self, older: Release | None = None) -> AsyncIterator[None]:
        require(not listening(), "The service port was already open.")
        cwd, env = self.home, self.clean_env
        command: Command = (env["ComSpec"], "/d", "/c", "call", START)
        if older is not None:
            cwd = older.extracted
            env = env | {"PYTHONPATH": str(cwd / "src")}
            command = (self.python, "-B", "-m", "react_frontend", "--root", str(self.workspace))
            command += ("--accounts-dir", str(self.accounts), "--port", str(PORT))
        log = Path(env["TEMP"]) / "credit-os-start.log"
        async with self.process(command, cwd, console=True, env=env) as (child, row):
            try:
                async with asyncio.timeout(90):
                    while child.returncode is None and not listening(ready=True):
                        await asyncio.sleep(0.2)
                require(child.returncode is None, "Service exited during startup.")
            except Exception:
                if log.is_file():
                    row["start_log"] = self.evidence.redact(log.read_text(errors="replace"))
                raise
            yield
            alive = child.returncode is None and listening(ready=True)
            require(alive, "Service stopped before Ctrl+C.")
            await self.run(sys.executable, "-I", "-B", "-c", PRESS_CTRL_C, str(child.pid))
            reply = b"Y\r\n" if older is None else None  # cmd asks to end its batch job.
            output, _ = await asyncio.wait_for(child.communicate(reply), 30)
            row.update(output=output.decode("utf-8", errors="replace"), exit_code=child.returncode)
            require(not listening(), "The service port still answers after Ctrl+C.")
            expected = 255 if older is None else 0
            require(child.returncode == expected, "Unexpected service exit code.")

    async def browser(self, phase: str, release: Release) -> str:
        paths = (release.revision, str(release.extracted / "proof"), str(self.evidence.folder))
        accounts = (ADMIN, READER), self.invites, self.passcodes
        data = json.dumps((phase, f"http://localhost:{PORT}", *paths, *accounts)).encode()
        output = await self.run(
            "node", "web/scripts/windows-release-rehearsal.mjs", data=data, seconds=150
        )
        digest: str = json.loads(output.splitlines()[-1])["digest"]
        return digest

    async def history(self, *args: str) -> str:
        root, _ = self.active_pair()
        command = (self.python, "-I", "-B", "-c", HISTORY, str(self.workspace), *args)
        return await self.run(*command, cwd=root, private=bool(args))

    def identities(self) -> list[tuple[object, ...]]:
        # Ordinary sign-in leaves accounts unchanged. Invite redemption is a separate step.
        database = (self.accounts / "accounts.db").as_uri()
        with closing(sqlite3.connect(database + "?mode=ro", uri=True)) as db:
            return list(db.execute("SELECT * FROM accounts ORDER BY email"))

    async def altered(self, old: Release, new: Release) -> None:
        _, archive, digest, revision = new.apply_args()
        wrong = ("0" if digest[0] != "0" else "1") + digest[1:]
        rejected = (2, BAD_ARCHIVE)
        with self.evidence.record("A3 Refuse wrong digest and changed web asset") as row:
            await self.update(("apply", archive, wrong, revision), rejected)
            self.active(old)
            altered = self.scratch / "altered.zip"
            prefix = "web/dist/connected-assets/"
            asset = next(name for name in new.files if name.startswith(prefix))
            with ZipFile(new.archive) as source, ZipFile(altered, "w", ZIP_DEFLATED) as target:
                for entry in source.infolist():
                    data = source.read(entry)
                    target.writestr(entry, data + b"\n" if entry.filename == asset else data)
            row["altered_asset"] = asset
            await self.update(("apply", str(altered), sha(altered), revision), rejected)
            async with self.service():
                self.active(old)

    async def refuse_while_serving(
        self, new: Release, history: str, *, older: Release | None = None
    ) -> None:
        identities = self.identities()
        message = BUSY if older is None else WATCHER
        async with self.service(older):
            await self.update(new.apply_args(), (2, message), serving=True)
        require(await self.history() == history, "The refused update changed run history.")
        require(self.identities() == identities, "The refused update changed the accounts.")

    async def journey(self, old: Release, new: Release) -> None:
        with self.evidence.record("A1 Install, start and review offline"):
            tools = ("py", "python", "uv", "node", "git", "cl")
            await self.run(self.where, *tools, cwd=self.scratch, expected=1)
            require(
                self.evidence.rows[-1]["stdout"] == "",
                "A development tool is reachable on the clean PATH.",
            )
            runtime = tree(self.env)
            history = await self.install(old)
            stable = self.settings()
            async with self.service():
                reviewed = await self.browser("previous", old)
                require(await self.history() == history, "Direct submission changed run history.")
        with self.evidence.record("A6 Refuse an update while Credit OS is running"):
            await self.refuse_while_serving(new, history)
        await self.altered(old, new)
        with self.evidence.record("A2/A7 Upgrade, repeat, review and check diagnostics"):
            # Place a file where a live run would write after the working directory change.
            state = self.home / ".copilot-home/rehearsal-digest/rehearsal-call/state.json"
            state.parent.mkdir(parents=True)
            state.write_bytes(b"{}\n")
            await self.update(new.apply_args())
            self.active(new)
            self.kept(old)
            await self.update(new.apply_args(), (0, ALREADY_ACTIVE))
            async with self.service():
                await self.browser("new", new)
            require(await self.history() == history, "B changed run history.")
            identities = self.identities()
        with self.evidence.record("A6 Roll back and review on A"):
            self.rollback = {"result": "Failed"}
            await self.update(("rollback",))
            self.active(old)
            self.kept(new)
            require(state.read_bytes() == b"{}\n", "Rollback changed the Copilot home file.")
            async with self.service():
                require(
                    await self.browser("rollback", old) == reviewed,
                    "The Review digest changed after the rollback.",
                )
            require(await self.history() == history, "Rollback changed run history.")
            require(self.identities() == identities, "Rollback changed the accounts.")
            self.rollback = {"result": ACTIVATED, "restored_revision": old.revision}
        with self.evidence.record("A6 Refuse the older service, then apply"):
            await self.refuse_while_serving(new, history, older=old)
            await self.update(new.apply_args())
            self.active(new)
            self.kept(old)
            require(tree(self.env) == runtime, "The managed Python environment changed.")
            require(self.settings() == stable, "The launcher or settings changed.")
            require(await self.history() == history, "Reapplying B changed run history.")
            require(self.identities() == identities, "Reapplying B changed the accounts.")

    async def rehearse(self) -> None:
        try:
            with self.evidence.record("A1/A2 Prepare and package both releases"):
                old, new = await self.prepare()
            async with self.offline():
                await self.journey(old, new)
        finally:
            self.report()

    def report(self) -> None:
        summary: dict[str, object] = {"candidates": self.candidates, "tools": self.versions}
        steps = {row["step"]: row["seconds"] for row in self.evidence.rows if not row["command"]}
        summary.update(rollback=self.rollback, step_seconds=steps)
        summary.update(changed_prompt_files=self.prompts, web_dist_changed=self.ui_changed)
        content = json.dumps(summary, indent=2, ensure_ascii=False)
        (self.evidence.folder / "summary.json").write_text(content + "\n", encoding="utf-8")
        if destination := os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(destination).open("a", encoding="utf-8") as stream:
                stream.write(f"~~~json\n{content}\n~~~\n")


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
