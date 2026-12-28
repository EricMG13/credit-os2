"""The quality loop's records tool: `anchors`, `merge [--check]`, `run`, `results` and
`exit-check` (plan sections 3 to 5, 10 and 12).

`anchors` reads the entry points out of the code (`anchor-sources.json`). `merge` validates the
per-area fragments, checks that anchors, crawled controls and product files are covered, derives
statuses and writes `quality-loop.csv`. `run` is the only way a suite is executed (offline, from a
clean tree, leaving a manifest), `results` derives result rows from that evidence, and
`exit-check` says whether the loop may stop. Every problem is printed and any problem exits 1.
Two things only the owner decides, each with `decision` (D<number>) and `decision_reason`: a
defect `Waived` with `waiver: owner-decision`, and a planned new case with the disposition
`Not written:owner-decision`, which never counts as run or passed.
Standard library only. Anchors are a floor: an entry point built from computed strings is missed.
"""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import io
import itertools
import json
import os
import re
import shutil
import subprocess  # nosec B404
import sys
import tomllib
import xml.etree.ElementTree as ET  # nosec B405
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, NamedTuple

AUDIT = "docs/audit/2026-12-04-quality-loop"
HEADER_LINE = (
    "Feature ID,Feature Name,User Story,Expected Behaviour,Edge Cases,Test Cases,"
    "Current Status,Defect Count,Severity,Notes,Last Tested Date"
)
CATEGORIES = {
    "H": "happy",
    "E": "error",
    "B": "boundary",
    "I": "invalid",
    "S": "security",
    "P": "performance",
    "R": "width",
    "J": "journey",
}
WAIVERS = ("hostile-input", "needs-paid-run", "needs-credentials", "needs-work-pc")
NOT_APPLICABLE = ("desktop-only", "no-stated-budget", "no-auth-surface", "no-input")
DESKTOP_ONLY = "N/A: desktop only (DESIGN.md, owner 2026-11-25)"
RESULT_STATUSES = ("Pass", "Fail", "Blocked", "Not run")
SEVERITIES = ("Critical", "High", "Medium", "Low", "UX")  # highest first
CLOSED = ("Verified", "Not reproduced", "Waived")
DEFECT_STATUSES = ("Imported", "Open", "Fixing", "Fixed", "Low batch", "Owner", *CLOSED)
OWNER = "owner-decision"  # the waiver code of a defect, and the reason a case is not written
NOT_WRITTEN = f"Not written:{OWNER}"
DECISION = ("decision", "decision_reason")
DECISION_ID = r"D[1-9][0-9]*"
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
ROUTE_PREFIXES = ("/api/", "/connected/", "/auth/", "/signal/")
LITERAL_GROUP = re.compile(r"\(((?:[\w/-]|\\.)+(?:\|(?:[\w/-]|\\.)+)*)\)(\?)?")
WRAPPED = re.compile(r"(.*)\(\?:((?:[^()]|\([^()]*\))*)\)\?")


def _schema(text: str, lists: str = "", **enums: tuple[str, ...]) -> dict[str, Any]:
    fields: dict[str, Any] = dict.fromkeys(text.split(), str)
    fields.update(dict.fromkeys(lists.split(), list))
    return {**fields, **enums}


SCHEMAS: dict[str, dict[str, Any]] = {
    "features": _schema(
        "id name user_story expected notes inventory_reason",
        "edge_cases dependencies assumptions anchors files",
        scope=("shipped", "inventory"),
    ),
    "cases": _schema(
        "id feature_id title steps expected ref assertion disposition decision decision_reason",
        category=tuple(CATEGORIES.values()),
        method=("pytest", "vitest", "node-test", "browser"),
        server=("none", "proof", "live-harness", "preview", "from-disk"),
        origin=("existing", "new"),
    ),
    "defects": _schema(
        "id feature_id case_id title reproduction expected actual root_cause_hypothesis "
        "root_cause origin fix decision decision_reason",
        "history",
        waiver=(OWNER,),
        severity=SEVERITIES,
        kind=("ordinary", *WAIVERS),
        status=DEFECT_STATUSES,
    ),
    "controls": _schema("screen state role name"),
    "results": {
        **_schema("case_id sha executed_at", status=RESULT_STATUSES),
        "iteration": int,
        "source": dict,
    },
}

# Asked only of an inventory feature outside area INV, and of the two owner decisions.
OPTIONAL = ("inventory_reason", "waiver", *DECISION)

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

    def area_problems(self) -> list[str]:
        """Every product file has an area, and apart from the `priority` areas (matched first)
        and the `remainder` areas (what is left) no two areas claim one file."""
        problems = []
        for name in self.product:
            claims = self.claims(name)
            if not claims:
                problems.append(f"{name} matches no area")
            elif claims[0].get("role") != "priority":
                own = [area["id"] for area in claims if not area.get("role")]
                if len(own) > 1:
                    problems.append(f"{name} is claimed by {' and '.join(own)}")
        return problems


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


_METHOD_NAMES = frozenset({"method", "command"})


def _is_method_expr(node: ast.expr) -> bool:
    if isinstance(node, ast.Name):
        return node.id in _METHOD_NAMES
    return isinstance(node, ast.Attribute) and node.attr in _METHOD_NAMES


def _literal_methods(node: ast.expr) -> set[str]:
    elts = node.elts if isinstance(node, ast.Tuple | ast.List | ast.Set) else (node,)
    return {_literal(elt) or "" for elt in elts} & set(METHODS)


def _method_compare(part: ast.Compare) -> tuple[bool, set[str]] | None:
    if len(part.ops) != 1 or len(part.comparators) != 1:
        return None
    op, left, right = part.ops[0], part.left, part.comparators[0]
    if isinstance(op, ast.Eq | ast.NotEq) and (_is_method_expr(left) or _is_method_expr(right)):
        expr = right if _is_method_expr(left) else left
        return isinstance(op, ast.Eq), _literal_methods(expr)
    if isinstance(op, ast.In | ast.NotIn) and _is_method_expr(left):
        return isinstance(op, ast.In), _literal_methods(right)
    return None


def _is_405_return(stmt: ast.stmt) -> bool:
    if not isinstance(stmt, ast.Return) or not isinstance(stmt.value, ast.Call):
        return False
    values = [*stmt.value.args, *(kw.value for kw in stmt.value.keywords if kw.arg == "status")]
    return any(isinstance(value, ast.Constant) and value.value == 405 for value in values)


def _exits(stmts: list[ast.stmt], *, refusal: bool = False) -> bool:
    if not stmts:
        return False
    last = stmts[-1]
    direct = _is_405_return(last) if refusal else isinstance(last, ast.Return)
    if isinstance(last, ast.Raise) or direct:
        return True
    return (
        isinstance(last, ast.If)
        and _exits(last.body, refusal=refusal)
        and _exits(last.orelse, refusal=refusal)
    )


def _unwrap_not(expr: ast.expr) -> tuple[bool, ast.expr]:
    negated = False
    while isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
        negated = not negated
        expr = expr.operand
    return negated, expr


def _guard_methods(stmt: ast.If) -> set[str]:
    """Methods allowed through by a pure refusal guard on `method`/`command`."""
    if not _exits(stmt.body, refusal=True):
        return set()
    test = stmt.test
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And):
        parts = test.values
    else:
        parts = [test]
    found: set[str] = set()
    for part in parts:
        negated, inner = _unwrap_not(part)
        if not isinstance(inner, ast.Compare):
            return set()
        parsed = _method_compare(inner)
        if parsed is None or not parsed[1]:
            return set()
        positive = not parsed[0] if negated else parsed[0]
        if positive:
            return set()
        found |= parsed[1]
    return found


def _positive_methods(expr: ast.expr, *, negated: bool = False) -> set[str]:
    """Methods required when `expr` holds (or fails when `negated` is true)."""
    inner_neg, inner = _unwrap_not(expr)
    neg = negated ^ inner_neg
    if isinstance(inner, ast.Compare):
        parsed = _method_compare(inner)
        if parsed is None:
            return set()
        positive = not parsed[0] if neg else parsed[0]
        return parsed[1] if positive else set()
    if isinstance(inner, ast.BoolOp):
        is_and = isinstance(inner.op, ast.And) ^ neg
        parts = [_positive_methods(value, negated=neg) for value in inner.values]
        if is_and or (parts and all(parts)):
            return {method for part in parts for method in part}
    return set()


def _enclosing_suite(parent: ast.AST, child: ast.AST) -> list[ast.stmt] | None:
    suites: tuple[list[ast.stmt], ...] = ()
    if isinstance(parent, ast.If | ast.For | ast.AsyncFor | ast.While):
        suites = (parent.body, parent.orelse)
    elif isinstance(parent, ast.Try | ast.TryStar):
        suites = (parent.body, parent.orelse, parent.finalbody)
    elif isinstance(parent, ast.With | ast.AsyncWith | ast.ExceptHandler | ast.match_case):
        suites = (parent.body,)
    return next((suite for suite in suites if any(stmt is child for stmt in suite)), None)


def _suite_guards(
    suite: list[ast.stmt], target: ast.stmt, falls_through: bool
) -> tuple[set[str], bool]:
    """Refusal guards in `suite` governing `target`, and whether control can fall past `suite`."""
    idx = next((i for i, stmt in enumerate(suite) if stmt is target), None)
    if idx is None:
        return set(), falls_through
    found: set[str] = set()
    for stmt in suite[:idx]:
        if isinstance(stmt, ast.If):
            found |= _guard_methods(stmt)
    if not falls_through:
        return found, False
    for stmt in suite[idx + 1 :]:
        if isinstance(stmt, ast.If):
            found |= _guard_methods(stmt)
        if _exits([stmt]):
            return found, False
    return found, True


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
                found = {m for use in uses for m in self.methods(use, seen | {parent.name})}
                return found or self.dispatched(node, parent)
        return set()

    def _compare_polarity(self, part: ast.Compare) -> tuple[bool, ast.If | None]:
        """Whether `part` is negated and the enclosing `If` whose test holds it."""
        negated = False
        for child, parent in self.up(part):
            if isinstance(parent, ast.UnaryOp) and isinstance(parent.op, ast.Not):
                negated = not negated
            elif isinstance(parent, ast.If) and parent.test is child:
                return negated, parent
            elif not isinstance(parent, ast.BoolOp):
                break
        return negated, None

    def compared(self, scope: ast.AST) -> set[str]:
        """Methods served according to comparisons on `method`/`command` in `scope`."""
        found: set[str] = set()
        for part in ast.walk(scope):
            if not isinstance(part, ast.Compare):
                continue
            parsed = _method_compare(part)
            if parsed is None or not parsed[1]:
                continue
            positive, methods = parsed
            negated, if_node = self._compare_polarity(part)
            positive = not positive if negated else positive
            refusal = if_node is not None and _exits(if_node.body, refusal=True)
            if (positive and not refusal) or (not positive and refusal):
                found |= methods
        return found

    @staticmethod
    def strips_path(function: ast.FunctionDef) -> bool:
        """Does it call `removeprefix` on a request path: `x.path`, a parameter named `path`, or
        a name bound from `x.path`?"""
        params = (*function.args.posonlyargs, *function.args.args, *function.args.kwonlyargs)
        paths = {a.arg for a in params if a.arg == "path"}
        for n in ast.walk(function):
            if (
                isinstance(n, ast.Assign | ast.AnnAssign)
                and isinstance(n.value, ast.Attribute)
                and n.value.attr == "path"
            ):
                targets = n.targets if isinstance(n, ast.Assign) else (n.target,)
                paths |= {ast.unparse(t) for t in targets}
        return any(
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute)
            and n.func.attr == "removeprefix"
            and (
                isinstance(n.func.value, ast.Attribute)
                and n.func.value.attr == "path"
                or ast.unparse(n.func.value) in paths
            )
            for n in ast.walk(function)
        )

    def _preceding_guards(self, branch: ast.If, function: ast.FunctionDef) -> set[str]:
        """Method guards in `function` that govern `branch`."""
        found: set[str] = set()
        falls_through = not _exits(branch.body)
        for child, parent in self.up(branch):
            if parent is function:
                if isinstance(child, ast.stmt):
                    guards, _ = _suite_guards(function.body, child, falls_through)
                    found |= guards
                break
            if isinstance(parent, ast.If):
                if any(stmt is child for stmt in parent.body):
                    found |= _positive_methods(parent.test)
                elif any(stmt is child for stmt in parent.orelse):
                    found |= _positive_methods(parent.test, negated=True)
            suite = _enclosing_suite(parent, child)
            if suite is not None and isinstance(child, ast.stmt):
                guards, falls_through = _suite_guards(suite, child, falls_through)
                found |= guards
        return found

    def dispatched(self, node: ast.AST, function: ast.FunctionDef) -> set[str]:
        """A path compared in an `if` of a function that strips a prefix off the request path
        (`path = url.path.removeprefix(P)`) and dispatches on the rest: the methods compared
        by the branch or the functions of this file that the `if` calls, else the guards
        that govern the branch."""
        if not self.strips_path(function):
            return set()
        branch = next((p for c, p in self.up(node) if isinstance(p, ast.If) and c is p.test), None)
        parent = self.parents.get(node)
        if (
            isinstance(parent, ast.Compare)
            and parent.left is node
            and any(isinstance(op, ast.In | ast.NotIn) for op in parent.ops)
        ):
            return set()  # `"/" in segment` searches the text; it is not the path compared
        if branch is None:
            return set()
        called = {
            n.func.id
            for part in branch.body
            for n in ast.walk(part)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }
        found: set[str] = set()
        for other in self.nodes:
            if isinstance(other, ast.FunctionDef) and other.name in called:
                found |= self.compared(other)
        for part in (branch.test, *branch.body):
            found |= self.compared(part)
        return found or self._preceding_guards(branch, function)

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

    def has_path_tail(self, node: ast.expr) -> bool:
        """Whether dispatch matches this prefix and then strips it to read the path tail."""
        if (name := self.constant(node)) is None:
            return False
        operations: set[str] = set()
        for use in self.uses(name):
            call = self.parents[use]
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.args == [use]
                and _is_request_path(call.func.value)
            ):
                operations.add(call.func.attr)
        return {"startswith", "removeprefix"} <= operations


def _is_request_path(node: ast.expr) -> bool:
    return (isinstance(node, ast.Name) and node.id == "path") or (
        isinstance(node, ast.Attribute) and node.attr == "path"
    )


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
            forms = _forms(text)
            if text.endswith("/") and module.has_path_tail(node):
                forms.append((f"{text}{{var}}", {}))
            for form, values in forms:
                methods = _served(modules, module, node, values) or {"ANY"}
                path = source.get("prefix", "") + form
                found += [(f"http:{m} {path}", module.name, node.lineno) for m in methods]
        results.append(found)
    return results


def _unlisted(repo: Repo, listed: set[str], exclusions: set[tuple[str, str]]) -> list[str]:
    """Find route-like literals outside the registry, accounting for file-scoped links."""
    links = exclusions.copy()
    problems = []
    for name in repo.shipped():
        if not name.endswith(".py") or name in listed:
            continue
        for node, text in Module(repo, name).paths():
            if not text.startswith(ROUTE_PREFIXES):
                continue
            link = (name, f"http:ANY {text}")
            if link in links:
                links.remove(link)
            else:
                problems.append(f"unlisted route source {name}:{node.lineno}: {text}")
    problems.extend(
        f"exclusion matches no unlisted link: {name}: {anchor}" for name, anchor in sorted(links)
    )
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


def _anchor_exclusions(repo: Repo, problems: list[str]) -> tuple[list[str], set[tuple[str, str]]]:
    """Validate exclusions before they can remove an anchor or unlisted literal."""
    config: object = repo.load("anchor-exclusions")
    if not isinstance(config, list):
        problems.append("anchor-exclusions must be a list")
        return [], set()
    unscoped: list[str] = []
    links: set[tuple[str, str]] = set()
    for number, entry in enumerate(config, 1):
        where = f"anchor-exclusions:{number}"
        if not isinstance(entry, dict):
            problems.append(f"{where}: expected an object")
            continue
        if extra := entry.keys() - {"anchor", "file", "reason"}:
            problems.append(f"{where}: unknown fields: {', '.join(sorted(extra))}")
            continue
        anchor, reason = entry.get("anchor"), entry.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            problems.append(f"exclusion needs a reason: {anchor}")
            continue
        if not isinstance(anchor, str) or not anchor.strip():
            problems.append(f"{where}: anchor must be a non-empty string")
        elif "file" not in entry:
            unscoped.append(anchor)
        elif isinstance(name := entry["file"], str) and name.strip():
            links.add((name, anchor))
        else:
            problems.append(f"{where}: file must be a non-empty string")
    return unscoped, links


def anchors(repo: Repo) -> tuple[list[Row], list[str]]:
    sources: list[Row] = repo.load("anchor-sources")
    web = [s for s in sources if s["kind"] == "http"]
    pairs = list(zip(web, _http(repo, web)))
    pairs += [(s, EXTRACTORS[s["kind"]](repo, s)) for s in sources if s["kind"] != "http"]
    problems = [f"source yields no anchor: {label(s)}" for s, found in pairs if not found]
    unscoped, links = _anchor_exclusions(repo, problems)
    problems += _unlisted(repo, {s["file"] for s in web}, links)
    rows: dict[str, Row] = {}
    for source, found in pairs:
        for anchor, name, line in sorted(found, key=lambda hit: hit[1:]):
            row = rows.setdefault(
                anchor, {"anchor": anchor, "file": name, "line": line, "sources": []}
            )
            if label(source) not in row["sources"]:
                row["sources"].append(label(source))
    for anchor in unscoped:
        if rows.pop(anchor, None) is None:
            problems.append(f"exclusion matches no anchor: {anchor}")
    return [rows[anchor] for anchor in sorted(rows)], problems


# --- merge -----------------------------------------------------------------------------------


def _field_problem(key: str, kind: Any, value: Any) -> str | None:
    if isinstance(kind, tuple):
        return None if value in kind else f"{key} {value!r} not in {list(kind)}"
    if kind is list:
        good = isinstance(value, list) and all(isinstance(item, str) for item in value)
        return None if good else f"{key} must be a list of strings"
    return None if type(value) is kind else f"{key} must be {kind.__name__}"


def read_rows(path: Path, kind: str, where: str, problems: list[str]) -> list[Row]:
    """The rows of one JSON Lines file that fit the schema; each other row is a problem."""
    rows = []
    schema = SCHEMAS[kind]
    for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        if not line.strip():
            continue
        at = f"{where}:{number}"
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            problems.append(f"{at}: not JSON: {error.msg}")
            continue
        if not isinstance(row, dict):
            problems.append(f"{at}: not an object")
            continue
        found = [f"missing field {key}" for key in schema if key not in {*row, *OPTIONAL}]
        found += [f"unknown field {key}" for key in row if key not in schema]
        checks = (_field_problem(k, v, row[k]) for k, v in schema.items() if k in row)
        found += [problem for problem in checks if problem]
        problems += [f"{at}: {problem}" for problem in found]
        if not found:
            rows.append({**row, "_at": at})
    return rows


def fragments(repo: Repo, problems: list[str]) -> dict[str, list[Row]]:
    rows: dict[str, list[Row]] = {kind: [] for kind in SCHEMAS if kind != "results"}
    areas = {area["id"] for area in repo.areas}
    base = repo.audit / "fragments"
    for path in sorted(p for p in base.rglob("*") if p.is_file()):
        where = path.relative_to(repo.audit).as_posix()
        parts = path.relative_to(base).parts
        if len(parts) != 2 or path.suffix != ".jsonl" or path.stem not in rows:
            problems.append(f"unexpected file {where}")
        elif parts[0] not in areas:
            problems.append(f"{where}: unknown area {parts[0]}")
        else:
            found = read_rows(path, path.stem, where, problems)
            rows[path.stem] += [{**row, "_area": parts[0]} for row in found]
    return rows


def _by_id(rows: list[Row], pattern: Callable[[Row], str], problems: list[str]) -> dict[str, Row]:
    found: dict[str, Row] = {}
    for row in rows:
        if not re.fullmatch(pattern(row), row["id"]):
            problems.append(f"{row['_at']}: bad id {row['id']} (want {pattern(row)})")
        if row["id"] in found:
            problems.append(f"{row['_at']}: duplicate id {row['id']}")
        found.setdefault(row["id"], row)
    return found


def _feature_pattern(row: Row) -> str:
    return rf"F-{row['_area']}-\d{{{2 if row['_area'] == 'JNY' else 3}}}"


def _case_pattern(row: Row) -> str:
    """`T-<AREA>-<feature number>-<K><NN>`, K the letter of the case's category."""
    number = row["feature_id"].rsplit("-", 1)[-1]
    digits = rf"0?{re.escape(number)}" if row["_area"] == "JNY" else re.escape(number)
    letter = next(k for k, name in CATEGORIES.items() if name == row["category"])
    return rf"T-{row['_area']}-{digits}-{letter}\d\d"


def _removed(feature: Row) -> bool:
    return bool(re.match(r"Removed: \S", feature["notes"]))


def _unreached(feature: Row) -> bool:
    """Inventory only outside area INV: a feature of a shipped area that no product path reaches
    (owner decision D152). It covers its anchors and files, its existing tests still run, and it
    owes no happy pass."""
    return bool(feature["scope"] == "inventory" and feature["_area"] != "INV")


def _reason(feature: Row) -> str:
    return " ".join(str(feature.get("inventory_reason", "")).split())


def _scope_problems(row: Row) -> list[str]:
    problems = []
    if row["_area"] == "INV" and row["scope"] != "inventory":
        problems.append("area INV holds inventory scope only")
    if row["_area"] == "JNY" and row["scope"] != "shipped":
        problems.append("a journey is a product path: area JNY holds shipped scope only")
    elif _unreached(row) and not _reason(row):
        problems.append("inventory scope outside INV needs inventory_reason (ruling or evidence)")
    if row["scope"] == "shipped" and _reason(row):
        problems.append("inventory_reason on a shipped feature")
    return [f"{row['_at']}: {problem}" for problem in problems]


def _link_problems(row: Row, features: dict[str, Row]) -> list[str]:
    feature = features.get(row["feature_id"])
    if feature is None:
        return [f"{row['_at']}: unknown feature {row['feature_id']}"]
    if feature["_area"] != row["_area"]:
        return [f"{row['_at']}: {row['feature_id']} belongs to area {feature['_area']}"]
    return []


def _decision_problems(row: Row, claimed: bool, form: str) -> list[str]:
    """An owner decision names its id and reason; nothing else carries either field."""
    at = row["_at"]
    if not claimed:
        return [f"{at}: {key} without an {OWNER}" for key in DECISION if key in row]
    problems = []
    if not re.fullmatch(DECISION_ID, row.get("decision", "")):
        problems.append(f"{at}: {form} needs a decision D<number>, not {row.get('decision', '')!r}")
    if not row.get("decision_reason", "").strip():
        problems.append(f"{at}: {form} needs a decision_reason")
    return problems


def _case_problems(row: Row, features: dict[str, Row]) -> list[str]:
    problems = _link_problems(row, features)
    allowed = ["run", *(f"Waived:{c}" for c in WAIVERS), *(f"N/A:{r}" for r in NOT_APPLICABLE)]
    unwritten = row["disposition"] == NOT_WRITTEN
    problems += _decision_problems(row, unwritten, NOT_WRITTEN)
    if unwritten and row["origin"] != "new":
        problems.append(f"{row['_at']}: only a planned new case can be not written")
    if row["disposition"] not in (*allowed, NOT_WRITTEN):
        problems.append(f"{row['_at']}: disposition {row['disposition']!r} is not allowed")
    if "\n" in row["title"]:
        problems.append(f"{row['_at']}: title must be one line")
    feature = features.get(row["feature_id"])
    if feature and feature["scope"] == "inventory":
        at = f"{row['_at']}: inventory feature {row['feature_id']}"
        if feature["_area"] == "INV":
            problems.append(f"{at} carries cases")
        elif (row["origin"], row["disposition"]) == ("new", "run"):
            problems.append(f"{at} carries a new run case; remove it")
    return problems


def _defect_problems(row: Row, features: dict[str, Row], cases: dict[str, Row]) -> list[str]:
    problems = _link_problems(row, features)
    if row["case_id"] and row["case_id"] not in cases:
        problems.append(f"{row['_at']}: unknown case {row['case_id']}")
    elif row["case_id"] and cases[row["case_id"]]["feature_id"] != row["feature_id"]:
        problems.append(f"{row['_at']}: case {row['case_id']} is of another feature")
    feature = features.get(row["feature_id"])
    if feature and _unreached(feature) and row["severity"] != "Low":
        at = f"{row['_at']}: inventory feature {row['feature_id']}"
        problems.append(f"{at} has a {row['severity']} defect; its defects are Low")
    owned = "waiver" in row
    problems += _decision_problems(row, owned, f"waiver {OWNER}")
    if owned and row["status"] != "Waived":
        problems.append(f"{row['_at']}: waiver {OWNER} needs status Waived, not {row['status']}")
    if row["status"] == "Waived" and row["kind"] == "ordinary" and not owned:
        problems.append(f"{row['_at']}: Waived needs a waiver code in kind or waiver")
    case = cases.get(row["case_id"])
    return problems + (_unwritten_defect(row, case) if case else [])


def _unwritten_defect(row: Row, case: Row) -> list[str]:
    """A defect whose case was not written is neither serious and open, nor closed by running."""
    if case["disposition"] != NOT_WRITTEN:
        return []
    status, severity = row["status"], row["severity"]
    if status not in CLOSED and severity in ("Critical", "High"):
        why = f"case {case['id']} of an open {severity} defect cannot be not written"
    elif status in ("Verified", "Not reproduced"):
        why = f"{status} needs an executed case; {case['id']} is not written"
    else:
        return []
    return [f"{row['_at']}: {why}"]


def _recorded_problems(repo: Repo, cases: list[Row]) -> list[str]:
    """A case with a result row in any iteration was written. Asked here, before `results` could
    rewrite an iteration without the row."""
    unwritten = {case["id"] for case in cases if case["disposition"] == NOT_WRITTEN}
    problems: list[str] = []
    for path in sorted((repo.audit / "results").glob("*.jsonl")) if unwritten else []:
        for row in read_rows(path, "results", f"results/{path.name}", problems):
            if row["case_id"] in unwritten:
                why = f"{row['case_id']} is not written but has a recorded result"
                problems.append(f"{row['_at']}: {why}")
    return problems


def records(repo: Repo, problems: list[str]) -> tuple[dict[str, Row], list[Row], list[Row], Any]:
    """Features by id, cases, defects and controls, with ids and links checked."""
    rows = fragments(repo, problems)
    features = _by_id(rows["features"], _feature_pattern, problems)
    cases = _by_id(rows["cases"], _case_pattern, problems)
    _by_id(rows["defects"], lambda row: rf"D-{row['_area']}-\d{{3}}", problems)
    for row in features.values():
        problems += _scope_problems(row)
        if not _removed(row):
            missing = sorted(set(row["files"]) - set(repo.tracked))
            problems += [f"{row['_at']}: untracked file {name}" for name in missing]
    for row in rows["cases"]:
        problems += _case_problems(row, features)
    for row in rows["defects"]:
        problems += _defect_problems(row, features, cases)
    problems += _recorded_problems(repo, list(cases.values()))
    return features, list(cases.values()), rows["defects"], rows["controls"]


def _result_problems(row: Row, number: str) -> list[str]:
    problems = []
    if str(row["iteration"]) != number:
        problems.append(f"iteration {row['iteration']} in file {number}")
    if not re.fullmatch(r"[0-9a-f]{40}", row["sha"]):
        problems.append("sha must be 40 hex digits")
    ran = row["status"] in ("Pass", "Fail")
    path, digest = (str(row["source"].get(key, "")) for key in ("path", "sha256"))
    if path and (
        not re.fullmatch(rf"{re.escape(number)}/[^/]+", path)
        or PurePosixPath(path).name in (".", "..")
    ):
        problems.append(f"source path must be {number}/<result file>, in the evidence folder")
    if ran and not (path and re.fullmatch(r"[0-9a-f]{64}", digest)):
        problems.append(f"{row['status']} needs a result file and its sha256")
    if ran or row["executed_at"]:
        try:
            zone = datetime.fromisoformat(row["executed_at"]).tzinfo
        except ValueError:
            zone = None
        if zone is None:
            problems.append(f"executed_at {row['executed_at']!r} is not ISO 8601 with a zone")
    return [f"{row['_at']}: {problem}" for problem in problems]


def results(repo: Repo, cases: list[Row], problems: list[str]) -> tuple[dict[str, list[Row]], str]:
    """Result rows by case, oldest iteration first, and the current candidate: the one SHA of the
    highest iteration."""
    known = {row["id"] for row in cases}
    by_case: dict[str, list[Row]] = {}
    candidate = ""
    paths = list((repo.audit / "results").glob("*.jsonl"))
    problems += [f"results file {p.name} is not <iteration>.jsonl" for p in paths if not _number(p)]
    for path in sorted(filter(_number, paths), key=_number):
        rows = read_rows(path, "results", f"results/{path.name}", problems)
        seen: set[str] = set()
        for row in rows:
            problems += _result_problems(row, path.stem)
            if row["case_id"] not in known:
                problems.append(f"{row['_at']}: unknown case {row['case_id']}")
            if row["case_id"] in seen:
                problems.append(f"{row['_at']}: second result for {row['case_id']}")
            seen.add(row["case_id"])
            by_case.setdefault(row["case_id"], []).append(row)
        shas = sorted({row["sha"] for row in rows})
        if len(shas) > 1:
            problems.append(f"results/{path.name}: more than one sha: {', '.join(shas)}")
        candidate = shas[0] if shas else candidate
    return by_case, candidate


def _number(path: Path) -> int:
    return int(path.stem) if re.fullmatch(r"[1-9]\d*", path.stem) else 0


def coverage_problems(repo: Repo, features: dict[str, Row], controls: list[Row]) -> list[str]:
    live = [row for row in features.values() if not _removed(row)]
    ships = [row for row in live if row["_area"] != "INV"]  # INV covers inventory paths only
    anchored = {anchor for row in ships for anchor in row["anchors"]}
    listed = {anchor for row in live for anchor in row["anchors"]}
    found, problems = anchors(repo)
    problems += [
        f"uncovered anchor {a['anchor']} ({a['file']}:{a['line']})"
        for a in found
        if a["anchor"] not in anchored
    ]
    for row in controls:
        control = f"control:{row['screen']}|{row['role']}|{row['name']}"
        if control not in (listed if row["_area"] == "INV" else anchored):
            problems.append(f"{row['_at']}: no feature anchors {control}")
    shipped = repo.shipped()
    inventoried = {name for row in live if row["_area"] == "INV" for name in row["files"]}
    problems += [
        f"no inventory row cites {name}"
        for name in repo.product
        if name not in shipped and name not in inventoried
    ]
    cited = {name for row in ships for name in row["files"]}
    for entry in repo.load("dependency-only"):
        if not entry.get("reason"):
            problems.append(f"dependency-only entry needs a reason: {entry.get('file')}")
        elif entry.get("file") not in shipped:
            problems.append(f"dependency-only names no shipped file: {entry.get('file')}")
        else:
            cited.add(entry["file"])
    problems += [f"no feature cites {name}" for name in shipped if name not in cited]
    return problems + repo.area_problems()


def case_status(case: Row, history: list[Row], candidate: str) -> str:
    kind, _, reason = case["disposition"].partition(":")
    if kind == "Waived":
        return f"Waived: {reason}"
    if kind == "N/A":
        return DESKTOP_ONLY if reason == "desktop-only" else f"N/A: {reason}"
    if kind == "Not written":
        return f"Not written: owner decision {_stated(case, 'decision')}"
    if not history:
        return "Not run"
    latest = history[-1]
    # A pass counts only on the current candidate; an older failure stays until it is re-run.
    if latest["status"] == "Pass" and latest["sha"] != candidate:
        return "Not run"
    return str(latest["status"])


def feature_status(feature: Row, cases: list[tuple[Row, str]]) -> str:
    if _removed(feature):
        return "Removed"
    every = {status.partition(":")[0] for _, status in cases}
    states = every - {"N/A", "Not written"}
    if "Fail" in states:
        return "Fail"
    if states & {"Not run", "Blocked"}:
        return "Partial"
    if feature["scope"] == "inventory":  # nothing failing or unrun; never reads as Pass
        return "Inventory only"
    if "Pass" in states:
        happy = any(case["category"] == "happy" and status == "Pass" for case, status in cases)
        return "Pass" if happy else "Partial"
    return "Waived" if states and "Not written" not in every else "Untested"


def _stated(row: Row, key: str) -> str:
    """A decision field on one line. `exit-check` also prints refused records, which may lack it."""
    return " ".join(str(row.get(key, "")).split()) or "(missing)"


def _owner_decisions(cases: list[Row], defects: list[Row]) -> list[str]:
    """The cases not written, counted by decision and reason, and each defect the owner waived."""
    unwritten = Counter(
        tuple(_stated(case, key) for key in DECISION)
        for case in cases
        if case["disposition"] == NOT_WRITTEN
    )
    waived = [
        ": ".join([d["id"], *(_stated(d, key) for key in DECISION)])
        for d in defects
        if d.get("waiver") == OWNER
    ]
    lines = [f"cases not written by owner decision: {unwritten.total()}"] if unwritten else []
    lines += [f"{key}: {number}: {why}" for (key, why), number in sorted(unwritten.items())]
    lines += [f"defects waived by owner decision: {len(waived)}"] if waived else []
    return lines + sorted(waived)


def _csv_row(
    feature: Row, cases: list[Row], defects: list[Row], history: dict[str, list[Row]], sha: str
) -> list[str]:
    own = sorted((c for c in cases if c["feature_id"] == feature["id"]), key=lambda c: str(c["id"]))
    states = [(case, case_status(case, history.get(case["id"], []), sha)) for case in own]
    found = [d for d in defects if d["feature_id"] == feature["id"]]
    open_now = [d["severity"] for d in found if d["status"] not in CLOSED]
    tested = [r["executed_at"] for c in own for r in history.get(c["id"], []) if r["executed_at"]]
    notes = [
        ("Dependencies: ", "; ".join(feature["dependencies"])),
        ("Assumptions: ", "; ".join(feature["assumptions"])),
        ("Scope: ", feature["scope"]),
        ("Inventory reason: ", _reason(feature)),
        ("Anchors: ", "; ".join(feature["anchors"])),
        ("", "\n".join(line[0].upper() + line[1:] for line in _owner_decisions(own, found))),
        ("", feature["notes"]),
    ]
    return [
        feature["id"],
        feature["name"],
        feature["user_story"],
        feature["expected"],
        "\n".join(feature["edge_cases"]),
        "\n".join(f"{c['id']} [{c['category']}] {c['title']} — {state}" for c, state in states),
        feature_status(feature, states),
        str(sum(d["status"] != "Not reproduced" for d in found)),
        min(open_now, key=SEVERITIES.index, default=""),
        "\n".join(head + value for head, value in notes if value),
        max(tested, key=datetime.fromisoformat, default=""),
    ]


def merge(repo: Repo, check: bool, base: Path) -> list[str]:
    problems: list[str] = []
    features, cases, defects, controls = records(repo, problems)
    history, candidate = results(repo, cases, problems)
    problems += coverage_problems(repo, features, controls)
    unproven, unchecked = evidence_problems(repo, cases, history, candidate, base)
    problems += unproven
    if unchecked:
        print(f"merge: {unchecked} Pass result(s) not checked: no evidence folder under {base}")
    if problems:
        return problems
    order = [area["id"] for area in repo.areas]
    ordered = sorted(features.values(), key=lambda f: (order.index(f["_area"]), f["id"]))
    text = io.StringIO(newline="")
    writer = csv.writer(text)  # RFC 4180: CRLF rows, quotes doubled
    writer.writerow(HEADER_LINE.split(","))
    writer.writerows(_csv_row(f, cases, defects, history, candidate) for f in ordered)
    data = text.getvalue().encode("utf-8")
    path = repo.audit / "quality-loop.csv"
    if not check:
        path.write_bytes(data)
    elif not path.is_file() or path.read_bytes() != data:
        return [f"{path.name} differs from the fragments; run merge"]
    for line in _owner_decisions(cases, defects):
        print(line)
    print(f"merge: {len(ordered)} features, {len(cases)} cases, {len(defects)} defects")
    return []


# --- evidence: run, results and exit-check ---------------------------------------------------

EVIDENCE = ".superpowers/sdd/quality-loop/evidence"  # gitignored; one folder per iteration
SANDBOX_EXEC = "/usr/bin/sandbox-exec"
SHA_RE = re.compile(r"[0-9a-f]{40}")
KEY_VARIABLES = (
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "COPILOT_GITHUB_TOKEN",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "COPILOT_USE_GH_LOGIN",
    "CREDIT_OS_SEARCH_API_KEY",
    "TAVILY_API_KEY",
    "OPENFIGI_API_KEY",
    "CREDIT_OS_TEAMS_WEBHOOK",
    "COPILOT_CLI_PATH",
    "GEMINI_API_KEY",
    "CREDIT_OS2_METERED_KEY",
    "CREDIT_OS2_METERED_WORKER_TOKEN",
)
KEY_VARIABLE_NAMES = frozenset(KEY_VARIABLES)
# pytest options that narrow the run or disable ql_pytest, letting failures pass or skip.
PYTEST_FORBIDDEN_LONG = frozenset(
    {
        "--exitfirst",
        "--maxfail",
        "--deselect",
        "--lf",
        "--last-failed",
        "--sw",
        "--stepwise",
        "--sw-skip",
        "--stepwise-skip",
        "--sw-reset",
        "--stepwise-reset",
        "--lfnf",
        "--last-failed-no-failures",
        "--override-ini",
        "--config-file",
        "--ignore",
        "--ignore-glob",
        "--runxfail",
        "--collect-only",
        "--co",
        "--setup-only",
        "--setup-plan",
        "--noconftest",
        "--confcutdir",
        "--rootdir",
        "--disable-plugin-autoload",
    }
)
SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "csh", "tcsh", "fish"})
SAFE_ENV_KEYS = frozenset(
    {
        "PATH",
        "HOME",
        "TMPDIR",
        "TEMP",
        "TMP",
        "USER",
        "LOGNAME",
        "SHELL",
        "TERM",
        "TZ",
        "LANG",
        "CI",
        "VIRTUAL_ENV",
        "PYTHONIOENCODING",
        "PYTHONUTF8",
        "NO_COLOR",
        "FORCE_COLOR",
        "COLORTERM",
        "PYTEST_SHARD_INDEX",
        "PYTEST_SHARD_TOTAL",
        "UV_CACHE_DIR",
        "UV_PYTHON_INSTALL_DIR",
        "UV_OFFLINE",
        "UV_NO_SYNC",
        "UV_FROZEN",
    }
)
SAFE_ENV_PREFIXES = ("LC_", "PLAYWRIGHT_")
ALLOWED_CMD_ENV_KEYS = frozenset(
    {
        "CI",
        "PYTEST_SHARD_INDEX",
        "PYTEST_SHARD_TOTAL",
        "NO_COLOR",
        "FORCE_COLOR",
        "COLORTERM",
        "TERM",
        "TZ",
        "LANG",
        "PYTHONIOENCODING",
        "PYTHONUTF8",
        "CREDIT_OS_OUT_DIR",
        "CREDIT_OS_BROWSER_TIMEOUT_MS",
        "CREDIT_OS2_DASHBOARD_PROOF",
    }
)
ALLOWED_CMD_ENV_PREFIXES = ("LC_",)
COMMAND_WRAPPERS = frozenset(
    {
        "xargs",
        "nohup",
        "nice",
        "renice",
        "ionice",
        "time",
        "timeout",
        "gtimeout",
        "caffeinate",
        "arch",
        "script",
        "stdbuf",
        "setsid",
        "sudo",
        "doas",
        "su",
        "watch",
        "parallel",
        "exec",
        "eval",
        "command",
        "uvx",
        "npx",
        "bunx",
        "pnpx",
        "pipx",
    }
)
SAFE_UV_FLAGS = frozenset({"-q", "--quiet", "--no-progress", "--offline", "--frozen", "--locked"})
SAFE_UV_RUN_FLAGS = frozenset(
    {
        "--no-sync",
        "--locked",
        "--frozen",
        "--offline",
        "--quiet",
        "-q",
        "--no-progress",
        "--no-env-file",
    }
)
SAFE_PYTHON_FLAGS = frozenset("bBOquvP")
WRAPPER_PY_MODULES = frozenset(
    {
        "runpy",
        "pdb",
        "cProfile",
        "profile",
        "trace",
        "timeit",
        "code",
        "idlelib",
        "doctest",
        "subprocess",
        "webbrowser",
        "venv",
        "pip",
        "ensurepip",
    }
)
SAFE_NODE_FLAGS = frozenset({"--test", "--no-warnings"})
SAFE_NODE_VALUE_OPTS = frozenset(
    {
        "--test-reporter",
        "--test-reporter-destination",
        "--test-concurrency",
        "--disable-warning",
    }
)
SAFE_NPM_FLAGS = frozenset({"-s", "--silent", "--no-audit", "--no-fund", "--offline"})
SAFE_NPM_SUBCOMMANDS = frozenset({"run", "run-script", "test"})
NPM_FORBIDDEN_SHELL_OPTS = frozenset({"--script-shell", "--shell"})
SCRIPT_INTERPRETERS = frozenset(
    {
        "perl",
        "ruby",
        "php",
        "lua",
        "osascript",
        "tclsh",
        "expect",
        "pwsh",
        "powershell",
        "deno",
        "bun",
    }
)
INTERP_FORBIDDEN_SHORT = frozenset("eErci")
INTERP_FORBIDDEN_LONG = frozenset({"--eval", "-eval", "-command", "-encodedcommand"})
ASSIGN_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_-]*)=(.*)", re.DOTALL)
PYTEST_EXE_RE = re.compile(r"py\.?test(?:-?\d+(?:\.\d+)*)?")
PYTHON_EXE_RE = re.compile(r"(?:python|pypy)(?:\d+(?:\.\d+)*)?")
NODE_EXE_RE = re.compile(r"node(?:js)?(?:\d+(?:\.\d+)*)?")
INLINE_PY_FORBIDDEN_RE = re.compile(
    r"\b(?:pytest|ql_pytest|PYTEST_ADDOPTS|junitxml|subprocess"
    r"|os\.system|os\.popen|os\.exec\w*)\b"
)
SECRET_SUFFIXES = ("_API_KEY", "_TOKEN", "_SECRET", "_WEBHOOK", "_PASSWORD", "_PASSCODE")
OUTPUTS = (".xml", ".json", ".tap")
MANIFEST = {"iteration": int, "exit_code": int, "clean": bool, "clean_after": bool}
MANIFEST |= {"root": str, "head": str, "head_after": str, "ended": str}
MANIFEST |= {"command": list, "shard": list, "results": dict}
WORST = ("Fail", "Blocked", "Not run", "Pass")

RUN_HELP = """The full run of one iteration (plan section 12), from the worktree root, with
QL="uv run python docs/audit/2026-12-04-quality-loop/tools/ql.py" and
E="$PWD/.superpowers/sdd/quality-loop/evidence/<n>", each line as
`$QL run --iteration <n> --name <group> -- <command>` (a result file is named after its group):

pytest-<i>, i = 0 to 5, three at a time:
  env CI=true PYTEST_SHARD_TOTAL=6 PYTEST_SHARD_INDEX=<i> uv run pytest -q -p no:cacheprovider
  -m "not live and not browser" --basetemp=/tmp/ql-pt<i> --junitxml=$E/pytest-<i>.xml
  tests proof/test_launcher.py
pytest-browser, alone:
  env CI=true uv run pytest -q -p no:cacheprovider -m "browser and not live"
  --basetemp=/tmp/ql-ptb --junitxml=$E/pytest-browser.xml tests
(--basetemp stays short: the default macOS temp root exceeds the application's 80 characters.)
vitest:
  npm --prefix web test -- --maxWorkers=6 --coverage.thresholds.lines=0
  --reporter=default --reporter=junit --outputFile.junit=$E/vitest.xml
web-scripts:
  node --test --test-reporter=junit --test-reporter-destination=$E/web-scripts.xml
  web/scripts/*.test.mjs docs/design/preview/*.test.cjs
journey-<id>: node web/scripts/ql-journey-<id>.mjs, which writes $QL_EVIDENCE/journey-<id>.json:
  {"script": "web/scripts/ql-journey-<id>.mjs",
   "tests": [{"name": "...", "status": "passed|failed|skipped"}], "complete": true}
  "complete": true goes in only after the last step; without it nothing in the file passes.
No result rows: from-disk (npm --prefix web run test:file:gates), proof (npm --prefix web run
proof:connected), uv run python tools/quality_gate.py --checks code|imports, npm --prefix web run
lint|format:check|typecheck|unused|duplication.
quality_gate.py --checks security (network) and bash tools/gitleaks_tracked.sh (shell) run
outside `run`.

When a run's passes count: exit 0; for pytest and a journey also exit 1 with a failing test in
that file. A vitest or node run must exit 0: their files do not show an unhandled error beside
a real failure, so after exit 1 their passes read Blocked.

A case's ref: pytest, the node id; vitest and node-test, <test file>::<suite > test name>;
browser, <journey script> (every test in it) or <journey script>::<name>."""


def _git(root: Path, *args: str) -> str:
    command = ["git", "-C", str(root), *args]
    done = subprocess.run(command, capture_output=True, check=True)  # nosec B603
    return done.stdout.decode("utf-8")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _is_proxy_var(name: str) -> bool:
    low = name.lower()
    return low == "proxy" or low.endswith(("_proxy", "-proxy"))


def _is_secret_var(name: str) -> bool:
    up = name.upper()
    return up in KEY_VARIABLE_NAMES or up.endswith(SECRET_SUFFIXES)


class CommandInfo(NamedTuple):
    is_pytest: bool
    is_inline: bool
    shards: dict[str, str]
    problems: list[str]


def _is_pytest_exe(word: str) -> bool:
    return bool(PYTEST_EXE_RE.fullmatch(PurePosixPath(word).name))


def _is_python_exe(word: str) -> bool:
    return bool(PYTHON_EXE_RE.fullmatch(PurePosixPath(word).name))


def _is_node_exe(word: str) -> bool:
    return bool(NODE_EXE_RE.fullmatch(PurePosixPath(word).name))


def _is_pytest_module(mod: str) -> bool:
    return mod == "pytest" or mod.startswith("pytest.")


def _assignment_problems(word: str, *, allowlist: bool) -> list[str]:
    match = ASSIGN_RE.fullmatch(word)
    if not match:
        return []
    var, val = match.group(1), match.group(2)
    if _is_secret_var(var):
        problem = f"{var} must not be passed in command"
    elif _is_proxy_var(var):
        problem = f"{var} proxy variable is not allowed in command"
    elif var.upper() == "PYTEST_ADDOPTS":
        problem = f"{var} is not allowed in command"
    elif allowlist and var == "CI" and val not in ("true", "1"):
        problem = f"CI={val!r} is not allowed in command"
    elif (
        allowlist
        and var not in ALLOWED_CMD_ENV_KEYS
        and not var.startswith(ALLOWED_CMD_ENV_PREFIXES)
    ):
        problem = f"env variable {var!r} is not allowed in command"
    else:
        return []
    return [problem]


def _trailing_problems(args: list[str]) -> list[str]:
    problems: list[str] = []
    for word in args:
        if PurePosixPath(word).name in SHELLS:
            problems.append(f"shell wrapper {word!r} is not allowed")
        problems.extend(_assignment_problems(word, allowlist=False))
    return problems


def _consume_env_prefix(command: list[str]) -> tuple[int, dict[str, str], list[str]]:
    idx = 0
    saw_env = False
    shards: dict[str, str] = {}
    problems: list[str] = []
    while idx < len(command):
        word = command[idx]
        if PurePosixPath(word).name == "env":
            saw_env = True
        elif match := ASSIGN_RE.fullmatch(word):
            problems.extend(_assignment_problems(word, allowlist=True))
            if match.group(1) in ("PYTEST_SHARD_INDEX", "PYTEST_SHARD_TOTAL"):
                shards[match.group(1)] = match.group(2)
        elif saw_env and word.startswith("-"):
            problems.append(f"env option {word!r} is not allowed")
        else:
            break
        idx += 1
    if idx >= len(command):
        problems.append("missing command after env")
    return idx, shards, problems


def _check_uv_inner(command: list[str], idx: int) -> tuple[int, list[str]]:
    if idx >= len(command):
        return len(command), ["missing executable after uv run"]
    inner = command[idx]
    name = PurePosixPath(inner).name
    problem: list[str] = []
    if ASSIGN_RE.fullmatch(inner):
        problem = _assignment_problems(inner, allowlist=True) or [
            f"env assignment {inner!r} is not allowed after uv run"
        ]
    elif name == "env":
        problem = ["env is not allowed after uv run"]
    elif name == "uv":
        problem = ["nested uv is not allowed"]
    elif name in SHELLS:
        problem = [f"shell wrapper {inner!r} is not allowed"]
    elif name in COMMAND_WRAPPERS:
        problem = [f"command wrapper {inner!r} is not allowed"]
    return (len(command), problem) if problem else (idx, [])


def _consume_uv_prefix(command: list[str], start: int) -> tuple[int, list[str]]:
    idx = start + 1
    while idx < len(command) and command[idx] != "run":
        if command[idx] not in SAFE_UV_FLAGS:
            return len(command), [f"uv option or subcommand {command[idx]!r} is not allowed"]
        idx += 1
    if idx >= len(command):
        return len(command), ["uv command must use 'uv run'"]
    idx += 1
    while idx < len(command):
        word = command[idx]
        if word == "--":
            idx += 1
            break
        if not word.startswith("-"):
            break
        if word not in SAFE_UV_RUN_FLAGS:
            return len(command), [f"uv run option {word!r} is not allowed"]
        idx += 1
    return _check_uv_inner(command, idx)


def _short_flag_problems(args: list[str], index: int, word: str) -> list[str]:
    problems: list[str] = []
    if word.startswith("-p"):
        tail = word[2:].lstrip("=")
        plugin_arg = args[index + 1] if word == "-p" and index + 1 < len(args) else tail
        if plugin_arg.replace("-", "_") == "no:ql_pytest":
            problems.append(f"{word} disables ql_pytest")
        return problems
    flags = word[1:].split("=", 1)[0]
    if "p" in flags and not word.startswith(("-W", "-m")):
        idx_p = flags.index("p")
        after_p = word[1:][idx_p + 1 :].lstrip("=")
        plugin_arg = after_p or (args[index + 1] if index + 1 < len(args) else "")
        if plugin_arg.replace("-", "_") == "no:ql_pytest":
            problems.append(f"{word} disables ql_pytest")
        flags = flags[: idx_p + 1]
    if not word.startswith(("-W", "-m")) and any(ch in "xkoc" for ch in flags):
        problems.append(f"{word} narrows a pytest run")
    return problems


def _pytest_args_problems(args: list[str]) -> list[str]:
    problems: list[str] = []
    for i, word in enumerate(args):
        prev = args[i - 1] if i > 0 else ""
        if (
            "::" in word
            and not word.startswith(("-W", "--pythonwarnings="))
            and prev not in ("-W", "--pythonwarnings")
        ):
            problems.append(f"{word} narrows a pytest run")
        elif word.startswith("--"):
            if word.split("=", 1)[0] in PYTEST_FORBIDDEN_LONG:
                problems.append(f"{word} narrows a pytest run")
        elif word.startswith("-") and len(word) > 1:
            problems.extend(_short_flag_problems(args, i, word))
    return problems


def _inspect_python_module(
    mod: str, args: list[str], problems: list[str]
) -> tuple[bool, bool, list[str]]:
    if mod in ("pytest", "pytest.__main__"):
        return True, False, [*problems, *_trailing_problems(args), *_pytest_args_problems(args)]
    base = mod.split(".", 1)[0]
    if mod.startswith("pytest.") or mod in WRAPPER_PY_MODULES or base in WRAPPER_PY_MODULES:
        return False, False, [*problems, f"python module {mod!r} is not allowed"]
    return False, False, [*problems, *_trailing_problems(args)]


def _inspect_python_inline(
    code: str, args: list[str], problems: list[str]
) -> tuple[bool, bool, list[str]]:
    found = [*problems, *_trailing_problems(args)]
    if INLINE_PY_FORBIDDEN_RE.search(code):
        found.append("python -c cannot invoke pytest, subprocess, or shell execution")
    for i, arg in enumerate(args):
        if _is_pytest_exe(arg) or arg.startswith("--junitxml"):
            found.append(f"python -c cannot pass {arg!r}")
        elif re.fullmatch(r"-[A-Za-z]*m", arg) and i + 1 < len(args):
            if _is_pytest_module(args[i + 1]):
                found.append(f"python -c cannot wrap -m {args[i + 1]}")
        elif (match := re.fullmatch(r"-[A-Za-z]*m(.+)", arg)) and _is_pytest_module(match.group(1)):
            found.append(f"python -c cannot wrap {arg!r}")
    return False, True, found


def _consume_py_flags(
    command: list[str], j: int
) -> tuple[int, tuple[bool, bool, list[str]] | None]:
    flags = command[j][1:]
    for k, ch in enumerate(flags):
        if ch in SAFE_PYTHON_FLAGS:
            continue
        tail = flags[k + 1 :]
        if ch == "W":
            step = 1 if tail else 2
            if not tail and j + 1 >= len(command):
                return j, (False, False, ["python -W requires an argument"])
            return j + step, None
        if ch == "m":
            mod = tail or (command[j + 1] if j + 1 < len(command) else "")
            args = command[j + 1 :] if tail else command[j + 2 :]
            res = (
                _inspect_python_module(mod, args, [])
                if mod
                else (False, False, ["python -m requires a module name"])
            )
            return j, res
        if ch == "c":
            code = tail or (command[j + 1] if j + 1 < len(command) else None)
            args = command[j + 1 :] if tail else command[j + 2 :]
            res = (
                _inspect_python_inline(code, args, [])
                if code is not None
                else (False, True, ["python -c requires code"])
            )
            return j, res
        return j, (False, False, [f"python option -{ch} is not allowed"])
    return j + 1, None


def _inspect_python(command: list[str], start: int) -> tuple[bool, bool, list[str]]:
    j = start + 1
    while j < len(command):
        word = command[j]
        if word == "--":
            j += 1
            break
        if word == "-" or not word.startswith("-"):
            break
        if word.startswith("--"):
            return False, False, [f"python option {word!r} is not allowed"]
        j, done = _consume_py_flags(command, j)
        if done is not None:
            return done
    if j >= len(command):
        return False, False, ["python command is missing a target script"]
    if command[j] == "-":
        return False, True, ["python stdin '-' is not allowed"]
    if _is_pytest_exe(command[j]):
        return False, False, [f"python cannot execute pytest script {command[j]!r} directly"]
    return False, False, _trailing_problems(command[j:])


def _node_opt_step(args: list[str], idx: int) -> tuple[int, bool, bool, str | None]:
    word = args[idx]
    if word == "-":
        return idx + 1, False, True, "node stdin '-' is not allowed"
    if word in SAFE_NODE_FLAGS or ("=" in word and word.split("=", 1)[0] in SAFE_NODE_VALUE_OPTS):
        return idx + 1, word == "--test", False, None
    if word in SAFE_NODE_VALUE_OPTS:
        if idx + 1 < len(args) and not args[idx + 1].startswith("-"):
            return idx + 2, False, False, None
        return idx + 1, False, True, f"node option {word!r} requires a value"
    return idx + 1, False, True, f"node option {word!r} is not allowed"


def _inspect_node(command: list[str], start: int) -> tuple[bool, bool, list[str]]:
    args = command[start + 1 :]
    problems = _trailing_problems(args)
    is_inline = False
    has_test = False
    has_target = False
    idx = 0
    while idx < len(args):
        word = args[idx]
        if word == "--":
            has_target = has_target or idx + 1 < len(args)
            break
        if word == "inspect" and not has_target and not has_test:
            problems.append("node inspect is not allowed")
            idx += 1
        elif word.startswith("-"):
            idx, test_flag, inline, problem = _node_opt_step(args, idx)
            has_test = has_test or test_flag
            is_inline = is_inline or inline
            if problem:
                problems.append(problem)
        else:
            has_target = True
            idx += 1
            if not has_test:
                break
    if not has_target and not has_test:
        problems.append("bare node command is not allowed")
    return False, is_inline, problems


def _consume_npm_flags(command: list[str], start: int) -> tuple[int, list[str]]:
    idx = start + 1
    while idx < len(command):
        word = command[idx]
        if not word.startswith("-"):
            break
        if word == "--prefix":
            if idx + 1 >= len(command) or command[idx + 1].startswith("-"):
                return len(command), ["npm option '--prefix' requires a directory"]
            idx += 2
        elif word.startswith("--prefix=") or word in SAFE_NPM_FLAGS:
            idx += 1
        else:
            return len(command), [f"npm option {word!r} is not allowed"]
    return idx, []


def _inspect_npm(command: list[str], start: int) -> tuple[bool, bool, list[str]]:
    idx, problems = _consume_npm_flags(command, start)
    if problems:
        return False, False, problems
    if idx >= len(command):
        return False, False, ["npm command is missing a subcommand"]
    sub = command[idx]
    if sub not in SAFE_NPM_SUBCOMMANDS:
        return False, False, [f"npm subcommand {sub!r} is not allowed"]
    idx += 1
    if sub in ("run", "run-script"):
        if idx >= len(command) or command[idx].startswith("-"):
            return False, False, [f"npm {sub} is missing a script name"]
        idx += 1
    rest = command[idx:]
    found = _trailing_problems(rest)
    for word in rest:
        if word.split("=", 1)[0] in NPM_FORBIDDEN_SHELL_OPTS:
            found.append(f"npm option {word!r} is not allowed")
    return False, False, found


def _inspect_script_interpreter(command: list[str], start: int) -> tuple[bool, bool, list[str]]:
    exe = command[start]
    args = command[start + 1 :]
    problems = _trailing_problems(args)
    is_inline = False
    if not args:
        problems.append(f"bare interpreter {exe!r} is not allowed")
    for word in args:
        low = word.lower()
        if word == "-" or low in INTERP_FORBIDDEN_LONG or word == "eval":
            is_inline = True
            problems.append(f"{exe!r} inline or eval option {word!r} is not allowed")
        elif word.startswith("-") and not word.startswith("--"):
            flags = word[1:].split("=", 1)[0]
            if any(ch in INTERP_FORBIDDEN_SHORT for ch in flags):
                is_inline = True
                problems.append(f"{exe!r} inline option {word!r} is not allowed")
        elif (
            _is_pytest_exe(word)
            or PurePosixPath(word).name in SHELLS | COMMAND_WRAPPERS
            or INLINE_PY_FORBIDDEN_RE.search(word)
        ):
            problems.append(f"{exe!r} cannot wrap {word!r}")
    return False, is_inline, problems


def _inspect_executable(command: list[str], idx: int) -> tuple[bool, bool, list[str]]:
    exe = command[idx]
    name = PurePosixPath(exe).name
    args = command[idx + 1 :]
    if exe.startswith("-"):
        result = (False, False, [f"unexpected option {exe!r}"])
    elif name in SHELLS:
        result = (False, False, [f"shell wrapper {exe!r} is not allowed"])
    elif name in COMMAND_WRAPPERS:
        result = (False, False, [f"command wrapper {exe!r} is not allowed"])
    elif _is_pytest_exe(exe):
        result = (True, False, [*_trailing_problems(args), *_pytest_args_problems(args)])
    elif _is_python_exe(exe):
        result = _inspect_python(command, idx)
    elif _is_node_exe(exe):
        result = _inspect_node(command, idx)
    elif name == "npm":
        result = _inspect_npm(command, idx)
    elif name in SCRIPT_INTERPRETERS:
        result = _inspect_script_interpreter(command, idx)
    else:
        result = (False, False, _trailing_problems(args))
    return result


def _inspect_command(command: list[str]) -> CommandInfo:
    if not command:
        return CommandInfo(False, False, {}, ["empty command"])
    idx, shards, problems = _consume_env_prefix(command)
    if idx < len(command) and PurePosixPath(command[idx]).name == "uv":
        idx, uv_problems = _consume_uv_prefix(command, idx)
        problems.extend(uv_problems)
    if idx >= len(command):
        return CommandInfo(False, False, shards, problems)
    is_pytest, is_inline, more = _inspect_executable(command, idx)
    return CommandInfo(is_pytest, is_inline, shards, [*problems, *more])


def _shard_values(
    cmd_shards: Mapping[str, str], env: Mapping[str, str]
) -> tuple[list[int], list[str]]:
    given: dict[str, str] = {
        k: v for k, v in env.items() if k in ("PYTEST_SHARD_INDEX", "PYTEST_SHARD_TOTAL")
    }
    given.update(cmd_shards)
    problems: list[str] = []
    parsed: dict[str, int] = {}
    for key, default in (("PYTEST_SHARD_INDEX", "0"), ("PYTEST_SHARD_TOTAL", "1")):
        raw = given.get(key, default)
        try:
            parsed[key] = int(raw)
        except ValueError:
            problems.append(f"{key}={raw!r} must be an integer")
    if problems:
        return [0, 1], problems
    idx, total = parsed["PYTEST_SHARD_INDEX"], parsed["PYTEST_SHARD_TOTAL"]
    if total < 1 or idx < 0 or idx >= total:
        problems.append(f"invalid shard {idx}/{total}")
    return [idx, total], problems


def _child_env(tools: Path, folder: Path, plugin: bool) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if (k in SAFE_ENV_KEYS or k.startswith(SAFE_ENV_PREFIXES))
        and not _is_proxy_var(k)
        and not _is_secret_var(k)
    }
    env["QL_EVIDENCE"] = str(folder)
    env["QL_OFFLINE_SANDBOX"] = "1"
    if plugin:
        env["PYTEST_ADDOPTS"] = "-p ql_pytest"
        env["PYTHONPATH"] = str(tools)
    return env


def _refusals(
    root: Path, iteration: int, name: str, command: list[str]
) -> tuple[bool, list[int], list[str]]:
    problems = [
        f"{key} is set; strip the key variables"
        for key in sorted(os.environ)
        if key.upper() in KEY_VARIABLE_NAMES
    ]
    if iteration < 1:
        problems.append(f"iteration must be >= 1, got {iteration}")
    if _git(root, "status", "--porcelain"):
        problems.append("working tree is not clean")
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]*", name) or name.startswith("manifest"):
        problems.append(f"bad group name {name!r}")
    info = _inspect_command(command)
    problems.extend(info.problems)
    shard, shard_problems = _shard_values(info.shards, os.environ)
    problems.extend(shard_problems)
    return info.is_pytest, shard, problems


def run(root: Path, iteration: int, name: str, command: list[str]) -> int:
    """Runs one suite offline from a clean tree and records what ran in `manifest-<name>.json`."""
    found = shutil.which("sandbox-exec")
    sandbox = SANDBOX_EXEC if (found and os.path.isfile(SANDBOX_EXEC)) else found
    plugin, shard, problems = _refusals(root, iteration, name, command)
    if sandbox is None:
        problems.append("sandbox-exec not found: nothing runs without the offline sandbox")
    if sandbox is None or problems:
        print("\n".join([*problems, f"run: {len(problems)} problem(s), nothing was run"]))
        return 1
    folder = root.resolve() / EVIDENCE / str(iteration)
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / f"manifest-{name}.json"
    outputs = [folder / f"{name}{suffix}" for suffix in OUTPUTS]
    for path in (manifest, *outputs):  # an earlier run's file must not pass as this run's
        path.unlink(missing_ok=True)
    tools = Path(__file__).resolve().parent
    env = _child_env(tools, folder, plugin)
    head = _git(root, "rev-parse", "HEAD").strip()
    started = _now()
    wrapped = [sandbox, "-f", str(tools / "offline.sb"), *command]
    code = subprocess.run(wrapped, cwd=root, env=env, check=False).returncode  # nosec B603
    record = {
        "iteration": iteration,
        "root": str(root.resolve()),
        "head": head,
        "head_after": _git(root, "rev-parse", "HEAD").strip(),
        "clean": True,  # refused above otherwise
        "clean_after": not _git(root, "status", "--porcelain", "--untracked-files=no"),
        "command": command,
        "started": started,
        "ended": _now(),
        "exit_code": code,
        "xpass_plugin": plugin,
        "shard": shard,
        "results": {p.name: _digest(p) for p in outputs if p.is_file()},
    }
    manifest.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(f"run: {name} exit {code}, manifest {manifest}")
    return code if code >= 0 else 1


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Hit(NamedTuple):
    method: str
    file: str  # the test file; for pytest the dotted module, with any test class
    name: str  # "" for a whole file that was skipped or did not load
    status: str
    source: str  # result file name


def _outcome(case: ET.Element) -> str:
    if case.find("skipped") is not None:  # skip, xfail, xpass (see ql_pytest) and todo
        return "Not run"
    failed = case.find("failure") is not None or case.find("error") is not None
    return "Fail" if failed else "Pass"


def _pytest_hit(case: ET.Element) -> tuple[str, str, str, str]:
    module, name = case.get("classname", ""), case.get("name", "")
    if module:
        return "pytest", module, name, _outcome(case)
    return "pytest", name, "", "Blocked" if case.find("error") is not None else _outcome(case)


def _vitest_hit(case: ET.Element) -> tuple[str, str, str, str]:
    file, name = case.get("classname", ""), case.get("name", "")
    if name != file:
        return "vitest", f"web/{file}", name, _outcome(case)
    return "vitest", f"web/{file}", "", "Blocked"


def _node_hits(
    node: ET.Element, root: str, suites: str = ""
) -> Iterator[tuple[str, str, str, str]]:
    for child in node:
        name = child.get("name", "")
        if child.tag == "testsuite":
            yield from _node_hits(child, root, f"{suites}{name} > ")
        elif child.tag == "testcase":
            file = PurePosixPath(child.get("file", "")).relative_to(root).as_posix()
            status = _outcome(child)
            if status == "Fail" and PurePosixPath(name).name == PurePosixPath(file).name:
                yield "node-test", file, "", "Blocked"  # the file itself did not load or finish
            else:
                yield "node-test", file, suites + name, status


def _xml_hits(data: bytes, root: str) -> list[tuple[str, str, str, str]]:
    top = ET.fromstring(data)  # nosec B314
    found = list(top.iter("testcase"))
    if top.find("testsuite[@name='pytest']") is not None:
        return [_pytest_hit(case) for case in found]
    if top.get("name") == "vitest tests":
        return [_vitest_hit(case) for case in found]
    if all(case.get("file") for case in found):
        return list(_node_hits(top, root))
    raise ValueError("not a pytest, vitest or Node JUnit file")


def _load_manifest(path: Path) -> Row | None:
    """The manifest, or None where it is not one."""
    if not path.is_file():
        return None
    try:
        row = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    typed = isinstance(row, dict) and all(type(row.get(k)) is t for k, t in MANIFEST.items())
    return row if typed and [type(n) for n in row["shard"]] == [int, int] else None


def _finished(code: int, found: list[tuple[str, str, str, str]]) -> bool:
    """Whether the run behind a result file ran to its end. pytest and a journey exit 1 for a
    failing test. vitest and node also do for an unhandled error, which their files do not show
    beside a real failure, so for them only 0 counts."""
    own = all(hit[0] in ("pytest", "browser") for hit in found)
    return code == 0 or (code == 1 and own and any(h[3] in ("Fail", "Blocked") for h in found))


def _journey_hits(data: bytes) -> list[tuple[str, str, str, str]]:
    words = {"passed": "Pass", "failed": "Fail", "skipped": "Not run"}
    journey = json.loads(data)
    try:
        script = str(journey["script"])
        found = [("browser", script, str(t["name"]), words[t["status"]]) for t in journey["tests"]]
    except (KeyError, TypeError) as error:
        raise ValueError(f"not a journey result: {error!r}") from error
    if journey.get("complete") is True:
        return found
    held = [(*hit[:3], "Blocked" if hit[3] == "Pass" else hit[3]) for hit in found]
    return [*held, ("browser", script, "", "Blocked")]  # steps it never reached


class Evidence:
    """One iteration's evidence folder: its run manifests and the testcases of its result files.
    A testcase passes only from a file its run wrote, in a run that finished."""

    def __init__(self, repo: Repo, folder: Path, iteration: int) -> None:
        self.repo, self.iteration = repo, iteration
        self.problems: list[str] = []
        self.hits: list[Hit] = []
        self.digests: dict[str, str] = {}
        self.ended: dict[str, str] = {}
        self.manifests: dict[str, Row] = {}
        self.finished: set[str] = set()  # result files of runs that ran to their end
        for path in sorted(folder.glob("manifest-*.json")):
            self._manifest(path)
        heads = sorted({str(m["head"]) for m in self.manifests.values()})
        self.sha = heads[0] if heads else ""
        if len(heads) != 1:
            wrong = f"manifests name more than one HEAD: {heads}" if heads else "no run manifest"
            self.problems.append(wrong)
        for path in sorted(folder.glob("*")):
            if path.suffix == ".tap":
                why = "TAP names no file for a passing test; use --test-reporter=junit"
                self.problems.append(f"{path.name}: {why}")
            elif path.suffix == ".xml" or path.match("journey-*.json"):
                self._read(path)
        self.missing_shards = self._missing_shards()

    def _manifest(self, path: Path) -> None:
        row = _load_manifest(path)
        if row is None:
            self.problems.append(f"{path.name}: malformed manifest")
            return
        self.manifests[path.stem.removeprefix("manifest-")] = row
        if not (row["clean"] and row["clean_after"] and row["head"] == row["head_after"]):
            self.problems.append(f"{path.name}: not a clean tree at one HEAD")
        if row["iteration"] != self.iteration:
            self.problems.append(f"{path.name}: iteration {row['iteration']}")
        idx, total = row["shard"]
        if total < 1 or idx < 0 or idx >= total:
            self.problems.append(f"{path.name}: invalid shard {idx}/{total}")
        cmd = row["command"]
        if not cmd or not all(isinstance(word, str) for word in cmd):
            self.problems.append(f"{path.name}: malformed command")
            return
        info = _inspect_command(cmd)
        self.problems.extend(f"{path.name}: {p}" for p in info.problems)
        if row.get("xpass_plugin") and not info.is_pytest:
            self.problems.append(f"{path.name}: xpass_plugin claimed by non-pytest command")
        if info.is_inline and (row["results"] or row.get("xpass_plugin")):
            self.problems.append(f"{path.name}: inline code cannot supply test results")

    def _read(self, path: Path) -> None:
        if not path.is_file():
            self.problems.append(f"{path.name}: cannot be read: not a regular file")
            return
        try:
            data = path.read_bytes()
        except OSError as error:
            self.problems.append(f"{path.name}: cannot be read: {error}")
            return
        self.digests[path.name] = hashlib.sha256(data).hexdigest()
        manifest = self.manifests.get(path.stem)
        if manifest and manifest["results"].get(path.name) != self.digests[path.name]:
            self.problems.append(f"{path.name} is not the file its run wrote")
        root = str(manifest["root"] if manifest else self.repo.root.resolve())
        try:
            found = _journey_hits(data) if path.suffix == ".json" else _xml_hits(data, root)
        except (ValueError, ET.ParseError) as error:
            self.problems.append(f"{path.name}: cannot be read: {error}")
            return
        if manifest:
            self.ended[path.name] = str(manifest["ended"])
            if any(hit[0] == "pytest" for hit in found) and not manifest.get("xpass_plugin"):
                self.problems.append(f"{path.name}: pytest ran without the xpass plugin")
        done = manifest is not None and _finished(manifest["exit_code"], found)
        self.finished |= {path.stem} if done else set()
        for method, file, name, status in found:
            if not manifest or (not done and status == "Pass"):
                status = "Blocked"
            self.hits.append(Hit(method, file, name, status, path.name))

    def _missing_shards(self) -> bool:
        done: dict[int, set[int]] = {}
        for name, manifest in self.manifests.items():
            index, total = manifest["shard"]
            if total > 1:
                ran = done.setdefault(total, set())
                if name in self.finished:
                    ran.add(index)
        return any(ran != set(range(total)) for total, ran in done.items())

    def _expects_failure(self, path: str) -> bool:
        text = self.repo.read(path) if path in self.repo.tracked else ""
        return bool(re.search(r"\b(?:it|test|describe)\.fails\b|\bfails:\s*true\b", text))

    def _testcases(self, method: str, path: str, name: str) -> tuple[list[Hit], list[Hit], str]:
        """The testcases of a ref's file, those the ref names (all of them for a bare journey
        script), and the test name as the result file writes it."""
        module = file = path
        if method == "pytest":
            head, bracket, tail = name.partition("[")
            *classes, last = head.split("::")
            module = path.removesuffix(".py").replace("/", ".")
            file, name = ".".join([module, *classes]), last + bracket + tail
        here = [h for h in self.hits if h.method == method]
        classes_of = module + "." if method == "pytest" else None  # its test classes
        here = [
            h for h in here if h.file == module or (classes_of and h.file.startswith(classes_of))
        ]
        family = name + "[" if method == "pytest" and "[" not in name else None
        found = [
            h
            for h in here
            if h.name
            and h.file == file
            and (h.name == name or not name or (family and h.name.startswith(family)))
        ]
        return here, found, name

    def holds_test(self, case: Row) -> bool:
        """Whether a result file holds a testcase the ref names, whatever its outcome."""
        path, _, name = case["ref"].partition("::")
        if not path or (case["method"] != "browser" and not name):
            return False  # the ref names no test
        return bool(self._testcases(case["method"], path, name)[1])

    def judge(self, case: Row) -> tuple[str, str, str]:
        """The status of a case, the result file that shows it, and an error if its ref is wrong."""
        method, ref = case["method"], case["ref"]
        path, _, name = ref.partition("::")
        if not ref:
            return "Not run", "", ""
        if method != "browser" and not name:
            return "", "", f"{case['id']}: ref {ref} names no test"
        if method == "vitest" and self._expects_failure(path):
            return "", "", f"{case['id']}: {path} uses .fails, which vitest reports as a pass"
        here, found, name = self._testcases(method, path, name)
        split = method == "pytest" and self.missing_shards
        split = split and (not found or any(h.name != name for h in found))
        found += [h for h in here if not h.name]  # the whole file was skipped or did not load
        if not found:
            if split:
                return "Blocked", "", ""
            wrong = f"{case['id']}: ref {ref} matches no testcase in {path}, which ran"
            return ("", "", wrong) if here else ("Not run", "", "")
        states = {h.status for h in found} | ({"Blocked"} if split else set())
        status = min(states, key=WORST.index)
        return status, next((h.source for h in found if h.status == status), found[0].source), ""

    def row(self, case: Row) -> tuple[Row, str]:
        status, source, error = self.judge(case)
        where = f"{self.iteration}/{source}" if source else ""
        return {
            "case_id": case["id"],
            "iteration": self.iteration,
            "sha": self.sha,
            "status": status,
            "source": {"path": where, "sha256": self.digests.get(source, "")},
            "executed_at": self.ended.get(source, ""),
        }, error

    def disproof(self, case: Row, claimed: Row) -> str:
        """Why the folder does not bear out a result row; "" when it does."""
        derived, error = self.row(case)
        if self.problems or error:
            return "; ".join(filter(None, [*self.problems, error]))
        differ = [key for key, value in derived.items() if claimed[key] != value]
        return f"it gives another {', '.join(differ)} ({derived['status']})" if differ else ""


def write_results(repo: Repo, iteration: int, folder: Path) -> list[str]:
    problems: list[str] = []
    if iteration < 1:
        problems.append(f"iteration must be >= 1, got {iteration}")
    cases = records(repo, problems)[1]
    if folder.name != str(iteration) or not folder.is_dir():
        return [*problems, f"{folder} is not the evidence folder of iteration {iteration}"]
    evidence = Evidence(repo, folder, iteration)
    rows = []
    for case in sorted(cases, key=lambda c: str(c["id"])):
        if case["disposition"] == "run":
            row, error = evidence.row(case)
            rows.append(row)
            problems += [error] if error else []
        elif case["disposition"] == NOT_WRITTEN and evidence.holds_test(case):
            problems.append(f"{case['id']} is not written but its test is in this evidence")
    problems += evidence.problems
    if problems:
        return problems
    path = repo.audit / "results" / f"{iteration}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    counts = _tally(Counter(row["status"] for row in rows))
    print(f"results: {len(rows)} rows for candidate {evidence.sha}: {counts}")
    return []


def evidence_problems(
    repo: Repo, cases: list[Row], history: dict[str, list[Row]], sha: str, base: Path
) -> tuple[list[str], int]:
    """Checks every result that counts as a Pass against its evidence folder. The folders are not
    tracked: the number that could not be checked for want of one is returned too, which `merge`
    prints and `exit-check` fails on."""
    problems: list[str] = []
    folders: dict[int, Evidence] = {}
    unchecked = 0
    for case in cases:
        rows = history.get(case["id"])
        if case["disposition"] != "run" or not rows:
            continue
        row = rows[-1]
        if (row["status"], row["sha"]) != ("Pass", sha):
            continue
        number = row["iteration"]
        folder = base / str(number)
        if not folder.is_dir():
            unchecked += 1
            continue
        if number not in folders:
            folders[number] = Evidence(repo, folder, number)
        if why := folders[number].disproof(case, row):
            problems.append(f"{row['_at']}: {case['id']}: Pass is not borne out by {folder}: {why}")
    return problems, unchecked


def _tally(counts: Counter[str]) -> str:
    return ", ".join(f"{key} {number}" for key, number in sorted(counts.items())) or "none"


def _tree_gaps(repo: Repo, sha: str) -> list[str]:
    """Coverage is read from this checkout: its product and test files must be the candidate's."""
    if not SHA_RE.fullmatch(sha):
        return [f"candidate {sha!r} is not a 40-hex SHA"]
    command = [
        "git",
        "-C",
        str(repo.root),
        "diff",
        "--name-only",
        "-z",
        "--end-of-options",
        sha,
        "--",
    ]
    done = subprocess.run(command, capture_output=True, check=False)  # nosec B603
    if done.returncode:
        return [f"candidate {sha} cannot be compared: {done.stderr.decode('utf-8').strip()}"]
    globs = repo.config["product"] + repo.config["tests"]
    names = done.stdout.decode("utf-8").split("\0")
    return [f"differs from the candidate: {n}" for n in names if n and _matches(n, globs)]


type Pairs = dict[str, list[tuple[Row, str]]]  # feature id: its cases with their status


def _case_gaps(features: list[Row], pairs: Pairs) -> list[str]:
    gaps = []
    journeys = 0
    for feature in features:
        states = pairs[feature["id"]]
        if feature["scope"] == "shipped":
            status = feature_status(feature, states)
            if status in ("Untested", "Partial", "Fail"):
                gaps.append(f"{feature['id']}: status is {status}")
            if not any(c["category"] == "happy" and s == "Pass" for c, s in states):
                gaps.append(f"{feature['id']}: no executed happy case passed")
        for case, state in states:
            journey = feature["_area"] == "JNY" or case["category"] == "journey"
            journeys += journey
            if state.partition(":")[0] in ("Fail", "Not run", "Blocked") or (
                journey and state != "Pass"
            ):
                gaps.append(f"case {case['id']} is {state}")
    return gaps if journeys else [*gaps, "no journey case"]


def _coverage_counts(repo: Repo, features: list[Row], controls: list[Row]) -> None:
    anchored = {anchor for f in features if f["_area"] != "INV" for anchor in f["anchors"]}
    listed = {anchor for f in features for anchor in f["anchors"]}
    found = anchors(repo)[0]
    print(f"anchors covered: {sum(a['anchor'] in anchored for a in found)}/{len(found)}")
    names = [(c["_area"], f"control:{c['screen']}|{c['role']}|{c['name']}") for c in controls]
    hit = sum(name in (listed if area == "INV" else anchored) for area, name in names)
    print(f"controls covered: {hit}/{len(names)}")


def _record_counts(
    features: list[Row], pairs: Pairs, defects: list[Row], history: dict[str, list[Row]]
) -> None:
    statuses = Counter(feature_status(f, pairs[f["id"]]) for f in features)
    print(f"features by status: {_tally(statuses)}")
    every = [pair for f in features for pair in pairs[f["id"]]]
    for category in CATEGORIES.values():
        states = Counter(s.partition(":")[0] for c, s in every if c["category"] == category)
        print(f"cases {category}: {_tally(states)}")
    latest = max((r["iteration"] for rows in history.values() for r in rows), default=0)
    ran = {
        case["id"]
        for case, _ in every
        for r in history.get(case["id"], [])
        if r["iteration"] == latest and r["executed_at"]
    }
    tested = [f["_area"] for f in features if any(c["id"] in ran for c, _ in pairs[f["id"]])]
    print(f"features tested in iteration {latest}: {len(tested)} ({_tally(Counter(tested))})")
    origins = Counter(
        f"{d['severity']} {d['origin'] if d['origin'] in ('loop', 'regression') else 'imported'}"
        for d in defects
    )
    print(f"defects by severity and origin: {_tally(origins)}")
    print(f"defects by status: {_tally(Counter(d['status'] for d in defects))}")
    excused = Counter(s for _, s in every if s.startswith(("Waived", "N/A")))
    print(f"waived and N/A cases: {_tally(excused)}")


def _print_unreached(features: list[Row]) -> None:
    """Every feature excused from a happy pass by inventory scope, named with its reason."""
    found = [f for f in features if _unreached(f)]
    print(f"inventory-only features outside INV: {len(found)}")
    for feature in found:
        print(f"inventory-only {feature['id']} {feature['name']}: {_reason(feature)}")


def _merge_base(root: Path, against: str, sha: str) -> str:
    if against.startswith("-") or (sha and not SHA_RE.fullmatch(sha)):
        return ""
    merged = subprocess.run(  # nosec B603 B607
        ["git", "-C", str(root), "merge-base", "--end-of-options", against, sha or "HEAD"],
        capture_output=True,
        check=False,
    )
    return merged.stdout.decode().strip()


def exit_check(repo: Repo, base: Path, against: str) -> list[str]:
    """Plan section 10. Prints the counts, and the exit statement only when nothing is missing."""
    gaps: list[str] = []
    if against.startswith("-"):
        gaps.append(f"bad base ref {against!r}")
    features, cases, defects, controls = records(repo, gaps)
    history, sha = results(repo, cases, gaps)
    gaps += coverage_problems(repo, features, controls)
    gaps += _tree_gaps(repo, sha) if sha else ["no result rows: nothing was executed"]
    unproven, unchecked = evidence_problems(repo, cases, history, sha, base)
    gaps += unproven
    if unchecked:
        gaps.append(f"{unchecked} Pass result(s): evidence folder absent under {base}")
    live = [f for f in features.values() if not _removed(f)]
    pairs: Pairs = {f["id"]: [] for f in live}
    for case in cases:
        if case["feature_id"] in pairs:
            state = case_status(case, history.get(case["id"], []), sha)
            pairs[case["feature_id"]].append((case, state))
    gaps += _case_gaps(live, pairs)
    gaps += [f"defect {d['id']} is {d['status']}" for d in defects if d["status"] not in CLOSED]
    base_sha = _merge_base(repo.root, against, sha)
    print(f"candidate: {sha or 'none'}")
    print(f"base: {base_sha or f'not resolved from {against}'}")
    _coverage_counts(repo, live, controls)
    _record_counts(live, pairs, defects, history)
    _print_unreached(live)
    for line in _owner_decisions(cases, defects):
        print(line)
    for number in sorted({r["iteration"] for rows in history.values() for r in rows}):
        paths = sorted((base / str(number)).glob("manifest-*.json"))
        rows = {p.stem.removeprefix("manifest-"): _load_manifest(p) or {} for p in paths}
        codes = (f"{name}={row.get('exit_code', 'malformed')}" for name, row in rows.items())
        print(f"run exit codes of iteration {number}: {', '.join(codes) or 'no manifest'}")
    if not gaps:
        waived = sum(s.startswith("Waived") for states in pairs.values() for _, s in states)
        unwritten = sum(case["disposition"] == NOT_WRITTEN for case in cases)
        owned = sum(d.get("waiver") == OWNER for d in defects)
        also = f", {unwritten} cases not written and {owned} defects waived by owner decision"
        tail = also if unwritten or owned else ""
        print(f"exit criteria met on candidate {sha} with {waived} waived cases{tail}")
    return gaps


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ql", description="Quality loop records.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    commands = parser.add_subparsers(dest="command", required=True)
    extract = commands.add_parser("anchors", help="extract entry points into anchors.json")
    extract.add_argument("--out", type=Path, help="default: anchors.json in the audit folder")
    merged = commands.add_parser("merge", help="validate the fragments and write the CSV")
    merged.add_argument("--check", action="store_true", help="compare with the tracked CSV")
    done = commands.add_parser("exit-check", help="may the loop stop? prints counts and gaps")
    done.add_argument("--base", default="origin/main", help="ref the candidate is measured from")
    for command in (merged, done):
        command.add_argument("--evidence", type=Path, help=f"default: <root>/{EVIDENCE}")
    ran = commands.add_parser(
        "run",
        help="run a suite offline and record it",
        epilog=RUN_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ran.add_argument("--name", required=True, help="group: names the manifest and result file")
    ran.add_argument("argv", nargs="+", metavar="command", help="after --")
    derived = commands.add_parser("results", help="derive result rows from an evidence folder")
    derived.add_argument("folder", type=Path, help="the evidence folder of the iteration")
    for command in (ran, derived):
        command.add_argument("--iteration", type=int, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "run":
        return run(args.root, args.iteration, args.name, args.argv)
    repo = Repo(args.root)
    base = getattr(args, "evidence", None) or repo.root / EVIDENCE
    if args.command == "merge":
        problems = merge(repo, args.check, base)
    elif args.command == "results":
        problems = write_results(repo, args.iteration, args.folder)
    elif args.command == "exit-check":
        problems = exit_check(repo, base, args.base)
    else:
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
