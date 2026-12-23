"""Synthetic proof for the connected shell, portable publication and separated forecast rows."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import credit_snapshot_case as cs
import pytest
from test_credit_snapshot_axis import gathered, with_forecast
from test_credit_snapshot_html import assets
from test_react_frontend import SNAPSHOT_PATH, _publish_run, hosted, request, root, web

from deploy_workflow import credit_snapshot as snapshot
from deploy_workflow import credit_snapshot_axis as axis
from deploy_workflow import credit_snapshot_html as page
from deploy_workflow import credit_snapshot_payload as payload
from deploy_workflow.accounts.cost_visibility import WORKING_ROUTE_SPEND_KEYS
from deploy_workflow.run_start.service import _Server
from react_frontend import deliverables

__all__ = ["hosted", "root", "web"]

_POLICY = (
    "default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
    "font-src data:; img-src data:; connect-src 'self'; base-uri 'none'; form-action 'none'"
)


def test_inline_responses_bypass_the_cache(hosted: _Server, root: Path) -> None:
    built = cs.build_case(root / "_engine", cs.CASES["full"])
    _publish_run(root, built.case.run_id)
    deliverables.clear_cache()

    path = SNAPSHOT_PATH.format(built.case.run_id)
    nonces = []
    for _ in range(2):
        status, body, headers = request(hosted, path)
        assert (status, headers["Cache-Control"]) == (200, "no-store")
        csp = headers["Content-Security-Policy"]
        match = re.search(r"script-src 'nonce-([A-Za-z0-9_-]{32})'", csp)
        assert match is not None
        nonce = match[1]
        policy = _POLICY.format(nonce=nonce)
        assert csp == f"{policy}; frame-ancestors 'none'"
        assert f'<meta http-equiv="Content-Security-Policy" content="{policy}">'.encode() in body
        assert f'<style nonce="{nonce}">'.encode() in body
        assert f'<script nonce="{nonce}">'.encode() in body
        assert not deliverables._CACHE
        nonces.append(nonce)
    assert nonces[0] != nonces[1]

    status, body, headers = request(hosted, path + "?download=1")
    assert status == 200
    assert headers["Content-Disposition"].startswith("attachment;")
    assert b"connect-src 'none'" in body
    assert b"nonce=" not in body
    assert tuple(deliverables._CACHE.values()) == (body,)


def test_portable_publication_is_deterministic_and_read_only(tmp_path: Path) -> None:
    built = cs.build_case(tmp_path / "_engine", cs.MODEL_CASES["interim"])
    run = snapshot.load_run(built.folder, built.stores.both())
    state = {
        "schema": "credit-snapshot-analyst/1",
        "initialMode": "edit",
        "thesis": "Revisit </script> after results",
        "manualOverrides": {"Cash flow|Capex and intangibles:FY2025": 60},
    }
    publication = page.SnapshotPublication(
        2,
        "Avery & Co",
        "2026-12-23T09:30:00Z",
        {**state, "csrfToken": "private-csrf", "route": "/connected/private"},
    )
    directory = assets(tmp_path)
    deliverables.clear_cache()
    document = deliverables.portable_snapshot_bytes(
        run, assets_dir=directory, publication=publication
    ).decode("utf-8")
    reloaded = replace(
        publication, analyst_state=dict(reversed(tuple(publication.analyst_state.items())))
    )
    assert deliverables.portable_snapshot_bytes(
        run, assets_dir=directory, publication=reloaded
    ) == document.encode("utf-8")
    assert not deliverables._CACHE
    for text in ('nonce="', "nonce-", "private-csrf", "/connected/private", state["thesis"]):
        assert text not in document
    meta = f'<meta http-equiv="Content-Security-Policy" content="{page.STANDALONE_CSP}">'
    assert meta in document
    stamp = '<p>v2 · Avery &amp; Co · <time datetime="2026-12-23">2026-12-23</time></p>'
    assert stamp in document
    chrome = re.search(r'<details class="snapshot-verify">(.*?)</details>', document, re.DOTALL)
    assert chrome is not None
    assert chrome.start() < document.index('<div id="root">')
    assert "<summary>Verify</summary>" in chrome[1]
    assert "Analyst override — Model baseline: -65.0" in chrome[1]
    assert not re.search(r"<(?:input|select|textarea)\b|\bcontenteditable\b", chrome[1])
    css = re.search(r"<style>(.*?)</style>", document, re.DOTALL)
    assert css is not None
    assert re.search(r"@media print\s*\{\s*\.snapshot-verify[^{}]+\{\s*display: none", css[1])
    assert '<p id="snapshot-modified-copy" hidden>Modified copy</p>' in document
    analyst = re.search(
        r'<script id="credit-snapshot-analyst" type="application/json">(.*?)</script>', document
    )
    assert analyst is not None
    assert json.loads(analyst[1]) == {**state, "initialMode": "reader"}


@pytest.mark.parametrize("state", [{}, {"schema": "wrong/0"}])
def test_portable_publication_uses_the_current_reader_state_schema(
    tmp_path: Path, state: dict[str, str]
) -> None:
    publication = page.SnapshotPublication(2, "Avery", "2026-12-23", state)
    document = page.html_bytes({}, assets_dir=assets(tmp_path), publication=publication)
    analyst = re.search(
        rb'id="credit-snapshot-analyst" type="application/json">(.*?)</script>', document
    )
    assert analyst is not None
    assert json.loads(analyst[1]) == {
        "schema": "credit-snapshot-analyst/1",
        "initialMode": "reader",
    }


@pytest.mark.parametrize("version", ["2", 2.0, True, 0, -1])
def test_portable_publication_requires_a_positive_integer_version(
    tmp_path: Path, version: Any
) -> None:
    publication = page.SnapshotPublication(version, "Avery", "2026-12-23", {})
    with pytest.raises(ValueError, match="publication version must be a positive integer"):
        page.html_bytes({}, assets_dir=assets(tmp_path), publication=publication)


@pytest.mark.parametrize("overrides", [[], ["capex:FY2025"], "capex:FY2025"])
def test_portable_publication_requires_a_mapping_for_overrides(
    tmp_path: Path, overrides: Any
) -> None:
    state = {"manualOverrides": overrides}
    publication = page.SnapshotPublication(2, "Avery", "2026-12-23", state)
    with pytest.raises(ValueError, match="manualOverrides must be a mapping"):
        page.html_bytes({}, assets_dir=assets(tmp_path), publication=publication)


def test_portable_publication_scrubs_nested_spend_and_connected_state(tmp_path: Path) -> None:
    kept = {"cap": "USD 1,250m", "hold": "Hold"}
    checkpoint = {
        "id": "base-case",
        "name": "Base case",
        "at": "2026-12-23T09:30:00Z",
        "assumptions": {
            "base": {"deltas": {}, "cashSweep": False},
            "downside": {"deltas": {}, "cashSweep": False},
        },
        "manualOverrides": {"capex:FY2025": 60},
    }
    spend = dict.fromkeys(WORKING_ROUTE_SPEND_KEYS, "internal-cost")
    url = "https://host/connected/private"
    state = {
        "schema": "credit-snapshot-analyst/1",
        "thesis": url,
        "inputs": {**kept, **spend, "path": "/connected/private", "url": url},
        "checkpoints": [
            {
                **checkpoint,
                "manualOverrides": {"capex:FY2025": 60, "hold_usd": 1},
                "X-CSRF-Token": "private-csrf",
                "session_token": "private-session",
            }
        ],
        "manualOverrides": {"provider_cost_usd": 2},
    }
    publication = page.SnapshotPublication(2, "Avery", "2026-12-23", state)
    document = page.html_bytes({}, assets_dir=assets(tmp_path), publication=publication)
    for field in (
        "provider_cost_usd",
        "internal-cost",
        "hold_usd",
        "/connected/",
        "X-CSRF-Token",
        "private-csrf",
        "session_token",
        "private-session",
    ):
        assert field.encode() not in document
    assert b"No model overrides" in document
    analyst = re.search(
        rb'id="credit-snapshot-analyst" type="application/json">(.*?)</script>', document
    )
    assert analyst is not None
    assert json.loads(analyst[1]) == {
        "schema": "credit-snapshot-analyst/1",
        "initialMode": "reader",
        "inputs": kept,
        "checkpoints": [checkpoint],
        "manualOverrides": {},
    }


@pytest.mark.parametrize("wc", ["0.00", None])
def test_separated_forecast_values_reach_the_model(tmp_path: Path, wc: str | None) -> None:
    legacy = gathered(tmp_path, cs.MODEL_CASES["interim"])
    separated_drivers = {"cash_tax_pct_revenue": "0.03125", "working_capital_pct_revenue": "0.00"}

    def edit(forecast: dict[str, Any]) -> None:
        year = forecast["outputs"]["REFERENCE"]["years"][0]
        del year["tax_wc"]
        year["cash_tax"] = {"amount": "12.125", "reason": None}
        year["working_capital"] = {"amount": wc, "reason": "Not supplied" if wc is None else None}
        forecast["reference_drivers"].update(
            {name: {"values": [value]} for name, value in separated_drivers.items()}
        )

    modern = with_forecast(legacy, edit)
    projected = axis.project_snapshot_model(modern)
    (base,) = projected.forecast_engine.base_years
    assert (base.cash_tax, base.working_capital, base.tax_wc) == ("12.125", wc, None)
    model = payload.build_payload(modern)["model"]
    engine = model["forecastEngine"]
    (written,) = engine["base_years"]
    assert written["drivers"] == {"revenue_growth": "0.05", **separated_drivers}
    assert written["cash_tax"] == "12.125"
    assert ("working_capital" in written) is (wc is not None)
    assert written.get("working_capital") == wc
    assert engine["downside_years"][0]["tax_wc"] == "124.0"
    assert engine["outflow_signs"]["cash_tax"] == 1
    assert ("working_capital" in engine["outflow_signs"]) is (wc is not None)
    section = next(section for section in model["sections"] if section["title"] == "Cash flow")
    rows = {row["label"]: row for row in section["rows"]}
    cash_tax = rows["Cash taxes"]
    working_capital = rows["Change in working capital"]
    assert cash_tax["editable"] is True
    assert cash_tax["cells"][written["period_id"]]["value"] == "12.125"
    assert working_capital["editable"] is (wc is not None)
    assert working_capital["cells"][written["period_id"]]["value"] == wc

    old_model = payload.build_payload(legacy)["model"]
    old_engine = old_model["forecastEngine"]
    legacy_signs = {"interest", "tax_wc", "capex", "dividends", "acquisitions"}
    assert set(old_engine["outflow_signs"]) == legacy_signs
    (old_year,) = old_engine["base_years"]
    assert old_year["drivers"] == {"revenue_growth": "0.05"}
    assert old_year["tax_wc"] == "132.0"
    assert "cash_tax" not in old_year and "working_capital" not in old_year
    old_section = next(s for s in old_model["sections"] if s["title"] == "Cash flow")
    old_rows = {row["label"]: row for row in old_section["rows"]}
    assert old_rows["Cash taxes"]["editable"] is False
    assert old_rows["Change in working capital"]["editable"] is False
