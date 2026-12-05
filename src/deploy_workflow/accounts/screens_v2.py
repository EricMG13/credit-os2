"""Validate saved Coverage screens and translate the legacy wire contract."""

from __future__ import annotations

import unicodedata
from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Any

from deploy_workflow.accounts.screens import ScreenError, decimal_text

_VIEWS = {
    "grid": ("screener", "issuers"),
    "trend": ("charts_compare", "trends"),
    "scatter": ("charts_compare", "scatter"),
}
_LEGACY_VIEWS = {pair: view for view, pair in _VIEWS.items()}
_FIELDS = {
    "cp-1/coverage-data/net-leverage": "cp1.ratio.net_lev",
    "cp-1/coverage-data/gross-leverage": "cp1.ratio.gross_lev",
    "cp-1/coverage-data/interest-cover": "cp1.ratio.int_cov",
    "dm": "rv.mid_3y_dm",
    "yield": "rv.mid_ytm",
}
_COLUMNS = {
    ("mkt:" if key in ("dm", "yield") else "fact:") + key: val for key, val in _FIELDS.items()
}
_LEGACY_FIELDS = {val: key for key, val in _FIELDS.items()}
_LEGACY_COLUMNS = {val: key for key, val in _COLUMNS.items()}
_LEGACY = "legacy:"
_TIE_BREAK = {"field": "issuer.key", "dir": "asc"}
_LISTS = (
    ("state", "run.state"),
    ("sector", "run.sector"),
    ("sectorL1", "taxonomy.l1"),
    ("sectorL2", "taxonomy.l2"),
    ("rating", "rating.bucket"),
    ("tenor", "rv.tenor_bucket"),
    ("pathway", "run.pathway"),
)
_RATINGS = {"rating.bucket": "composite", **{f"rating.{k}": k for k in ("moodys", "sp", "fitch")}}
_SIGNAL_7D = {"field": "completeness.signal_7d", "op": "eq", "value": True}
_PUBLIC = ("id", "owner", "revision")
_FLAGS = ("shared", "deskDefault")
_BOUND_KEYS = ("min", "max", "unit")
_SAFE_INT = 2**53 - 1
_LOGIC = ("and", "or", "not")
_LEAVES = ("between", "in", "is_missing", "eq", "contains_literal", "gt", "gte", "lt", "lte")
_CONTEXT = ("schemaVersion", "name", "lens", "subView", "scope", "recommendationReference")
_REQUIRED = (*_CONTEXT, "period", "columns", "sort", "filter", "instrumentMatchMode")
_PERIODS = {"latest": (), "group": ("groupId",), "range": ("start", "end")}
_WATCH = ("watchlistId",)
_SCOPES = {"all": (), "sector": ("sector",), "watchlist": _WATCH}
_REFERENCES = {"none": (), "standing": ("key",), "run": ("key", "runFolder"), "watchlist": _WATCH}


def _field(field: str, *, column: bool = False) -> str:
    # Position determines the canonical legacy spelling. Escape alternate spellings, unknown
    # legacy IDs and spread, which cannot safely stand for either OAS or Z-spread.
    return (_COLUMNS if column else _FIELDS).get(field, _LEGACY + field)


def _legacy_field(field: str, *, column: bool = False) -> str:
    if field.startswith(_LEGACY):
        return _text(field.removeprefix(_LEGACY))
    return (_LEGACY_COLUMNS if column else _LEGACY_FIELDS).get(field, field)


def _levels(notify: Mapping[str, Any], translate: Callable[[str], str]) -> dict[str, Any]:
    levels = [{**level, "field": translate(level["field"])} for level in notify["levels"]]
    return {**notify, "levels": levels}


def _v2_leaves(filters: Mapping[str, Any]) -> list[dict[str, Any]]:
    leaves = []
    for key, field in _LISTS:
        values = filters.get(key)
        if key == "rating" and values:
            basis = values["basis"]
            field = field if basis == "composite" else f"rating.{basis}"
            values = values["values"]
        if values:
            leaves.append({"field": field, "op": "in", "values": values})
    if filters["news7d"]:
        leaves.append(dict(_SIGNAL_7D))
    for field, bounds in filters["ranges"].items():
        leaves.append({**bounds, "field": _field(field), "op": "between", "includeMissing": False})
    return leaves


def migrate_v1_to_v2(v1: Mapping[str, Any]) -> dict[str, Any]:
    """Translate a validated v1 body, without exposing or inventing alert preferences."""
    lens, subview = _VIEWS[v1["view"]]
    group, sort, filters = v1["periodGroup"], v1["sort"], v1["filters"]
    order = [{**sort, "field": _field(sort["field"], column=True)}] if sort else []
    return {
        "schemaVersion": 2,
        **{key: v1[key] for key in ("name", *_FLAGS)},
        "lens": lens,
        "subView": subview,
        "scope": {"kind": "all"},
        "recommendationReference": {"kind": "none"},
        "period": {"mode": "latest"} if group is None else {"mode": "group", "groupId": group},
        "columns": [_field(field, column=True) for field in v1["columns"]],
        "sort": [*order, dict(_TIE_BREAK)],
        "filter": {"op": "and", "children": _v2_leaves(filters)},
        "instrumentMatchMode": "same_tranche",
        **({"trend": filters["trend"]} if filters.get("trend") is not None else {}),
        **({"notify": _levels(v1["notify"], _field)} if "notify" in v1 else {}),
    }


def _object(value: object, required: tuple[str, ...], *optional: str) -> dict[str, Any]:
    if not isinstance(value, dict) or set(required) - value.keys():
        raise ScreenError(f"expected an object with keys {required}")
    if value.keys() - set(required + optional):
        raise ScreenError(f"invalid object; expected keys {required + optional}")
    return value


def _text(value: object, limit: int = 200) -> str:
    if (
        not isinstance(value, str)
        or not 1 <= len(value) <= limit
        or any(unicodedata.category(char).startswith("C") for char in value)
    ):
        raise ScreenError(f"expected 1 to {limit} printable characters")
    return value


def _list(value: object, limit: int) -> list[Any]:
    if not isinstance(value, list) or len(value) > limit:
        raise ScreenError(f"expected a list with at most {limit} entries")
    return value


def _choice(value: object, *options: str) -> str:
    if not isinstance(value, str) or value not in options:
        raise ScreenError(f"expected one of {options}")
    return value


def _variant(value: object, tag: str, variants: Mapping[str, tuple[str, ...]]) -> None:
    if not isinstance(value, dict):
        raise ScreenError(f"invalid {tag}")
    keys = variants[_choice(value.get(tag), *variants)]
    obj = _object(value, (tag, *keys))
    for key in keys:
        _text(obj[key])


def _scope(value: object) -> None:
    if isinstance(value, dict) and value.get("kind") == "portfolio":
        mode = _choice(value.get("portfolioScope"), "standing", "run")
        keys = ("portfolioScope", "key")
        _variant(value, "kind", {"portfolio": (*keys, "runFolder") if mode == "run" else keys})
    else:
        _variant(value, "kind", _SCOPES)


def _flag(value: object) -> bool:
    if type(value) is not bool:
        raise ScreenError("expected a boolean")
    return value


def _scalar(value: object, *, flag: bool = False) -> None:
    if value is None or isinstance(value, str) or (flag and type(value) is bool):
        return
    if type(value) is not int or abs(value) > _SAFE_INT:
        raise ScreenError("expected a string, null or safe integer")


def _bound(value: Any) -> Decimal | None:
    _scalar(value)
    if value is None:
        return None
    return Decimal(value if type(value) is int else decimal_text(value, "a filter bound"))


def _predicate(node: dict[str, Any], op: str) -> None:
    field = _text(node.get("field"), 207)
    key = ("field", "op")
    if "includeMissing" in node:
        _flag(node["includeMissing"])
    if op == "between":
        _object(node, (*key, "min", "max"), "includeMissing", "unit")
        low, high = _bound(node["min"]), _bound(node["max"])
        if low is not None and high is not None and low > high:
            raise ScreenError("min is above max")
        if "unit" in node:
            _text(node["unit"], 40)
    elif op == "in":
        _object(node, (*key, "values"), "includeMissing")
        for value in _list(node["values"], 50):
            _scalar(value)
    elif op == "is_missing":
        _object(node, key, "includeMissing")
    else:
        value = _object(node, (*key, "value"), "includeMissing")["value"]
        if op == "contains_literal":
            _text(value)
        elif op == "eq":
            _scalar(value, flag=field.startswith("completeness."))
        elif _bound(value) is None:
            raise ScreenError("an ordered comparison needs a bound")


def _ast(value: object, depth: int = 1, remaining: int = 32) -> int:
    if depth > 4 or not isinstance(value, dict):
        raise ScreenError("invalid filter or depth exceeds 4")
    op = _choice(value.get("op"), *_LOGIC, *_LEAVES)
    if op == "not":
        return _ast(_object(value, ("op", "child"))["child"], depth + 1, remaining)
    if op in ("and", "or"):
        children = _list(_object(value, ("op", "children"))["children"], 32)
        if not children and (depth != 1 or op != "and"):
            raise ScreenError("empty filter group")
        for child in children:
            remaining = _ast(child, depth + 1, remaining)
        return remaining
    if not remaining:
        raise ScreenError("filter exceeds 32 predicates")
    _predicate(value, op)
    return remaining - 1


def _notify(value: object) -> dict[str, Any]:
    notify = _object(value, (), "membership", "levels", "news")
    levels = _list(notify.get("levels", []), 20)
    for item in levels:
        level = _object(item, ("field", "op", "level"))
        _text(level["field"], 207)
        _choice(level["op"], "above", "below")
        decimal_text(level["level"], "a level")
    flags = {key: _flag(notify.get(key, False)) for key in ("membership", "news")}
    return {**flags, "levels": levels}


def _trend(value: object) -> dict[str, Any]:
    trend = _object(value, ("field", "span", "word"))
    _text(trend["field"])
    _choice(trend["span"], "YoY", "QoQ")
    _choice(trend["word"], "better", "worse", "no change")
    return trend


def validate_v2(record: object) -> dict[str, Any]:
    """Validate a v2 body and drop the server-owned identity and revision."""
    one = _object(record, _REQUIRED, *_PUBLIC, *_FLAGS, "trend", "notify")
    if type(one["schemaVersion"]) is not int or one["schemaVersion"] != 2:
        raise ScreenError("expected schemaVersion 2")
    if "id" in one:
        _text(one["id"])
    for key in ("owner", "revision"):
        if key in one and (type(one[key]) is not int or abs(one[key]) > _SAFE_INT):
            raise ScreenError(f"{key} must be a safe integer")
    _choice(one["lens"], "monitor", "screener", "charts_compare", "credit_risk", "qualitative")
    _text(one["subView"])
    _scope(one["scope"])
    _variant(one["recommendationReference"], "kind", _REFERENCES)
    _variant(one["period"], "mode", _PERIODS)
    _choice(one["instrumentMatchMode"], "same_tranche", "any_tranche")
    for column in _list(one["columns"], 80):
        _text(column, 207)
    for item in _list(one["sort"], 80):
        sort = _object(item, ("field", "dir"))
        _text(sort["field"], 207)
        _choice(sort["dir"], "asc", "desc")
    _ast(one["filter"])
    return {
        **{key: one[key] for key in _REQUIRED},
        "name": _text(_text(one["name"]).strip(), 80),
        **{key: _flag(one.get(key, False)) for key in _FLAGS},
        **({"trend": _trend(one["trend"])} if one.get("trend") is not None else {}),
        "notify": _notify(one.get("notify", {})),
    }


def _legacy_filters(v2: Mapping[str, Any]) -> dict[str, Any]:
    filters: dict[str, Any] = {key: [] for key, _ in _LISTS}
    filters.update(rating=None, ranges={}, trend=v2.get("trend"), news7d=False)
    for leaf in v2["filter"].get("children", []):
        field = leaf.get("field")
        if leaf["op"] == "in" and field in _RATINGS:
            values = [_text(value, 20) for value in leaf["values"]]
            filters["rating"] = {"basis": _RATINGS[field], "values": values}
        elif leaf["op"] == "in":
            for key, target in _LISTS:
                if target == field:
                    filters[key] = [_text(value, 80) for value in leaf["values"]]
        elif leaf["op"] == "between":
            legacy = _legacy_field(field)
            bounds = {k: leaf[k] for k in _BOUND_KEYS if k in leaf}
            for key in ("min", "max"):
                if bounds[key] is not None:
                    decimal_text(bounds[key], "a legacy bound")
            if "unit" in bounds and legacy in ("dm", "spread", "yield"):
                raise ScreenError("a legacy market range has a fixed unit")
            filters["ranges"][legacy] = bounds
        elif leaf.get("value") is True and leaf == _SIGNAL_7D:
            filters["news7d"] = True
    if len(filters["ranges"]) > 30 or any(
        tenor not in ("under 3 years", "3 to 5 years", "over 5 years") for tenor in filters["tenor"]
    ):
        raise ScreenError("invalid legacy ranges or tenor")
    return filters


def is_v1_representable(stored_record: Mapping[str, Any]) -> bool:
    """Whether the legacy record can express this screen without loss."""
    try:
        project_v1(stored_record)
    except ScreenError:
        return False
    return True


def project_v1(stored_record: Mapping[str, Any]) -> dict[str, Any]:
    """Project a stored screen, refusing any v2 settings the legacy client cannot express."""
    if stored_record.get("schemaVersion") != 2:
        return dict(stored_record)
    v2 = {key: val for key, val in stored_record.items() if key not in _PUBLIC}
    view = _LEGACY_VIEWS.get((v2["lens"], v2["subView"]))
    if view is None:
        raise ScreenError("v2_screen_requires_schema_2")
    group = v2["period"].get("groupId")
    sorts = v2["sort"]
    sort = None
    if len(sorts) == 2:
        sort = {**sorts[0], "field": _legacy_field(sorts[0]["field"], column=True)}
    v1 = {
        **{key: v2[key] for key in ("name", *_FLAGS)},
        "view": view,
        "periodGroup": None if group is None else _text(group, 40),
        "columns": [_legacy_field(field, column=True) for field in v2["columns"]],
        "sort": sort,
        "filters": _legacy_filters(v2),
        **({"notify": _levels(v2["notify"], _legacy_field)} if "notify" in v2 else {}),
    }
    if migrate_v1_to_v2(v1) != v2:
        raise ScreenError("v2_screen_requires_schema_2")
    return {**v1, **{key: stored_record[key] for key in _PUBLIC[:2] if key in stored_record}}


def project_v2(stored_record: Mapping[str, Any]) -> dict[str, Any]:
    """Project either stored schema in the current wire format."""
    if stored_record.get("schemaVersion") == 2:
        return dict(stored_record)
    metadata = {key: stored_record[key] for key in _PUBLIC if key in stored_record}
    return migrate_v1_to_v2(stored_record) | metadata
