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


def _powershell(text: str) -> list[str]:
    return re.findall(r"(?ms)^```powershell\n(.*?)^```$", text)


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


def test_approved_digest_is_lowercase_at_build_and_apply() -> None:
    requirements, _, builder = _powershell(_section("Build and approve a release"))
    (approval,) = _powershell(_section("Check the approved ZIP"))
    assert re.search(r"(?m)^\(Get-FileHash .*\.Hash\.ToLowerInvariant\(\)$", builder)
    assert re.search(r"(?m)^\s*\$digest = .*\.ToLowerInvariant\(\)$", approval)
    assert "$digest -cnotmatch '^[0-9a-f]{64}$'" in approval
    assert "$digest -cne $archiveHash" in approval
    assert requirements.startswith(". {\n")
    assert re.search(
        r"(?m)^    if \(\$LASTEXITCODE -ne 0\) \{\n"
        r"        throw 'Could not write the runtime requirements\.'\n"
        r"    \} else \{\n"
        r"        \(Get-FileHash -LiteralPath 'requirements\.txt' .*\.Hash\.ToLowerInvariant\(\)$",
        requirements,
    )


def test_offline_setup_checks_requirements_before_installing() -> None:
    (offline,) = _powershell(_section("Prepare the managed Python offline"))
    assert re.search(r"(?m)^\s*\$requirementsDigest = .*\.ToLowerInvariant\(\)$", offline)
    assert "$requirementsDigest -cnotmatch '^[0-9a-f]{64}$'" in offline
    assert (
        offline.index("Copy-Item -LiteralPath $requirements -Destination $requirementsCopy")
        < offline.index("Get-FileHash -LiteralPath $requirementsCopy -Algorithm SHA256")
        < offline.index("$requirementsDigest -cne $requirementsHash) {\n            throw '")
        < offline.index("& $base -I -B -m venv --without-pip $managed")
        < offline.index("uv --no-config pip install")
        < offline.index("-r $requirementsCopy")
        < offline.index("if ($LASTEXITCODE -ne 0) { throw 'Could not install")
        < offline.index('\n        "$managed\\Scripts\\python.exe"\n    } finally {')
    )


def test_first_apply_can_resume_in_a_new_window() -> None:
    extraction, apply = _powershell(_section("Extract and apply"))
    recovery = _section("Resume an interrupted first install")
    (settings,) = _powershell(_section("Read the installation settings"))
    assert '"Extraction folder: $stage"' in extraction
    assert "Expand-Archive" not in apply
    assert "--home $install apply $archive $digest $revision" in apply
    assert "run both blocks under **Extract and apply**" in recovery
    assert "Read the installation settings" in " ".join(recovery.split())
    assert "Check the approved ZIP" in recovery
    assigned = set(re.findall(r"(?m)^\s*\$(\w+) =", settings))
    assert {"install", "python", "accounts"} <= assigned


def test_prompts_can_be_pasted() -> None:
    for block in _powershell(GUIDE):
        if "Read-Host" in block:
            assert re.findall(r"(?m)^\S.*$", block) == [". {", "}"], block


def _guide_tokens(shell: str) -> list[str]:
    prose = re.sub(r"(?ms)^```[^\n]*\n.*?^```$", "", GUIDE)
    tokens = re.findall(r"`([^`\n]+)`", prose)
    tokens.extend(token for _, token in re.findall(r"""(['"])(.*?)\1""", shell))
    return tokens


def test_guide_paths() -> None:
    shell = "\n".join(_powershell(GUIDE))
    paths = {
        re.sub(r"^\$(?:env:)?\w+[\\/]", "", token).replace("\\", "/")
        for token in _guide_tokens(shell)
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
    for path in paths - {"cmd.exe", "python.exe"}:
        if path in generated:
            assert path in (ROOT / generated[path]).read_text(encoding="utf-8"), path
        else:
            assert (ROOT / path).exists(), path

    for module in re.findall(r"(?<!\S)-m ([\w.]+)", shell):
        if module == "venv":
            assert module in sys.stdlib_module_names
            continue
        path = module.replace(".", "/")
        top_level = ROOT / f"{path}.py"
        package_main = ROOT / "src" / path / "__main__.py"
        assert top_level.is_file() or package_main.is_file(), module

    for target in re.findall(r"\]\(([^()\s]+\.md)\)", GUIDE):
        assert (ROOT / "docs" / target).is_file(), target


def test_guide_options() -> None:
    shell = "\n".join(_powershell(GUIDE))
    assert shell
    assert "utf8nobom" not in shell.casefold()
    external = (
        "--% --locked /d /v:on /c -Algorithm -B -I -P -s -m -ItemType -Path -PathType -Force "
        "-Raw -LiteralPath -Encoding -Value -Destination -DestinationPath -ErrorAction -Depth "
        "-NotePropertyName -NotePropertyValue -notlike -ne -cne -cnotmatch -or "
        "--without-pip --python --offline --no-index --no-deps --link-mode --require-hashes "
        "--find-links --no-config -r"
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
    used = set(re.findall(r"(?<!\S)(--%|--?[A-Za-z][\w-]*|/[a-z:]+)(?=[\s`]|$)", shell))
    used.update(token for token in _guide_tokens(shell) if token.startswith("--"))
    assert used <= options, sorted(used - options)
