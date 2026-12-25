import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = (ROOT / "docs/windows-release.md").read_text(encoding="utf-8")


def _literals(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def test_troubleshooting_quotes_match_operator_messages() -> None:
    windows = ROOT / "windows"
    sources = [*windows.glob("*.py"), ROOT / "react_frontend/windows_entry.py"]
    messages = {message for source in sources for message in _literals(source)}
    launcher = (windows / "Start Credit OS.cmd").read_text(encoding="utf-8-sig")
    reason = re.search(r'^set "reason=(.+)"$', launcher, re.MULTILINE)
    assert reason is not None
    messages.update(
        re.findall(r"^echo (.+)$", launcher.replace("%reason%", reason[1]), re.MULTILINE)
    )
    quoted = set(re.findall(r"(?m)^\| `([^`\n]+)` \|", GUIDE))
    assert quoted
    assert quoted <= messages, sorted(quoted - messages)


def test_guide_paths_and_options() -> None:
    shell = "\n".join(re.findall(r"(?ms)^```powershell\n(.*?)^```$", GUIDE))
    assert shell
    assert "utf8nobom" not in shell.casefold()
    prose = re.sub(r"(?ms)^```[^\n]*\n.*?^```$", "", GUIDE)
    tokens = re.findall(r"`([^`\n]+)`", prose)
    tokens.extend(token for _, token in re.findall(r"""(['"])(.*?)\1""", shell))
    paths = {
        re.sub(r"^\$(?:env:)?\w+[\\/]", "", token).replace("\\", "/")
        for token in tokens
        if re.fullmatch(r"[\w $.:/\\-]+\.[A-Za-z][A-Za-z0-9]*", token)
        or token in {"releases", "src"}
    }
    generated = {
        "Start Credit OS.cmd": "windows/update.py",
        "active-pair.json": "windows/bootstrap.py",
        "credit-os-start.log": "windows/Start Credit OS.cmd",
        "delivery/credit-os2-react.zip": "tools/package_react_windows.py",
        "python-path.txt": "windows/bootstrap.py",
        "releases": "windows/update.py",
        "runtime-manifest.json": "src/deploy_vii/runtime/release_archive.py",
        "settings.json": "windows/bootstrap.py",
    }
    for path in paths - {"cmd.exe", "python.exe"}:
        if path in generated:
            assert path in (ROOT / generated[path]).read_text(encoding="utf-8"), path
        else:
            assert (ROOT / path).exists(), path
    for module in re.findall(r"(?<!\S)-m ([\w.]+)", shell):
        path = module.replace(".", "/")
        assert (ROOT / f"{path}.py").is_file() or (ROOT / "src" / path / "__main__.py").is_file(), (
            module
        )

    external = (
        "--% --locked /d /v:on /c -Algorithm -B -I -P -s -m -ItemType -Path -Force -Raw "
        "-LiteralPath -Encoding -Value -DestinationPath -ErrorAction -ne -ine -cnotmatch -or"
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
    used.update(token for token in tokens if token.startswith("--"))
    assert used <= options, sorted(used - options)
