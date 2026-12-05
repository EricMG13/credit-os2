"""`ql.py anchors` (quality loop plan, sections 1, 3, 4 and 5).

Expected values are literals taken from the plan, never from the tool.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess  # nosec B404
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
AUDIT = "docs/audit/2026-12-04-quality-loop"
_SPEC = importlib.util.spec_from_file_location("ql", REPO / AUDIT / "tools/ql.py")
assert _SPEC is not None and _SPEC.loader is not None
ql = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ql)

COVERAGE = "http:GET /connected/coverage"
SERVER = "react_frontend/__init__.py"
AREAS = {
    "product": ["react_frontend/**", "web/**"],
    "tests": ["tests/**"],
    "areas": [
        {"id": "INV", "role": "priority", "globs": ["web/scripts/**"]},
        {"id": "SVC", "globs": ["react_frontend/**"]},
        {"id": "WSH", "role": "remainder", "globs": ["web/**"]},
        {"id": "JNY", "globs": []},
    ],
}
SERVER_CODE = """def _inner(path):
    return path == "/connected/coverage"


def _app_get(path):
    return _inner(path)
"""


class Fixture:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.put(SERVER, SERVER_CODE)
        self.config("areas", AREAS)
        self.config("anchor-sources", [{"kind": "http", "file": SERVER}])
        self.config("anchor-exclusions", [])
        subprocess.run(["git", "init", "-q", str(root)], check=True)  # nosec B603 B607

    def put(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def config(self, name: str, value: object) -> None:
        self.put(f"{AUDIT}/tools/{name}.json", json.dumps(value))

    def run(self, *args: str) -> int:
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True)  # nosec B603 B607
        return int(ql.main(["--root", str(self.root), *args]))


@pytest.fixture
def repo(tmp_path: Path) -> Fixture:
    return Fixture(tmp_path)


def test_anchor_source_floors_and_exclusions(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.put("react_frontend/extra.py", 'PATH = f"/api/extra/{1}"\n')
    repo.put("react_frontend/empty.py", "X = 1\n")
    sources = [{"kind": "http", "file": f} for f in (SERVER, "react_frontend/empty.py")]
    repo.config("anchor-sources", sources)
    repo.config("anchor-exclusions", [{"anchor": "http:GET /nothing", "reason": "x"}])
    assert repo.run("anchors") == 1
    printed = capsys.readouterr().out
    for needle in (
        "unlisted route source react_frontend/extra.py:1",
        "source yields no anchor: http react_frontend/empty.py",
        "exclusion matches no anchor: http:GET /nothing",
    ):
        assert needle in printed


def test_every_anchor_kind(repo: Fixture, tmp_path: Path) -> None:
    files = {
        "react_frontend/api.py": 'import re\nR = (Route("POST", re.compile(f"/api/x/{ID}")),)\n'
        'ITEM = re.compile("/api/item")\n\ndef _delete(p):\n    return ITEM.fullmatch(p)\n',
        "web/routes.tsx": 'export const aRoutes = [\n  { path: "/a/:id" },\n];\n',
        "web/App.tsx": 'if (path === "/b") x(/^\\/c\\/(\\d+)$/);\n',
        "pyproject.toml": '[project.scripts]\ntool = "m:main"\n',
        "react_frontend/cli.py": 'import os\nNAME = "BY_NAME"\nos.environ.get(NAME)\n'
        'os.getenv("DIRECT")\nos.environ["SUB"]\n'
        'ALIAS = OTHER\nOTHER = "CREDIT_OS_ALIASED"\nenv.get(ALIAS)\n'
        'source.get("CREDIT_OS_MAPPED")\nenv.get("plain")\np.add_parser("go")\np.add_argument("--flag")\n'
        'if __name__ == "__main__":\n    pass\n',
        "web/m.json": '[{"module_id": "CP-9"}]',
        "web/c.py": '_PRESETS: dict = {"lite": ()}\n',
        "web/math.ts": "export function sum() {}\n"
        "export const has = (a: string): boolean => true;\n",
    }
    for name, text in files.items():
        repo.put(name, text)
    python = ["react_frontend/*.py"]
    repo.config(
        "anchor-sources",
        [
            {"kind": "http", "file": SERVER},
            {"kind": "http", "file": "react_frontend/api.py", "prefix": "/signal"},
            {"kind": "client-routes", "file": "web/routes.tsx"},
            {"kind": "client-paths", "file": "web/App.tsx"},
            {"kind": "project-scripts", "file": "pyproject.toml"},
            {"kind": "cli", "files": python},
            {"kind": "env", "files": python},
            {"kind": "module-ids", "file": "web/m.json"},
            {"kind": "dict-keys", "file": "web/c.py", "name": "_PRESETS", "prefix": "pathway:"},
            {"kind": "ts-exports", "file": "web/math.ts", "prefix": "calc:coverage "},
        ],
    )
    out = tmp_path / "anchors.json"
    assert repo.run("anchors", "--out", str(out)) == 0
    assert [row["anchor"] for row in json.loads(out.read_text())] == [
        "calc:coverage has",
        "calc:coverage sum",
        "cli:react_frontend/cli.py",
        "cli:react_frontend/cli.py --flag",
        "cli:react_frontend/cli.py go",
        "cli:tool",
        "env:BY_NAME",
        "env:CREDIT_OS_ALIASED",
        "env:CREDIT_OS_MAPPED",
        "env:DIRECT",
        "env:SUB",
        "http:DELETE /signal/api/item",
        COVERAGE,
        "http:POST /signal/api/x/{ID}",
        "module:CP-9",
        "pathway:lite",
        "route:/a/:id",
        "route:/b",
        "route:^\\/c\\/(\\d+)$",
    ]


ROUTES = """import re

S = re.compile(r"/api/s/([^/]+)/(read|send|drop)")
T = re.compile(r"/api/t(?:/([a-z]+)(/go)?)?")


def _get(path):
    found = S.fullmatch(path)
    return found and found[2] == "read"


def _post(path):
    if (t := T.fullmatch(path)) and t[1]:
        return True
    found = S.fullmatch(path)
    sid, action = found[1], found[2]
    return action == "send"


def _delete(path):
    t = T.fullmatch(path)
    return t and t[1] and t[2] == "/go"
"""


def test_a_route_alternation_gets_the_methods_the_code_serves(
    repo: Fixture, tmp_path: Path
) -> None:
    repo.put("react_frontend/api.py", ROUTES)
    repo.config("anchor-sources", [{"kind": "http", "file": "react_frontend/api.py"}])
    out = tmp_path / "anchors.json"
    assert repo.run("anchors", "--out", str(out)) == 1  # SERVER is now unlisted
    assert [row["anchor"] for row in json.loads(out.read_text())] == [
        "http:ANY /api/s/([^/]+)/drop",
        "http:ANY /api/t",
        "http:DELETE /api/t/([a-z]+)/go",
        "http:DELETE /go",  # the compared suffix: over-collection, excluded in the real list
        "http:GET /api/s/([^/]+)/read",
        "http:POST /api/s/([^/]+)/send",
        "http:POST /api/t/([a-z]+)",
        "http:POST /api/t/([a-z]+)/go",
    ]


def test_real_repository_anchors(tmp_path: Path) -> None:
    out = tmp_path / "anchors.json"
    assert ql.main(["--root", str(REPO), "anchors", "--out", str(out)]) == 0
    rows = json.loads(out.read_text())
    sources = json.loads((REPO / AUDIT / "tools/anchor-sources.json").read_text())
    for source in sources:
        label = ql.label(source)
        assert any(label in row["sources"] for row in rows), label
    anchors = {row["anchor"] for row in rows}
    assert {COVERAGE, "module:CP-4", "cap:custom", "cli:deploy-vii"} <= anchors
    assert {"env:CREDIT_OS_TEAMS_WEBHOOK", "env:CREDIT_OS_SEARCH_PROVIDER"} <= anchors
    # The served method and tail pairs of `requires_preparer` and its neighbours, by hand.
    for path, pairs in {
        "/api/submissions/([^/]+)/": "GET:reading POST:files DELETE:files POST:summary "
        "POST:submit POST:carry POST:public-filings",
        "/api/submissions/([^/]+)/reference-portfolio": "GET: POST: POST:/files DELETE: "
        "DELETE:/files",
        "/api/reference-portfolios/([a-z0-9_-]{1,64})": "POST: POST:/refresh POST:/files "
        "DELETE:/files",
        "/auth/accounts/([1-9][0-9]{0,17})/": "POST:disable POST:enable POST:profile-type",
        "/api/public-filings/": "GET:status GET:search GET:filings GET:documents",
    }.items():
        served = [pair.split(":") for pair in pairs.split()]
        names = {f"http:{m} {path}{tail}" for m in ql.METHODS for _, tail in served}
        assert anchors & names == {f"http:{m} {path}{tail}" for m, tail in served}, path
