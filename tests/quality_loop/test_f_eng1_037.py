"""F-ENG1-037 (D-ENG1-003): the offline Model page's module and Model destinations draw no hash,
table id or module code. Synthetic view, opened in headless Chrome. The strings looked for are the
ones typed here."""

from __future__ import annotations

import hashlib
import html
import json
import re
from pathlib import Path

import pytest
from browser_helper import visit
from test_model_shell_browser import fixture_view

from deploy_vii.contracts import Fact, ModuleView
from deploy_vii.render import render

pytestmark = pytest.mark.browser

HEAD = hashlib.sha256(b"synthetic model head").hexdigest()
CP1 = hashlib.sha256(b"synthetic cp1 head").hexdigest()
PACK = hashlib.sha256(b"synthetic pack").hexdigest()

PROBE = r"""(async () => {
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  for (let i = 0; i < 100 && !document.querySelector("#module-list a"); i++) await sleep(50);
  const out = {};
  for (const hash of ["#CP-MODEL", "#CP-1"]) {
    location.hash = hash; await sleep(60);
    out[hash] = document.getElementById("view-root").innerText;
  }
  const pre = document.createElement("pre"); pre.id = "probe";
  pre.textContent = JSON.stringify(out);
  document.body.append(pre);
})();"""


def _model_module(base: ModuleView) -> ModuleView:
    def fact(table: str, row: str, field: str, text: str) -> Fact:
        return Fact(
            fact_id=f"{row}-{field}",
            label=field,
            table_id=table,
            row_id=row,
            field=field,
            text=text,
        )

    return ModuleView.model_validate(
        base.model_dump()
        | {
            "module_id": "CP-MODEL",
            "title": "Synthetic cash flow model",
            "status": "candidate",
            "artifact_sha256": HEAD,
            "facts": (
                fact("model-destination", "calculation-json", "path", "calculation.json"),
                fact("model-provenance", "cp1-head", "sha256", CP1),
                fact("model-provenance", "pack", "sha256", PACK),
            ),
            "tables": (),
        }
    )


def test_no_ids_outside_evidence(tmp_path: Path) -> None:
    view = fixture_view()
    cp1 = next(module for module in view.modules if module.module_id == "CP-1")
    others = tuple(module for module in view.modules if module.module_id != "CP-MODEL")
    view = view.model_copy(update={"modules": (*others, _model_module(cp1))})
    page = tmp_path / "model.html"
    page.write_text(
        render(view).replace("</body>", f"<script>{PROBE}</script></body>"), encoding="utf-8"
    )
    dom, console = visit(page)
    assert console == []
    found = re.search(r'<pre id="probe">(.*?)</pre>', dom, re.DOTALL)
    assert found is not None
    drawn = json.loads(html.unescape(found[1]))
    assert "Calculation JSON" in drawn["#CP-1"]  # the built Model panel is the one read
    for route, text in drawn.items():
        hits = re.findall(rf"\bCP-[A-Z0-9]+\b|\bT4\.4\b|{HEAD[:12]}|{CP1[:12]}|{PACK[:12]}", text)
        assert not hits, f"{route} draws {sorted(set(hits))}"
