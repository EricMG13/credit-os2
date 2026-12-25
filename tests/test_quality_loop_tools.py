"""`ql.py anchors` and `ql.py merge` (quality loop plan, sections 1, 3, 4 and 5).

Expected values are literals taken from the plan, never from the tool.
"""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import subprocess  # nosec B404
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
AUDIT = "docs/audit/2026-12-04-quality-loop"
_SPEC = importlib.util.spec_from_file_location("ql", REPO / AUDIT / "tools/ql.py")
assert _SPEC is not None and _SPEC.loader is not None
ql = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ql)

HEADER = (
    "Feature ID,Feature Name,User Story,Expected Behaviour,Edge Cases,Test Cases,"
    "Current Status,Defect Count,Severity,Notes,Last Tested Date"
)
SHA, OLD, DIGEST = "a" * 40, "b" * 40, "c" * 64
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


def feature(number: int = 1, **over: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": f"F-SVC-{number:03}",
        "name": "Coverage",
        "user_story": "As a reader, I read coverage",
        "expected": 'answers, "as written" (react_frontend/__init__.py:2)',
        "edge_cases": ["no desk", "no run"],
        "dependencies": ["desk"],
        "assumptions": [],
        "anchors": [COVERAGE],
        "files": [SERVER],
        "scope": "shipped",
        "notes": "",
    }
    return {**row, **over}


def case(key: str = "H01", **over: Any) -> dict[str, Any]:
    category = {"H": "happy", "E": "error", "R": "width"}[key[0]]
    row: dict[str, Any] = {
        "id": f"T-SVC-001-{key}",
        "feature_id": "F-SVC-001",
        "category": category,
        "title": f"title {key}",
        "steps": "",
        "expected": "",
        "method": "pytest",
        "server": "none",
        "ref": "",
        "assertion": "",
        "disposition": "run",
        "origin": "new",
    }
    return {**row, **over}


def defect(number: int, severity: str, status: str) -> dict[str, Any]:
    text = ("title", "reproduction", "expected", "actual", "root_cause_hypothesis")
    row: dict[str, Any] = dict.fromkeys((*text, "root_cause", "origin", "fix", "case_id"), "")
    row.update(id=f"D-SVC-{number:03}", feature_id="F-SVC-001", severity=severity)
    return {**row, "kind": "ordinary", "status": status, "history": []}


def result(key: str, status: str, iteration: int = 1, sha: str = SHA) -> dict[str, Any]:
    return {
        "case_id": f"T-SVC-001-{key}",
        "iteration": iteration,
        "sha": sha,
        "status": status,
        "source": {"path": f"{iteration}/pytest.xml", "sha256": DIGEST},
        "executed_at": f"2026-12-0{iteration}T10:00:00+00:00",
    }


class Fixture:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.put(SERVER, SERVER_CODE)
        self.config("areas", AREAS)
        self.config("anchor-sources", [{"kind": "http", "file": SERVER}])
        self.config("anchor-exclusions", [])
        self.config("dependency-only", [])
        self.rows("SVC", "features", [feature()])
        subprocess.run(["git", "init", "-q", str(root)], check=True)  # nosec B603 B607

    def put(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def config(self, name: str, value: object) -> None:
        self.put(f"{AUDIT}/tools/{name}.json", json.dumps(value))

    def rows(self, area: str, kind: str, rows: list[dict[str, Any]]) -> None:
        self.put(f"{AUDIT}/fragments/{area}/{kind}.jsonl", lines(rows))

    def results(self, rows: list[dict[str, Any]], iteration: int = 1) -> None:
        self.put(f"{AUDIT}/results/{iteration}.jsonl", lines(rows))

    def run(self, *args: str) -> int:
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True)  # nosec B603 B607
        return int(ql.main(["--root", str(self.root), *(args or ("merge",))]))

    def table(self) -> list[dict[str, str]]:
        text = (self.root / AUDIT / "quality-loop.csv").read_bytes().decode("utf-8")
        return list(csv.DictReader(io.StringIO(text, newline="")))


def lines(rows: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(row) + "\n" for row in rows)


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


LINK_FILE = "react_frontend/link.py"
LINK_PATH = "/connected/report/example"
LINK_ANCHOR = f"http:ANY {LINK_PATH}"
STALE_LINK = f"exclusion matches no unlisted link: {LINK_FILE}: {LINK_ANCHOR}"


@pytest.mark.parametrize(
    ("file", "copies", "expected"),
    [
        (LINK_FILE, 1, []),
        (LINK_FILE, 0, [STALE_LINK]),
        (LINK_FILE, 2, [f"unlisted route source {LINK_FILE}:2: {LINK_PATH}"]),
        (
            "react_frontend/moved.py",
            1,
            [f"unlisted route source react_frontend/moved.py:1: {LINK_PATH}", STALE_LINK],
        ),
    ],
    ids=["exact", "stale", "duplicate-literal", "wrong-file"],
)
def test_scoped_anchor_exclusions_match_one_literal_in_one_file(
    repo: Fixture, capsys: pytest.CaptureFixture[str], file: str, copies: int, expected: list[str]
) -> None:
    repo.put(file, f'LINK = "{LINK_PATH}"\n' * copies)
    repo.config(
        "anchor-exclusions",
        [{"file": LINK_FILE, "anchor": LINK_ANCHOR, "reason": "link builder"}],
    )
    assert repo.run("anchors") == (1 if expected else 0)
    assert capsys.readouterr().out.splitlines()[1:-1] == expected


def test_scoped_anchor_exclusion_cannot_remove_a_registered_anchor(
    repo: Fixture, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.put(LINK_FILE, f'PATH = "{LINK_PATH}"\n')
    repo.config("anchor-sources", [{"kind": "http", "file": f} for f in (SERVER, LINK_FILE)])
    repo.config(
        "anchor-exclusions",
        [{"file": LINK_FILE, "anchor": LINK_ANCHOR, "reason": "link builder"}],
    )
    out = tmp_path / "anchors.json"
    assert repo.run("anchors", "--out", str(out)) == 1
    assert STALE_LINK in capsys.readouterr().out
    assert {row["anchor"] for row in json.loads(out.read_text())} == {COVERAGE, LINK_ANCHOR}


@pytest.mark.parametrize(
    ("exclusions", "message"),
    [
        ({}, "anchor-exclusions must be a list"),
        ([None], "anchor-exclusions:1: expected an object"),
        ([{"anchor": [COVERAGE], "reason": "x"}], "anchor must be a non-empty string"),
        ([{"anchor": COVERAGE, "file": [], "reason": "x"}], "file must be a non-empty string"),
        ([{"anchor": COVERAGE, "files": SERVER, "reason": "x"}], "unknown fields: files"),
        ([{"anchor": COVERAGE}], f"exclusion needs a reason: {COVERAGE}"),
        ([{"anchor": COVERAGE, "reason": " "}], f"exclusion needs a reason: {COVERAGE}"),
        ([{"anchor": COVERAGE, "reason": True}], f"exclusion needs a reason: {COVERAGE}"),
    ],
)
def test_invalid_anchor_exclusion_does_not_remove_an_anchor(
    repo: Fixture,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    exclusions: object,
    message: str,
) -> None:
    repo.config("anchor-exclusions", exclusions)
    out = tmp_path / "anchors.json"
    assert repo.run("anchors", "--out", str(out)) == 1
    assert message in capsys.readouterr().out
    assert [row["anchor"] for row in json.loads(out.read_text())] == [COVERAGE]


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


DISPATCH = """import re

PREFIX = "/api/d"
_DROP = re.compile(r"/items/([^/]+)/drop")


def _both(handler):
    if handler.command == "GET":
        return 1
    if handler.command == "POST":
        return 2


def _read(path, *, method):
    if method != "GET":
        raise ValueError
    return path


def _dispatch(handler, url):
    path = url.path.removeprefix(PREFIX)
    if path == "/items":
        return _both(handler)
    if path in {"/view", "/list"}:
        return _read(path, method=handler.command)
    if match := _DROP.fullmatch(path):
        pass
    else:
        raise KeyError
    if handler.command != "POST":
        raise ValueError
    if "/" in path:
        return match[1]
"""


def test_a_prefix_stripping_dispatcher_gets_the_methods_its_branches_serve(
    repo: Fixture, tmp_path: Path
) -> None:
    repo.put("react_frontend/d.py", DISPATCH)
    repo.config("anchor-sources", [{"kind": "http", "file": "react_frontend/d.py"}])
    out = tmp_path / "anchors.json"
    assert repo.run("anchors", "--out", str(out)) == 1  # SERVER is now unlisted
    found = [row["anchor"] for row in json.loads(out.read_text())]
    assert [a for a in found if a.startswith("http:") and a != "http:ANY /api/d"] == [
        "http:ANY /",  # `"/" in path` searches the text; it stays unresolved
        "http:GET /items",
        "http:GET /list",
        "http:GET /view",
        "http:POST /items",
        "http:POST /items/([^/]+)/drop",
    ]


OTHER = """def _both(handler):
    if handler.command == "GET":
        return 1


def _serve(handler, name):
    label = name.removeprefix("x-")
    if label == "/thing":
        return _both(handler)
    if handler.command != "POST":
        raise ValueError
"""


def test_removeprefix_on_something_other_than_the_path_dispatches_nothing(
    repo: Fixture, tmp_path: Path
) -> None:
    repo.put("react_frontend/o.py", OTHER)
    repo.config("anchor-sources", [{"kind": "http", "file": "react_frontend/o.py"}])
    out = tmp_path / "anchors.json"
    assert repo.run("anchors", "--out", str(out)) == 1  # SERVER is now unlisted
    assert [row["anchor"] for row in json.loads(out.read_text())] == ["http:ANY /thing"]


DISPATCH_HARDENED = """PREFIX = "/api/h"


def _non_method(handler, path):
    if handler.role == "GET": return 1
    if handler.command == "GET": raise ValueError
    if handler.command != "DELETE": return 2


def _dispatch_ann(handler, url, /, *, extra=None):
    raw: str = url.path
    segment = raw.removeprefix(PREFIX)
    if segment == "/early": return 1
    if segment == "/nonmethod": return _non_method(handler, segment)
    if segment == "/x" and handler.command != "DELETE": raise ValueError
    if handler.command != "POST": raise ValueError
    if "/yoda" == segment: return 2
    if segment == "/other": return _non_method(handler, segment)


def _dispatch_pos(handler, path, /):
    if path.removeprefix(PREFIX) == "/pos" and handler.command == "PUT": return 1


def _dispatch_kw(handler, *, path):
    if path.removeprefix(PREFIX) == "/kw" and handler.command == "PATCH": return 1
"""


def test_dispatched_respects_polarity_preceding_guards_and_path_bindings(
    repo: Fixture, tmp_path: Path
) -> None:
    repo.put("react_frontend/h.py", DISPATCH_HARDENED)
    repo.config("anchor-sources", [{"kind": "http", "file": "react_frontend/h.py"}])
    out = tmp_path / "anchors.json"
    assert repo.run("anchors", "--out", str(out)) == 1
    found = [row["anchor"] for row in json.loads(out.read_text())]
    expected = [
        "http:ANY /early",
        "http:ANY /nonmethod",
        "http:DELETE /x",
        "http:PATCH /kw",
        "http:POST /other",
        "http:POST /yoda",
        "http:PUT /pos",
    ]
    assert [a for a in found if not a.endswith(" /api/h")] == expected


DISPATCH_GUARDS = """PREFIX = "/api/g"


def _negated_enclosing(handler, url):
    path = url.path.removeprefix(PREFIX)
    if handler.command != "DELETE":
        if path == "/a":
            return 1
        raise ValueError


def _branch_exits_after(handler, url, flag):
    path = url.path.removeprefix(PREFIX)
    if flag:
        if path == "/x":
            pass
        return 1
    if handler.command != "POST":
        raise ValueError


def _branch_falls_through(handler, url, flag):
    path = url.path.removeprefix(PREFIX)
    if flag:
        if path == "/fall":
            pass
    if handler.command != "POST":
        raise ValueError


def _kw_405(handler, url):
    path = url.path.removeprefix(PREFIX)
    if handler.command != "PUT":
        return Reply(status=405)
    if path == "/kw405":
        return 1
"""


def test_dispatched_handles_negated_enclosing_if_branch_return_and_keyword_405(
    repo: Fixture, tmp_path: Path
) -> None:
    repo.put("react_frontend/g.py", DISPATCH_GUARDS)
    repo.config("anchor-sources", [{"kind": "http", "file": "react_frontend/g.py"}])
    out = tmp_path / "anchors.json"
    assert repo.run("anchors", "--out", str(out)) == 1
    found = [row["anchor"] for row in json.loads(out.read_text())]
    assert sorted(a for a in found if a != "http:ANY /api/g") == [
        "http:ANY /a",
        "http:ANY /x",
        "http:POST /fall",
        "http:PUT /kw405",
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
    assert {
        "env:CREDIT_OS_SEARCH_API_KEY",
        "env:CREDIT_OS_SEARCH_PROVIDER",
        "env:CREDIT_OS_TAVILY_SEARCH_DEPTH",
        "env:CREDIT_OS_TEAMS_WEBHOOK",
        "env:TAVILY_API_KEY",
    } <= anchors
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


def test_real_repository_areas_claim_each_product_file_once() -> None:
    areas = ql.Repo(REPO)
    assert areas.product
    assert areas.area_problems() == []
    assert areas.area_of("react_frontend/signal_host.py") == "SIG"
    assert areas.area_of("web/src/pages/Kit.tsx") == "INV"
    assert areas.area_of("react_frontend/coverage.py") == "SVC"


# --- merge ---


def fails(repo: Fixture, capsys: pytest.CaptureFixture[str], *needles: str) -> None:
    assert repo.run() == 1
    printed = capsys.readouterr().out
    for needle in needles:
        assert needle in printed


def test_merge_writes_the_csv_and_check_compares_it(repo: Fixture) -> None:
    assert repo.run() == 0
    path = repo.root / AUDIT / "quality-loop.csv"
    assert path.read_bytes().split(b"\r\n")[0] == HEADER.encode()
    row = repo.table()[0]
    assert row["Expected Behaviour"] == 'answers, "as written" (react_frontend/__init__.py:2)'
    assert row["Edge Cases"] == "no desk\nno run"
    assert row["Current Status"] == "Untested"
    assert row["Notes"] == f"Dependencies: desk\nScope: shipped\nAnchors: {COVERAGE}"
    assert repo.run("merge", "--check") == 0
    path.write_bytes(path.read_bytes() + b"x")
    assert repo.run("merge", "--check") == 1


def test_removing_the_covering_feature_names_the_anchor(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.rows("SVC", "features", [feature(anchors=[])])
    fails(repo, capsys, "uncovered anchor", COVERAGE)


def test_a_second_feature_with_one_id_names_the_id(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.rows("SVC", "features", [feature(), feature()])
    fails(repo, capsys, "duplicate id F-SVC-001")


def test_a_row_missing_a_field_names_file_and_line(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = feature(2)
    del broken["user_story"]
    repo.rows("SVC", "features", [feature(), broken])
    fails(repo, capsys, "fragments/SVC/features.jsonl:2: missing field user_story")


def test_a_file_without_a_citation_is_named_unless_dependency_only(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.put("react_frontend/helper.py", "X = 1\n")
    fails(repo, capsys, "no feature cites react_frontend/helper.py")
    repo.config("dependency-only", [{"file": "react_frontend/helper.py", "reason": ""}])
    fails(repo, capsys, "needs a reason")
    repo.config("dependency-only", [{"file": "react_frontend/helper.py", "reason": "constants"}])
    assert repo.run() == 0


@pytest.mark.parametrize(
    ("kind", "row", "needle"),
    [
        ("features", feature(2, extra=1), "unknown field extra"),
        ("features", feature(2, files="x"), "files must be a list of strings"),
        ("features", feature(2, scope="other"), "scope 'other'"),
        ("features", feature(2, id="F-SVC-2"), "bad id F-SVC-2"),
        ("features", feature(2, id="F-WSH-002"), "bad id F-WSH-002"),
        ("features", feature(2, scope="inventory"), "needs inventory_reason"),
        ("features", feature(2, files=["gone.py"]), "untracked file gone.py"),
        ("cases", case(feature_id="F-SVC-009"), "unknown feature F-SVC-009"),
        ("cases", case(id="T-SVC-002-H01"), "bad id T-SVC-002-H01"),
        ("cases", case(category="error"), "bad id T-SVC-001-H01"),
        ("cases", case(disposition="Waived:too-hard"), "disposition 'Waived:too-hard'"),
        ("cases", case(disposition="N/A:later"), "disposition 'N/A:later'"),
        ("cases", case(method="read"), "method 'read'"),
        ("cases", case(title="two\nlines"), "title must be one line"),
        ("defects", defect(1, "Severe", "Open"), "severity 'Severe'"),
        ("defects", defect(1, "Low", "Waived"), "Waived needs a waiver code"),
        ("defects", {**defect(1, "Low", "Open"), "case_id": "T-SVC-001-H01"}, "unknown case"),
        ("controls", {"screen": "s", "state": "", "role": "button", "name": "Go"}, "control:s|"),
    ],
)
def test_schema_enum_id_and_link_problems(
    repo: Fixture, capsys: pytest.CaptureFixture[str], kind: str, row: dict[str, Any], needle: str
) -> None:
    repo.rows("SVC", kind, [feature(), row] if kind == "features" else [row])
    fails(repo, capsys, needle)


def test_inventory_rows_carry_no_cases(repo: Fixture, capsys: pytest.CaptureFixture[str]) -> None:
    tool = feature(id="F-INV-001", scope="inventory", anchors=[], files=[])
    repo.rows("INV", "features", [tool])
    assert repo.run() == 0
    assert [r["Current Status"] for r in repo.table()] == ["Inventory only", "Untested"]
    repo.rows("INV", "cases", [case(id="T-INV-001-H01", feature_id="F-INV-001")])
    fails(repo, capsys, "inventory feature F-INV-001 carries cases")


def test_an_inventory_row_covers_no_shipped_anchor_file_or_control(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    control = {"screen": "s", "state": "", "role": "button", "name": "Go"}
    tool = feature(id="F-INV-001", scope="inventory", anchors=[COVERAGE, "control:s|button|Go"])
    repo.rows("SVC", "features", [])
    repo.rows("INV", "features", [tool])
    repo.rows("SVC", "controls", [control])
    fails(repo, capsys, "uncovered anchor", f"no feature cites {SERVER}", "no feature anchors")


# --- inventory only outside INV: a feature no product path reaches (owner decision D152) -------

REASON = "D152: no product path reaches it (react_frontend/__init__.py:1)"


def unreached(number: int = 1, **over: Any) -> dict[str, Any]:
    return feature(number, scope="inventory", inventory_reason=REASON, **over)


def test_an_unreached_feature_covers_its_anchors_files_and_controls(repo: Fixture) -> None:
    control = "control:s|button|Go"
    repo.rows("SVC", "features", [unreached(anchors=[COVERAGE, control])])
    repo.rows("SVC", "controls", [{"screen": "s", "state": "", "role": "button", "name": "Go"}])
    assert repo.run() == 0
    row = repo.table()[0]
    assert row["Current Status"] == "Inventory only"
    assert f"Scope: inventory\nInventory reason: {REASON}\n" in row["Notes"]


def test_an_unreached_feature_covers_no_inventory_area_file(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.put("web/scripts/tool.mjs", "export {};\n")
    repo.rows("SVC", "features", [unreached(files=[SERVER, "web/scripts/tool.mjs"])])
    fails(repo, capsys, "no inventory row cites web/scripts/tool.mjs")


@pytest.mark.parametrize("over", [{}, {"inventory_reason": ""}, {"inventory_reason": " \n "}])
def test_inventory_scope_outside_inv_needs_a_reason(
    repo: Fixture, capsys: pytest.CaptureFixture[str], over: dict[str, str]
) -> None:
    repo.rows("SVC", "features", [feature(scope="inventory", **over)])
    fails(repo, capsys, "fragments/SVC/features.jsonl:1: inventory scope outside INV needs")


def test_a_shipped_feature_carries_no_inventory_reason(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.rows("SVC", "features", [feature(inventory_reason=REASON)])
    fails(repo, capsys, "inventory_reason on a shipped feature")


def test_area_inv_holds_inventory_scope_only(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.rows("INV", "features", [feature(id="F-INV-001", anchors=[], files=[])])
    fails(repo, capsys, "area INV holds inventory scope only")


def test_an_unreached_feature_keeps_existing_cases_and_no_new_run_case(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.rows("SVC", "features", [unreached()])
    kept = [case("H01", origin="existing"), case("R01", disposition="N/A:desktop-only")]
    repo.rows("SVC", "cases", kept)
    assert repo.run() == 0
    assert "T-SVC-001-H01 [happy] title H01 — Not run" in repo.table()[0]["Test Cases"]
    repo.rows("SVC", "cases", [*kept, case("E01")])
    fails(repo, capsys, "cases.jsonl:3: inventory feature F-SVC-001 carries a new run case")


@pytest.mark.parametrize(
    ("ran", "status"),
    [
        ([("H01", "Pass"), ("E01", "Fail")], "Fail"),
        ([("E01", "Fail")], "Fail"),
        ([("H01", "Pass"), ("E01", "Blocked")], "Partial"),
        ([("H01", "Pass")], "Partial"),
        ([], "Partial"),
        ([("H01", "Pass"), ("E01", "Pass")], "Inventory only"),
    ],
)
def test_an_unreached_feature_shows_fail_or_partial_before_inventory_only(
    repo: Fixture, ran: list[tuple[str, str]], status: str
) -> None:
    repo.rows("SVC", "features", [unreached()])
    repo.rows("SVC", "cases", [case(key, origin="existing") for key in ("H01", "E01")])
    repo.results([result(key, state) for key, state in ran])
    assert repo.run() == 0
    assert repo.table()[0]["Current Status"] == status


@pytest.mark.parametrize("reason", [{}, {"inventory_reason": REASON}])
def test_a_journey_is_never_inventory(
    repo: Fixture, capsys: pytest.CaptureFixture[str], reason: dict[str, str]
) -> None:
    walk = feature(id="F-JNY-01", anchors=[], files=[], scope="inventory", **reason)
    repo.rows("JNY", "features", [walk])
    fails(repo, capsys, "fragments/JNY/features.jsonl:1: a journey is a product path")


@pytest.mark.parametrize("severity", ["Critical", "High", "Medium", "UX"])
def test_a_defect_of_an_unreached_feature_is_low(
    repo: Fixture, capsys: pytest.CaptureFixture[str], severity: str
) -> None:
    repo.rows("SVC", "features", [unreached()])
    repo.rows("SVC", "defects", [defect(1, "Low", "Open")])
    assert repo.run() == 0
    repo.rows("SVC", "defects", [defect(1, severity, "Open")])
    fails(repo, capsys, f"defects.jsonl:1: inventory feature F-SVC-001 has a {severity} defect")


def test_every_inventory_file_has_an_inventory_row(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.put("web/scripts/tool.mjs", "export {};\n")
    fails(repo, capsys, "no inventory row cites web/scripts/tool.mjs")
    tool = feature(id="F-INV-001", scope="inventory", anchors=["control:s|button|Go"])
    repo.rows("INV", "features", [{**tool, "files": ["web/scripts/tool.mjs"]}])
    repo.rows("INV", "controls", [{"screen": "s", "state": "", "role": "button", "name": "Go"}])
    assert repo.run() == 0


def test_stray_fragment_files_and_unowned_files_fail(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    repo.rows("SVC", "feature", [])
    repo.rows("XXX", "features", [])
    repo.config("areas", {**AREAS, "product": ["**/*.py"]})
    repo.put("other/lost.py", "X = 1\n")
    fails(repo, capsys, "unexpected file", "unknown area XXX", "other/lost.py matches no area")


def test_a_file_claimed_by_two_areas_fails(
    repo: Fixture, capsys: pytest.CaptureFixture[str]
) -> None:
    twice = {"id": "RUN", "globs": ["react_frontend/*.py"]}
    repo.config("areas", {**AREAS, "areas": [*AREAS["areas"], twice]})
    fails(repo, capsys, f"{SERVER} is claimed by SVC and RUN")


@pytest.mark.parametrize(
    ("cases", "results", "status"),
    [
        (["H01", "E01"], [("H01", "Pass"), ("E01", "Fail")], "Fail"),
        (["H01", "E01"], [("H01", "Pass")], "Partial"),
        (["H01", "E01"], [("H01", "Pass"), ("E01", "Blocked")], "Partial"),
        (["H01", "E01"], [("H01", "Pass"), ("E01", "Pass")], "Pass"),
        (["E01"], [("E01", "Pass")], "Partial"),
    ],
)
def test_feature_status_is_derived(
    repo: Fixture, cases: list[str], results: list[tuple[str, str]], status: str
) -> None:
    repo.rows("SVC", "cases", [case(key) for key in cases])
    repo.results([result(key, state) for key, state in results])
    assert repo.run() == 0
    assert repo.table()[0]["Current Status"] == status


def test_a_pass_on_an_earlier_candidate_is_not_run(repo: Fixture) -> None:
    repo.rows("SVC", "cases", [case("H01"), case("E01")])
    repo.results([result("H01", "Pass", sha=OLD), result("E01", "Pass", sha=OLD)])
    repo.results([result("E01", "Pass", 2)], 2)
    assert repo.run() == 0
    row = repo.table()[0]
    assert row["Current Status"] == "Partial"
    assert "T-SVC-001-H01 [happy] title H01 — Not run" in row["Test Cases"]


def test_cells_for_waived_na_defects_and_removed(repo: Fixture) -> None:
    repo.rows(
        "SVC",
        "cases",
        [
            case("H01", disposition="Waived:needs-paid-run"),
            case("R01", disposition="N/A:desktop-only"),
        ],
    )
    gone = feature(2, anchors=[], files=[], notes="Removed: route deleted")
    repo.rows("SVC", "features", [gone, feature()])
    defects = [("Low", "Open"), ("High", "Owner"), ("Critical", "Verified")]
    rows = [defect(n, *pair) for n, pair in enumerate([*defects, ("High", "Not reproduced")], 1)]
    repo.rows("SVC", "defects", rows)
    assert repo.run() == 0
    first, second = repo.table()
    assert first["Test Cases"] == (
        "T-SVC-001-H01 [happy] title H01 — Waived: needs-paid-run\n"
        "T-SVC-001-R01 [width] title R01 — N/A: desktop only (DESIGN.md, owner 2026-11-25)"
    )
    assert (first["Current Status"], first["Defect Count"], first["Severity"]) == (
        "Waived",
        "3",
        "High",
    )
    assert (second["Feature ID"], second["Current Status"]) == ("F-SVC-002", "Removed")
    assert first["Last Tested Date"] == ""


@pytest.mark.parametrize(
    ("over", "needle"),
    [
        ({"sha": "abc"}, "sha must be 40 hex"),
        ({"source": {"path": "", "sha256": ""}}, "Pass needs a result file and its sha256"),
        ({"executed_at": "yesterday"}, "executed_at"),
        ({"case_id": "T-SVC-001-H09"}, "unknown case T-SVC-001-H09"),
        ({"iteration": 2}, "iteration 2 in file 1"),
    ],
)
def test_result_rows_are_checked(
    repo: Fixture, capsys: pytest.CaptureFixture[str], over: dict[str, Any], needle: str
) -> None:
    repo.rows("SVC", "cases", [case()])
    repo.results([{**result("H01", "Pass"), **over}])
    fails(repo, capsys, needle)
