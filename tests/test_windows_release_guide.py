import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT / "docs/windows-release.md").read_text(encoding="utf-8")


def _literals(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    fragments = {
        part
        for node in ast.walk(tree)
        if isinstance(node, ast.JoinedStr)
        for part in node.values
        if isinstance(part, ast.Constant)
    }
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node not in fragments
    }


def _cmd_blocks(text: str) -> list[str]:
    return re.findall(r"(?ms)^```bat\n(.*?)^```$", text)


def _section(heading: str) -> str:
    section = re.search(rf"(?ms)^#+ {re.escape(heading)}\n(.*?)(?=^#|\Z)", GUIDE)
    assert section is not None, heading
    return section[1]


def test_troubleshooting_quotes_match_operator_messages() -> None:
    windows = ROOT / "windows"
    sources = [
        *windows.glob("*.py"),
        ROOT / "react_frontend/windows_entry.py",
        ROOT / "src/deploy_workflow/http_base.py",
    ]
    messages = {message for source in sources for message in _literals(source)}
    launcher = (windows / "Start Credit OS.cmd").read_text(encoding="utf-8-sig")
    messages.update(re.findall(r"(?m)^echo ([^%\n]+)$", launcher))
    quoted = set(re.findall(r"(?m)^\| `([^`\n]+)` \|", GUIDE))
    assert quoted
    assert quoted <= messages, sorted(quoted - messages)


def test_troubleshooting_includes_required_rows() -> None:
    rows = set(re.findall(r"(?m)^\| ([^|\n]+) \|", GUIDE))
    required = {
        "`Copilot could not be verified. Offline review is available without Submit.`",
        (
            "`Credit OS could not start. See credit-os-start.log in your temporary folder"
            " for details.`"
        ),
        "`Installation or state storage is redirected. Ask the maintainer.`",
        "`State could not be classified. Ask the maintainer to inspect it before updating.`",
        "`Unknown database or unsupported SQLite sidecar. Ask the maintainer before updating.`",
        "No previous release is recorded. Select an approved archive to apply.",
        "Offline preflight refused {capability}. Restore the verified runtime.",
        "`this address is not the one the service was started on`",
        "The managed interpreter is missing or invalid. Restore the interpreter configuration.",
        "Update stopped ({error type}). Check the installation and try again.",
    }
    assert required <= rows, sorted(required - rows)


def test_archive_digest_and_revision_are_checked_before_extraction() -> None:
    requirements, wheelhouse, builder = _cmd_blocks(_section("Build and approve a release"))
    (approval,) = _cmd_blocks(_section("Check the approved ZIP"))
    assert (
        requirements.index('--requirements > "requirements.txt" &&')
        < requirements.index("hashlib.file_digest")
        and '--wheelhouse "%WHEELHOUSE%" > "runtime-manifest.json"' in wheelhouse
    )
    assert builder.index('--output "delivery\\credit-os2-react.zip" &&') < builder.index(
        "hashlib.file_digest"
    )
    assert requirements.count(".hexdigest()") == builder.count(".hexdigest()") == 1
    assert (
        approval.index('set "ARCHIVE="')
        < approval.index('mkdir "%STAGE%" && copy /b "%DELIVERED_ZIP%" "%ZIP_COPY%" &&')
        < approval.index("hashlib.file_digest")
        < approval.index("actual == sys.argv[2]")
        < approval.index("re.fullmatch('[0-9a-f]{40}',sys.argv[3])")
        < approval.index('"%ZIP_COPY%" "%DIGEST%" "%REVISION%" && set "ARCHIVE=%ZIP_COPY%"')
    )


def test_offline_setup_checks_requirements_before_installing() -> None:
    (offline,) = _cmd_blocks(_section("Prepare the managed Python offline"))
    locked_input = r'--require-hashes --find-links "%WHEELHOUSE%" -r "%SETUP%\requirements.txt"'
    assert (
        offline.index('copy /b "%REQUIREMENTS%" "%SETUP%\\requirements.txt"')
        < offline.index("hashlib.file_digest")
        < offline.index("actual == sys.argv[2]")
        < offline.index('"%REQUIREMENTS_DIGEST%" && mkdir "%MANAGED%"')
        < offline.index('&& "%BASE%" -I -B -m venv --without-pip "%MANAGED%"')
        < offline.index("&& uv --no-config pip install")
        < offline.index(locked_input)
    )


def test_first_apply_can_resume_in_a_new_window() -> None:
    (first_install,) = _cmd_blocks(_section("Extract and apply"))
    recovery = _section("Resume an interrupted first install")
    settings = _section("Read the installation settings")
    assert (
        first_install.index('set "EXTRACTED="')
        < first_install.index("if defined ARCHIVE (mkdir")
        < first_install.index('-m zipfile -e "%ARCHIVE%"')
        < first_install.index('&& set "EXTRACTED=%STAGE%\\release"')
        < first_install.index("if defined ARCHIVE if defined EXTRACTED")
        < first_install.index(
            r'windows\update.py" --home "%INSTALL%" apply "%ARCHIVE%" "%DIGEST%" "%REVISION%"'
        )
    )
    assert "run the block under **Extract and apply**" in recovery
    assert "Read the installation settings" in recovery
    assert "Check the approved ZIP" in recovery
    assigned = set(re.findall(r'(?m)^set "(\w+)=', settings))
    assert {"INSTALL", "PYTHON"} <= assigned


def test_cmd_examples_and_embedded_python() -> None:
    languages = set(re.findall(r"(?m)^```(\w+)", GUIDE))
    assert languages == {"bat", "json"}
    shell = "\n".join(_cmd_blocks(GUIDE))
    assert "powershell" not in GUIDE.casefold()
    assert "pwsh" not in GUIDE.casefold()
    python_commands = re.findall(r' -c "([^"]+)"', shell)
    assert python_commands
    for command in python_commands:
        ast.parse(command)


def _guide_tokens(shell: str) -> list[str]:
    prose = re.sub(r"(?ms)^```[^\n]*\n.*?^```$", "", GUIDE)
    tokens = re.findall(r"`([^`\n]+)`", prose)
    tokens.extend(re.findall(r'"([^"\n]+)"', shell))
    return tokens


def test_guide_paths() -> None:
    shell = "\n".join(_cmd_blocks(GUIDE))
    tokens = _guide_tokens(shell)
    candidates = [re.sub(r"^%\w+%[\\/](?:release[\\/])?", "", token) for token in tokens]
    paths = {
        token.replace("\\", "/")
        for token in candidates
        if not re.match(r"^[A-Za-z]:[\\/]", token)
        and (
            re.fullmatch(r"[\w $:/\\-][\w $.:/\\-]*\.[A-Za-z][A-Za-z0-9]*", token)
            or token in {"releases", "src"}
        )
    }
    generated = {
        "Scripts/python.exe": "tools/windows_release_rehearsal.py",
        "Start Credit OS.cmd": "windows/update.py",
        "active-pair.json": "windows/bootstrap.py",
        "credit-os-start.log": "windows/Start Credit OS.cmd",
        "delivery/credit-os2-react.zip": "tools/package_react_windows.py",
        "python-path.txt": "windows/bootstrap.py",
        "releases": "windows/update.py",
        "requirements.txt": "tools/windows_release_rehearsal.py",
        "runtime-manifest.json": "src/deploy_vii/runtime/release_archive.py",
        "settings.json": "windows/bootstrap.py",
    }
    for path in paths - {"approved.zip", "cmd.exe", "python.exe"}:
        if path in generated:
            assert path in (ROOT / generated[path]).read_text(encoding="utf-8"), path
        else:
            assert (ROOT / path).exists(), path

    for module in re.findall(r"(?<!\S)-m ([\w.]+)", shell):
        if module in {"venv", "zipfile"}:
            assert module in sys.stdlib_module_names
            continue
        path = module.replace(".", "/")
        top_level = ROOT / f"{path}.py"
        package_main = ROOT / "src" / path / "__main__.py"
        assert top_level.is_file() or package_main.is_file(), module

    for target in re.findall(r"\]\(([^()\s]+\.md)(?:#[^()\s]+)?\)", GUIDE):
        assert (ROOT / "docs" / target).is_file(), target


def test_guide_options() -> None:
    shell = "\n".join(_cmd_blocks(GUIDE))
    assert shell
    external = (
        "/b -B -I -P -s -m -c -e -r --without-pip --python --offline --no-index "
        "--no-deps --link-mode --require-hashes --find-links --no-config --locked"
    )
    parsers = (
        "react_frontend/__main__.py",
        "src/deploy_workflow/accounts/cli.py",
        "tools/package_react_windows.py",
        "tools/windows_runtime.py",
        "windows/update.py",
    )
    options = set(external.split())
    options.update(option for source in parsers for option in _literals(ROOT / source))
    used = set(re.findall(r"(?<!\S)(--?[A-Za-z][\w-]*|/[a-z:]+)(?=[\s`]|$)", shell))
    used.update(token for token in _guide_tokens(shell) if token.startswith("--"))
    assert used <= options, sorted(used - options)
