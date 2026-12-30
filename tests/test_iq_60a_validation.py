import json
from dataclasses import replace
from timeit import repeat

import pytest

from deploy_workflow.iq import app_validator as validator
from deploy_workflow.iq.connectors import ConnectorRights

_A, _B, _C = "a" * 64, "b" * 64, "c" * 64


def _block(name: str, kind: str, order: int, bindings: str) -> dict:
    block = {"blockId": name, "kind": kind, "order": order, "optional": False}
    block.update(capabilityPin=None, methodRef=None, pauseRule=None)
    keys = ("slot", "from", "expectedKind")
    inputs = [dict(zip(keys, item.split(","), strict=True)) for item in bindings.split()]
    return dict(block, display={"density": "compact", "showWarnings": True}, inputBindings=inputs)


@pytest.fixture
def app() -> dict:
    definition = json.loads("""{
  "schemaVersion":1,"title":"Relative value challenge","subjectType":"cohort",
  "purpose":"Compare subject and peer spreads with reasons.","audienceRequest":"private",
  "defaultCutoffPolicy":"as_of_date","outputType":"comparison_matrix","updatePolicy":"manual",
  "inputs":[{"inputId":"subject","kind":"issuer_ref","required":true,"defaultRef":null},
            {"inputId":"peers","kind":"cohort_ref","required":true,"defaultRef":null}],
  "suggestedText":"Summarize included and excluded instruments.",
  "essentialDisclosures":{"preserveWarnings":true,"preserveExclusions":true,"preserveLimitations":true},
  "statusTaxonomy":{"notAttempted":"Not attempted","refused":"Refused",
                    "absentFullSearch":"Absent in fully searched document",
                    "unreadableEvidence":"Unreadable evidence"}}""")
    subjects = "subject,input:subject,issuer_ref peers,input:peers,cohort_ref"
    cohort = "cohort,block:ctx,cohort_ref"
    m1, m2 = _block("m1", "metric", 1, cohort), _block("m2", "metric", 2, cohort)
    pin = {"connectorId": "conn_rv", "descriptorVersion": 1, "fieldId": "oas_bps"}
    m1["capabilityPin"], m2["capabilityPin"] = [pin | {"schemaSha256": _A} for _ in range(2)]
    method = {"methodId": "whats-changed", "methodVersion": "MV-1"}
    m2.update(methodRef=method, pauseRule={"trigger": "on_missing", "mode": "pause"})
    series = "left,block:m1,observation_series right,block:m2,observation_series"
    cmp = _block("cmp", "comparison", 3, series)
    cmp["display"]["density"] = "comfortable"
    return dict(definition, blocks=[_block("ctx", "context_selector", 0, subjects), m1, m2, cmp])


@pytest.fixture
def catalogue() -> validator.AppCatalogue:
    source = ("as_of_date", "unavailable", ConnectorRights(True, True, True, True, True))
    spread = ("conn_rv", 1, "oas_bps", "OAS", "decimal", "bp", "1", "USD", "point_in_time", _A)
    leverage = ("conn_rv", 1, "lev_x", "Leverage", "ratio", "x", "1", None, "ltm", _B)
    fields = {(r[0], r[2]): validator.CapabilityField(*r, *source) for r in (spread, leverage)}
    method = validator.MethodEntry("whats-changed", "MV-1", "verified", True, None)
    bindings = frozenset({"CONN_RV_KEY", "ＣＯＮＮ  R\u200bV KEY"})
    return validator.AppCatalogue(fields, {}, frozenset(), {method.method_id: method}, bindings, _A)


def test_parser_and_graph(app: dict, catalogue: validator.AppCatalogue) -> None:
    body = json.dumps(app).encode().ljust(65536)
    result = validator.validate_app_definition(validator.parse_app_json(body), catalogue)
    assert result.valid and result.execution_order == ("ctx", "m1", "m2", "cmp")
    with pytest.raises(validator.PayloadTooLargeError, match="^payload_too_large$"):
        validator.parse_app_json(body + b" ")
    _refuse({k: v for k, v in app.items() if k != "purpose"}, catalogue, "missing_field")
    ctx, m1, m2, cmp = app["blocks"]
    cmp["order"], m1["order"], m2["order"] = 1, 2, 3
    reordered = [_block("independent", "context_selector", 4, ""), cmp, m2, m1, ctx]
    result = validator.validate_app_definition(dict(app, blocks=reordered), catalogue)
    assert result.valid and result.execution_order == ("ctx", "m1", "m2", "cmp", "independent")
    invalid = b'{"a":1,"a":2}|{"a":NaN}|{"a":Infinity}|{"a":-Infinity}|{"a":1e999}|[]|{'.split(b"|")
    deep = b'{"a":' + b"[" * 12 + b"0" + b"]" * 12 + b"}"
    for raw in [*invalid, b"\xff", b"\x00", b'{"a":"\\u0000"}', deep]:
        with pytest.raises(validator.InvalidAppJsonError, match="^invalid_json$"):
            validator.parse_app_json(raw)
    first, second = (metric["inputBindings"][0] for metric in (m1, m2))
    first["from"], second["from"] = "block:m2", "block:m1"
    _refuse(app, catalogue, "cycle_detected")
    first["from"] = second["from"] = "block:ctx"
    m2["capabilityPin"].update(fieldId="lev_x", schemaSha256=_B)
    _refuse(app, catalogue, "incompatible_dimension")
    tables = "left,block:cmp,comparison_table right,block:right,comparison_table"
    cmp["inputBindings"].pop()
    for kind in ("cited_table", "maturity_strip", "comparison"):
        right = _block("right", kind, 4, "series,block:m2,observation_series")
        nested = dict(app, blocks=[*app["blocks"], right, _block("outer", "comparison", 5, tables)])
        assert _refuse(nested, catalogue, "incompatible_dimension").path == "blocks[5]"
    _refuse(dict(app, blocks=app["blocks"] + [ctx] * 9), catalogue, "limit_exceeded")
    m1["inputBindings"] *= 4
    _refuse(app, catalogue, "limit_exceeded")


@pytest.mark.parametrize("kind", ["text", "date"])
def test_comparison_requires_numeric_measure(app, catalogue, kind):
    key = ("conn_rv", "oas_bps")
    field = replace(catalogue.capabilities[key], value_kind=kind)
    source = replace(catalogue, capabilities={**catalogue.capabilities, key: field})
    _refuse(app, source, "non_numeric_comparison")


def test_binding_names_exempt_validated_references_only(app, catalogue):
    bindings = catalogue.credential_binding_names | {"whats-changed", "m1", "prod_api_binding"}
    source = replace(catalogue, credential_binding_names=bindings)
    assert validator.validate_app_definition(app, source).valid
    for name in ("whats-changed", "m1", "prod_api_binding"):
        _refuse(app | {"purpose": f"Read {name}."}, source, "path_or_secret_forbidden")


def test_input_slot_rejects_registered_binding_name(app, catalogue):
    app["blocks"][0]["inputBindings"][0]["slot"] = "CONN_RV_KEY"
    _refuse(app, catalogue, "path_or_secret_forbidden")


def test_comparison_includes_its_own_pin_dimension(app, catalogue):
    cmp = app["blocks"][3]
    cmp["inputBindings"].pop()
    cmp["capabilityPin"] = app["blocks"][1]["capabilityPin"] | {
        "fieldId": "lev_x",
        "schemaSha256": _B,
    }
    assert _refuse(app, catalogue, "incompatible_dimension").path == "blocks[3]"
    result = validator.validate_app_for_preview(app, catalogue)
    assert [(r.code, r.path) for r in result.blocking_refusals] == [
        ("incompatible_dimension", "blocks[3]")
    ]


@pytest.mark.parametrize("through_timeline", [False, True])
def test_comparison_preserves_evidence_dimensions(app, catalogue, through_timeline):
    ctx, m1, m2, cmp = app["blocks"]
    link = _block("link", "evidence_link", 3, "series,block:m1,observation_series")
    chain = [ctx, m1, m2, link]
    if through_timeline:
        link.update(capabilityPin=m1["capabilityPin"], inputBindings=[])
        chain.append(_block("timeline", "timeline", 4, "evidence,block:link,evidence_ref"))
    source = chain[-1]["blockId"]
    table = _block("table", "cited_table", 5, f"evidence,block:{source},evidence_ref")
    inputs = "left,block:table,comparison_table right,block:m2,observation_series"
    cmp.update(_block("cmp", "comparison", 6, inputs))
    app["blocks"] = [*chain, table, cmp]
    assert validator.validate_app_definition(app, catalogue).valid
    assert not validator.validate_app_for_preview(app, catalogue).blocking_refusals
    if through_timeline:
        cmp["inputBindings"].pop()
        cmp["capabilityPin"] = m2["capabilityPin"]
    m2["capabilityPin"].update(fieldId="lev_x", schemaSha256=_B)
    path = f"blocks[{len(app['blocks']) - 1}]"
    assert _refuse(app, catalogue, "incompatible_dimension").path == path
    refusals = validator.validate_app_for_preview(app, catalogue).blocking_refusals
    assert [(r.code, r.path) for r in refusals] == [("incompatible_dimension", path)]


def _refuse(app: dict, catalogue: validator.AppCatalogue, code: str) -> validator.ValidationRefusal:
    result = validator.validate_app_definition(app, catalogue)
    assert not result.valid and result.refusals[0].code == code
    return result.refusals[0]


# Refusal code, JSON path, replacement value. Each row starts from APP-BASE-01.
_CASES = r"""
cycle_detected blocks.1.inputBindings.0.from "block:m1"
cycle_detected blocks.0.inputBindings.0.from "block:cmp"
missing_dependency blocks.1.inputBindings.0.from "block:does_not_exist"
self_triggering_action updatePolicy "auto"
self_triggering_action blocks.2.pauseRule.mode "rerun"
unknown_field blocks.1.capabilityPin.fieldId "removed_field"
unknown_field blocks.1.capabilityPin.schemaSha256 "unattested"
unknown_field extra [1,"Scenario A\nKia exposure"]
unknown_field blocks.1.display.foo 1
type_mismatch schemaVersion ["1",true]
type_mismatch blocks.1.order "1"
type_mismatch blocks.2.inputBindings.0.expectedKind "evidence_ref"
embedded_observation_forbidden inputs.0.defaultRef {"value":"4.2x"}
executable_content_forbidden blocks.2.pauseRule.script "return true"
executable_content_forbidden blocks.2.pauseRule.trigger ["eval(1)","return(1)","return;"]
obsolete_schema schemaVersion 0
unsupported_schema_version schemaVersion 2
disclosure_weakened blocks.1.display.showWarnings false
disclosure_weakened essentialDisclosures.preserveWarnings false
disclosure_weakened essentialDisclosures.preserveExclusions false
disclosure_weakened essentialDisclosures.preserveLimitations false
invalid_status_taxonomy statusTaxonomy.refused ["Not attempted","not attempted"]
desk_field_forbidden purpose ["P\u200beer 3Y DM","Peer Basis","DM vs Peer","RV Signal","rv.signal"]
path_or_secret_forbidden purpose ["/Users/a/b","C:\\x","\\\\?\\c","file:///a","https://x.test","https\t://example.invalid","file\t:///a","http\n://x.test"]
path_or_secret_forbidden purpose ["s3://b","%2e%2e","%252e%252e","&#x25;2e&#x25;2e","C:/x","..\\x"]
path_or_secret_forbidden purpose ["sk-1234567890","Bearer abc","ghp_abc","AKIA123","-----BEGIN"]
path_or_secret_forbidden suggestedText ["secret=1","CONN_RV_KEY","conn rv key","secret = 1"]
query_forbidden suggestedText ["SELECT * FROM screens","PRAGMA user_version","ATTACH 'x'"]
query_forbidden suggestedText ["WITH a AS (SELECT 1)","ATTACH'x'","ATTACH\"x\"","UPDATE t SET x=1"]
private_value_forbidden suggestedText ["private_issuer:ACME","mnpi:deal"]
executable_content_forbidden purpose ["<script>alert(1)</script>","<svg>","java%09script:alert(1)"]
executable_content_forbidden purpose ["\\u003cscript>","__import__('os')","onerror&Tab;=x","{{x}}"]
executable_content_forbidden purpose ["&#x3c;script>","%3Cscript>","Function('x')","require('fs')"]
executable_content_forbidden purpose ["javascript:x","onerror =x","subprocess","\u0024{x}","<%x%>"]
executable_content_forbidden purpose ["<iframe>","srcdoc=","eval(x)","exec(x)","{%x%}","$(id)"]
unapproved_operation blocks.1.kind ["outside_mcp","web_search","sandbox","fork","run_code"]
unapproved_operation blocks.1.kind ["calculate_table","mcp_call","mcp_tools"]
executable_content_forbidden purpose ["<scr%00ipt>","<scr\\u0000ipt>","\\ud800","&#0;","%ED%A0%80"]
executable_content_forbidden purpose ["hello%00world","%be%00","%be%ed%af%bf","<%73cript>%be"]
desk_field_forbidden purpose ["Peer\u200bBasis","Peer\u200b3Y\u200bDM","peerbasis"]
invalid_status_taxonomy statusTaxonomy.absentFullSearch "Unreadable evidence"
invalid_status_taxonomy statusTaxonomy.absentFullSearch ["Refu\u200bsed","\uff32efused","\u200b"]
valid purpose ["Compare issuers trading 8%below par.","Compare risk-adjusted spreads."]
valid purpose "Review Slovakia exposure."
valid suggestedText ["Scenario A\nKia exposure","CONN_RV_\nKEY"]
"""


@pytest.mark.parametrize("case", _CASES.strip().splitlines())
def test_schema(app: dict, catalogue: validator.AppCatalogue, case: str) -> None:
    code, path, value = case.split(" ", 2)
    parts = path.split(".")
    node = app
    for key in parts[:-1]:
        node = node[int(key) if key.isdigit() else key]
    values = json.loads(value)
    for value in values if isinstance(values, list) else [values]:
        node[parts[-1]] = value
        result = validator.validate_app_definition(app, catalogue)
        assert ("valid" if result.valid else result.refusals[0].code) == code


def test_catalogue_refusals(app: dict, catalogue: validator.AppCatalogue) -> None:
    pin = app["blocks"][1]["capabilityPin"]
    message = "Capability or field is unavailable in the approved catalogue."
    expected = validator.ValidationRefusal("unknown_field", "blocks[1].capabilityPin", message)
    # The two conn_priv cases both arrive absent after audience filtering.
    for connector in ("conn_nope", "conn_priv", "conn_priv", "conn_draft", "conn_nodisplay"):
        pin["connectorId"] = connector
        assert _refuse(app, catalogue, "unknown_field") == expected
    key = ("conn_rv", "oas_bps")
    pin["connectorId"] = "conn_priv"
    field = replace(catalogue.capabilities[key], connector_id="conn_priv")
    fields = {**catalogue.capabilities, ("conn_priv", key[1]): field}
    assert validator.validate_app_definition(app, replace(catalogue, capabilities=fields)).valid
    pin["connectorId"] = "conn_rv"
    public = replace(catalogue, unavailable_public_connectors=frozenset({"conn_rv"}))
    _refuse(app, public, "unapproved_operation")
    dims = ("decimal", "bp", "1", "USD", "point_in_time", _A)
    old = validator.HistoricalCapability(key[0], 1, key[1], *dims)
    active = replace(catalogue.capabilities[key], active_version=2, scale="100", schema_sha256=_C)
    drift = replace(catalogue, capabilities={key: active}, historical={("conn_rv", 1, key[1]): old})
    result = validator.validate_app_definition(app, drift)
    assert not result.valid and result.refusals[0].code == "obsolete_capability_schema"
    preview = """{"connectorId":"conn_rv","fieldId":"oas_bps","pinnedVersion":1,"activeVersion":2,
  "pinnedSchemaSha256":"$a","activeSchemaSha256":"$c","fieldChanges":{"scale":["1","100"]}}"""
    assert result.migration_preview == (json.loads(preview.replace("$a", _A).replace("$c", _C)),)
    method = replace(catalogue.methods["whats-changed"], method_version="MV-2")
    both = replace(drift, methods={"whats-changed": method})
    combined = validator.validate_app_definition(app, both)
    expected_codes = {"obsolete_capability_schema", "method_unverified"}
    assert {r.code for r in combined.refusals} == expected_codes
    assert combined.migration_preview == result.migration_preview
    for name, version, status, available, code in (
        ("document-grid", "MV-1", "verified", False, "method_unavailable"),
        ("ll-2-loan-grid", "MV-1", "verified", False, "method_unavailable"),
        ("whats-changed", "MV-1", "revoked", True, "method_revoked"),
        ("whats-changed", "MV-2", "verified", True, "method_unverified"),
    ):
        app["blocks"][2]["methodRef"]["methodId"] = name
        method = validator.MethodEntry(name, version, status, available, None)
        _refuse(app, replace(catalogue, methods={name: method}), code)


@pytest.mark.parametrize("method_block", (2, 3))
@pytest.mark.parametrize("obsolete", (False, True), ids=("current", "obsolete"))
def test_unavailable_pin_does_not_hide_method_drift(app, catalogue, method_block, obsolete):
    method = replace(catalogue.methods["whats-changed"], method_version="MV-2")
    drift = replace(catalogue, methods={"whats-changed": method})
    expected = []
    if obsolete:
        key = ("conn_rv", "oas_bps")
        dims = ("decimal", "bp", "1", "USD", "point_in_time", _A)
        old = validator.HistoricalCapability(key[0], 1, key[1], *dims)
        current = replace(catalogue.capabilities[key], active_version=2, schema_sha256=_C)
        drift = replace(drift, capabilities={key: current}, historical={(key[0], 1, key[1]): old})
        expected.append(("obsolete_capability_schema", "blocks[1].capabilityPin"))
    m2 = app["blocks"][2]
    method_ref = m2["methodRef"]
    m2["methodRef"] = None
    app["blocks"][method_block]["methodRef"] = method_ref
    expected.extend(
        [
            ("unknown_field", "blocks[2].capabilityPin"),
            ("method_unverified", f"blocks[{method_block}].methodRef"),
        ]
    )
    message = "Capability or field is unavailable in the approved catalogue."
    for connector in ("conn_nope", "conn_priv", "conn_draft", "conn_nodisplay"):
        m2["capabilityPin"]["connectorId"] = connector
        result = validator.validate_app_definition(app, drift)
        assert [(ref.code, ref.path) for ref in result.refusals] == expected
        assert result.refusals[-2].message == message


@pytest.mark.parametrize("encoded", (True, False), ids=("nested-encoding", "sql-prefixes"))
def test_scan_work_is_bounded(app: dict, catalogue: validator.AppCatalogue, encoded: bool) -> None:
    code = "executable_content_forbidden" if encoded else "limit_exceeded"
    samples = []
    for size in (250, 1000):
        app["suggestedText"] = "%" + "25" * size + "3c" if encoded else "select " * size
        samples.append(min(repeat(lambda: _refuse(app, catalogue, code), number=1)))
    assert samples[1] <= 8 * samples[0]


def test_frozen_selective_dependency_hashes(app: dict) -> None:
    targets = (f"target,input:doc_{i}_ref,issuer_ref" for i in (1, 2, 3))
    docs = [_block(f"doc_{i}", "evidence_link", i - 1, ref) for i, ref in enumerate(targets, 1)]
    summary = _block("summary_2", "instruction", 3, "evidence,block:doc_2,evidence_ref")
    summary["methodRef"] = app["blocks"][2]["methodRef"]
    app["blocks"] = [*docs, summary]
    before = {"doc_1_ref": "rev-a1", "doc_2_ref": "rev-b1", "doc_3_ref": "rev-c1"}
    expected = {
        "doc_1": "824752d31b519eff88fdb403a0919818371e7cc0ccba7de96e36f0e5b0a8c43d",
        "doc_2": "406fe9a2e82880f81570769c836e585e8dc8eb89f1759047c9d8f437593be3df",
        "doc_3": "704bc5bfc67b0607b171b2ee2f23def0709d3e12c190a513db46e73c9989c7ce",
        "summary_2": "3e4fc8af8b05c7c191cd782af357a1c2f1be9610f0393cb7bd9604998294071f",
    }
    assert validator.compute_block_dependency_hashes(app, before) == expected
    changed = before | {"doc_2_ref": "rev-b2"}
    assert validator.compute_block_dependency_hashes(app, changed) == expected | {
        "doc_2": "de18acf0a6fd27e28eeacf387716fd0f59cbfd55402a9b98d5a47676f802382d",
        "summary_2": "ca17daab9dcb1fb87899c079d18995cd97a1186eef6669eb50b3e757e322aae4",
    }
