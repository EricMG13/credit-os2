"""Root-cause probes on main: is the application right where the weekly test fails?"""

import json
import logging

import pytest
import test_credit_os_catalogue as cat
import test_credit_snapshot as cs
from test_merged_pr_fixes_e import _spans

import react_frontend
from deploy_vii.statement_extract import is_period_label
from deploy_workflow import statement_lines
from deploy_workflow.run_start import service


def test_a_really_unreadable_handoff_names_the_error_kind_only(tmp_path):
    cat.make_run(tmp_path, "run-a")
    library = cat.build_library(tmp_path, tmp_path / "library", cat.method())
    (delivery,) = (tmp_path / "runs" / "run-a" / "deliveries").iterdir()
    (delivery / "CP-1.md").chmod(0)
    result = cat.catalogue(tmp_path, library)
    print("PROBE catalogue issues:", result["issues"])
    assert result["issues"] == ["run-a: delivery not catalogued (PermissionError)"]
    assert str(tmp_path) not in json.dumps(result)


@pytest.mark.parametrize("level", [logging.INFO, logging.DEBUG])
def test_the_skip_reason_is_logged_at_which_level(tmp_path, caplog, level):
    (note := tmp_path / "note.txt").write_text("just a note, not a sheet\n", "utf-8")
    (binary := tmp_path / "scan.pdf").write_bytes(b"%PDF-1.7\x00\x01\x02 not a sheet")
    with caplog.at_level(level, logger=cs.LOGGER):
        snapshot, _ = cs.gathered_with(tmp_path, ("note.txt", note), ("scan.pdf", binary))
    lines = [
        (r.levelname, r.getMessage())
        for r in caplog.records
        if "note.txt" in r.getMessage() or "scan.pdf" in r.getMessage()
    ]
    print("PROBE skip reasons at", logging.getLevelName(level), lines)
    assert len(lines) == (2 if level == logging.DEBUG else 0)
    assert cs.where(snapshot, "Market identifiers")[0].text == cs.snap.NO_MARKET


def test_startup_announces_env_sign_in_once_a_page_exists(tmp_path, capsys, monkeypatch):
    (web := tmp_path / "web").mkdir()
    (root := tmp_path / "shared").mkdir()
    (web / "index.html").write_text(
        "<html><head><meta content=\"connect-src 'none'\"></head></html>", "utf-8"
    )
    monkeypatch.setattr(react_frontend, "read_front_page", lambda _dist: b"<html></html>")
    monkeypatch.setattr(react_frontend, "front_assets", lambda _dist: {"a": web})

    def stop(_scheduler):
        raise KeyboardInterrupt

    monkeypatch.setattr(service, "_loop", stop)
    environ = {"CREDIT_OS_ACCOUNTS_DIR": str(tmp_path / "private-store")}
    with pytest.raises(KeyboardInterrupt):
        react_frontend.serve(root, web=web, environ=environ)
    err = capsys.readouterr().err
    print("PROBE startup:", err)
    assert "sign-in is on because CREDIT_OS_ACCOUNTS_DIR is set" in err


def test_the_odd_header_is_refused_on_its_own_line():
    for lines in (["12,5 2023 2022"], ["12,5 2023 2022", "Revenue 5,6 1,234 1,100"]):
        with pytest.raises(statement_lines.ToolError) as caught:
            statement_lines.line_table(_spans(lines), f"line:1-{len(lines)}", "s1")
        print("PROBE header:", lines, "->", str(caught.value)[:70])
        assert str(caught.value).startswith("line:1 of s1")
    print("PROBE sets columns:", statement_lines._sets_columns("12,5 2023 2022"))
    print("PROBE is_period_label:", is_period_label("12,5"))
