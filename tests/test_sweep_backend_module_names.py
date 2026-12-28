"""BACKEND-Q-012: no code is both named and listed as unnamed, and Python matches api.ts."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from deploy_workflow import credit_os_chips as chips
from deploy_workflow import credit_snapshot as snap

API_TS = Path(__file__).resolve().parents[1] / "web" / "src" / "pages" / "connected" / "api.ts"
NAMED_PHASE_CODES = ("CP-1E", "CP-2B", "CP-2C", "CP-2F", "CP-3A", "CP-3B", "CP-5A", "CP-6A")


def _api_module_names_and_unnamed() -> tuple[dict[str, str], set[str]]:
    source = API_TS.read_text(encoding="utf-8")
    names_block = source.partition("const MODULE_NAMES: Readonly<Record<string, string>> = {")[2]
    names_block = names_block.partition("\n};")[0]
    names = dict(re.findall(r'"(CP-[0-9A-Z]+)":\s*"([^"]+)"', names_block))

    unnamed_block = source.partition("const UNNAMED_CODES: ReadonlySet<string> = new Set([")[2]
    unnamed_block = unnamed_block.partition("\n]);")[0]
    unnamed = set(re.findall(r'"(CP-[0-9A-Z]+)"', unnamed_block))
    return names, unnamed


def test_named_covenant_code_still_draws_its_name() -> None:
    assert snap.reader_text("CP-4A reads it.", chips.module_names(None)) == (
        "Covenant capacity reads it."
    )


def test_unnamed_codes_hold_no_named_module() -> None:
    assert not snap.UNNAMED_CODES & set(chips.MODULE_NAMES)


def test_python_module_names_and_unnamed_codes_match_api_ts() -> None:
    api_names, api_unnamed = _api_module_names_and_unnamed()
    assert chips.MODULE_NAMES == api_names
    assert snap.UNNAMED_CODES == api_unnamed


@pytest.mark.parametrize("code", NAMED_PHASE_CODES)
def test_named_phase_codes_draw_reader_names_not_unnamed(code: str) -> None:
    rendered = snap.reader_text(f"{code} reads it.", chips.module_names(None))
    assert rendered == f"{chips.MODULE_NAMES[code]} reads it."
    assert snap.UNNAMED_MODULE not in rendered
