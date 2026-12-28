"""ANALYTICAL-Q-030: only the routing part of a joined declared column is exempt."""

from deploy_workflow import method_scripts_completeness as c


def _doc(module: str, cols: list[str], register: str) -> str:
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    body = "| " + " | ".join("x" for _ in cols) + " |\n"
    return f"---\nmodule_id: {module}\n---\n\n## Findings\n\n### {register} - x\n\n{head}{body}\n"


def _outcome(module: str, register: str, cols: list[str]) -> c.Outcome:
    found = [
        o
        for o in c.check(module, _doc(module, cols, register), None, ())
        if o.register == register and o.figure == "columns"
    ]
    assert len(found) == 1, found
    return found[0]


def _declared(module: str, register: str) -> list[str]:
    return list(c.contract(module)["registers"][register]["columns"])


def test_cp1a_t2d11_with_only_export_record_misses_affected_section_and_flag() -> None:
    joined = "Affected Section / Flag / Export Record"
    cols = [("Export Record" if x == joined else x) for x in _declared("CP-1A", "T2D.11")]
    assert joined in _declared("CP-1A", "T2D.11")
    out = _outcome("CP-1A", "T2D.11", cols)
    assert out.status in ("missing", "noted")
    assert "Affected Section" in out.reason and "Flag" in out.reason or joined in out.reason


def test_cp2g_t2h1_with_only_upstream_module_misses_run_and_period() -> None:
    joined = "upstream module/run/period"
    cols = [("Upstream Module" if x == joined else x) for x in _declared("CP-2G", "T2H.1")]
    out = _outcome("CP-2G", "T2H.1", cols)
    assert out.status in ("missing", "noted")
    assert joined in out.reason or ("run" in out.reason and "period" in out.reason)


def test_full_joined_header_is_present() -> None:
    cols = _declared("CP-1A", "T2D.11")
    assert _outcome("CP-1A", "T2D.11", cols).status == "present"


def test_a_column_whose_every_part_is_routing_stays_exempt() -> None:
    assert c._routing_only("Export Record")
    assert c._routing_only("downstream / consumer")
    assert not c._routing_only("Affected Section / Flag / Export Record")
