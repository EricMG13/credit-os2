"""Deterministic arithmetic verifier for ``## Calculations`` pipe tables.

Pure module (stdlib only, transitively): zero I/O, zero ``eval()`` or ``exec()``. Numeric
literals are replaced with fresh placeholder names (``_n0``, ``_n1``, ...) bound to exact
``Decimal`` values and evaluated over a strictly whitelisted ``ast.parse(..., mode="eval")``
tree inside a dynamically sized ``Decimal`` ``localcontext``.
"""

from __future__ import annotations

import ast
import operator
import re
from collections.abc import Callable
from decimal import (
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    Context,
    Decimal,
    DecimalException,
    DivisionByZero,
    DivisionUndefined,
    localcontext,
)
from typing import Literal, NamedTuple

from deploy_workflow.prose_checks import _strip_comments

FENCE = "```"
HEADING = re.compile(r"(#{1,6}) +(.*?)\s*")
_DELIM_CELL_RE = re.compile(r"^:?-+:?$")

_MAX_EXPR_LEN = 256
_MAX_AST_DEPTH = 20
_MAX_PREC = 512
_MIN_PREC = 28
_EXP_BOUND = 1000

_THOUSANDS_COMMA_RE = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
_CURRENCY_PREFIX_RE = re.compile(r"(?:(?<![A-Za-z0-9_])(?:USD|EUR|GBP)|[$€£])\s*(?=[(\-+\d])")
_NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:\.\d+)?(?![A-Za-z0-9_.])")
_ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_PAREN_NEG_RE = re.compile(r"(?<![A-Za-z0-9_.+-])\(\s*(\d+(?:\.\d+)?)\s*\)")

_CUR_PAT = r"(?:USD|EUR|GBP|[$€£])"
_STATED_BODY_PAT = (
    rf"(?:{_CUR_PAT}\s*)?"
    rf"(?:(?P<outer_sign>[+\-])\s*(?=(?:{_CUR_PAT})?\s*(?:\(|\d)))?"
    rf"(?:{_CUR_PAT}\s*)?"
    rf"(?:\(\s*(?:(?P<psign>[+\-])\s*(?:{_CUR_PAT}\s*)?|{_CUR_PAT}\s*(?P<psign2>[+\-])?\s*)?"
    rf"(?P<pnum>\d+(?:\.\d+)?)\s*\)"
    rf"|(?P<sign>[+\-])?\s*(?P<num>\d+(?:\.\d+)?))"
    r"\s*(?P<unit>%|x|bps?)?"
)
_TRAILING_EQ_RE = re.compile(rf"\s*=\s*{_STATED_BODY_PAT}\s*$", re.IGNORECASE)
_RESULT_FULL_RE = re.compile(rf"^\s*{_STATED_BODY_PAT}(?:\s*\([^()]*\))?\s*$", re.IGNORECASE)
_RHS_LEAD_RE = re.compile(rf"^\s*{_STATED_BODY_PAT}", re.IGNORECASE)

_CHAINED_FOLLOW_RE = re.compile(
    r"^(?:[+\-*/=]|(?:plus|less|minus|times|over|million|billion|thousand|mn|bn|mm|k|m)\b)",
    re.IGNORECASE,
)

_WORD_OPS = {
    "plus": "+",
    "less": "-",
    "minus": "-",
    "times": "*",
    "over": "/",
}
_WORD_BETWEEN_NUMS_RE = re.compile(
    r"(?<=[\d)])\s+(plus|less|minus|times|over)\s+(?=[(\-+]?\d|(?:USD|EUR|GBP|[$€£]))",
    re.IGNORECASE,
)
_EXPLICIT_NEG_PAREN_RE = re.compile(r"\(\s*-")

_LABEL_PREFIX_RE = re.compile(
    r"^(?:(?!negative\b|minus\b|less\b|plus\b|times\b|over\b)[A-Za-z][A-Za-z0-9\-'&,]*\s+)+"
)
_PERIOD_YEAR_PREFIX_RE = re.compile(
    r"^(?:(?:FY|CY|LTM|Q[1-4]|H[12]|\d+M|[A-Za-z]+\s+(?:quarter|months?|year))\s+"
    r"(?:19|20)\d{2}\s+)",
    re.IGNORECASE,
)
_NEGATIVE_WORD_RE = re.compile(r"\bnegative\s+(?=(?:(?:USD|EUR|GBP|[$€£])\s*)?\d)", re.IGNORECASE)
_SEG_SPLIT_RE = re.compile(r";|<br\s*/?>|(?<!\d)\.(?!\d)|\.(?=\s|$)", re.IGNORECASE)

_BIN_OPS: dict[type[ast.operator], Callable[[Decimal, Decimal], Decimal]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}

_UNARY_OPS: dict[type[ast.unaryop], Callable[[Decimal], Decimal]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


class _ColumnMap(NamedTuple):
    id_col: int | None
    formula_col: int | None
    inputs_col: int | None
    result_col: int | None
    unit_col: int | None


class _StatedResult(NamedTuple):
    raw_display: str
    value: Decimal
    places: int
    suffix_unit: str | None


class _ParsedExpr(NamedTuple):
    tree: ast.Expression
    env: dict[str, Decimal]
    total_digits: int
    display: str


def _physical_lines(text: str) -> list[str]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and not lines[-1]:
        lines.pop()
    return lines


def _visible_lines(text: str) -> list[tuple[int, str, bool]]:
    out: list[tuple[int, str, bool]] = []
    fenced = in_comment = False
    for number, raw in enumerate(_physical_lines(text), 1):
        cleaned = raw
        if not fenced:
            cleaned, in_comment = _strip_comments(raw, in_comment)
        marker = cleaned.lstrip().startswith(FENCE)
        if marker:
            fenced = not fenced
        out.append((number, cleaned, marker or fenced))
    return out


def _split_row(row: str) -> list[str]:
    inner = row.strip()[1:]
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    return [c.replace("\\|", "|").strip() for c in re.split(r"(?<!\\)\|", inner)]


def _flush_table(
    buf: list[tuple[int, list[str]]],
    tables: list[tuple[list[str], list[tuple[int, list[str]]]]],
) -> None:
    if len(buf) >= 3:
        header = [c.strip("`* ") for c in buf[0][1]]
        delim = buf[1][1]
        is_valid = (
            len(header) >= 2
            and len(delim) == len(header)
            and all(_DELIM_CELL_RE.fullmatch(cell.strip()) for cell in delim)
        )
        if is_valid:
            tables.append((header, buf[2:]))
    buf.clear()


def _calc_tables(text: str) -> list[tuple[list[str], list[tuple[int, list[str]]]]]:
    tables: list[tuple[list[str], list[tuple[int, list[str]]]]] = []
    buf: list[tuple[int, list[str]]] = []
    in_calc = False
    for line_no, cleaned, skipped in _visible_lines(text):
        heading = None if skipped else HEADING.fullmatch(cleaned)
        if heading is not None and len(heading[1]) <= 2:
            _flush_table(buf, tables)
            in_calc = len(heading[1]) == 2 and heading[2] == "Calculations"
            continue
        if in_calc and not skipped and cleaned.lstrip().startswith("|"):
            buf.append((line_no, _split_row(cleaned)))
        else:
            _flush_table(buf, tables)
    _flush_table(buf, tables)
    return tables


def _find_col(headers: list[str], predicate: Callable[[str], bool]) -> int | None:
    for idx, hdr in enumerate(headers):
        if predicate(hdr.casefold()):
            return idx
    return None


def _is_explicit_formula(folded: str) -> bool:
    exact = {"formula", "expression", "operation", "operation and complete operands"}
    prefixes = (
        "formula ",
        "formula/",
        "expression ",
        "expression/",
        "operation ",
        "operation/",
    )
    return folded in exact or folded.startswith(prefixes)


def _is_inputs_col(folded: str) -> bool:
    exact = {"inputs", "operands", "working", "workings", "steps", "method"}
    prefixes = ("inputs ", "inputs(", "inputs/", "operands ", "working ", "workings ", "steps ")
    return folded in exact or folded.startswith(prefixes)


def _is_result_col(folded: str) -> bool:
    exact = {"result", "value", "output", "computed"}
    prefixes = ("result ", "result/", "result(", "value ", "output ")
    return folded in exact or folded.startswith(prefixes)


def _is_unit_col(folded: str) -> bool:
    exact = {"unit", "units", "unit / limitation", "period and unit"}
    prefixes = ("unit ", "unit/", "units ", "units/")
    return folded in exact or folded.startswith(prefixes)


def _resolve_columns(headers: list[str]) -> _ColumnMap:
    id_col = _find_col(headers, lambda h: h == "id" or h.endswith(" id"))
    formula_col = _find_col(headers, _is_explicit_formula)
    if formula_col is None:
        formula_col = _find_col(headers, lambda h: h == "calculation")
    inputs_col = _find_col(headers, _is_inputs_col)
    if inputs_col == formula_col:
        inputs_col = None
    result_col = _find_col(headers, _is_result_col)
    unit_col = _find_col(headers, _is_unit_col)
    return _ColumnMap(id_col, formula_col, inputs_col, result_col, unit_col)


def _normalize_ops(s: str) -> str:
    return (
        s.replace("\u00a0", " ")
        .replace("\u202f", " ")
        .replace("\u2009", " ")
        .replace("×", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("–", "-")
    )


def _validate_ast(node: ast.AST, env: dict[str, Decimal], depth: int) -> tuple[bool, bool]:
    """Return (is_valid, has_binop) for a whitelisted AST."""
    result = (False, False)
    if depth <= _MAX_AST_DEPTH:
        if isinstance(node, ast.Expression):
            result = _validate_ast(node.body, env, depth + 1)
        elif isinstance(node, ast.Name):
            result = (node.id in env, False)
        elif isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
            result = _validate_ast(node.operand, env, depth + 1)
        elif isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
            ok_l, _ = _validate_ast(node.left, env, depth + 1)
            ok_r, _ = _validate_ast(node.right, env, depth + 1)
            result = (ok_l and ok_r, True)
    return result


def _eval_ast(node: ast.AST, env: dict[str, Decimal]) -> Decimal:
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body, env)
    if isinstance(node, ast.Name):
        return env[node.id]
    if isinstance(node, ast.UnaryOp):
        return _UNARY_OPS[type(node.op)](_eval_ast(node.operand, env))
    if isinstance(node, ast.BinOp):
        left = _eval_ast(node.left, env)
        right = _eval_ast(node.right, env)
        if isinstance(node.op, ast.Div) and right == 0:
            raise ZeroDivisionError("division by zero")
        return _BIN_OPS[type(node.op)](left, right)
    raise ValueError("Unsupported AST node")


def _rewrite_paren_neg(expr: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        prefix = expr[: match.start()].rstrip()
        if prefix.endswith(("+", "-")):
            before_sign = prefix[:-1].rstrip()
            if not before_sign or before_sign[-1] in "+-*/(":
                return match.group(0)
        return f"(-{match.group(1)})"

    return _PAREN_NEG_RE.sub(_replace, expr)


def _parse_expr(raw_expr: str, *, allow_paren_neg: bool = True) -> _ParsedExpr | None:
    expr = _CURRENCY_PREFIX_RE.sub("", raw_expr.strip())
    if not expr or len(expr) > _MAX_EXPR_LEN or any(c.isalpha() for c in expr):
        return None
    if _ISO_DATE_RE.search(expr):
        return None
    expr_eval = _rewrite_paren_neg(expr) if allow_paren_neg else expr
    env: dict[str, Decimal] = {}
    digits_count = 0

    def _sub(match: re.Match[str]) -> str:
        nonlocal digits_count
        token = match.group(0)
        name = f"_n{len(env)}"
        env[name] = Decimal(token)
        digits_count += len(token.replace(".", ""))
        return name

    substituted = _NUMBER_TOKEN_RE.sub(_sub, expr_eval)
    if not env:
        return None
    try:
        tree = ast.parse(substituted, mode="eval")
    except SyntaxError:
        return None
    valid, has_binop = _validate_ast(tree, env, 0)
    if not valid or not has_binop:
        return None
    return _ParsedExpr(tree, env, digits_count, " ".join(expr.split()))


def _clean_mode_a_expr(raw: str) -> _ParsedExpr | None:
    s = _normalize_ops(raw.strip().strip("`* "))
    s = " ".join(s.split())
    if len(s) > _MAX_EXPR_LEN * 2:
        return None
    s = _THOUSANDS_COMMA_RE.sub("", s)
    s = _TRAILING_EQ_RE.sub("", s).strip()
    return _parse_expr(s, allow_paren_neg=not _EXPLICIT_NEG_PAREN_RE.search(s))


def _extract_stated(match: re.Match[str], raw_display: str) -> _StatedResult | None:
    pnum = match.group("pnum")
    if pnum is not None:
        sign = match.group("psign") or match.group("psign2") or ""
        negative = (sign == "-") or (sign == "" and match.group("outer_sign") != "+")
        num_str = f"-{pnum}" if negative else pnum
        places = len(pnum.partition(".")[2])
    else:
        num = match.group("num")
        sign = match.group("sign") or match.group("outer_sign") or ""
        num_str = f"-{num}" if sign == "-" else num
        places = len(num.partition(".")[2])
    digit_count = sum(ch.isdigit() for ch in num_str)
    if len(num_str) > _MAX_EXPR_LEN or digit_count > _MAX_EXPR_LEN:
        return None
    try:
        value = Decimal(num_str)
    except DecimalException:
        # Unparseable/overflowing Decimal literal (beyond context limits) cannot be checked.
        return None
    unit_raw = match.group("unit")
    unit = unit_raw.casefold() if unit_raw else None
    return _StatedResult(raw_display, value, places, unit)


def _parse_result(raw: str) -> _StatedResult | None:
    display = raw.strip()
    cleaned = _normalize_ops(display.strip("`* "))
    cleaned = _THOUSANDS_COMMA_RE.sub("", cleaned)
    if not cleaned or len(cleaned) > _MAX_EXPR_LEN:
        return None
    match = _RESULT_FULL_RE.fullmatch(cleaned)
    if match is None:
        return None
    return _extract_stated(match, display)


def _unit_flags(stated: _StatedResult, unit_text: str) -> tuple[bool, bool]:
    if stated.suffix_unit == "%":
        return True, False
    if stated.suffix_unit in {"bp", "bps"}:
        return False, True
    if stated.suffix_unit is not None:
        return False, False
    primary = _normalize_ops(unit_text.split(";", 1)[0])
    is_pct = bool(
        re.search(r"(?:^|[\s,(/])%(?:$|[\s,)/])|\bpercent(?:age)?\b", primary, re.IGNORECASE)
    )
    is_bps = bool(re.search(r"\b(?:bps?|basis\s+points?)\b", primary, re.IGNORECASE))
    return is_pct, is_bps


def _is_factor(node: ast.expr, env: dict[str, Decimal], want: Decimal) -> bool:
    return isinstance(node, ast.Name) and env.get(node.id) == want


def _scale_kind(
    node: ast.AST,
    env: dict[str, Decimal],
    factor: Decimal,
    *,
    in_div_num: bool = False,
) -> Literal["explicit", "interior", "none"]:
    """Classify ``factor`` scaling in ``node`` as ``'explicit'``, ``'interior'``, or ``'none'``.

    Top-level (or additive) ``* factor``, ``factor *``, or ``/ (1 / factor)`` (even inside a
    numerator, such as ``0.005 / 0.01 / 2``) is ``'explicit'``: the formula already scales to
    percent/bps regardless of magnitude (even when ``|x| < 1``).
    A ``factor`` multiplier inside a division numerator (``100 * a / b``) is ``'interior'``:
    ambiguous with a literal operand (``100 * 0.065 / 260 = 2.5%`` vs
    ``100 * 2,891 / 60,981 = 4.74 != 474%``), so for percent scaling it suppresses rescaling only
    when ``|x| >= 1``. Formulas like ``100 * (a - b) / b`` with ``|x| < 1`` share this AST shape
    and retain an irreducible ambiguity without operand units.
    """
    if isinstance(node, ast.Expression):
        return _scale_kind(node.body, env, factor, in_div_num=in_div_num)
    if isinstance(node, ast.UnaryOp):
        return _scale_kind(node.operand, env, factor, in_div_num=in_div_num)
    kind: Literal["explicit", "interior", "none"] = "none"
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Div):
            if _is_factor(node.right, env, Decimal(1) / factor):
                kind = "explicit"
            else:
                kind = _scale_kind(node.left, env, factor, in_div_num=True)
        elif isinstance(node.op, ast.Mult) and (
            _is_factor(node.left, env, factor) or _is_factor(node.right, env, factor)
        ):
            kind = "interior" if in_div_num else "explicit"
        else:
            sides = (
                _scale_kind(node.left, env, factor, in_div_num=in_div_num),
                _scale_kind(node.right, env, factor, in_div_num=in_div_num),
            )
            if "explicit" in sides:
                kind = "explicit"
            elif "interior" in sides:
                kind = "interior"
    return kind


def _quantize_matches(candidate: Decimal, stated: _StatedResult, prec: int) -> bool:
    if stated.value == 0:
        return candidate == 0
    with localcontext(Context(prec=prec, Emax=_EXP_BOUND, Emin=-_EXP_BOUND)):
        try:
            exponent = Decimal(1).scaleb(-stated.places)
            q_up = candidate.quantize(exponent, rounding=ROUND_HALF_UP)
            q_even = candidate.quantize(exponent, rounding=ROUND_HALF_EVEN)
        except DecimalException:
            # Pathological quantize overflow/InvalidOperation beyond Emax=1000 is uncheckable.
            return False
        return stated.value in (q_up, q_even)


def _matches_stated(
    computed: Decimal, stated: _StatedResult, is_pct: bool, is_bps: bool, prec: int
) -> bool:
    if stated.value == 0:
        return computed == 0
    if _quantize_matches(computed, stated, prec):
        return True
    with localcontext(Context(prec=prec, Emax=_EXP_BOUND, Emin=-_EXP_BOUND)):
        try:
            if is_pct and _quantize_matches(computed * Decimal(100), stated, prec):
                return True
            if is_bps and _quantize_matches(computed * Decimal(10000), stated, prec):
                return True
        except DecimalException:
            # Pathological scaling overflow/InvalidOperation beyond Emax=1000 is uncheckable.
            return False
    return False


def _format_decimal(value: Decimal, min_places: int) -> str:
    if value == 0:
        return "0"
    fixed = f"{value:f}"
    if "." in fixed:
        frac = fixed.split(".", 1)[1].rstrip("0")
        if len(frac) <= 6:
            return fixed.rstrip("0").rstrip(".") if frac else fixed.split(".", 1)[0]
    places = min(12, max(min_places, 4))
    with localcontext(Context(prec=_MAX_PREC, Emax=_EXP_BOUND, Emin=-_EXP_BOUND)):
        try:
            rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
            if rounded != 0:
                s = f"{rounded:f}"
                return s.rstrip("0").rstrip(".") if "." in s else s
        except DecimalException:
            # Overflow/InvalidOperation beyond Emax=1000 falls back to {value:.6g} below.
            pass
    return f"{value:.6g}"


def _format_scaled(scaled: Decimal, stated: _StatedResult) -> str:
    if stated.places > 0:
        try:
            rounded = scaled.quantize(Decimal(1).scaleb(-stated.places), rounding=ROUND_HALF_UP)
            if rounded != 0 and rounded != stated.value:
                s = f"{rounded:f}"
                return s.rstrip("0").rstrip(".") if "." in s else s
        except DecimalException:
            # Overflow/InvalidOperation beyond Emax=1000 falls back to _format_decimal below.
            pass
    return _format_decimal(scaled, stated.places)


def _format_computed(
    computed: Decimal, stated: _StatedResult, is_pct: bool, is_bps: bool, prec: int
) -> str:
    computed_str = _format_decimal(computed, stated.places)
    with localcontext(Context(prec=prec, Emax=_EXP_BOUND, Emin=-_EXP_BOUND)):
        if is_pct and abs(computed) <= Decimal(10):
            pct_str = _format_scaled(computed * Decimal(100), stated)
            return f"{computed_str} ({pct_str}%)"
        if is_bps and abs(computed) < Decimal(1):
            bps_str = _format_scaled(computed * Decimal(10000), stated)
            return f"{computed_str} ({bps_str}bp)"
    return computed_str


def _evaluate_and_compare(
    parsed: _ParsedExpr,
    stated: _StatedResult,
    unit_text: str,
    line_no: int,
    row_label: str,
) -> str | None:
    prec = min(_MAX_PREC, max(_MIN_PREC, parsed.total_digits + stated.places + 12))
    is_pct, is_bps = _unit_flags(stated, unit_text)
    pct_scale = _scale_kind(parsed.tree, parsed.env, Decimal(100))
    bps_scale = _scale_kind(parsed.tree, parsed.env, Decimal(10000))
    try:
        with localcontext(Context(prec=prec, Emax=_EXP_BOUND, Emin=-_EXP_BOUND)):
            computed = _eval_ast(parsed.tree, parsed.env)
    except (ZeroDivisionError, DivisionByZero, DivisionUndefined):
        return (
            f'Calculation check, line {line_no}: {row_label}"{parsed.display}" = '
            f"undefined (division by zero), not {stated.raw_display}."
        )
    except DecimalException:
        # Fail-open on overflow/InvalidOperation beyond Emax=1000 (div-by-zero caught above).
        return None
    # Top-level scaling (* 100, / 0.01) and explicit / 0.01 in a numerator yield percent at any
    # magnitude, including sub-1% results. Interior * 100 in a division numerator (100 * a / b)
    # is ambiguous with a literal 100 operand (100 * 0.065 / 260 = 2.5% vs
    # 100 * 2,891 / 60,981 = 4.74 != 474%), so it suppresses rescaling only when |computed| >= 1.
    # Basis-point scaling (* 10000, / 0.0001) suppresses bps rescaling unconditionally.
    has_pct = pct_scale == "explicit" or (pct_scale == "interior" and abs(computed) >= 1)
    has_bps = bps_scale != "none"
    rescale_pct = is_pct and not has_pct
    rescale_bps = is_bps and not has_bps
    try:
        if _matches_stated(computed, stated, rescale_pct, rescale_bps, prec):
            return None
        computed_str = _format_computed(computed, stated, rescale_pct, rescale_bps, prec)
    except DecimalException:
        # Fail-open on comparison/formatting overflow/InvalidOperation beyond Emax=1000.
        return None
    return (
        f'Calculation check, line {line_no}: {row_label}"{parsed.display}" = '
        f"{computed_str}, not {stated.raw_display}."
    )


def _strip_leading_label(lhs: str) -> str:
    if ":" in lhs:
        lhs = lhs.rsplit(":", 1)[1]
    lhs = _PERIOD_YEAR_PREFIX_RE.sub("", lhs.strip())
    lhs = _NEGATIVE_WORD_RE.sub("-", lhs.strip())
    return _LABEL_PREFIX_RE.sub("", lhs).strip()


def _parse_rhs_with_guard(rhs: str, has_more_eq: bool) -> _StatedResult | None:
    """Return a parsed scalar RHS unless followed by a chained expression or unit word."""
    rhs = " ".join(rhs.split())
    if len(rhs) > _MAX_EXPR_LEN * 2:
        rhs = rhs[: _MAX_EXPR_LEN * 2]
    match = _RHS_LEAD_RE.match(rhs)
    if match is None:
        return None
    tail = rhs[match.end() :].lstrip()
    if has_more_eq and not tail:
        return None
    if tail and _CHAINED_FOLLOW_RE.match(tail):
        return None
    raw_display = rhs[: match.end()].strip()
    if len(raw_display) > _MAX_EXPR_LEN:
        return None
    return _extract_stated(match, raw_display)


def _replace_word_ops(lhs: str) -> str:
    prev = ""
    cur = lhs
    while cur != prev:
        prev = cur
        cur = _WORD_BETWEEN_NUMS_RE.sub(lambda m: f" {_WORD_OPS[m.group(1).casefold()]} ", cur)
    return cur


def _mode_b_segment_issues(
    seg: str, line_no: int, row_label: str, *, allow_paren_neg: bool
) -> list[str]:
    clean = _THOUSANDS_COMMA_RE.sub("", _normalize_ops(seg.replace("`", "")).strip())
    if "=" not in clean:
        return []
    parts = clean.split("=")
    issues: list[str] = []
    for idx in range(len(parts) - 1):
        stated = _parse_rhs_with_guard(parts[idx + 1], has_more_eq=(idx + 1 < len(parts) - 1))
        if stated is None:
            continue
        lhs_raw = _strip_leading_label(parts[idx]) if idx == 0 else parts[idx].strip()
        lhs_sym = _replace_word_ops(_NEGATIVE_WORD_RE.sub("-", lhs_raw))
        parsed = _parse_expr(lhs_sym, allow_paren_neg=allow_paren_neg)
        if parsed is None:
            continue
        issue = _evaluate_and_compare(parsed, stated, "", line_no, row_label)
        if issue is not None:
            issues.append(issue)
    return issues


def _check_row(
    cols: _ColumnMap,
    line_no: int,
    cells: list[str],
) -> list[str]:
    def _cell(idx: int | None) -> str:
        return cells[idx] if idx is not None and idx < len(cells) else ""

    row_id = _cell(cols.id_col).strip("`* ")
    row_label = f"{row_id}: " if row_id else ""
    unit_text = _cell(cols.unit_col)
    issues: list[str] = []
    checked_cols: set[int] = set()

    if cols.result_col is not None:
        stated = _parse_result(_cell(cols.result_col))
        if stated is not None:
            for candidate_col in (cols.formula_col, cols.inputs_col):
                if candidate_col is None:
                    continue
                parsed = _clean_mode_a_expr(_cell(candidate_col))
                if parsed is not None:
                    checked_cols.add(candidate_col)
                    eff_unit = unit_text
                    if (
                        not eff_unit
                        and candidate_col == cols.inputs_col
                        and cols.formula_col is not None
                    ):
                        eff_unit = _cell(cols.formula_col)
                    issue = _evaluate_and_compare(parsed, stated, eff_unit, line_no, row_label)
                    if issue is not None:
                        issues.append(issue)
                    break

    for inline_col in (cols.formula_col, cols.inputs_col):
        if inline_col is None or inline_col in checked_cols:
            continue
        cell_text = _cell(inline_col)
        allow_paren_neg = not _EXPLICIT_NEG_PAREN_RE.search(_normalize_ops(cell_text))
        for seg in _SEG_SPLIT_RE.split(cell_text):
            issues.extend(
                _mode_b_segment_issues(seg, line_no, row_label, allow_paren_neg=allow_paren_neg)
            )

    return issues


def calc_issues(text: str) -> tuple[str, ...]:
    """Verify deterministic arithmetic inside ``## Calculations`` pipe tables."""
    issues: list[str] = []
    for header, rows in _calc_tables(text):
        cols = _resolve_columns(header)
        for line_no, cells in rows:
            issues.extend(_check_row(cols, line_no, cells))
    return tuple(issues)
