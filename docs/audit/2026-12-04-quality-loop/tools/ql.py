"""The quality loop's records tool: `anchors` (plan sections 3 to 5).

`anchors` reads the entry points out of the code (`anchor-sources.json`). Every problem is
printed and any problem exits 1.
Standard library only. Anchors are a floor: an entry point built from computed strings is missed.
"""

from __future__ import annotations

import argparse
import ast
import itertools
import json
import re
import subprocess  # nosec B404
import sys
import tomllib
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath
from typing import Any

AUDIT = "docs/audit/2026-12-04-quality-loop"
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
ROUTE_PREFIXES = ("/api/", "/connected/", "/auth/", "/signal/")
LITERAL_GROUP = re.compile(r"\(((?:[\w/-]|\\.)+(?:\|(?:[\w/-]|\\.)+)*)\)(\?)?")
WRAPPED = re.compile(r"(.*)\(\?:((?:[^()]|\([^()]*\))*)\)\?")


type Row = dict[str, Any]
type Found = list[tuple[str, str, int]]  # anchor, file, line


class Repo:
    """The tracked files of a checkout and the audit folder's configuration."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.audit = root / AUDIT
        listed = subprocess.run(  # nosec B603 B607
            ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True
        )
        self.tracked = sorted(listed.stdout.decode("utf-8").split("\0")[:-1])
        self.config = self.load("areas")
        self.areas: list[Row] = self.config["areas"]
        self.product = [
            name
            for name in self.tracked
            if _matches(name, self.config["product"]) and not _matches(name, self.config["tests"])
        ]

    def load(self, name: str) -> Any:
        return json.loads(self.read(f"{AUDIT}/tools/{name}.json"))

    def read(self, name: str) -> str:
        return (self.root / name).read_text(encoding="utf-8")

    def claims(self, name: str) -> list[Row]:
        return [area for area in self.areas if _matches(name, area["globs"])]

    def area_of(self, name: str) -> str:
        claims = self.claims(name)
        return str(claims[0]["id"]) if claims else ""

    def shipped(self) -> list[str]:
        return [name for name in self.product if self.area_of(name) != "INV"]


def _matches(name: str, globs: list[str]) -> bool:
    return any(PurePosixPath(name).full_match(glob) for glob in globs)


# --- anchors ---------------------------------------------------------------------------------


def _literal(node: ast.AST) -> str | None:
    """A string constant, or an f-string with each substitution written as `{expression}`."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if not isinstance(node, ast.JoinedStr):
        return None
    return "".join(
        "{" + ast.unparse(part.value) + "}"
        if isinstance(part, ast.FormattedValue)
        else str(getattr(part, "value", ""))
        for part in node.values
    )


class Module:
    """One Python file with parent links, for finding the HTTP method a route literal serves."""

    def __init__(self, repo: Repo, name: str) -> None:
        self.name = name
        self.nodes = list(ast.walk(ast.parse(repo.read(name), filename=name)))
        self.parents = {c: node for node in self.nodes for c in ast.iter_child_nodes(node)}

    def paths(self) -> Iterator[tuple[ast.expr, str]]:
        """String literals that start with "/", except arguments of string splitting methods."""
        for node in self.nodes:
            parent = self.parents.get(node)
            if isinstance(node, ast.expr) and not isinstance(parent, ast.JoinedStr):
                text = _literal(node)
                if text is not None and text.startswith("/") and not _is_separator(parent):
                    yield node, text

    def up(self, node: ast.AST) -> Iterator[tuple[ast.AST, ast.AST]]:
        while node in self.parents:
            yield node, self.parents[node]
            node = self.parents[node]

    def stated(self, node: ast.AST) -> set[str]:
        """A method written beside the literal: `Route("GET", x)`, `("GET", x)`, or
        `command == "POST" and x`."""
        for child, parent in self.up(node):
            if isinstance(parent, ast.Call | ast.Tuple):
                items = parent.args if isinstance(parent, ast.Call) else parent.elts
                if items and child is not items[0] and _literal(items[0]) in METHODS:
                    return {str(_literal(items[0]))}
            if isinstance(parent, ast.BoolOp) and isinstance(parent.op, ast.And):
                compared = (v for v in parent.values if isinstance(v, ast.Compare))
                found = {_literal(c) for v in compared for c in v.comparators} & set(METHODS)
                if found:
                    return {str(method) for method in found}
        return set()

    def methods(self, node: ast.AST, seen: frozenset[str] = frozenset()) -> set[str]:
        """Stated beside the node, else named by its function (`_app_get`), else those of the
        functions in this file that use that function."""
        if stated := self.stated(node):
            return stated
        for _, parent in self.up(node):
            if isinstance(parent, ast.FunctionDef):
                named = {word.upper() for word in parent.name.split("_")} & set(METHODS)
                if named or parent.name in seen:
                    return named
                uses = self.uses(parent.name)
                return {m for use in uses for m in self.methods(use, seen | {parent.name})}
        return set()

    def uses(self, name: str, module: str = "self") -> list[ast.AST]:
        """Reads of `name` here (a bare name, or `module.name`)."""
        return [
            node
            for node in self.nodes
            if (module == "self" and isinstance(node, ast.Name) and node.id == name)
            and isinstance(node.ctx, ast.Load)
            or (isinstance(node, ast.Attribute) and node.attr == name)
            and isinstance(node.value, ast.Name)
            and node.value.id == module
        ]

    def constant(self, node: ast.AST) -> str | None:
        """The module-level name whose value holds `node`."""
        for _, parent in self.up(node):
            if isinstance(parent, ast.Assign | ast.AnnAssign):
                if not isinstance(self.parents[parent], ast.Module):
                    return None
                target = parent.targets[0] if isinstance(parent, ast.Assign) else parent.target
                return target.id if isinstance(target, ast.Name) else None
        return None


def _is_separator(parent: ast.AST | None) -> bool:
    cut = ("strip", "lstrip", "rstrip", "split", "rsplit", "partition", "rpartition", "join")
    return (
        isinstance(parent, ast.Call)
        and isinstance(parent.func, ast.Attribute)
        and parent.func.attr in (*cut, "replace")
    )


def _forms(pattern: str) -> list[tuple[str, dict[int, str]]]:
    """One form per alternative of each literal group (`(a|b)`, `(/a)?`) and of a trailing
    `(?:…)?`, each with the value of every capturing group in it ("" where absent)."""
    starts = [m.start() for m in re.finditer(r"(?<!\\)\((?!\?)", pattern)]
    groups = {
        starts.index(m.start()) + 1: m
        for m in LITERAL_GROUP.finditer(pattern)
        if "|" in m[1] or m[2]
    }
    choices = [m[1].split("|") + ([""] if m[2] else []) for m in groups.values()]
    found: dict[str, dict[int, str]] = {}
    for pick in itertools.product(*choices):
        values = dict.fromkeys(range(1, len(starts) + 1), "*") | dict(zip(groups, pick))
        text = pattern
        for number, group in reversed(groups.items()):  # right to left keeps the offsets
            text = text[: group.start()] + values[number] + text[group.end() :]
        if (wrap := WRAPPED.fullmatch(text)) and (whole := WRAPPED.fullmatch(pattern)):
            inside = {n: "" for n, start in enumerate(starts, 1) if start > len(whole[1])}
            found[wrap[1]] = values | inside
            text = wrap[1] + wrap[2]
        found[text] = values
    return list(found.items())


type Ask = tuple[bool, str | None]  # (the group must equal it, the value)


def _asks(node: ast.AST) -> list[tuple[ast.AST, Ask]]:
    """The group tests `x == "lit"`, `not x` and the operands of `x and …`."""
    if isinstance(node, ast.Compare) and isinstance(node.ops[0], ast.Eq):
        return [(node.left, (True, _literal(node.comparators[0])))]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return [(node.operand, (True, ""))]
    if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
        return [(operand, (False, "")) for operand in node.values]
    return []


def _aliases(nodes: list[ast.AST]) -> dict[str, str]:
    names: dict[str, str] = {}
    for node in nodes:
        if isinstance(node, ast.Assign):
            left, right = node.targets[0], node.value
            if isinstance(left, ast.Tuple) and isinstance(right, ast.Tuple):
                names.update(zip(map(ast.unparse, left.elts), map(ast.unparse, right.elts)))
            else:
                names[ast.unparse(left)] = ast.unparse(right)
    return names


def _conditions(module: Module, use: ast.AST) -> dict[int, list[Ask]]:
    """What the function holding `match = USE.fullmatch(…)` asks of each group before serving it,
    read as `match[g]` or through `name = match[g]`."""
    chain = [parent for _, parent in module.up(use)]
    target = chain[2] if len(chain) > 2 else None
    if isinstance(target, ast.NamedExpr):
        match = ast.unparse(target.target)
    elif isinstance(target, ast.Assign):
        match = ast.unparse(target.targets[0])
    else:
        return {}
    scope = next((p for p in chain if isinstance(p, ast.FunctionDef)), None)
    nodes = list(ast.walk(scope)) if scope else []
    names = _aliases(nodes)
    asked: dict[int, list[Ask]] = {}
    for node in nodes:
        for operand, ask in _asks(node):
            text = ast.unparse(operand)
            if found := re.fullmatch(rf"{re.escape(match)}\[(\d+)\]", names.get(text, text)):
                asked.setdefault(int(found[1]), []).append(ask)
    return asked


def _serves(module: Module, use: ast.AST, values: dict[int, str]) -> bool:
    return all(
        any((values.get(group, "") == wanted) is equal for equal, wanted in asks)
        for group, asks in _conditions(module, use).items()
    )


def _served(
    modules: list[Module], module: Module, node: ast.expr, values: dict[int, str]
) -> set[str]:
    """The methods a literal is served on; for a module constant, those of the uses that serve
    this form of it."""
    if methods := module.methods(node):
        return methods
    if name := module.constant(node):
        stem = PurePosixPath(module.name).stem
        for other in modules:
            for use in other.uses(name, "self" if other is module else stem):
                if _serves(other, use, values):
                    methods |= other.methods(use)
    return methods


def _http(repo: Repo, sources: list[Row]) -> list[Found]:
    modules = [Module(repo, source["file"]) for source in sources]
    results = []
    for source, module in zip(sources, modules):
        found: Found = []
        for node, text in module.paths():
            for form, values in _forms(text):
                methods = _served(modules, module, node, values) or {"ANY"}
                path = source.get("prefix", "") + form
                found += [(f"http:{m} {path}", module.name, node.lineno) for m in methods]
        results.append(found)
    return results


def _unlisted(repo: Repo, listed: set[str]) -> list[str]:
    problems = []
    for name in repo.shipped():
        if name.endswith(".py") and name not in listed:
            for node, text in Module(repo, name).paths():
                if text.startswith(ROUTE_PREFIXES):
                    problems.append(f"unlisted route source {name}:{node.lineno}: {text}")
    return problems


def _scan(name: str, text: str, pattern: str, form: str) -> Found:
    return [
        (form + match[1], name, text.count("\n", 0, match.start(1)) + 1)
        for match in re.finditer(pattern, text, re.MULTILINE)
    ]


def _client_routes(repo: Repo, source: Row) -> Found:
    """The rule of `web/scripts/route-paths.mjs`: literal `path: "/…"` properties inside exported
    `routes` / `…Routes` arrays."""
    name, found = source["file"], []
    text = repo.read(name)
    array = r"^export const (?:routes|\w+Routes)\b[^\n]*= \[\n.*?^\];"
    for block in re.finditer(array, text, re.MULTILINE | re.DOTALL):
        before = text.count("\n", 0, block.start())
        hits = _scan(name, block[0], r'\bpath:\s*"(/[^"\n]*)"', "route:")
        found += [(anchor, name, line + before) for anchor, _, line in hits]
    return found


def _client_paths(repo: Repo, source: Row) -> Found:
    name = source["file"]
    text = repo.read(name)
    compared = _scan(name, text, r'(?:===|!==)\s*"(/[^"\n]*)"', "route:")
    paired = _scan(name, text, r'\[\s*"(/[^"\n]*)",', "route:")
    regex = r"/(\^\\/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])*)/"
    return compared + paired + _scan(name, text, regex, "route:")


def _project_scripts(repo: Repo, source: Row) -> Found:
    scripts = tomllib.loads(repo.read(source["file"]))["project"]["scripts"]
    return [(f"cli:{script}", source["file"], 1) for script in scripts]


def _python_files(repo: Repo, source: Row) -> list[str]:
    return [n for n in repo.shipped() if n.endswith(".py") and _matches(n, source["files"])]


def _cli(repo: Repo, source: Row) -> Found:
    found: Found = []
    for name in _python_files(repo, source):
        module = Module(repo, name)
        guard = re.search(r"^if __name__ == .__main__.:", repo.read(name), re.MULTILINE)
        if guard or name.endswith("/__main__.py"):
            found.append((f"cli:{name}", name, 1))
        for node in module.nodes:
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            texts = [t for t in map(_literal, node.args) if t is not None]
            if node.func.attr == "add_parser":
                found += [(f"cli:{name} {t}", name, node.lineno) for t in texts[:1]]
            if node.func.attr == "add_argument":
                flags = [t for t in texts if t.startswith("--")]
                found += [(f"cli:{name} {t}", name, node.lineno) for t in flags]
    return found


def _env_key(node: ast.AST) -> tuple[ast.expr, bool] | None:
    """The key of an environment read (`os.getenv(k)`, `environ.get(k)`, `environment[k]`) and
    True; a read from a mapping named `env` or `source` gives False, and only an
    environment-style key (`A_B`) counts there."""
    if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load):
        receiver, key = node.value, node.slice
    elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args:
        if node.func.attr == "getenv":
            return node.args[0], True
        if node.func.attr != "get":
            return None
        receiver, key = node.func.value, node.args[0]
    else:
        return None
    last = ast.unparse(receiver).rsplit(".", 1)[-1]
    if last in ("environ", "environment"):
        return key, True
    return (key, False) if last in ("env", "source") else None


def _env(repo: Repo, source: Row) -> Found:
    """Environment variables read by a literal name, written in place or as a module constant."""
    modules = [Module(repo, name) for name in _python_files(repo, source)]
    constants: dict[str, set[str]] = {}
    for module in modules:
        for node in module.nodes:
            text = _literal(node) if isinstance(node, ast.expr) else None
            whole = isinstance(module.parents.get(node), ast.Assign | ast.AnnAssign)
            if whole and text is not None and (name := module.constant(node)):
                constants.setdefault(name, set()).add(text)
    for module in modules:  # a constant that names another constant
        for node in module.nodes:
            if (
                isinstance(node, ast.Name)
                and isinstance(module.parents.get(node), ast.Assign)
                and (name := module.constant(node))
            ):
                constants.setdefault(name, set()).update(constants.get(node.id, ()))
    found: Found = []
    for module in modules:
        for node in module.nodes:
            if (read := _env_key(node)) is None:
                continue
            key, certain = read
            name = ast.unparse(key).rsplit(".", 1)[-1]
            text = _literal(key)
            values = {text} if text is not None else constants.get(name, set())
            found += [
                (f"env:{value}", module.name, key.lineno)
                for value in values
                if certain or re.fullmatch(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+", value)
            ]
    return found


def _module_ids(repo: Repo, source: Row) -> Found:
    entries = json.loads(repo.read(source["file"]))
    return [(f"module:{entry['module_id']}", source["file"], 1) for entry in entries]


def _dict_keys(repo: Repo, source: Row) -> Found:
    module = Module(repo, source["file"])
    return [
        (source["prefix"] + str(_literal(key)), module.name, key.lineno)
        for node in module.nodes
        if isinstance(node, ast.Dict) and module.constant(node) == source["name"]
        for key in node.keys
        if key is not None and _literal(key) is not None
    ]


def _ts_exports(repo: Repo, source: Row) -> Found:
    name = source["file"]
    pattern = (
        r"^export (?:(?:async )?function (?=\w)|const (?=\w+ = (?:\([^;]*?\)[^;=]*|\w+ )=>))(\w+)"
    )
    return _scan(name, repo.read(name), pattern, source["prefix"])


EXTRACTORS: dict[str, Callable[[Repo, Row], Found]] = {
    "client-routes": _client_routes,
    "client-paths": _client_paths,
    "project-scripts": _project_scripts,
    "cli": _cli,
    "env": _env,
    "module-ids": _module_ids,
    "dict-keys": _dict_keys,
    "ts-exports": _ts_exports,
}


def label(source: Row) -> str:
    where = source.get("file") or ",".join(source["files"])
    return " ".join(filter(None, (source["kind"], where, source.get("name"))))


def anchors(repo: Repo) -> tuple[list[Row], list[str]]:
    sources: list[Row] = repo.load("anchor-sources")
    web = [s for s in sources if s["kind"] == "http"]
    pairs = list(zip(web, _http(repo, web)))
    pairs += [(s, EXTRACTORS[s["kind"]](repo, s)) for s in sources if s["kind"] != "http"]
    problems = [f"source yields no anchor: {label(s)}" for s, found in pairs if not found]
    problems += _unlisted(repo, {s["file"] for s in web})
    rows: dict[str, Row] = {}
    for source, found in pairs:
        for anchor, name, line in sorted(found, key=lambda hit: hit[1:]):
            row = rows.setdefault(
                anchor, {"anchor": anchor, "file": name, "line": line, "sources": []}
            )
            if label(source) not in row["sources"]:
                row["sources"].append(label(source))
    for entry in repo.load("anchor-exclusions"):
        if not entry.get("reason"):
            problems.append(f"exclusion needs a reason: {entry.get('anchor')}")
        if rows.pop(entry.get("anchor"), None) is None:
            problems.append(f"exclusion matches no anchor: {entry.get('anchor')}")
    return [rows[anchor] for anchor in sorted(rows)], problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ql", description="Quality loop records.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser("anchors", help="extract entry points into anchors.json")
    extract.add_argument("--out", type=Path, help="default: anchors.json in the audit folder")
    args = parser.parse_args(argv)
    repo = Repo(args.root)
    rows, problems = anchors(repo)
    out = args.out or repo.audit / "anchors.json"
    out.write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
    print(f"anchors: {len(rows)} written to {out}")
    for problem in problems:
        print(problem)
    if problems:
        print(f"{args.command}: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
