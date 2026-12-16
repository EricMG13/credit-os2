"""Deterministic retained-data offline proof (outdated FY2024 TransDigm Group Incorporated
evidence as of 2024-09-30; not a live provider run)."""

import hashlib
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import credit_snapshot_case as cs
import pytest

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_html as html_mod
from deploy_workflow import credit_snapshot_payload as payload_mod

_TESTS = Path(__file__).resolve().parent
_LIVE_2026_11_15 = _TESTS / "fixtures" / "live_2026_11_15"
_LIVE_2026_11_25 = _TESTS / "fixtures" / "live_2026_11_25"

_RETAINED_HANDOFFS: dict[str, Path] = {
    "CP-0": _LIVE_2026_11_25 / "CP-0-sources-replay-tdg.md",
    "CP-1": _LIVE_2026_11_15 / "earnings_update-CP-1-draft3-accepted.md",
    "CP-2": _LIVE_2026_11_25 / "CP-2-strengths-replay-tdg.md",
    "CP-2G": _LIVE_2026_11_25 / "CP-2G-replay-tdg.md",
}

_HANDOFF_CODE_RE = re.compile(r"\bCP-(?:0|1[A-D]?|2[DG]?|3[ABC]?|5|6|8|DR|MODEL)\b")
_HEX64_RE = re.compile(r"\b[0-9a-f]{64}\b")
_EXTERNAL_URL_RE = re.compile(r"https?://|file://")
_PATH_PREFIX_RE = re.compile(r"/Users/|/tmp/")
_FONT_FACE_RE = re.compile(r"@font-face\s*\{[^}]+\}")
_PAYLOAD_SCRIPT_RE = re.compile(
    r'<script id="credit-snapshot-data" type="application/json">(.*?)</script>',
    re.DOTALL,
)
_STRENGTHS_GAP = "The Strengths and weaknesses table of Fundamental credit could not be read."


def _walk_strings(value: Any, path: str = "$") -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
        return
    if isinstance(value, dict):
        for key, child in value.items():
            if path == "$" and key == "sources":
                continue
            yield from _walk_strings(child, f"{path}.{key}")
        return
    if isinstance(value, list):
        for index, child in enumerate(value):
            yield from _walk_strings(child, f"{path}[{index}]")


def _synthetic_bundle(root: Path) -> tuple[Path, Path]:
    assets_dir = root / "bundle-assets"
    public_dir = root / "bundle-public"
    fonts_dir = public_dir / "fonts"
    assets_dir.mkdir(parents=True, exist_ok=True)
    fonts_dir.mkdir(parents=True, exist_ok=True)
    (assets_dir / "snapshot.js").write_text("console.log('tdg-snapshot');\n", encoding="utf-8")
    (assets_dir / "snapshot.css").write_text(".snap-root{display:block;}\n", encoding="utf-8")
    (public_dir / "symbol.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
        '<circle cx="8" cy="8" r="6" fill="currentColor"/></svg>',
        encoding="utf-8",
    )
    for _family, font_name, _weight, _style in html_mod.FONT_FILES:
        (fonts_dir / font_name).write_bytes(b"woff2-placeholder")
    return assets_dir, public_dir


@pytest.fixture(scope="module")
def retained_tdg_bundle(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], str]:
    tmp_path = tmp_path_factory.mktemp("retained_tdg")
    case = cs.Case(
        name="tdg_retained_multi_module",
        pathway="earnings_update",
        handoffs=_RETAINED_HANDOFFS,
        context=False,
        references=False,
        expected="",
        issuer_id="transdigm-group",
        issuer_name="TransDigm Group Incorporated",
        as_of="2024-09-30",
    )
    built = cs.build_case(tmp_path / "workspace", case)
    run = snap.load_run(built.folder, built.stores.both())
    snapshot = snap.gather(run)
    payload = payload_mod.build_payload(snapshot)
    assets_dir, public_dir = _synthetic_bundle(tmp_path / "html-deps")
    rendered = html_mod.render_html(payload, assets_dir=assets_dir, public_dir=public_dir)
    return payload, rendered


def test_retained_tdg_multi_module_payload_matches_source_evidence(
    retained_tdg_bundle: tuple[dict[str, Any], str],
) -> None:
    payload, _rendered = retained_tdg_bundle
    meta = payload["meta"]
    assert meta["issuer"] == "TransDigm Group Incorporated"
    assert meta["asOf"] == "2024-09-30"
    assert (meta["reportingCurrency"], meta["currencySymbol"], meta["unitLabel"]) == (
        "USD",
        "$",
        "$m",
    )
    assert meta["hasActiveDeal"] is False
    assert meta["pathwayTitle"] == "Earnings Update"
    assert meta["runKind"] == "Model provider"

    assert payload["kpis"]["liquidity"]["display"] == "$6,261m"
    assert payload["ebitdaBridge"]["reported"] == "3813"
    assert payload["ebitdaBridge"]["structuringEbitda"] == "4173"
    assert payload["ebitdaBridge"]["adjEbitda"] is None

    cap = payload["capitalStructure"]
    assert len(cap["instruments"]) == 18
    names = {inst["name"]: inst for inst in cap["instruments"]}
    assert names["Tranche I"]["outstanding"] == "1871"
    assert names["2028 secured notes"]["outstanding"] == "2100"
    assert names["Finance leases"]["outstanding"] == "262"
    assert "Financing cost adjustment" in names
    assert (cap["totalDebt"], cap["cash"], cap["netDebt"], cap["financeLeases"]) == (
        "24880",
        "6261",
        "18619",
        "262",
    )


def test_retained_tdg_segments_sources_and_verbatim_cp2_gap(
    retained_tdg_bundle: tuple[dict[str, Any], str],
) -> None:
    payload, _rendered = retained_tdg_bundle
    assert payload["narrative"]["segmentMix"] == []
    periods = {item["compactLabel"]: item["id"] for item in payload["model"]["periods"]}
    assert set(periods) == {"FY23", "FY24"}

    as_reported = next(sec for sec in payload["model"]["sections"] if sec["id"] == "as-reported")
    rows = {row["label"]: row["cells"] for row in as_reported["rows"]}
    expected_segments = {
        "Power & Control Net sales (USD millions)": ("3316", "3941"),
        "Airframe Net sales (USD millions)": ("3094", "3809"),
        "Non-aviation Net sales (USD millions)": ("175", "190"),
    }
    for label, (fy23, fy24) in expected_segments.items():
        assert rows[label][periods["FY23"]]["value"] == fy23
        assert rows[label][periods["FY24"]]["value"] == fy24

    digests = {item["fileName"]: item for item in payload["sources"]["handoffDigests"]}
    assert set(digests) == {"CP-0.md", "CP-1.md", "CP-2.md", "CP-2G.md"}
    assert digests["CP-0.md"]["moduleName"] == "Source readiness"
    assert digests["CP-1.md"]["moduleName"] == "Financial foundation"
    assert digests["CP-2.md"]["moduleName"] == "Fundamental credit"
    assert digests["CP-2G.md"]["moduleName"] == "Forward credit model"
    for module, path in _RETAINED_HANDOFFS.items():
        expected_sha = hashlib.sha256(path.read_bytes()).hexdigest()
        assert digests[f"{module}.md"]["sha256"] == expected_sha

    assert _STRENGTHS_GAP in payload["sources"]["limitations"]
    assert payload["narrative"]["creditSummary"]["strengths"] == []
    assert payload["narrative"]["creditSummary"]["weaknesses"] == []


def test_retained_tdg_has_no_provenance_leaks_and_renders_standalone_html(
    retained_tdg_bundle: tuple[dict[str, Any], str],
) -> None:
    payload, rendered = retained_tdg_bundle
    run_id = payload["sources"]["runId"]
    for path, text in _walk_strings(payload):
        assert _HANDOFF_CODE_RE.search(text) is None, (path, text)
        assert _HEX64_RE.search(text) is None, (path, text)
        assert _EXTERNAL_URL_RE.search(text) is None, (path, text)
        assert _PATH_PREFIX_RE.search(text) is None, (path, text)
        assert "\u2205" not in text, (path, text)
        assert run_id not in text, (path, text)

    csp_meta = f'<meta http-equiv="Content-Security-Policy" content="{html_mod.STANDALONE_CSP}">'
    assert csp_meta in rendered
    assert "http://" not in rendered
    assert "https://" not in rendered

    font_faces = _FONT_FACE_RE.findall(rendered)
    assert len(font_faces) == len(html_mod.FONT_FILES)
    assert all("data:font/woff2;base64," in block for block in font_faces)
    assert 'href="data:image/svg+xml;base64,' in rendered

    match = _PAYLOAD_SCRIPT_RE.search(rendered)
    assert match is not None
    embedded = json.loads(match.group(1))
    assert embedded["meta"]["issuer"] == "TransDigm Group Incorporated"
    assert embedded["capitalStructure"]["totalDebt"] == "24880"
