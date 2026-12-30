"""Validate declarative research apps against an already authorized catalogue."""

import hashlib
import heapq
import html
import json
import math
import re
import unicodedata
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

from deploy_workflow.iq import gates

if TYPE_CHECKING:
    from deploy_workflow.iq.connectors import ConnectorRights

type _Object = dict[str, Any]
type _Port = tuple[str, set[tuple[str | None, ...]]]
type _Permit = Callable[[tuple[str, int, str]], bool]


@dataclass(frozen=True)
class CapabilityField:
    connector_id: str
    active_version: int
    field_id: str
    label: str
    value_kind: str
    unit: str | None
    scale: str | None
    currency: str | None
    period_kind: str | None
    schema_sha256: str
    cutoff_policy: str
    freshness: str
    rights: "ConnectorRights"


@dataclass(frozen=True)
class HistoricalCapability:
    connector_id: str
    descriptor_version: int
    field_id: str
    value_kind: str
    unit: str | None
    scale: str | None
    currency: str | None
    period_kind: str | None
    schema_sha256: str


@dataclass(frozen=True)
class MethodEntry:
    method_id: str
    method_version: str
    verification_status: str
    available: bool
    unavailable_reason: str | None


@dataclass(frozen=True)
class AppCatalogue:
    capabilities: Mapping[tuple[str, str], CapabilityField]
    historical: Mapping[tuple[str, int, str], HistoricalCapability]
    unavailable_public_connectors: frozenset[str]
    methods: Mapping[str, MethodEntry]
    credential_binding_names: frozenset[str]
    catalogue_digest: str


@dataclass(frozen=True)
class ValidationRefusal:
    code: str
    path: str
    message: str


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    execution_order: tuple[str, ...]
    dependency_hashes: Mapping[str, str]
    capability_pins: tuple[dict[str, Any], ...]
    refusals: tuple[ValidationRefusal, ...]
    migration_preview: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class PreviewValidationResult:
    execution_order: tuple[str, ...]
    dependency_hashes: Mapping[str, str]
    unavailable_block_ids: frozenset[str]
    blocking_refusals: tuple[ValidationRefusal, ...]
    migration_previews: tuple[_Object, ...]


_ISSUER_COHORT = frozenset({"issuer_ref", "cohort_ref"})
_INPUTS = _ISSUER_COHORT | {"period_ref"}
_SERIES = _ISSUER_COHORT | {"observation_series"}
_TABLE = frozenset({"observation_series", "comparison_table"})
_NUMERIC_VALUE_KINDS = frozenset({"decimal", "ratio"})
_EVIDENCE = frozenset({"evidence_ref"})
_ROW_PORTS = _TABLE | _EVIDENCE
_TEXT = _EVIDENCE | {"comparison_table", "scenario_ref"}
BLOCK_PORT_CONTRACT = {
    "context_selector": (_INPUTS, "cohort_ref", "forbidden"),
    "metric": (_INPUTS, "observation_series", "required"),
    "cited_table": (_SERIES | _EVIDENCE, "comparison_table", "optional"),
    "comparison": (_TABLE | {"cohort_ref"}, "comparison_table", "optional"),
    "maturity_strip": (_SERIES, "comparison_table", "optional"),
    "timeline": (_ISSUER_COHORT | _EVIDENCE, "evidence_ref", "optional"),
    "scenario": (_TABLE | {"issuer_ref"}, "scenario_ref", "forbidden"),
    "evidence_link": (_SERIES, "evidence_ref", "optional"),
    "instruction": (_TEXT | _ISSUER_COHORT, "text_instruction", "forbidden"),
    "draft_destination": (_TEXT | {"text_instruction"}, "draft_ref", "forbidden"),
}
_ID = re.compile(r"[a-z][a-z0-9_-]{0,47}")
_BAD_TEXT = re.compile(r"[\x00\ud800-\udfff]")
_BAD_PERCENT = re.compile(r"%00|%ed%[ab][0-9a-f]%[89ab][0-9a-f]", re.IGNORECASE)
_ESCAPED_BYTES = re.compile(r"[\udc80-\udcff]")
_HEX = re.compile(r"\\(?:u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2}))")
_AUTO_PAUSES = {"retry", "rerun", "auto_run", "trigger_block"}
_AUTO_POLICIES = {"auto", "on_change", "on_output", "scheduled"}
_SCRIPT_KEYS = {"script", "code", "expression", "handler", "eval", "exec"}
_EXECUTABLE_FORBIDDEN = "executable_content_forbidden"
_EXECUTABLE = re.compile(
    r"</?script|<iframe|<svg|srcdoc=|javascript:|vbscript:|data:text/html|\bon[a-z]+\s*=|"
    r"\b(?:eval|exec|function|require)\s*\(|__import__|\bsubprocess\b|"
    r"\{\{|\}\}|\$\{|<%|%>|\{%|%\}|\x60|\$\("
)
_DESK_WORDS = ("(?:peer", "3y", "dm|peer", "basis|dm", "vs", "peer|rv", "signal)")
_DESK = re.compile(r"[\s_.\-/]*".join(_DESK_WORDS) + r"|rv\.")
_PATH = r"/(?:users|home|etc|var|private)/|c:[/\\]|\\\\|(?:file|https?|ftp|s3)://|%2e%2e|\.\.[/\\]"
_CREDENTIAL_LEAK_RE = (
    r"-----begin|(?<![a-z0-9])(?:sk-|bearer |ghp_|akia|xoxb-|eyj|api_key|"
    r"(?:secret|token|password)\s*=)"
)
_SECRET = _CREDENTIAL_LEAK_RE  # Used by app_catalogue's metadata filter.
_CREDENTIAL_LEAK = re.compile(_CREDENTIAL_LEAK_RE)
_STRUCTURAL_MEMBERS = frozenset(
    {
        "methodVersion",
        "methodId",
        "connectorId",
        "sourceId",
        "fieldId",
        "blockId",
        "inputId",
        "type",
        "kind",
        "subjectType",
        "defaultCutoffPolicy",
        "audienceRequest",
        "schemaVersion",
        "role",
        "mode",
        "operation",
        "inputs",
        "from",
        "expectedKind",
        "schemaSha256",
        "updatePolicy",
        "outputType",
        "density",
        "trigger",
    }
)
_SQL = re.compile(
    r"""\b(?:insert into|delete from|drop table|union select|pragma |attach[\s'"]|"""
    r"alter table|create table)"
)
_SQL_ENDS = {"select": r"\bfrom\b", "update": r"\bset\b", "with": r"\bas\s*\("}
_RETURN = re.compile(r"""\breturn[\s(;'"]""")
_PRIVATE = re.compile(r"private_issuer:|mnpi:")
_WHITESPACE = re.compile(r"\s+")
_BROWSER_STRIP = str.maketrans("", "", "\t\n\r")


class PayloadTooLargeError(ValueError): ...


class _Refused(ValueError):
    def __init__(self, code: str, path: str = "$", message: str = "", **preview: Any) -> None:
        self.refusal = ValidationRefusal(code, path, message or code)
        self.preview = (preview,) if preview else ()
        super().__init__(code)


class InvalidAppJsonError(_Refused): ...


def _require(ok: bool, code: str, path: str = "$") -> None:
    if not ok:
        raise _Refused(code, path)


def _walk(
    value: object, depth: int = 1, scope: str = "", member: str = ""
) -> Iterator[tuple[str, bool, str, str]]:
    if isinstance(value, (dict, list)) and depth > 12:
        raise InvalidAppJsonError("invalid_json")
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise InvalidAppJsonError("invalid_json")
            yield key, True, scope, key
            child_scope = "blocks" if depth == 1 and key == "blocks" else scope
            yield from _walk(item, depth + 1, "pause" if key == "pauseRule" else child_scope, key)
    elif isinstance(value, list):
        for item in value:
            yield from _walk(item, depth + 1, scope)
    elif isinstance(value, str):
        yield value, False, scope, member
    elif isinstance(value, float) and not math.isfinite(value):
        raise InvalidAppJsonError("invalid_json")


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    if len(members := dict(pairs)) != len(pairs):
        raise InvalidAppJsonError("invalid_json")
    return members


def parse_app_json(raw: bytes) -> _Object:
    if len(raw) > 65536:
        raise PayloadTooLargeError("payload_too_large")
    try:
        value = json.loads(raw.decode(), object_pairs_hook=_unique_object, parse_constant=float)
    except (ValueError, RecursionError):
        raise InvalidAppJsonError("invalid_json") from None
    if not isinstance(value, dict) or any(_BAD_TEXT.search(s) for s, _, _, _ in _walk(value)):
        raise InvalidAppJsonError("invalid_json")
    return value


def _canonical(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return "".join(c for c in text if unicodedata.category(c) != "Cf")


def _is_query(text: str) -> bool:
    return bool(_SQL.search(text)) or any(
        (start := re.search(rf"\b{word}\b.", text)) and re.compile(end).search(text, start.end())
        for word, end in _SQL_ENDS.items()
    )


def _decoded_forms(raw: str) -> Iterator[str]:
    if _BAD_TEXT.search(raw):
        raise InvalidAppJsonError("invalid_json")
    for _ in range(8):
        entities = html.unescape(canonical := _canonical(raw))
        _require(_BAD_PERCENT.search(entities) is None, _EXECUTABLE_FORBIDDEN)
        # Keep malformed octets literal while decoding adjacent valid escapes.
        octets = unquote(entities, errors="surrogateescape")
        urls = _ESCAPED_BYTES.sub(lambda m: f"%{ord(m[0]) - 0xDC00:02x}", octets)
        decoded = _HEX.sub(lambda m: chr(int(m[1] or m[2], 16)), urls)
        bad = _BAD_TEXT.search(decoded) or entities.count("\ufffd") > canonical.count("\ufffd")
        _require(not bad, _EXECUTABLE_FORBIDDEN)
        yield from dict.fromkeys((raw, entities, urls))
        if (raw := decoded) == canonical:
            return
    raise _Refused(_EXECUTABLE_FORBIDDEN)


def _scan_value(value: str, key: bool, scope: str) -> tuple[str, str]:
    folded = _canonical(value).casefold()
    normal = _WHITESPACE.sub(" ", folded)
    browser = _WHITESPACE.sub(" ", folded.translate(_BROWSER_STRIP))
    for form in (normal, browser):
        script = key and scope and form in _SCRIPT_KEYS
        returns = scope == "pause" and _RETURN.search(form)
        _require(not (script or returns or _EXECUTABLE.search(form)), _EXECUTABLE_FORBIDDEN)
    return normal, browser


def _scan_forms(definition: object) -> tuple[set[str], set[str], set[str]]:
    values, browser_forms, binding_text = set[str](), set[str](), set[str]()
    for raw, key, scope, member in _walk(definition):
        for value in _decoded_forms(raw):
            normal, browser = _scan_value(value, key, scope)
            values.add(normal)
            browser_forms.add(browser)
            # Object keys belong to the closed schema. Authored strings are values.
            if not key and member not in _STRUCTURAL_MEMBERS:
                binding_text.add(normal)
    return values, browser_forms, binding_text


def _has_binding_name(text: set[str], catalogue: AppCatalogue) -> bool:
    names = {" ".join(_canonical(n).casefold().split()) for n in catalogue.credential_binding_names}
    terms = "|".join(map(re.escape, sorted(names - {""})))
    if not terms:
        return False
    pattern = re.compile(rf"(?<![a-z0-9_-])(?:{terms})(?![a-z0-9_-])")
    return any(map(pattern.search, text))


def _scan(definition: object, catalogue: AppCatalogue) -> None:
    values, browser_forms, binding_text = _scan_forms(definition)
    _require(not any(map(_DESK.search, values)), "desk_field_forbidden")
    has_path = any(map(re.compile(_PATH).search, values | browser_forms))
    forbidden = has_path or any(map(_CREDENTIAL_LEAK.search, values))
    _require(
        not (forbidden or _has_binding_name(binding_text, catalogue)), "path_or_secret_forbidden"
    )
    _require(not any(map(_is_query, values)), "query_forbidden")
    _require(not any(map(_PRIVATE.search, values)), "private_value_forbidden")


def _closed(value: object, path: str, **schema: type) -> _Object:
    if type(value) is not dict:
        raise _Refused("type_mismatch", path)
    _require(schema.keys() <= value.keys(), "missing_field", path)
    _require(value.keys() <= schema.keys(), "unknown_field", path)
    for key, expected in schema.items():
        if expected is not object and type(value[key]) is not expected:
            raise _Refused("type_mismatch", f"{path}.{key}")
    return value


def _header(value: object) -> tuple[_Object, dict[str, _Port]]:
    strings = "title purpose subjectType defaultCutoffPolicy audienceRequest suggestedText"
    schema: dict[str, type] = dict.fromkeys(f"{strings} outputType updatePolicy".split(), str)
    if isinstance(value, dict) and "statusTaxonomy" in value:
        schema["statusTaxonomy"] = dict
    schema.update(schemaVersion=int, inputs=list, blocks=list, essentialDisclosures=dict)
    app = _closed(value, "$", **schema)
    _require(app["schemaVersion"] >= 1, "obsolete_schema", "schemaVersion")
    _require(app["schemaVersion"] == 1, "unsupported_schema_version", "schemaVersion")
    limits = (("title", 1, 120), ("purpose", 1, 400), ("suggestedText", 0, 1000))
    for key, minimum, maximum in (*limits, ("inputs", 0, 12), ("blocks", 1, 12)):
        _require(minimum <= len(app[key]) <= maximum, "limit_exceeded", key)
    outputs = "comparison_matrix metric_summary evidence_brief scenario_review draft_note"
    for key, allowed in (
        ("subjectType", "issuer cohort instrument period_review"),
        ("defaultCutoffPolicy", "as_of_date accepted_utc_inclusive release_vintage_inclusive"),
        ("outputType", outputs),
    ):
        _require(app[key] in allowed.split(), "type_mismatch", key)
    _require(app["audienceRequest"] == "private", "unapproved_operation", "audienceRequest")
    policy = app["updatePolicy"]
    code = "self_triggering_action" if policy in _AUTO_POLICIES else "type_mismatch"
    _require(policy == "manual", code, "updatePolicy")
    flags = dict.fromkeys(("preserveWarnings", "preserveExclusions", "preserveLimitations"), bool)
    disclosures = _closed(app["essentialDisclosures"], "essentialDisclosures", **flags)
    _require(all(disclosures.values()), "disclosure_weakened", "essentialDisclosures")
    if "statusTaxonomy" in app:
        names = ("notAttempted", "refused", "absentFullSearch", "unreadableEvidence")
        labels = _closed(app["statusTaxonomy"], "statusTaxonomy", **dict.fromkeys(names, str))
        distinct = {" ".join(_canonical(label).casefold().split()) for label in labels.values()}
        _require(len(distinct - {""}) == 4, "invalid_status_taxonomy", "statusTaxonomy")
    inputs: dict[str, _Port] = {}
    for idx, raw in enumerate(app["inputs"]):
        path = f"inputs[{idx}]"
        item = _closed(raw, path, inputId=str, kind=str, required=bool, defaultRef=object)
        name, kind = item["inputId"], item["kind"]
        _require(_ID.fullmatch(name) is not None and kind in _INPUTS, "type_mismatch", path)
        _require((ref := f"input:{name}") not in inputs, "duplicate_identifier", f"{path}.inputId")
        _require(item["defaultRef"] is None, "embedded_observation_forbidden", f"{path}.defaultRef")
        inputs[ref] = kind, set()
    return app, inputs


def _disabled(name: str) -> bool:
    disabled_parts = (part for part in gates.PARTS if not gates.enabled(part))
    return any(name == part or name in gates.PART_TOOLS[part] for part in disabled_parts)


def _block(raw: object, path: str) -> _Object:
    nullable = dict.fromkeys(("capabilityPin", "methodRef", "pauseRule"), object)
    schema = {"blockId": str, "kind": str, "order": int, "inputBindings": list, "display": dict}
    block = _closed(raw, path, **nullable, **schema, optional=bool)
    _require(bool(_ID.fullmatch(block["blockId"])) and block["order"] >= 0, "type_mismatch", path)
    _require(not _disabled(block["kind"]), "unapproved_operation", f"{path}.kind")
    _require(block["kind"] in BLOCK_PORT_CONTRACT, "type_mismatch", f"{path}.kind")
    display = _closed(block["display"], f"{path}.display", density=str, showWarnings=bool)
    _require(display["density"] in {"compact", "comfortable"}, "type_mismatch", f"{path}.display")
    _require(display["showWarnings"], "disclosure_weakened", f"{path}.display.showWarnings")
    if (pause := block["pauseRule"]) is not None:
        rule_path = f"{path}.pauseRule"
        rule = _closed(pause, rule_path, trigger=str, mode=str)
        allowed = rule["trigger"] in {"on_missing", "on_mismatch", "on_human_review"}
        _require(allowed, "type_mismatch", rule_path)
        mode = rule["mode"]
        code = "self_triggering_action" if mode in _AUTO_PAUSES else "type_mismatch"
        _require(mode == "pause", code, rule_path)
    path = f"{path}.inputBindings"
    _require(len(block["inputBindings"]) <= 3, "limit_exceeded", path)
    for binding in block["inputBindings"]:
        _closed(binding, path, slot=str, expectedKind=str, **{"from": str})
    return block


def _order(blocks: Mapping[str, _Object]) -> tuple[str, ...]:
    graph = TopologicalSorter[str]()
    for name, block in blocks.items():
        parents = [b["from"][6:] for b in block["inputBindings"] if b["from"].startswith("block:")]
        _require(all(parent in blocks for parent in parents), "missing_dependency", "blocks")
        graph.add(name, *parents)
    try:
        graph.prepare()
    except CycleError:
        raise _Refused("cycle_detected", "blocks") from None
    ready: list[tuple[int, str]] = []
    order: list[str] = []
    while graph:
        for name in graph.get_ready():
            heapq.heappush(ready, (blocks[name]["order"], name))
        order.append(heapq.heappop(ready)[1])
        graph.done(order[-1])
    return tuple(order)


def _dimensions(field: CapabilityField | HistoricalCapability) -> tuple[str | None, ...]:
    return (field.unit, field.scale, field.currency, field.period_kind, field.value_kind)


def _pin_dimensions(output: str, field: CapabilityField | None) -> set[tuple[str | None, ...]]:
    return {_dimensions(field)} if field is not None and output in _ROW_PORTS else set()


def _pin(
    pin: object, path: str, catalogue: AppCatalogue, policy: str, *, permit: _Permit | None = None
) -> CapabilityField | None:
    if pin is None:
        _require(policy != "required", "missing_field", path)
        return None
    _require(policy != "forbidden", "unapproved_operation", path)
    pin = _closed(pin, path, connectorId=str, descriptorVersion=int, fieldId=str, schemaSha256=str)
    connector, field, version = pin["connectorId"], pin["fieldId"], pin["descriptorVersion"]
    _require(version >= 1, "type_mismatch", path)
    prior_key = connector, version, field
    current = catalogue.capabilities.get((connector, field))
    if permit is not None:
        if current is None or not current.rights.display:
            raise _Refused("capability_unavailable", path)
        entitled_version = version if prior_key in catalogue.historical else current.active_version
        _require(permit((connector, entitled_version, field)), "capability_unavailable", path)
    denied = _disabled(connector) or connector in catalogue.unavailable_public_connectors
    _require(not denied, "unapproved_operation", path)
    if current and current.rights.display:
        digest = pin["schemaSha256"]
        if version == current.active_version and digest == current.schema_sha256:
            return current
        old = catalogue.historical.get(prior_key)
        if old and version < current.active_version and digest == old.schema_sha256:
            if old.schema_sha256 != current.schema_sha256:
                names = ("unit", "scale", "currency", "periodKind", "valueKind")
                pairs = zip(names, _dimensions(old), _dimensions(current), strict=True)
                preview = {"connectorId": connector, "fieldId": field, "pinnedVersion": version}
                preview.update(activeVersion=current.active_version, pinnedSchemaSha256=digest)
                preview["activeSchemaSha256"] = current.schema_sha256
                preview["fieldChanges"] = {key: [a, b] for key, a, b in pairs if a != b}
                raise _Refused("obsolete_capability_schema", path, **preview)
            return current
    code = "unknown_field" if permit is None else "capability_unavailable"
    raise _Refused(code, path, "Capability or field is unavailable in the approved catalogue.")


def _bound_port(block: _Object, path: str, ports: dict[str, _Port]) -> _Port:
    kind = block["kind"]
    allowed, output, _ = BLOCK_PORT_CONTRACT[kind]
    bound: list[str] = []
    dimensions: set[tuple[str | None, ...]] = set()
    for binding in block["inputBindings"]:
        source = binding["from"]
        _require(source in ports, "missing_dependency", path)
        actual, upstream = ports[source]
        _require(actual == binding["expectedKind"] and actual in allowed, "type_mismatch", path)
        bound.append(actual)
        dimensions.update(upstream)
    if kind == "context_selector" and bound.count("issuer_ref") == 1 and "cohort_ref" not in bound:
        output = "issuer_ref"
    _require(kind != "comparison" or len(dimensions) <= 1, "incompatible_dimension", path)
    return output, dimensions


def _check_comparison(kind: str, dimensions: set[tuple[str | None, ...]], path: str) -> None:
    if kind != "comparison":
        return
    _require(len(dimensions) <= 1, "incompatible_dimension", path)
    _require(
        all(dimension[-1] in _NUMERIC_VALUE_KINDS for dimension in dimensions),
        "non_numeric_comparison",
        path,
    )


def _bind(block: _Object, path: str, ports: dict[str, _Port], catalogue: AppCatalogue) -> None:
    output, dimensions = _bound_port(block, path, ports)
    policy = BLOCK_PORT_CONTRACT[block["kind"]][2]
    field = _pin(block["capabilityPin"], f"{path}.capabilityPin", catalogue, policy)
    dimensions.update(_pin_dimensions(output, field))
    _check_comparison(block["kind"], dimensions, path)
    ports[f"block:{block['blockId']}"] = output, dimensions if output in _ROW_PORTS else set()


def _redacted_pin(pin: object) -> bool:
    return isinstance(pin, dict) and pin.keys() == {"unavailable"} and pin["unavailable"] is True


def _validate_blocks(
    blocks: dict[str, _Object],
    order: tuple[str, ...],
    ports: dict[str, _Port],
    catalogue: AppCatalogue,
) -> tuple[tuple[ValidationRefusal, ...], tuple[_Object, ...]]:
    paths = {name: f"blocks[{i}]" for i, name in enumerate(blocks)}
    refusals: list[ValidationRefusal] = []
    migrations: list[_Object] = []
    pin_refused = False
    for name in order:
        block, path = blocks[name], paths[name]
        try:
            _bind(block, path, ports, catalogue)
        except _Refused as error:
            if not pin_refused:
                refusals.append(error.refusal)
                code = error.refusal.code
                if error.preview:
                    migrations.extend(item for item in error.preview if item not in migrations)
                elif (
                    code in {"unknown_field", "unapproved_operation", "capability_unavailable"}
                    or (code, error.refusal.path) == ("missing_field", f"{path}.capabilityPin")
                    and _redacted_pin(block["capabilityPin"])
                ):
                    # Preserve the first blocking pin refusal while checking subsequent methods.
                    pin_refused = True
                else:
                    break
            ports[f"block:{name}"] = BLOCK_PORT_CONTRACT[block["kind"]][1], set()
        try:
            _preview_method(block["methodRef"], f"{path}.methodRef", catalogue)
        except _Refused as error:
            refusals.append(error.refusal)
    return tuple(refusals), tuple(migrations)


def validate_app_definition(
    definition: object, catalogue: AppCatalogue, *, input_revisions: Mapping[str, str] | None = None
) -> ValidationResult:
    try:
        _scan(definition, catalogue)
        app, ports = _header(definition)
        blocks = [_block(raw, f"blocks[{i}]") for i, raw in enumerate(app["blocks"])]
        by_id = {block["blockId"]: block for block in blocks}
        unique = len(by_id) == len({b["order"] for b in blocks}) == len(blocks)
        _require(unique, "duplicate_identifier", "blocks")
        order = _order(by_id)
        refusals, migrations = _validate_blocks(by_id, order, ports, catalogue)
        if refusals:
            return ValidationResult(False, (), {}, (), refusals, migrations)
        pins = tuple(dict(pin) for b in blocks if (pin := b["capabilityPin"]) is not None)
        hashes = compute_block_dependency_hashes(app, input_revisions)
        return ValidationResult(True, order, hashes, pins, (), ())
    except _Refused as error:
        return ValidationResult(False, (), {}, (), (error.refusal,), error.preview)


def _preview_method(method: object, path: str, catalogue: AppCatalogue) -> None:
    if method is None:
        return
    ref = _closed(method, path, methodId=str, methodVersion=str)
    entry = catalogue.methods.get(ref["methodId"])
    if entry is None or not entry.available or entry.verification_status == "held":
        raise _Refused("method_unavailable", path)
    _require(entry.verification_status != "revoked", "method_revoked", path)
    verified = (entry.verification_status, entry.method_version)
    _require(verified == ("verified", ref["methodVersion"]), "method_unverified", path)


def _preview_blocks(
    blocks: dict[str, _Object],
    order: tuple[str, ...],
    ports: dict[str, _Port],
    catalogue: AppCatalogue,
    permit: _Permit,
) -> tuple[frozenset[str], tuple[ValidationRefusal, ...], tuple[_Object, ...]]:
    unavailable: set[str] = set()
    refusals: list[ValidationRefusal] = []
    migrations: list[_Object] = []
    paths = {name: f"blocks[{i}]" for i, name in enumerate(blocks)}
    for name in order:
        block, path = blocks[name], paths[name]
        try:
            output, dimensions = _bound_port(block, path, ports)
        except _Refused as error:
            refusals.append(error.refusal)
            output, dimensions = BLOCK_PORT_CONTRACT[block["kind"]][1], set()
        try:
            policy = BLOCK_PORT_CONTRACT[block["kind"]][2]
            field = _pin(
                block["capabilityPin"], f"{path}.capabilityPin", catalogue, policy, permit=permit
            )
            dimensions.update(_pin_dimensions(output, field))
            _check_comparison(block["kind"], dimensions, path)
        except _Refused as error:
            if error.refusal.code == "capability_unavailable":
                unavailable.add(name)
            elif error.preview:
                migrations.extend(error.preview)
            else:
                refusals.append(error.refusal)
        ports[f"block:{name}"] = output, dimensions if output in _ROW_PORTS else set()
        try:
            _preview_method(block["methodRef"], f"{path}.methodRef", catalogue)
        except _Refused as error:
            refusals.append(error.refusal)
    return frozenset(unavailable), tuple(refusals), tuple(migrations)


def validate_app_for_preview(
    definition: object, catalogue: AppCatalogue, *, permit: _Permit = lambda _: True
) -> PreviewValidationResult:
    """Check the DAG and all live pins and methods before any observation is read."""
    try:
        _scan(definition, catalogue)
        app, ports = _header(definition)
        blocks = [_block(raw, f"blocks[{i}]") for i, raw in enumerate(app["blocks"])]
        by_id = {block["blockId"]: block for block in blocks}
        unique = len(by_id) == len({b["order"] for b in blocks}) == len(blocks)
        _require(unique, "duplicate_identifier", "blocks")
        order = _order(by_id)
    except _Refused as error:
        return PreviewValidationResult((), {}, frozenset(), (error.refusal,), ())
    unavailable, refusals, migrations = _preview_blocks(by_id, order, ports, catalogue, permit)
    hashes = {} if refusals else compute_block_dependency_hashes(app)
    return PreviewValidationResult(order, hashes, unavailable, refusals, migrations)


def compute_block_dependency_hashes(
    definition: Mapping[str, Any], input_revisions: Mapping[str, str] | None = None
) -> dict[str, str]:
    blocks = {block["blockId"]: block for block in definition["blocks"]}
    revisions = input_revisions or {}
    hashes: dict[str, str] = {}
    for name in _order(blocks):
        block = blocks[name]
        refs = [binding["from"] for binding in block["inputBindings"]]
        pin, method = block["capabilityPin"], block["methodRef"]
        payload = {
            "block": block,
            "capabilitySchemaSha256": pin["schemaSha256"] if pin is not None else None,
            "inputRevisions": {s[6:]: revisions.get(s[6:]) for s in refs if s[:6] == "input:"},
            "methodVersion": method["methodVersion"] if method is not None else None,
            "upstream": {b[6:]: hashes[b[6:]] for b in refs if b.startswith("block:")},
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        hashes[name] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return hashes
