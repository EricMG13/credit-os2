"""F-ENG1-037 (D-ENG1-003): what the offline Model page no longer draws elsewhere stays reachable.
The publication hashes are on Evidence, and the places where the shell itself drew a module code,
reference id, block id or issuer id draw none. Words the data holds are not read here. Synthetic
view in headless Chrome."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

import pytest
from browser_helper import visit
from test_f_eng1_037 import CP1, HEAD, PACK, _model_module
from test_model_shell_browser import fixture_view

from deploy_vii.render import render

pytestmark = pytest.mark.browser

PROBE = r"""(async () => {
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  for (let i = 0; i < 100 && !document.querySelector("#module-list a"); i++) await sleep(50);
  const text = id => document.getElementById(id).innerText;
  const all = selector => [...document.querySelectorAll(selector)];
  const out = {};
  location.hash = "#evidence"; await sleep(60); out.evidence = text("view-root");
  location.hash = "#CP-1"; await sleep(60); out.module = text("view-root");
  location.hash = "#front"; await sleep(60);
  const input = document.getElementById("module-filter");
  input.value = "s"; input.dispatchEvent(new Event("input")); await sleep(60);
  out.heads = all("#view-root .block-head .meta").map(el => el.textContent);
  out.hits = all(".search-hit > .num").map(el => el.textContent);
  out.figures = all("button.fig").map(el => el.getAttribute("aria-label"));
  out.meta = text("nav-meta");
  location.hash = "#limitations"; await sleep(60);
  out.unplaced = all("#view-root li").map(el => el.textContent);
  const pre = document.createElement("pre"); pre.id = "probe";
  pre.textContent = JSON.stringify(out);
  document.body.append(pre);
})();"""


def test_the_trace_is_on_evidence_and_the_shell_draws_no_ids(tmp_path: Path) -> None:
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
    for sha in (CP1, PACK):
        assert sha in drawn["evidence"]
    assert HEAD not in drawn["module"] and "1200 US$m" in drawn["module"]  # the figure stays
    assert drawn["heads"] and drawn["hits"]
    for part in ("heads", "hits"):
        assert not [word for word in drawn[part] if re.search(r"\bCP-[A-Z0-9]+\b", word)], part
    assert not [word for word in drawn["hits"] if re.fullmatch(r"[CKSG]-?\d+|S\d+", word)]
    assert not [label for label in drawn["figures"] if re.search(r" [CKSG]-?\d+\)$", label)]
    assert "SYN" not in drawn["meta"]
    assert not [line for line in drawn["unplaced"] if re.search(r" · [a-z]+(-[a-z0-9]+)+ \(", line)]
