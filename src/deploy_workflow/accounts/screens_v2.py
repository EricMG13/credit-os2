"""Validate saved Coverage screens and translate the legacy wire contract."""

from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Any

from deploy_workflow import coverage_vocabulary as vocab
from deploy_workflow.accounts import screens
from deploy_workflow.accounts.screens import ScreenError, decimal_text

_VIEWS = {
    "grid": ("screener", "issuers"),
    "trend": ("charts_compare", "trends"),
    "scatter": ("charts_compare", "scatter"),
}
_LEGACY_VIEWS = {pair: view for view, pair in _VIEWS.items()}
_TIE_BREAK = {"field": "issuer.key", "dir": "asc"}
_LISTS = {
    "run.state": "state",
    "run.sector": "sector",
    "taxonomy.l1": "sectorL1",
    "taxonomy.l2": "sectorL2",
    "rating.bucket": "rating",
    "rv.tenor_bucket": "tenor",
    "run.pathway": "pathway",
}
_RATINGS = {"rating.bucket": "composite", **{f"rating.{k}": k for k in ("moodys", "sp", "fitch")}}
_SIGNAL_7D = {"field": "completeness.signal_7d", "op": "eq", "value": True}
_PUBLIC = ("id", "owner", "revision", "revisionToken")
_FLAGS = ("shared", "deskDefault")
_BOUND_KEYS = ("min", "max", "unit")
_MAX_PREDICATES = 32
_SAFE_INT = 2**53 - 1
_LOGIC = ("and", "or", "not")
_LEAVES = ("between", "in", "is_missing", "eq", "contains_literal", "gt", "gte", "lt", "lte")
_CONTEXT = ("schemaVersion", "name", "lens", "subView", "scope", "recommendationReference")
_REQUIRED = (*_CONTEXT, "period", "columns", "sort", "filter", "instrumentMatchMode")
_PERIODS = {"latest": (), "group": ("groupId",), "range": ("start", "end")}
_WATCH = ("watchlistId",)
_SCOPES = {
    "all": (),
    "sector": ("sector",),
    "watchlist": _WATCH,
    "portfolio": ("portfolioScope", "key"),
}
_REFERENCES = {"none": (), "standing": ("key",), "run": ("key", "runFolder"), "watchlist": _WATCH}


def _field(field: str, *, column: bool = False) -> str:
    # The vocabulary escapes alternate spellings, unknown IDs and spread (distinct from OAS and
    # Z-spread) as `legacy:<id>`.
    return vocab.from_v1(field, column=column)


def _legacy_field(field: str, *, column: bool = False) -> str:
    if field.startswith(vocab.LEGACY):
        return _text(field.removeprefix(vocab.LEGACY))
    try:
        return vocab.to_v1(field, column=column)
    except vocab.UnknownField:
        raise ScreenError("v2_screen_requires_schema_2") from None


legacy_field = _legacy_field  # public: the v2 PUT route reads a level's field back to its v1 id


def _levels(notify: Mapping[str, Any], translate: Callable[[str], str]) -> dict[str, Any]:
    levels = [{**level, "field": translate(level["field"])} for level in notify["levels"]]
    return {**notify, "levels": levels}


def migrate_v1_to_v2(v1: Mapping[str, Any]) -> dict[str, Any]:
    """Translate a validated v1 body, preserving its selection and alert preferences."""
    filters = v1["filters"]
    leaves = []
    for field, key in _LISTS.items():
        values = filters.get(key)
        if values is None or (key != "rating" and not values):
            continue
        if key == "rating":
            basis = values["basis"]
            field = field if basis == "composite" else f"rating.{basis}"
            values = list(values["values"])
        leaves.append({"field": field, "op": "in", "values": values})
    if filters["news7d"]:
        leaves.append(dict(_SIGNAL_7D))
    for field, bounds in filters["ranges"].items():
        leaves.append({**bounds, "field": _field(field), "op": "between", "includeMissing": False})
    if len(leaves) > _MAX_PREDICATES:
        raise ScreenError("legacy screen exceeds the 32-predicate v2 limit")
    lens, subview = _VIEWS[v1["view"]]
    group, sort = v1["periodGroup"], v1["sort"]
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
        "filter": {"op": "and", "children": leaves},
        "instrumentMatchMode": "same_tranche",
        **({"trend": filters["trend"]} if filters.get("trend") is not None else {}),
        **({"notify": _levels(v1["notify"], _field)} if "notify" in v1 else {}),
    }


def _object(value: object, required: tuple[str, ...], *optional: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not set(required) <= value.keys() <= set(required + optional):
        raise ScreenError(f"expected keys {required}, with optional keys {optional}")
    return value


def _text(value: object, limit: int = 200) -> str:
    return screens._text(value, "a screen string", limit)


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
    variant = _choice(value.get(tag), *variants)
    keys = variants[variant]
    if variant == "portfolio" and _choice(value.get("portfolioScope"), "standing", "run") == "run":
        keys = (*keys, "runFolder")
    if variant == "sector" and value.keys() == {"kind", "value"}:
        value = {"kind": "sector", "sector": value["value"]}
    obj = _object(value, (tag, *keys))
    for key in keys:
        _text(obj[key])


def _scalar(value: object) -> None:
    if value is None or isinstance(value, str):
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
        screens._kind(node["includeMissing"], bool, "includeMissing")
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
        elif op == "eq" and field.startswith("completeness."):
            screens._kind(value, bool, field)
        elif op == "eq":
            _scalar(value)
        elif _bound(value) is None:
            raise ScreenError("an ordered comparison needs a bound")


def _ast(value: object, depth: int = 1, remaining: int = _MAX_PREDICATES) -> int:
    if depth > 4 or not isinstance(value, dict):
        raise ScreenError("invalid filter or depth exceeds 4")
    op = _choice(value.get("op"), *_LOGIC, *_LEAVES)
    if op == "not":
        return _ast(_object(value, ("op", "child"))["child"], depth + 1, remaining)
    if op in ("and", "or"):
        children = _list(_object(value, ("op", "children"))["children"], _MAX_PREDICATES)
        if not children and (depth != 1 or op != "and"):
            raise ScreenError("empty filter group")
        for child in children:
            remaining = _ast(child, depth + 1, remaining)
        return remaining
    if not remaining:
        raise ScreenError("filter exceeds 32 predicates")
    _predicate(value, op)
    return remaining - 1


def validate_v2(record: object, *, stored_period: object = None) -> dict[str, Any]:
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
    _variant(scope := one["scope"], "kind", _SCOPES)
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
    flags = {key: screens._kind(one.get(key, False), bool, key) for key in _FLAGS}
    if flags["deskDefault"] and not flags["shared"]:
        raise ScreenError("a desk default must be a shared screen")
    body = {key: one[key] for key in _REQUIRED} | flags
    body["period"] = _period(one["period"], stored_period)
    if scope["kind"] == "sector" and "value" in scope:
        body["scope"] = {"kind": "sector", "sector": scope["value"]}
    body["name"] = _text(_text(one["name"]).strip(), 80)
    body["notify"] = screens._notify(screens._kind(one.get("notify", {}), dict, "notify"), 207)
    if one.get("trend") is not None:
        body["trend"] = screens._trend(one["trend"])
    return body


def _period(period: Mapping[str, Any], stored_period: object) -> dict[str, Any]:
    """Canonicalize a group id and allow an existing free-text period to be saved as written."""
    if period["mode"] != "group":
        return dict(period)
    try:
        return {**period, "groupId": vocab.group_id(period["groupId"])}
    except vocab.UnknownPeriod:
        if period == stored_period:
            return dict(period)
        raise ScreenError("a group period id must be like FY/2024-Q4 or FQ:2024-Q3") from None


def _legacy_filters(v2: Mapping[str, Any]) -> dict[str, Any]:
    filters: dict[str, Any] = {"ranges": {}, "trend": v2.get("trend")}
    for leaf in v2["filter"].get("children", []):
        field = leaf.get("field")
        if leaf["op"] == "in" and field in _RATINGS:
            filters["rating"] = {"basis": _RATINGS[field], "values": leaf["values"]}
        elif leaf["op"] == "in" and field in _LISTS:
            filters[_LISTS[field]] = leaf["values"]
        elif leaf["op"] == "between":
            filters["ranges"][_legacy_field(field)] = {k: leaf[k] for k in _BOUND_KEYS if k in leaf}
        elif leaf.get("value") is True and leaf == _SIGNAL_7D:
            filters["news7d"] = True
    return screens._filters(filters)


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
    order = sorts[0] if len(sorts) == 2 else None
    sort = {**order, "field": _legacy_field(order["field"], column=True)} if order else None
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
