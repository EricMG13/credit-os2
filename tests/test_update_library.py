"""The update script: the static Credit OS library, written only to library/, from fixtures."""

import errno
import hashlib
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_changes as seam
import test_changes_direction as direction
from library_fixtures import (
    FINDING_ROW,
    make_custom_run,
    make_run,
    method,
    new_format_handoff,
    with_changes,
    without_report,
)

ROOT = Path(__file__).resolve().parents[1]

from deploy_workflow import update_library
from deploy_workflow.changes_check import cp8_issues
from deploy_workflow.credit_os import library_store
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.handoff_delivery import MarkdownLayout, MarkdownRoute
from deploy_workflow.library_index import Refused
from deploy_workflow.owners.cpos_launch import checker, method_text

PREFIX = "window.CREDIT_OS_DATA="
HOSTILE = '</script><script>alert(1)</script><!-- & "quoted"  '


@pytest.fixture(autouse=True)
def stand_in_method(monkeypatch):
    """The synthetic runs' method stands in for the launcher's current one."""
    monkeypatch.setattr("deploy_workflow.library_index.current_method", lambda: method())


def tree(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def _db_payload_run(row: dict, payload: dict) -> dict:
    summary = json.loads(row["run_summary_json"])
    run = payload["run"]
    if "issuerKey" in summary and summary["issuerKey"] != row["folder"]:
        run["issuerKey"] = summary["issuerKey"]
    for field in ("issuerHeading", "issuerTerms", "revisions"):
        if field in summary:
            run[field] = summary[field]
    return run


def _db_snapshot_of(library_dir: Path) -> dict:
    with closing(library_store.open_db(library_dir, read_only=True)) as db:
        db.execute("BEGIN")
        meta = library_store.read_meta(db)
        rows = library_store.list_runs(db)
        if run_order := json.loads(meta.get("run_order_json", "[]")):
            order_map = {key: i for i, key in enumerate(run_order)}
            rows.sort(key=lambda row: order_map.get(row["run_key"], len(order_map)))
        catalogue = list(json.loads(meta.get("unshown_catalogue_json", "[]")))
        payloads, records = [], {}
        for row in rows:
            payload = library_store.get_run_payload(db, row["folder"])
            assert payload is not None
            catalogue.append(json.loads(row["catalogue_json"]))
            records[row["run_key"]] = _db_payload_run(row, payload)
            payloads.append(payload)
    catalogue.sort(key=lambda entry: entry["id"])
    catalogue.sort(key=lambda entry: entry.get("date") or "", reverse=True)
    catalogue.sort(key=lambda entry: entry.get("name") or "")
    issues = json.loads(meta["issues_json"])
    catalogue_meta = json.loads(meta.get("catalogue_meta_json", meta.get("catalogue_json", "{}")))
    if (built_at := meta.get("catalogue_built_at")) is not None:
        catalogue_meta.setdefault("built_at", built_at)
    snapshot = {
        "catalogue": {
            "illustrative": [],
            "issues": [],
            "live": False,
            "policy_locked": False,
            **catalogue_meta,
            "real": catalogue,
            "sources": json.loads(meta["catalogue_sources_json"]),
        },
        "workspace": {
            "runs": records,
            "outputs": {k: v for item in payloads for k, v in item["outputs"].items()},
            "handoffs": {k: v for item in payloads for k, v in item["handoffs"].items()},
            "inputs": {k: v for item in payloads for k, v in item["inputs"].items()},
            "pins": json.loads(meta["pins_json"]),
            "models": json.loads(meta["models_json"]),
            "visuals": json.loads(meta["visuals_json"]),
            "issues": json.loads(meta.get("workspace_issues_json", meta["issues_json"])),
        },
        "activity": {"excluded": json.loads(meta["excluded_json"]), "issues": issues},
        "chips": {k: v for item in payloads for k, v in item["chips"].items()},
    }
    if (preview := json.loads(meta["preview_json"])) is not None:
        snapshot["preview"] = preview
    return snapshot


def data_of(workspace: Path) -> dict:
    legacy = workspace / "library/data.js"
    if legacy.is_file():
        text = legacy.read_text(encoding="utf-8")
        assert text.startswith(PREFIX) and text.rstrip().endswith(";")
        return json.loads(text.removeprefix(PREFIX).rstrip().removesuffix(";"))
    return _db_snapshot_of(workspace / "library")


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)


def test_writes_static_library(tmp_path):
    make_run(tmp_path, "run-a")
    before = tree(tmp_path)
    library = update_library.update_library(tmp_path, write_legacy_data_js=True)
    after = tree(tmp_path)
    assert [r["id"] for r in library.runs] == ["run-a"]
    # Only library/ is written; nothing else in the workspace changes, no temporary folder is left.
    assert {k: v for k, v in after.items() if not k.startswith("library/")} == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["library", "runs"]
    for name in ("library.db", "data.js"):
        assert (tmp_path / "library" / name).is_file()
    assert not [k for k in after if k.endswith(".test.cjs")]
    # The delivered report is retired (decision 1): no copy of it, no adapter, no reports list.
    assert not [k for k in after if k.startswith("library/reports/") or "report-adapter" in k]
    data = data_of(tmp_path)
    assert data["catalogue"]["real"][0]["id"] == "run-a"
    assert "reports" not in data["workspace"]
    assert not [s for s in strings(data) if s.startswith("/files/")]
    assert "../runs/run-a/" in "\n".join(strings(data))
    assert not [s for s in strings(data) if "sha256=" in s and s.startswith("../")]


def test_every_publication_is_marked_checked(tmp_path):
    make_run(tmp_path, "P1", issuer_id="XP", issuer_name="Example P")
    library = tmp_path / "library"
    for attempt, rebuild in enumerate((False, False, True)):
        if attempt:
            with closing(library_store.open_db(library)) as db:
                db.execute("UPDATE meta SET value=? WHERE key='case_kind_checked_by'", ("x" * 64,))
        update_library.update_library(tmp_path, rebuild=rebuild)
        with closing(library_store.open_db(library, read_only=True)) as db:
            meta = library_store.read_meta(db)
        assert meta["case_kind_checked_by"] == meta["publisher_code_digest"]
        assert re.fullmatch(r"[0-9a-f]{64}", meta["publisher_code_digest"])


def test_a_publication_by_other_code_is_admitted_again(tmp_path):
    make_run(tmp_path, "P1", issuer_id="XP", issuer_name="Example P", case_kind=False)
    update_library.update_library(tmp_path)
    with closing(library_store.open_db(tmp_path / "library")) as db:
        before = library_store.get_run_row(db, "P1")
        assert before is not None and before["case_kind"] == "unrecognised"
        db.execute("UPDATE meta SET value=? WHERE key='publisher_code_digest'", ("0" * 64,))
        db.execute("UPDATE runs SET case_kind=NULL WHERE folder='P1'")

    update_library.update_library(tmp_path)
    with closing(library_store.open_db(tmp_path / "library", read_only=True)) as db:
        after = library_store.get_run_row(db, "P1")
        meta = library_store.read_meta(db)
    assert after is not None and after["case_kind"] == "unrecognised"
    assert meta["case_kind_checked_by"] == meta["publisher_code_digest"]
    assert meta["publisher_code_digest"] != "0" * 64


def test_the_runs_own_files_are_not_changed_or_copied(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    before = tree(tmp_path)
    update_library.update_library(tmp_path)
    after = tree(tmp_path)
    assert {k: v for k, v in after.items() if not k.startswith("library/")} == before
    assert (run_dir / "deliveries").is_dir()
    assert not any(p.name == "report.html" for p in (tmp_path / "library").rglob("*"))


def test_refuses_library_symlink(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    workspace = tmp_path / "workspace"
    (workspace / "runs").mkdir(parents=True)
    (workspace / "library").symlink_to(elsewhere)
    with pytest.raises(Refused, match="is a link or a file"):
        update_library.update_library(workspace)
    assert list(elsewhere.iterdir()) == []


def test_checked_bytes_refuses_a_link_even_when_the_hash_matches(tmp_path):
    # The store never lists a linked handoff; this is the guard for a file swapped for a link after
    # the store read it (the bytes and so the hash still match).
    import hashlib

    target = tmp_path / "elsewhere.md"
    target.write_bytes(b"handoff\n")
    link = tmp_path / "CP-0.md"
    link.symlink_to(target)
    with pytest.raises(Refused, match="not a plain file"):
        update_library.checked_bytes(
            link, hashlib.sha256(b"handoff\n").hexdigest(), "run-a/CP-0.md"
        )


def test_a_symlinked_delivered_handoff_is_not_copied(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    (delivered,) = (run_dir / "deliveries").iterdir()
    real = delivered / "CP-0.md"
    elsewhere = tmp_path / "elsewhere.md"
    elsewhere.write_bytes(real.read_bytes())
    real.unlink()
    real.symlink_to(elsewhere)
    update_library.update_library(tmp_path)
    assert not (tmp_path / "library/downloads/run-a/CP-0.md").exists()


def test_empty_workspace(tmp_path):
    library = update_library.update_library(tmp_path)
    assert library.runs == [] and library.excluded == []
    with closing(library_store.open_db(tmp_path / "library", immutable=True)) as db:
        assert library_store.list_run_folders(db) == []
    assert sorted(
        p.relative_to(tmp_path / "library").as_posix()
        for p in (tmp_path / "library").rglob("*")
        if p.is_file()
    ) == ["library.db"]


def test_unlisted_run_contributes_nothing(tmp_path):
    make_run(tmp_path, "run-a")
    half = make_run(tmp_path, "run-half", issuer_id="zzz", issuer_name="Zeta Synthetic")
    next(half.glob("completed-*.json")).unlink()  # Not complete, so library_index does not list it.
    (tmp_path / "runs/legacy").mkdir()
    library = update_library.update_library(tmp_path, write_legacy_data_js=True)
    assert [r["id"] for r in library.runs] == ["run-a"]
    assert {name for name, _ in library.excluded} == {"run-half", "legacy"}
    data = data_of(tmp_path)
    # Run activity names the excluded folder and its reason; nothing else carries it.
    assert [name for name, _ in data["activity"]["excluded"]] == ["legacy", "run-half"]
    listed = json.dumps({k: v for k, v in data.items() if k != "activity"})
    assert "run-half" not in listed and "Zeta Synthetic" not in json.dumps(data)
    assert not (tmp_path / "library/reports").exists()


def test_hostile_run_text_cannot_leave_the_data_file(tmp_path):
    make_run(tmp_path, "run-a", issuer_name=HOSTILE)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    text = (tmp_path / "library/data.js").read_text(encoding="utf-8")
    assert "</script" not in text and "<!--" not in text
    assert data_of(tmp_path)["catalogue"]["real"][0]["name"] == HOSTILE


def test_a_rebuild_cleans_stale_files_and_keeps_the_database_inode(tmp_path):
    make_run(tmp_path, "run-a")
    update_library.update_library(tmp_path)
    db_path = tmp_path / "library/library.db"
    inode = db_path.stat().st_ino
    (tmp_path / "library/stale.txt").write_text("old")
    update_library.update_library(tmp_path, rebuild=True)
    assert not (tmp_path / "library/stale.txt").exists()
    assert db_path.stat().st_ino == inode
    assert sorted(
        p.relative_to(tmp_path / "library").as_posix()
        for p in (tmp_path / "library").rglob("*")
        if p.is_file()
    ) == [
        "downloads/run-a/CP-0.md",
        "downloads/run-a/CP-1.md",
        "downloads/run-a/handoffs.zip",
        "downloads/run-a/instructions/CP-0.md",
        "downloads/run-a/instructions/CP-1.md",
        "library.db",
    ]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["library", "runs"]


def test_a_failed_build_keeps_the_previous_library(tmp_path, monkeypatch):
    make_run(tmp_path, "run-a")
    update_library.update_library(tmp_path)
    before = tree(tmp_path / "library")

    def broken(*args, **kwargs):
        raise RuntimeError("cannot build")

    monkeypatch.setattr(update_library, "workspace_store", broken)
    with pytest.raises(RuntimeError, match="cannot build"):
        update_library.update_library(tmp_path)
    assert tree(tmp_path / "library") == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["library", "runs"]


def test_a_failed_build_recovers_the_previous_library_after_an_interrupted_swap(
    tmp_path, monkeypatch
):
    make_run(tmp_path, "run-a")
    update_library.update_library(tmp_path)
    published = tmp_path / "library"
    before = tree(published)
    previous = tmp_path / ".library-old"
    published.rename(previous)

    def broken(*args, **kwargs):
        raise RuntimeError("cannot build")

    monkeypatch.setattr(update_library, "workspace_store", broken)
    with pytest.raises(RuntimeError, match="cannot build"):
        update_library.update_library(tmp_path)
    assert tree(published) == before
    assert not previous.exists()


@pytest.mark.parametrize("legacy_flag", [[], ["--legacy-data-js"], ["--no-legacy-data-js"]])
def test_the_command_reports_what_it_listed_and_why_others_are_not_shown(
    tmp_path, capsys, legacy_flag
):
    make_run(tmp_path, "run-a")
    (tmp_path / "runs/legacy").mkdir()
    assert update_library.main(["--workspace", str(tmp_path), *legacy_flag]) == 0
    out = capsys.readouterr().out
    assert "Listed 1 run(s)." in out
    assert "  legacy: not a CP-OS launcher run (no workflow.json)" in out
    assert str(tmp_path.resolve() / "library/library.db") in out
    legacy = legacy_flag == ["--legacy-data-js"]
    assert (str(tmp_path.resolve() / "library/data.js") in out) is legacy
    assert (tmp_path / "library/data.js").exists() is legacy


def test_a_missing_workspace_is_refused(tmp_path):
    with pytest.raises(Refused, match="Workspace not found"):
        update_library.update_library(tmp_path / "absent")


def test_the_command_turns_a_refusal_into_an_exit(tmp_path):
    with pytest.raises(SystemExit, match="Workspace not found"):
        update_library.main(["--workspace", str(tmp_path / "absent")])


def test_a_run_with_no_delivered_report_page_is_listed_with_every_page_and_an_earlier_run_still_is(
    tmp_path,
):
    """M1: the library lists a run from its handoffs; no report.html is needed or written."""
    make_run(tmp_path, "run-old", issuer_id="old", issuer_name="Old Synthetic", report_page=True)
    new = make_run(tmp_path, "run-new", report_page=False)
    assert not list(new.glob("deliveries/*/report.html"))
    library = update_library.update_library(tmp_path, write_legacy_data_js=True)
    assert sorted(r["id"] for r in library.runs) == ["run-new", "run-old"]
    assert library.excluded == []
    assert not [p for p in tree(tmp_path) if p.startswith("library/reports")]
    data = data_of(tmp_path)
    assert sorted(r["id"] for r in data["catalogue"]["real"]) == ["run-new", "run-old"]
    workspace = data["workspace"]
    (run,) = [r for r in workspace["runs"].values() if r["folder"] == "run-new"]
    assert sorted(run["modules"]) == ["CP-0", "CP-1"]
    outputs = [o for o in workspace["outputs"].values() if o["run"] == run["folder"]]
    assert sorted(o["module"] for o in outputs) == ["CP-0", "CP-1"]
    assert all(o["firstHeading"] and o["sha256"] in workspace["handoffs"] for o in outputs)
    evidence = run["evidence"]
    assert [h["module"] for h in evidence["handoffs"]] == ["CP-0", "CP-1"]
    assert evidence["record"] is not None and evidence["zip"]
    # The earlier run's own file list names its report.html as stored; the new run's names none.
    assert not [s for s in strings(run) if "report.html" in s]


def test_data_js_carries_excluded_runs(tmp_path):
    make_run(tmp_path, "run-a")
    half = make_run(tmp_path, "run-half", issuer_id="zzz", issuer_name="Zeta Synthetic")
    next(half.glob("completed-*.json")).unlink()
    library = update_library.update_library(tmp_path, write_legacy_data_js=True)
    activity = data_of(tmp_path)["activity"]
    assert activity["excluded"] == [[name, reason] for name, reason in library.excluded]
    assert [name for name, _ in activity["excluded"]] == ["run-half"]
    assert activity["excluded"][0][1]  # library_index's own reason, not empty
    assert all(isinstance(i, str) for i in activity["issues"])


def test_data_js_carries_the_method_changes_of_each_listed_run(tmp_path, monkeypatch):
    make_run(tmp_path, "run-a", version="")
    make_run(tmp_path, "run-b", version=" Amended.", issuer_id="zzz", issuer_name="Zeta Synthetic")
    monkeypatch.setattr("deploy_workflow.library_index.current_method", lambda: method(" Amended."))
    library = update_library.update_library(tmp_path, write_legacy_data_js=True)
    assert library.excluded == []
    changes = {
        r["folder"]: r["methodChanges"] for r in data_of(tmp_path)["workspace"]["runs"].values()
    }
    assert changes == {
        "run-a": ["CP-0: methods/cp0.md changed", "CP-1: prompts/CP-1.md changed"],
        "run-b": [],
    }


def test_a_store_run_that_is_not_a_listed_run_is_refused_not_shown_as_current():
    listed = SimpleNamespace(runs=[{"id": "run-a", "method_changes": []}])
    store = {"runs": {"x": {"folder": "run-z"}}}
    with pytest.raises(KeyError):
        update_library.method_changes(store, listed)


def test_data_js_carries_state_placement_and_words(tmp_path):
    make_run(tmp_path, "run-a")
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    workspace = data_of(tmp_path)["workspace"]
    (output,) = [o for o in workspace["outputs"].values() if o["module"] == "CP-1"]
    assert output["state"] == {"established": True, "declared": None}
    assert len(output["placement"]) == len(workspace["handoffs"][output["sha256"]])
    assert set(output["words"]) == {"view", "reference", "calculations", "limits", "audit"}


def count_work(monkeypatch) -> dict[str, int]:
    """Wrap each reader of a delivery so one build's view.json reads and delivery checks count."""
    import deploy_workflow.credit_os_catalogue as cat
    import deploy_workflow.library_index as index
    from deploy_workflow.credit_os import store

    counts = {"view_reads": 0, "delivery_checks": 0}

    def reading(real):
        def read(folder, relative, *rest):
            counts["view_reads"] += relative.endswith("view.json")
            return real(folder, relative, *rest)

        return read

    def listing(real):
        def listed(folder, delivery, name):
            counts["view_reads"] += name == "view.json"
            return real(folder, delivery, name)

        return listed

    def checking(real):
        def check(*args, **kwargs):
            counts["delivery_checks"] += 1
            return real(*args, **kwargs)

        return check

    monkeypatch.setattr(index, "read_inside", reading(index.read_inside))
    monkeypatch.setattr(cat, "read_inside", reading(cat.read_inside))
    monkeypatch.setattr(store, "listed_bytes", listing(store.listed_bytes))
    real_check = index.delivery_folder
    for module in (index, cat):
        monkeypatch.setattr(module, "delivery_folder", checking(real_check))
    return counts


def test_one_build_verifies_each_delivery_once_and_reads_its_view_twice(tmp_path, monkeypatch):
    make_run(tmp_path, "run-a")
    counts = count_work(monkeypatch)
    update_library.update_library(tmp_path)
    # The library side reads view.json once, the store side once; the delivery is checked once.
    assert counts == {"view_reads": 2, "delivery_checks": 1}


def test_a_tampered_view_is_still_refused_in_a_build(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    (view,) = run_dir.glob("deliveries/*/view.json")
    view.write_bytes(view.read_bytes() + b" ")
    library = update_library.update_library(tmp_path)
    assert library.runs == [] and library.deliveries == {}
    assert "view.json no longer has its recorded sha256" in library.excluded[0][1]


# ---- Fix round 1 (2026-11-10): the run's own dependency edges and module times. Synthetic runs.
def record_of(tmp_path: Path, events: list[dict] | str | None, requested=("CP-0", "CP-1", "CP-1A")):
    run_dir = tmp_path / "runs" / "r1"
    run_dir.mkdir(parents=True)
    workflow = {"run": {"requested_modules": list(requested)}}
    (run_dir / "workflow.json").write_text(json.dumps(workflow), encoding="utf-8")
    if isinstance(events, list):
        lines = "".join(json.dumps(e) + "\n" for e in events)
        (run_dir / "events.jsonl").write_text(lines, encoding="utf-8")
    elif isinstance(events, str):
        (run_dir / "events.jsonl").write_text(events, encoding="utf-8")
    store = {"runs": {"r1": {"folder": "r1"}}, "issues": []}
    before = tree(run_dir)
    update_library.run_records(tmp_path, store)
    assert tree(run_dir) == before, "the run folder is only read"
    return store["runs"]["r1"].get("record"), store["issues"]


EVENTS = [
    {"at": "2026-01-01T10:00:00Z", "event": "module_started", "module": "CP-0"},
    {"at": "2026-01-01T10:05:00Z", "event": "module_accepted", "module": "CP-0"},
    {"at": "2026-01-01T10:06:00Z", "event": "module_started", "module": "CP-1A"},
    {"at": "2026-01-01T10:07:00Z", "event": "turn", "module": "CP-1A", "turn": 1},
]


def test_a_run_record_has_the_plan_order_of_the_started_modules_with_their_times(tmp_path):
    record, issues = record_of(tmp_path, EVENTS)
    assert issues == []
    assert "edges" not in record
    started = "2026-01-01T10:00:00Z"
    assert record["timed"] is True and record["steps"] == [
        {"module": "CP-0", "started": started, "accepted": "2026-01-01T10:05:00Z"},
        {"module": "CP-1A", "started": "2026-01-01T10:06:00Z", "accepted": None},
        {"module": "CP-1", "started": None, "accepted": None},
    ], "started modules in plan order, then those never started; no time invented"


def test_started_modules_are_in_plan_order_whatever_order_they_started(tmp_path):
    events = [
        {"at": "2026-01-01T10:00:00Z", "event": "module_started", "module": "CP-0"},
        {"at": "2026-01-01T10:01:00Z", "event": "module_started", "module": "CP-1D"},
        {"at": "2026-01-01T10:02:00Z", "event": "module_started", "module": "CP-1C"},
    ]
    record, issues = record_of(tmp_path, events, requested=("CP-0", "CP-1C", "CP-1D"))
    assert issues == []
    modules = [s["module"] for s in record["steps"]]
    assert modules[:3] == ["CP-0", "CP-1C", "CP-1D"], modules
    assert [s["started"] for s in record["steps"][:3]] == [
        "2026-01-01T10:00:00Z",
        "2026-01-01T10:02:00Z",
        "2026-01-01T10:01:00Z",
    ], "each module keeps its own start time"


def test_a_started_module_outside_the_plan_follows_the_planned_ones_once(tmp_path):
    events = [
        {"at": "2026-01-01T10:00:00Z", "event": "module_started", "module": "CP-0"},
        {"at": "2026-01-01T10:01:00Z", "event": "module_started", "module": "CP-1D"},
        {"at": "2026-01-01T10:02:00Z", "event": "module_started", "module": "CP-1"},
        {"at": "2026-01-01T10:03:00Z", "event": "module_started", "module": "CP-1D"},
    ]
    record, issues = record_of(tmp_path, events, requested=("CP-0", "CP-1"))
    assert issues == []
    steps = record["steps"]
    assert [s["module"] for s in steps] == ["CP-0", "CP-1", "CP-1D"], steps
    assert steps[2] == {"module": "CP-1D", "started": "2026-01-01T10:01:00Z", "accepted": None}


def test_a_run_without_an_event_log_has_the_plan_order_and_no_times(tmp_path):
    record, issues = record_of(tmp_path, None)
    assert issues == [] and record["timed"] is False
    assert [s["module"] for s in record["steps"]] == ["CP-0", "CP-1", "CP-1A"]
    assert all(s["started"] is None and s["accepted"] is None for s in record["steps"])


def test_a_run_without_a_workflow_record_has_no_run_record(tmp_path):
    store = {"runs": {"r1": {"folder": "r1"}}, "issues": []}
    (tmp_path / "runs" / "r1").mkdir(parents=True)
    update_library.run_records(tmp_path, store)
    assert "record" not in store["runs"]["r1"] and store["issues"] == []


def test_an_unreadable_event_log_draws_no_time_and_names_the_failure(tmp_path):
    record, issues = record_of(tmp_path, '{"event": "module_started"\nnot json\n{}\n')
    assert record["timed"] is False and record["steps"]
    assert any("r1: events.jsonl could not be read" in i for i in issues)
    assert record["eventsIssue"] == "ValueError", (
        "the record says the log failed, not that it is absent"
    )


def test_a_run_with_no_log_carries_no_event_failure(tmp_path):
    record, _ = record_of(tmp_path, None)
    assert "eventsIssue" not in record


@pytest.mark.parametrize("line", ["[1]", '"text"', "null", "3"])
def test_a_json_line_that_is_not_an_object_names_the_failure_and_does_not_stop_the_build(
    tmp_path, line
):
    good = json.dumps(EVENTS[0])
    record, issues = record_of(tmp_path, f"{line}\n{good}\n")
    assert record["timed"] is False and record["eventsIssue"] == "ValueError"
    assert any("r1: events.jsonl could not be read" in i for i in issues)


def test_handoffs_zip_holds_the_delivered_markdown_byte_for_byte(tmp_path):
    import zipfile

    run_dir = make_run(tmp_path, "run-a")
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    delivered = next((run_dir / "deliveries").iterdir())
    with zipfile.ZipFile(tmp_path / "library/downloads/run-a/handoffs.zip") as archive:
        assert archive.namelist() == ["CP-0.md", "CP-1.md"]
        for name in archive.namelist():
            assert archive.read(name) == (delivered / name).read_bytes()
    zip_path = data_of(tmp_path)["workspace"]["runs"]["run-a"]["evidence"]["zip"]
    assert (tmp_path / "library" / zip_path).is_file()


def test_each_handoff_and_instruction_is_a_library_file_the_evidence_links_to(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    delivered = next((run_dir / "deliveries").iterdir())
    library = tmp_path / "library"
    evidence = data_of(tmp_path)["workspace"]["runs"]["run-a"]["evidence"]
    assert [h["href"] for h in evidence["handoffs"]] == [
        "downloads/run-a/CP-0.md",
        "downloads/run-a/CP-1.md",
    ]
    for handoff in evidence["handoffs"]:
        assert (library / handoff["href"]).read_bytes() == (
            delivered / handoff["name"]
        ).read_bytes()
    instructions = evidence["record"]["instructions"]
    assert [i["href"] for i in instructions] == [
        "downloads/run-a/instructions/CP-0.md",
        "downloads/run-a/instructions/CP-1.md",
    ]
    for row in instructions:
        assert (library / row["href"]).read_bytes() == (
            run_dir / f"instructions/{row['module']}.md"
        ).read_bytes()


def test_an_instruction_file_that_changed_during_the_build_is_refused(tmp_path, monkeypatch):
    run_dir = make_run(tmp_path, "run-a")
    (run_dir / "instructions/CP-0.md").write_text("changed\n")
    with pytest.raises(Refused, match="instructions/CP-0.md changed during the build"):
        update_library.update_library(tmp_path)


def test_a_download_outside_the_library_folder_is_refused(tmp_path):
    library = tmp_path / "library"
    library.mkdir()
    with pytest.raises(Refused, match="outside the library folder"):
        update_library.write_download(library, library / "../escaped.md", b"x")
    assert not (tmp_path / "escaped.md").exists()
    update_library.write_download(library, library / "downloads/ok.md", b"x")
    assert (library / "downloads/ok.md").read_bytes() == b"x"


# ---- The Changes tab's data: each run carries what its delivery says about the comparison.
PACK = {
    "schema": "cpos-changes/2",
    "prior": {"run": "nbg-2024-09-30-credit_snapshot", "as_of": "2024-09-30"},
    "measures": [{"key": "cash", "comparable": "yes", "difference": "0"}],
}
NOTE = "changes: not produced \u2014 cpos_live_not_accepted: CP-8 not accepted within bounds"


def changes_of(workspace: Path, folder: str) -> dict:
    runs = data_of(workspace)["workspace"]["runs"]
    return next(run["changes"] for run in runs.values() if run["folder"] == folder)


def current_run(workspace: Path, folder: str, **spec) -> Path:
    """A run with a current-kind delivery; returns its run folder."""
    return without_report(make_run(workspace, folder, **spec)).parent.parent


def test_a_run_that_records_no_comparison_is_not_a_first_run(tmp_path):
    current_run(tmp_path, "old")
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    assert changes_of(tmp_path, "old") == {
        "lead": "CP-2",
        "first_run": False,
        "pack": None,
        "note": None,
        "problem": None,
        "verdicts": None,
    }


def test_a_first_run_is_the_run_that_records_it(tmp_path):
    with_changes(current_run(tmp_path, "first"), first=True)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    assert changes_of(tmp_path, "first") == {
        "lead": "CP-2",
        "first_run": True,
        "pack": None,
        "note": None,
        "problem": None,
        "verdicts": None,
    }


@pytest.mark.parametrize(
    "line",
    [
        "changes: first run of this pathway (not used: prior-1: its issuer name is another's)",
        "changes: not compared: the earlier run named at approval is no longer available",
        "changes: not compared: CP-8's first request would be over the cap",
    ],
)
def test_a_reason_the_run_records_for_no_comparison_reaches_the_library_verbatim(tmp_path, line):
    with_changes(current_run(tmp_path, "reasoned"), line=line)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    assert changes_of(tmp_path, "reasoned") == {
        "lead": "CP-2",
        "first_run": False,
        "pack": None,
        "note": line,
        "problem": None,
        "verdicts": None,
    }


@pytest.mark.parametrize(
    ("pathway", "lead"),
    [
        ("earnings_update", "CP-1B"),
        ("short_snapshot", "CP-L10"),
        ("relative_value", "CP-2"),
        ("credit_screening", "CP-L10"),
    ],
)
def test_the_lead_module_of_the_pathway_travels_with_the_run(tmp_path, pathway, lead):
    current_run(tmp_path, "r", pathway=pathway)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    assert changes_of(tmp_path, "r")["lead"] == lead


@pytest.mark.parametrize(
    ("modules", "lead"),
    [
        (("CP-0", "CP-1", "CP-4"), "CP-4"),  # Covenant Capacity
        (("CP-0", "CP-1", "CP-1A", "CP-2E"), "CP-2E"),  # Governance and ESG: last planned
        (("CP-0", "CP-1", "CP-1A", "CP-2"), "CP-2"),  # CP-2 wins whatever else ran
        (("CP-0", "CP-1", "CP-1A", "CP-2", "CP-2E"), "CP-2"),
        (("CP-0", "CP-1"), "CP-1"),
    ],
)
def test_the_lead_module_of_a_custom_run_is_cp2_else_the_last_planned_it_delivered(
    tmp_path, modules, lead
):
    """Synthetic custom run as the launcher records it (`make_custom_run`)."""
    without_report(make_custom_run(tmp_path, "c", modules))
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    assert changes_of(tmp_path, "c")["lead"] == lead


def _not_assessable(module: str) -> str:
    return new_format_handoff(module, "Not assessable: no rates supplied.")


@pytest.mark.parametrize(
    ("modules", "blocked", "lead"),
    [
        (("CP-0", "CP-1", "CP-1A", "CP-2E"), "CP-2E", "CP-1A"),  # reviewer's probe, M1
        (("CP-0", "CP-1", "CP-1A", "CP-2", "CP-2E"), "CP-2", "CP-2E"),  # blocked CP-2 yields
        (("CP-0", "CP-1", "CP-4"), "CP-4", "CP-1"),
    ],
)
def test_the_changes_lead_of_a_custom_run_is_the_first_usable_module_as_overview_picks_it(
    tmp_path, modules, blocked, lead
):
    run = make_custom_run(tmp_path, "c", modules, answers={blocked: _not_assessable(blocked)})
    without_report(run)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    assert changes_of(tmp_path, "c")["lead"] == lead


def test_a_cp8_given_to_make_custom_run_reaches_the_run(tmp_path):
    cp8 = new_format_handoff("CP-8", "The earlier run's view is unchanged.")
    run = make_custom_run(tmp_path, "c", ("CP-0", "CP-1", "CP-8"), cp8=cp8)
    written = [p.read_text() for p in run.glob("requests/CP-8/*/1.response.md")]
    assert written == [cp8]


def _bottom_line_second(module: str, summary_confidence: str | None = None) -> str:
    """A handoff whose Bottom line is not the first ### under Findings: `pickLead` still reads it
    (`readerPassages` takes any Bottom line under Findings); `blocked` then goes by the store's
    state, which an earlier-format Reader summary's Confidence sets."""
    table = (
        "### Reader summary\n\n| Bottom line | Confidence | Main limitation |\n"
        "| --- | --- | --- |\n"
        f"| x | {summary_confidence} | y |\n\n"
        "| Finding | Creditor impact | Confidence |\n| --- | --- | --- |\n"
        f"{FINDING_ROW}\n\n"
        if summary_confidence
        else ""
    )
    return (
        f"# {module} handoff\n\n## Request\nNorthbridge Synthetic Group, as of 2025-03-31.\n\n"
        f"## Findings\n\n{table}### Key findings\n\nA finding.\n\n### Bottom line\n\n"
        f"{module} view holds.\n\n### Limitations\n\nSynthetic.\n\n## Sources\n- fixture\n"
    )


@pytest.mark.parametrize(
    ("confidence", "lead"),
    [(None, "CP-2"), ("Medium", "CP-2"), ("Not assessable", "CP-1A")],
)
def test_a_bottom_line_that_is_not_the_first_h3_leads_as_the_overview_reads_it(
    tmp_path, confidence, lead
):
    modules = ("CP-0", "CP-1", "CP-1A", "CP-2")
    run = make_custom_run(
        tmp_path, "c", modules, answers={"CP-2": _bottom_line_second("CP-2", confidence)}
    )
    without_report(run)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    assert changes_of(tmp_path, "c")["lead"] == lead


def test_a_pack_of_the_newer_schema_is_carried_unchanged(tmp_path):
    pack = {
        **PACK,
        "schema": "cpos-changes/3",
        "prior": {**PACK["prior"], "selection": None},
        "current": {"as_of": "2025-03-31", "selection": "preset"},
    }
    with_changes(current_run(tmp_path, "later"), pack=json.dumps(pack).encode())
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    got = changes_of(tmp_path, "later")
    assert got["pack"] == pack
    assert got["problem"] is None


def test_the_published_pack_is_carried_unchanged(tmp_path):
    with_changes(current_run(tmp_path, "later"), pack=json.dumps(PACK).encode())
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    got = changes_of(tmp_path, "later")
    assert got["pack"] == PACK
    assert got["note"] is None
    assert got["problem"] is None


def test_a_cp8_that_was_not_produced_carries_its_recorded_reason(tmp_path):
    with_changes(current_run(tmp_path, "later"), note=NOTE)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    got = changes_of(tmp_path, "later")
    assert got["note"] == NOTE
    assert got["pack"] is None


@pytest.mark.parametrize(
    ("raw", "why"),
    [
        (b"{not json", "is not valid JSON"),
        (json.dumps({**PACK, "schema": "cpos-changes/1"}).encode(), "schema 'cpos-changes/1'"),
        (b"[1]", "is not a JSON object"),
    ],
)
def test_a_pack_that_cannot_be_read_is_said_so_and_is_never_a_first_run(tmp_path, raw, why):
    with_changes(current_run(tmp_path, "later"), pack=raw)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    got = changes_of(tmp_path, "later")
    assert got["pack"] is None
    assert why in got["problem"]
    issues = data_of(tmp_path)["workspace"]["issues"]
    assert any(i.startswith("later: ") and "changes.json" in i and why in i for i in issues)


# ---- One reader: the library carries the verdicts the Changes tab shows, read by the CP-8 checker.
SEAM_PACK = {
    **seam.PACK,
    "schema": "cpos-changes/2",
    "prior": {"run": "earlier", "as_of": "2024-09-30"},
}


def run_with_cp8(workspace: Path, text: str) -> Path:
    """A current run whose delivery lists the comparison pack (as `changes.json`) and whose CP-8
    handoff is `text`."""
    run = without_report(
        make_run(workspace, "later", modules=("CP-0", "CP-1", "CP-8"), cp8=text)
    ).parent.parent
    with_changes(run, pack=json.dumps(SEAM_PACK).encode())
    return run


# The answer key calls the pathway "full". Publication requires its registered ID.
SYNTHETIC_FULL_PATHWAY = "credit_snapshot"
SYNTHETIC_FULL_PATHWAYS = (SYNTHETIC_FULL_PATHWAY, SYNTHETIC_FULL_PATHWAY)


def publish_synthetic_direction(workspace: Path, text: str, pack: bytes) -> tuple[dict, dict]:
    run = current_run(
        workspace,
        "acme-full-002",
        issuer_id="acme",
        issuer_name="Acme Synthetic",
        as_of="2025-09-30",
        pathway=SYNTHETIC_FULL_PATHWAY,
        modules=("CP-2", "CP-8"),
        cp8=text,
        answers={"CP-2": direction.SYNTHETIC_CURRENT_CP2.decode()},
    )
    with_changes(run, pack=pack)
    update_library.update_library(workspace, write_legacy_data_js=True)
    data = data_of(workspace)
    assert data["activity"]["excluded"] == []
    store = data["workspace"]
    listed = next(run for run in store["runs"].values() if run["folder"] == "acme-full-002")
    assert listed["changes"]["problem"] is None
    return listed["changes"]["verdicts"], store


@pytest.mark.parametrize(
    ("earlier", "comparison", "ending"),
    [
        (
            direction.SYNTHETIC_PRIOR_CP2,
            ("Stable", "Comparable", direction.SYNTHETIC_COMPARABLE_REASON, "comparable"),
            "\n",
        ),
        (
            direction.SYNTHETIC_PRIOR_CP2,
            ("Stable", "Comparable", direction.SYNTHETIC_COMPARABLE_REASON, "comparable"),
            "\r\n",
        ),
        (
            direction.SYNTHETIC_PRIOR_CP2,
            (
                "Stable",
                "Not comparable",
                "The earlier credit analysis defined direction differently.",
                "not_comparable",
            ),
            "\n",
        ),
        (
            direction.SYNTHETIC_NO_ASSESSMENT,
            (None, "Not assessed", "The earlier run states no Credit Direction.", "not_assessed"),
            "\n",
        ),
    ],
    ids=["A-LF", "A-CRLF", "B", "C"],
)
def test_synthetic_direction_passes_full_launch_check_and_publishes_the_store_line(
    tmp_path, earlier, comparison, ending
):
    view, comparability, reason, state = comparison
    sources, pack = direction.synthetic_direction_inputs(
        earlier=earlier, pathways=SYNTHETIC_FULL_PATHWAYS
    )
    text = direction.synthetic_direction_handoff(
        earlier=earlier,
        view=view or "Not stated",
        comparability=comparability,
        reason=reason,
        pathways=SYNTHETIC_FULL_PATHWAYS,
    ).replace("\n", ending)
    raw = text.encode()
    task = HandoffTask(
        run=direction.synthetic_plan(prior=direction.synthetic_prior()).run.model_copy(
            update={"pathway": SYNTHETIC_FULL_PATHWAY, "case_kind": "public"}
        ),
        module_id="CP-8",
        instructions=method_text("CP-8").encode(),
        sources={**sources, "changes.json": pack},
        handoffs=direction.SYNTHETIC_CURRENT_HANDOFFS,
        attempt=1,
        feedback=(),
    )
    layout = MarkdownLayout(
        blocks=("credit-view",),
        routes=(
            MarkdownRoute(
                module_id="CP-2", heading="Bottom line", kind="prose", block_id="credit-view"
            ),
        ),
        scope="Synthetic credit direction comparison.",
    )
    assert json.loads(pack)["schema"] == "cpos-changes/4"
    assert checker(layout)(task, raw) == ()

    verdicts, store = publish_synthetic_direction(tmp_path, text, pack)
    digest = hashlib.sha256(raw).hexdigest()
    assert verdicts["credit_direction"] == {
        "state": state,
        "reason": reason,
        "earlier": {
            "run": "acme-full-001",
            "as_of": "2024-09-30",
            "assessment": view,
            "source": {"module": "CP-2", "sha256": hashlib.sha256(earlier).hexdigest()},
        },
        "current": {
            "run": "acme-full-002",
            "as_of": "2025-09-30",
            "assessment": "Deteriorating",
            "source": {
                "module": "CP-2",
                "sha256": hashlib.sha256(direction.SYNTHETIC_CURRENT_CP2).hexdigest(),
            },
        },
        "source": {"module": "CP-8", "sha256": digest, "line": 57},
    }
    section = next(
        s for s in store["handoffs"][digest] if s["heading"] == "Credit direction comparison"
    )
    assert section["blocks"][0]["rows"][0]["line"] == verdicts["credit_direction"]["source"]["line"]
    assert store["issues"] == []


def test_synthetic_direction_unreadable_register_publishes_a_gap_and_records_one_issue(tmp_path):
    _, pack = direction.synthetic_direction_inputs(pathways=SYNTHETIC_FULL_PATHWAYS)
    text = direction.synthetic_direction_handoff(
        reason="Not stated", pathways=SYNTHETIC_FULL_PATHWAYS
    )
    verdicts, store = publish_synthetic_direction(tmp_path, text, pack)
    comparison = verdicts["credit_direction"]
    assert comparison["state"] == "not_assessed"
    assert comparison["reason"] == "CP-8's Credit Direction comparison could not be read."
    assert comparison["source"]["line"] is None
    assert comparison["earlier"]["assessment"] == "Stable"
    assert comparison["current"]["assessment"] == "Deteriorating"
    assert store["issues"] == [
        "acme-full-002: CP-8's Credit Direction comparison could not be read."
    ]


def test_synthetic_direction_short_separator_publishes_a_gap_and_records_one_issue(tmp_path):
    _, pack = direction.synthetic_direction_inputs(pathways=SYNTHETIC_FULL_PATHWAYS)
    text = direction.synthetic_direction_handoff(pathways=SYNTHETIC_FULL_PATHWAYS)
    header = direction.SYNTHETIC_DIRECTION_COLUMNS
    accepted = f"{header}\n| --- | --- | --- | --- | --- |"
    assert text.count(accepted) == 1
    refused = text.replace(accepted, f"{header}\n| --- | --- |")

    verdicts, store = publish_synthetic_direction(tmp_path, refused, pack)

    comparison = verdicts["credit_direction"]
    assert comparison["state"] == "not_assessed"
    assert comparison["reason"] == "CP-8's Credit Direction comparison could not be read."
    assert comparison["source"]["line"] is None
    assert store["issues"] == [
        "acme-full-002: CP-8's Credit Direction comparison could not be read."
    ]


@pytest.mark.parametrize(
    "register", ["absent", "legacy", "extra"], ids=["D", "D2", "extra-heading"]
)
def test_synthetic_direction_absent_pack_key_has_no_published_record_or_issue(tmp_path, register):
    _, pack = direction.synthetic_direction_inputs(enabled=False, pathways=SYNTHETIC_FULL_PATHWAYS)
    text = direction.synthetic_direction_handoff(pathways=SYNTHETIC_FULL_PATHWAYS)
    if register != "extra":
        text = re.sub(
            r"### Credit direction comparison\n.*?(?=### Cross-run trajectory)",
            "",
            text,
            flags=re.DOTALL,
        )
    if register == "legacy":
        text = text.replace(
            "\n\n### What changed: the analysis",
            "\n| Credit Direction | Stable | Deteriorating | Unresolved | "
            "Not comparable: the earlier assessment uses a different direction definition. |"
            "\n\n### What changed: the analysis",
        )
    assert cp8_issues(text, json.loads(pack)) == ()
    verdicts, store = publish_synthetic_direction(tmp_path, text, pack)
    assert "credit_direction" not in verdicts
    assert store["issues"] == []


@pytest.mark.parametrize("case", seam.SEAM["measure_rows"], ids=lambda c: c["name"])
def test_the_library_carries_the_verdict_of_every_seam_case_the_fixture_states(tmp_path, case):
    text = seam._seam_text(case)
    run_with_cp8(tmp_path, text)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    verdicts = changes_of(tmp_path, "later")["verdicts"]
    assert verdicts["measures"][case["measure"]]["kind"] == case["page"]
    assert (cp8_issues(text, SEAM_PACK) == ()) is case["accepted"]


def test_the_library_carries_the_modules_and_the_ledger_counts_of_the_handoff(tmp_path):
    run_with_cp8(tmp_path, seam.REGISTERS)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    verdicts = changes_of(tmp_path, "later")["verdicts"]
    assert verdicts["modules"]["CP-2"] == {
        "status": "Strengthened",
        "cause": "New period",
        "why": "Leverage fell.",
    }
    assert verdicts["ledger"] == [
        ["Closed", 1],
        ["Remaining", 1],
        ["New", 1],
        ["No longer stated", 0],
    ]
    assert verdicts["measures"]["coverage"]["reason"] == "the earlier run does not state it"


@pytest.mark.parametrize("kind", ["no handoff", "no pack", "a note"])
def test_the_library_carries_no_verdicts_without_a_pack_and_a_handoff(tmp_path, kind):
    run = without_report(
        make_run(
            tmp_path,
            "later",
            modules=("CP-0", "CP-1") if kind == "no handoff" else ("CP-0", "CP-1", "CP-8"),
            cp8=seam.REGISTERS,
        )
    ).parent.parent
    if kind == "no handoff":
        with_changes(run, pack=json.dumps(SEAM_PACK).encode())
    else:
        with_changes(run, note=NOTE if kind == "a note" else None)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    assert changes_of(tmp_path, "later")["verdicts"] is None


def test_a_cp8_output_that_is_not_utf8_is_a_stated_problem_not_a_silent_null(tmp_path, monkeypatch):
    run_with_cp8(tmp_path, seam.REGISTERS)
    verdicts = update_library.cp8_verdicts

    def unreadable_for_changes(*args):
        with monkeypatch.context() as read:
            read.setattr(update_library, "checked_bytes", lambda *_: b"\xff\xfe")
            return verdicts(*args)

    monkeypatch.setattr(update_library, "cp8_verdicts", unreadable_for_changes)
    update_library.update_library(tmp_path, write_legacy_data_js=True)
    got = changes_of(tmp_path, "later")
    assert got["verdicts"] is None
    assert "CP-8" in got["problem"] and "not valid UTF-8" in got["problem"]
    issues = data_of(tmp_path)["workspace"]["issues"]
    assert any(i.startswith("later: ") and "not valid UTF-8" in i for i in issues)


# ---- the script-check records on Evidence (parked finding c) ------------------------------------
REASON = "every row of T3.3 states a gap, so its columns are not judged"
SCRIPT = "docs/reuse/selected-methods/scripts/completeness_check.py"


def outcome(status: str, reason: str = "", **rest) -> dict:
    return {
        "figure": rest.pop("figure", "columns"),
        "module": "CP-1",
        "reason": reason,
        "recomputed": None,
        "recomputed_label": None,
        "register": "T3.3",
        "row": "columns",
        "script": SCRIPT,
        "stated": None,
        "status": status,
        "tolerance": None,
        "unit": None,
    } | rest


def delivered_sha(run_dir: Path, module: str) -> str:
    """The sha256 of the delivered handoff, the response of the accepted write."""
    delivered = next((run_dir / "deliveries").iterdir()) / f"{module}.md"
    return hashlib.sha256(delivered.read_bytes()).hexdigest()


def write_record(run_dir: Path, module: str, fingerprint: str, attempt: int, outcomes, **rest):
    folder = run_dir / "requests" / module / fingerprint
    folder.mkdir(parents=True, exist_ok=True)
    record = {
        "kind": "method-script-checks/1",
        "module": module,
        "response_sha256": delivered_sha(run_dir, module),
        "scripts": {SCRIPT: "ab" * 32},
        "checks": outcomes,
    } | rest
    (folder / f"{attempt}.method-checks.json").write_text(json.dumps(record), encoding="utf-8")


def script_checks(workspace: Path, folder: str = "run-a") -> list[dict]:
    update_library.update_library(workspace, write_legacy_data_js=True)
    return data_of(workspace)["workspace"]["runs"][folder]["evidence"]["scriptChecks"]


def test_the_script_check_record_of_a_module_reaches_the_evidence_data(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    write_record(
        run_dir,
        "CP-1",
        "f" * 64,
        1,
        [
            outcome("not checked", REASON),
            outcome("agreed", "Net debt = Gross debt - Cash", figure="Net debt", stated="5,789"),
            outcome(
                "not checked", "not required in this transport (register scope or routing rule)"
            ),
        ],
    )
    (found,) = script_checks(tmp_path)
    assert found["module"] == "CP-1" and found["attempt"] == 1
    assert {c["status"]: c["n"] for c in found["counts"]} == {"agreed": 1, "not checked": 2}
    assert found["outcomes"][0]["reason"] == REASON
    assert found["scripts"] == [{"name": SCRIPT, "sha256": "ab" * 32}]


def test_a_run_with_no_script_check_record_builds_and_carries_none(tmp_path):
    make_run(tmp_path, "run-a")
    assert script_checks(tmp_path) == []


def test_the_last_attempts_record_is_the_one_carried(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    write_record(run_dir, "CP-1", "f" * 64, 1, [outcome("disagreed", "first write")])
    write_record(run_dir, "CP-1", "f" * 64, 2, [outcome("agreed", "second write")])
    (found,) = script_checks(tmp_path)
    assert found["attempt"] == 2
    assert [c["status"] for c in found["counts"]] == ["agreed"]


def test_an_unreadable_script_check_record_is_named_and_does_not_stop_the_build(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    folder = run_dir / "requests" / "CP-1" / ("f" * 64)
    folder.mkdir(parents=True)
    (folder / "1.method-checks.json").write_text("{not json", encoding="utf-8")
    assert script_checks(tmp_path) == []
    issues = data_of(tmp_path)["workspace"]["issues"]
    assert any("method-checks.json" in issue for issue in issues)


def test_a_record_whose_response_is_the_delivered_handoff_wins_over_a_later_one(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    write_record(run_dir, "CP-1", "a" * 64, 1, [outcome("agreed", "accepted")])
    write_record(
        run_dir,
        "CP-1",
        "b" * 64,
        2,
        [outcome("disagreed", "a rejected try")],
        response_sha256="1" * 64,
    )
    (found,) = script_checks(tmp_path)
    assert found["attempt"] == 1 and found["outcomes"][0]["reason"] == "accepted"


def sibling(run_dir: Path, reason: str, name: str | None = None) -> Path:
    """A recheck file kept beside CP-1's record of attempt 1, with one outcome of this reason."""
    folder = run_dir / "requests" / "CP-1" / ("f" * 64)
    record = json.loads((folder / "1.method-checks.json").read_text(encoding="utf-8"))
    record["checks"] = [outcome("agreed", reason)]
    path = folder / (name or f"1.method-checks-{'9' * 64}.json")
    path.write_text(json.dumps(record), encoding="utf-8")
    return path


def test_a_rechecked_write_shows_no_record_and_the_issue_names_run_and_module(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    write_record(run_dir, "CP-1", "f" * 64, 1, [outcome("disagreed", "old checker")])
    sibling(run_dir, "recheck")
    assert script_checks(tmp_path) == []
    issues = data_of(tmp_path)["workspace"]["issues"]
    assert any(
        "run-a" in i and "CP-1" in i and "rechecked" in i and "which record was acted on" in i
        for i in issues
    )


def test_a_byte_identical_sibling_counts_as_one_record(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    write_record(run_dir, "CP-1", "f" * 64, 1, [outcome("agreed", "same")])
    folder = run_dir / "requests" / "CP-1" / ("f" * 64)
    original = folder / "1.method-checks.json"
    (folder / f"1.method-checks-{'9' * 64}.json").write_bytes(original.read_bytes())
    (found,) = script_checks(tmp_path)
    assert [o["reason"] for o in found["outcomes"]] == ["same"]


def test_which_record_is_acted_on_never_depends_on_file_times(tmp_path):
    import os

    results = []
    for order in ((1, 2), (2, 1), (1, 1)):
        work = tmp_path / f"w{order[0]}{order[1]}"
        work.mkdir()
        run_dir = make_run(work, "run-a")
        write_record(run_dir, "CP-1", "f" * 64, 1, [outcome("disagreed", "old checker")])
        other = sibling(run_dir, "recheck")
        original = other.with_name("1.method-checks.json")
        os.utime(original, ns=(order[0] * 10**18, order[0] * 10**18))
        os.utime(other, ns=(order[1] * 10**18, order[1] * 10**18))
        results.append(script_checks(work))
    assert results == [[], [], []]


def test_no_record_for_the_delivered_write_carries_nothing_and_says_so(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    write_record(
        run_dir,
        "CP-1",
        "f" * 64,
        1,
        [outcome("disagreed", "rejected try")],
        response_sha256="1" * 64,
    )
    assert script_checks(tmp_path) == []
    assert any("CP-1" in i and "delivered" in i for i in data_of(tmp_path)["workspace"]["issues"])


def test_an_instruction_file_deleted_during_the_build_is_refused_not_a_traceback(tmp_path):
    """S14-1-5: a missing run file is the same fail-closed outcome as a changed one."""
    run_dir = make_run(tmp_path, "run-a")
    (run_dir / "instructions/CP-0.md").unlink()
    with pytest.raises(Refused, match="instructions/CP-0.md could not be read"):
        update_library.update_library(tmp_path)


def test_publication_updates_in_place_while_a_reader_holds_a_wal_snapshot(tmp_path):
    make_run(tmp_path, "run-a")
    update_library.update_library(tmp_path)
    target = tmp_path / "library"
    inode = library_store.db_path(target).stat().st_ino

    with closing(library_store.open_db(target, read_only=True)) as reader:
        reader.execute("BEGIN")
        assert library_store.list_run_folders(reader) == ["run-a"]
        make_run(tmp_path, "run-b", as_of="2025-06-30")
        with ThreadPoolExecutor(max_workers=1) as pool:
            published = pool.submit(update_library.publish, tmp_path).result(timeout=10)
        assert {run["id"] for run in published.runs} == {"run-a", "run-b"}
        assert library_store.list_run_folders(reader) == ["run-a"]
        reader.execute("COMMIT")
        assert library_store.list_run_folders(reader) == ["run-b", "run-a"]
    assert library_store.db_path(target).stat().st_ino == inode


def test_publish_rolls_back_when_installing_a_staged_download_fails(tmp_path, monkeypatch):
    make_run(tmp_path, "run-a")
    update_library.update_library(tmp_path)
    target = tmp_path / "library"
    original = tree(target / "downloads")
    make_run(tmp_path, "run-b", as_of="2025-06-30")
    real_replace = update_library.os.replace

    def fail_staged_download(source: Path, destination: Path) -> None:
        if destination == target / "downloads/run-b/CP-1.md":
            raise OSError(errno.EIO, "simulated staged download failure")
        real_replace(source, destination)

    monkeypatch.setattr(update_library.os, "replace", fail_staged_download)
    with pytest.raises(OSError, match="simulated staged download failure"):
        update_library.publish(tmp_path)
    with closing(library_store.open_db(target, immutable=True)) as db:
        assert library_store.list_run_folders(db) == ["run-a"]
    assert tree(target / "downloads") == original
    assert not list(target.glob(".downloads-stage-*"))


def test_exchange_directories_propagates_unexpected_os_error(tmp_path, monkeypatch):
    import ctypes

    staging = tmp_path / ".library-new-test"
    target = tmp_path / "library"
    staging.mkdir()
    target.mkdir()

    current_errno = {"value": 0}

    class FakeSym:
        def __init__(self) -> None:
            self.argtypes: list[object] = []
            self.restype: object = None

        def __call__(self, *_args: object) -> int:
            return -1

    fake_libc = SimpleNamespace(renamex_np=FakeSym(), renameat2=FakeSym())
    monkeypatch.setattr(update_library.sys, "platform", "darwin")
    monkeypatch.setattr(ctypes, "CDLL", lambda *_args, **_kwargs: fake_libc)
    monkeypatch.setattr(ctypes, "get_errno", lambda: current_errno["value"])

    for unsupported_errno in (errno.ENOTSUP, errno.EOPNOTSUPP, errno.ENOSYS, errno.EINVAL):
        current_errno["value"] = unsupported_errno
        assert update_library._exchange_directories(staging, target) is False

    current_errno["value"] = errno.EACCES
    with pytest.raises(OSError) as exc_info:
        update_library._exchange_directories(staging, target)
    assert exc_info.value.errno == errno.EACCES


AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0  # no geteuid on Windows


def test_remove_folder_handles_symlinks_files_and_propagates_errors(tmp_path):
    broken = tmp_path / "broken"
    broken.symlink_to(tmp_path / "does-not-exist")
    update_library.remove_folder(broken)
    assert not broken.is_symlink()

    external = tmp_path / "external"
    external.mkdir()
    keep = external / "keep.txt"
    keep.write_text("precious", encoding="utf-8")
    valid_link = tmp_path / "valid-link"
    valid_link.symlink_to(external)
    update_library.remove_folder(valid_link)
    assert not valid_link.is_symlink()
    assert external.is_dir() and keep.read_text(encoding="utf-8") == "precious"

    stray = tmp_path / "stray-file"
    stray.write_bytes(b"hello")
    update_library.remove_folder(stray)
    assert not stray.exists()


@pytest.mark.skipif(AS_ROOT, reason="root removes from any folder")
def test_remove_folder_propagates_errors_from_a_locked_parent(tmp_path):
    locked_parent = tmp_path / "locked-parent"
    locked_parent.mkdir()
    victim = locked_parent / "victim"
    victim.mkdir()
    (victim / "child.txt").write_bytes(b"x")
    locked_parent.chmod(0o555)
    try:
        with pytest.raises(OSError):
            update_library.remove_folder(victim)
    finally:
        locked_parent.chmod(0o755)


@pytest.mark.parametrize("broken", [True, False])
def test_update_library_cleans_symlinked_library_old_without_touching_target(tmp_path, broken):
    make_run(tmp_path, "run-a")
    external = tmp_path / "external-old"
    if not broken:
        external.mkdir()
        (external / "keep.txt").write_text("safe", encoding="utf-8")
    old = tmp_path / ".library-old"
    old.symlink_to(external)

    library = update_library.update_library(tmp_path)

    assert [r["id"] for r in library.runs] == ["run-a"]
    assert (tmp_path / "library/library.db").is_file()
    assert not old.is_symlink()
    if not broken:
        assert (external / "keep.txt").read_text(encoding="utf-8") == "safe"


def test_update_library_refuses_intermediate_symlink_in_instruction_path(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "CP-0.md"
    secret.write_bytes(b"outside instruction\n")
    digest = hashlib.sha256(b"outside instruction\n").hexdigest()
    (run_dir / "instructions/sub").symlink_to(outside)
    workflow = json.loads((run_dir / "workflow.json").read_text(encoding="utf-8"))
    workflow["instructions"]["CP-0"] = {"path": "instructions/sub/CP-0.md", "sha256": digest}
    (run_dir / "workflow.json").write_text(json.dumps(workflow), encoding="utf-8")

    with pytest.raises(Refused, match="not a plain file"):
        update_library.update_library(tmp_path)


def test_handoff_zip_refuses_intermediate_symlink_in_output_source(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    outside = tmp_path / "outside-delivery"
    outside.mkdir()
    payload = b"outside handoff\n"
    (outside / "CP-0.md").write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    (run_dir / "deliveries/linked").symlink_to(outside)

    folder = tmp_path / "staging"
    folder.mkdir()
    run = {
        "folder": "run-a",
        "modules": {"CP-0": {"default": "out-0"}},
        "evidence": {
            "zip": "downloads/run-a/handoffs.zip",
            "handoffs": [
                {
                    "module": "CP-0",
                    "name": "CP-0.md",
                    "href": "downloads/run-a/CP-0.md",
                }
            ],
            "record": {"instructions": []},
        },
    }
    store = {"outputs": {"out-0": {"source": "deliveries/linked/CP-0.md", "sha256": digest}}}
    with pytest.raises(Refused, match="not a plain file"):
        update_library.handoff_zip(folder, tmp_path, run, store)


def test_update_library_preserves_prior_refusal_when_staging_cleanup_fails(
    tmp_path, monkeypatch, caplog
):
    make_run(tmp_path, "run-a")

    def failing_stage_downloads(folder: Path, workspace: Path, publication: object) -> None:
        raise Refused("original staging refusal")

    def failing_remove_folder(folder: Path) -> None:
        raise OSError(f"cannot remove {folder}")

    monkeypatch.setattr(update_library, "_stage_downloads", failing_stage_downloads)
    monkeypatch.setattr(update_library, "remove_folder", failing_remove_folder)
    with (
        caplog.at_level("WARNING", logger=update_library.__name__),
        pytest.raises(Refused, match="original staging refusal"),
    ):
        update_library.update_library(tmp_path)
    assert "Could not remove staging" in caplog.text


def test_cp8_verdicts_refuses_symlinked_runs_root_and_run_dir(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    payload = b"## Findings\n### Bottom line\nOutside CP-8\n"
    (outside / "CP-8.md").write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs/run-a").symlink_to(outside)

    store = {"outputs": {"out-8": {"source": "CP-8.md", "sha256": digest}}}
    run = {"folder": "run-a", "modules": {"CP-8": {"default": "out-8"}}}
    pack = {"modules": [], "measures": {}}

    verdicts, problem = update_library.cp8_verdicts(tmp_path, store, run, pack)
    assert verdicts is None and problem is not None

    ws2 = tmp_path / "ws2"
    ws2.mkdir()
    (ws2 / "runs").symlink_to(tmp_path / "runs")
    verdicts2, problem2 = update_library.cp8_verdicts(ws2, store, run, pack)
    assert verdicts2 is None and problem2 is not None


def test_handoff_zip_refuses_symlinked_runs_root_and_missing_workflow(tmp_path):
    run_dir = make_run(tmp_path, "run-a")
    folder = tmp_path / "staging"
    folder.mkdir()
    run = {
        "folder": "run-a",
        "modules": {},
        "evidence": {
            "zip": None,
            "handoffs": [],
            "record": {"instructions": [{"module": "CP-0", "href": "downloads/run-a/i.md"}]},
        },
    }
    (run_dir / "workflow.json").unlink()
    with pytest.raises(Refused, match="workflow.json could not be read"):
        update_library.handoff_zip(folder, tmp_path, run, {"outputs": {}})

    ws2 = tmp_path / "ws2"
    ws2.mkdir()
    (ws2 / "runs").symlink_to(tmp_path / "runs")
    with pytest.raises(Refused, match="not a plain file"):
        update_library.handoff_zip(folder, ws2, run, {"outputs": {}})
