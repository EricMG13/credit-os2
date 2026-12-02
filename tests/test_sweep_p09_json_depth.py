"""Too-deep JSON in run files is named unreadable, never a RecursionError."""

from deploy_workflow import library_index
from deploy_workflow.credit_os_chips import read_pages

DEEP = b"[" * 100_000 + b"]" * 100_000


def test_read_pages_names_deep_json_unreadable() -> None:
    pages, reason = read_pages(b'{"page": 1, "text": ' + DEEP + b"}\n")
    assert pages == {}
    assert reason is not None
    assert reason.startswith("source text unreadable: RecursionError")


def test_pack_of_names_deep_pack_not_valid_json(tmp_path, monkeypatch) -> None:
    import sys

    sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
    from library_fixtures import make_run, method, with_changes

    from deploy_workflow import update_library

    monkeypatch.setattr(library_index, "current_method", lambda: method())
    make_run(tmp_path, "run-a")
    with_changes(make_run(tmp_path, "run-b"), pack=DEEP)
    library = update_library.update_library(tmp_path)
    assert [r["id"] for r in library.runs] == ["run-a", "run-b"]
    record = {r["id"]: r for r in library.runs}["run-b"]
    pack, problem = update_library.pack_of(tmp_path, record, library.deliveries["run-b"])
    assert pack is None
    assert problem == f"{record['changes']['pack']['path']} is not valid JSON"
