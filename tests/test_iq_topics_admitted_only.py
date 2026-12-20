"""Synthetic regressions for admitted-only bindings (D1504: T7b-9 to T7b-13, R-72 to R-74)."""

from __future__ import annotations

import copy
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from iq_topics_helpers import (
    A1_BY_P,
    A2_BY_P,
    B1,
    FIGI1,
    FIGI2,
    FIGI9,
    P_NAMES,
    P_PUB,
    _desk,
    _desk_of,
    _library,
    _no_identifier_is_logged,  # noqa: F401  (autouse, R-66)
    _pub,
    _rr,
    _run_members,
    _wrap,
)

from deploy_workflow.credit_os import store as credit_store
from deploy_workflow.iq.inputs import RunRef
from deploy_workflow.signal import issuers as signal_issuers
from deploy_workflow.signal import store as signal_store
from react_frontend import iq_topics, market


def test_t7b_09_binding_needing_an_unadmitted_name_is_dropped_synthetic_regression() -> None:
    issuers = _library(_rr("fp", "Example P", "p"))
    # The Library, over the non-admitted run in `fn` as well, wrote these terms for `fp`.
    publication = _pub(("fp", "Example P", "id:p", ["Example P", "Example R", "p"]))
    desk = _desk_of(B1, **{"id:p": (FIGI1, ("example p", "example r", "p"))})
    got = iq_topics.members(issuers, desk, publication, None)
    assert got.status == "ready"
    assert got.by_topic == A2_BY_P
    assert got.unclassified == ()


def test_t7b_10_binding_the_admitted_runs_reproduce_is_honoured_synthetic_regression() -> None:
    issuers = _library(_rr("fp", "Example P", "p"), _rr("fp2", "Example T", "p"))
    assert list(issuers) == ["id:p"]
    terms = ["Example P", "Example T", "p"]
    publication = _pub(("fp", "Example P", "id:p", terms), ("fp2", "Example T", "id:p", terms))
    got = _run_members(issuers, publication, **{"id:p": (FIGI1, ("example p", "example t", "p"))})
    assert got.by_topic == A1_BY_P
    assert got.unclassified == ()


def test_t7b_11_unadmitted_run_changes_nothing_by_its_name_synthetic_regression() -> None:
    issuers = _library(_rr("fp", "Example P", "p"))
    state1 = P_PUB
    state2 = _pub(("fp", "Example P", "id:p", ["Example P", "Example R", "p"]))
    for publication in (state1, state2):
        got = _run_members(issuers, publication, **{"id:p": (FIGI1, P_NAMES)})
        assert got.by_topic == A1_BY_P
        assert got.unclassified == ()


def test_t7b_12_unadmitted_run_changes_nothing_by_its_id_synthetic_regression() -> None:
    issuers = _library(_rr("fp", "Example P"))
    assert list(issuers) == ["name:Example P"]
    want = {
        "industry:Industry A": ("name:Example P",),
        "sector:Sector A1": ("name:Example P",),
    }
    for key, terms in (("name:Example P", ["Example P"]), ("id:x", ["Example P", "x"])):
        publication = _pub(("fp", "Example P", key, terms))
        got = _run_members(issuers, publication, **{"name:Example P": (FIGI1, ("example p",))})
        assert got.by_topic == want
        assert got.unclassified == ()


def test_t7b_13_binding_under_a_key_no_admitted_run_holds_is_not_read_synthetic_regression() -> (
    None
):
    issuers = _library(_rr("fp", "Example P"))
    publication = _pub(("fp", "Example P", "id:x", ["Example P", "x"]))
    got = _run_members(issuers, publication, **{"id:x": (FIGI1, ("example p", "x"))})
    assert got.by_topic == {
        "industry:Industry A": ("name:Example P",),
        "sector:Sector A2": ("name:Example P",),
    }
    assert got.unclassified == ()


def _rich_publication() -> dict[str, Any]:
    def record(folder: str, key: str, terms: list[str], **more: Any) -> dict[str, Any]:
        return {
            "folder": folder,
            "issuerKey": key,
            "issuerTerms": terms,
            "issuerHeading": "Library heading",
            "revisions": [1],
        } | more

    return {
        "workspace": {
            "runs": {
                "ra": record("fa", "id:lib", ["L"], issuer="Example P"),
                "rn": record("fn", "id:lib", ["L"], issuer="Example R"),
                "rb": record("fb", "id:lib", ["L"]),
            },
            "outputs": {"x": 1},
            "handoffs": {"x": 1},
        },
        "catalogue": {
            "real": [
                {"id": "fa", "name": "Example P", "cik": "1"},
                {"id": "fn", "name": "Example R"},
                {"id": "fb", "name": "Example Q"},
            ],
            "issues": ["i"],
        },
        "models": {"x": 1},
        "preview": {"x": 1},
    }


def test_r72_the_filter_is_compared_whole_with_a_hand_written_mapping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ident = _wrap(monkeypatch, market, "issuer_identities")
    handed = _rich_publication()
    issuers = _library(_rr("fa", "Example P", "p"), _rr("fb", "Example Q", "q"))
    iq_topics.members(issuers, _desk_of(B1), handed, None)
    got = ident[0][0][0]
    assert got == {
        "workspace": {
            "runs": {
                "ra": {
                    "folder": "fa",
                    "issuer": "Example P",
                    "issuerKey": "id:p",
                    "issuerTerms": ["Example P", "p"],
                },
                "rb": {"folder": "fb", "issuerKey": "id:q", "issuerTerms": ["Example Q", "q"]},
            }
        },
        "catalogue": {
            "real": [
                {"id": "fa", "name": "Example P", "cik": "1"},
                {"id": "fb", "name": "Example Q"},
            ]
        },
    }
    assert got["catalogue"]["real"][0] is handed["catalogue"]["real"][0]
    assert got["catalogue"]["real"][1] is handed["catalogue"]["real"][2]
    # A run in no group has an issuerKey of None and issuerTerms of [].
    ident.clear()
    bare = _library(_rr("fa"))
    iq_topics.members(bare, _desk_of(B1), handed, None)
    only = ident[0][0][0]["workspace"]["runs"]
    assert only == {
        "ra": {"folder": "fa", "issuer": "Example P", "issuerKey": None, "issuerTerms": []}
    }


def test_r73_the_handed_publication_is_never_mutated(monkeypatch: pytest.MonkeyPatch) -> None:
    ident = _wrap(monkeypatch, market, "issuer_identities")
    handed = _rich_publication()
    before = copy.deepcopy(handed)
    issuers = _library(_rr("fa", "Example P", "p"), _rr("fb", "Example Q", "q"))
    desk = _desk_of(B1, **{"id:p": (FIGI1, P_NAMES)})
    assert iq_topics.members(issuers, desk, handed, None).status == "ready"
    assert handed == before
    captured = ident[0][0][0]
    assert captured is not handed
    for place in ("workspace", "catalogue"):
        assert captured[place] is not handed[place]
    assert captured["workspace"]["runs"] is not handed["workspace"]["runs"]
    assert captured["catalogue"]["real"] is not handed["catalogue"]["real"]
    for run_key, record in captured["workspace"]["runs"].items():
        assert record is not handed["workspace"]["runs"][run_key]
    iq_topics.members(issuers, None, handed, None)
    iq_topics.members(issuers, _desk(market.Snapshot(None, False)), handed, None)
    iq_topics.members(issuers, desk, None, None)
    monkeypatch.setattr(market, "issuer_identities", _boom)
    iq_topics.members(issuers, desk, handed, None)
    assert handed == before
    monkeypatch.undo()
    lost = _library(_rr("fa", "Example P", "p"), _rr("fz", "Example Z", "z"))
    iq_topics.members(lost, desk, handed, None)
    assert handed == before


def _boom(*_: Any, **__: Any) -> Any:
    raise OSError("x")


# ---- R-74: a run that is not admitted changes nothing ---
_Spec = tuple[str | None, str | None, bool]  # (recorded name, recorded id, admitted)


_FIGIS = (FIGI1, FIGI1, FIGI2, FIGI9)  # FIGI1 twice: it is the one most rows share


def _inputs_in(runs: list[RunRef]) -> dict[str, set[str]]:
    """Per key `issuer_groups` gives over `runs` (a bare folder for a run in no group), the folded
    names and terms the identities of its runs would hold, written out here, not read from IQ."""
    fields, _ = credit_store.issuer_groups({run.folder: (run.name, run.issuer_id) for run in runs})
    found: dict[str, set[str]] = {}
    for run in runs:
        key = fields[run.folder]["issuerKey"] or run.folder
        texts = [*fields[run.folder]["issuerTerms"], *([run.name] if run.name else [])]
        found.setdefault(key, set()).update(text.strip().casefold() for text in texts)
    return found


def _library_form(
    runs: list[RunRef], shown: list[RunRef], extra: list[RunRef] | None = None
) -> dict[str, Any]:
    """A publication as the publisher builds it: `issuer_groups` over `runs`, records for `shown`"""
    fields, _ = credit_store.issuer_groups({run.folder: (run.name, run.issuer_id) for run in runs})
    held = [*shown, *(extra or [])]
    return {
        "workspace": {
            "runs": {
                f"r-{run.folder}": {
                    "folder": run.folder,
                    "issuer": run.name or "",
                    "issuerKey": fields[run.folder]["issuerKey"],
                    "issuerTerms": fields[run.folder]["issuerTerms"],
                }
                for run in held
            }
        },
        "catalogue": {"real": [{"id": run.folder, "name": run.name or ""} for run in held]},
    }


@settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    specs=st.lists(
        st.tuples(
            st.sampled_from(("Example P", "Example Q", None)),
            st.sampled_from(("p", "q", None)),
            st.booleans(),
        ),
        min_size=2,
        max_size=6,
    ),
    data=st.data(),
)
def test_r74_a_run_that_is_not_admitted_changes_nothing(specs: list[_Spec], data: Any) -> None:
    runs = [_rr(f"f{n}", name, issuer_id) for n, (name, issuer_id, _) in enumerate(specs)]
    admitted = [run for run, (_, _, yes) in zip(runs, specs, strict=True) if yes]
    hidden = [run for run, (_, _, yes) in zip(runs, specs, strict=True) if not yes]
    issuers = _library(*admitted)
    # Keys and inputs from both groupings (whole library, admitted runs) and bare folders.
    options: dict[str, set[tuple[str, ...]]] = {run.folder: set() for run in runs}
    for grouping in (_inputs_in(runs), _inputs_in(admitted)):
        for key, texts in grouping.items():
            options.setdefault(key, set()).add(tuple(sorted(texts)))
    keys = sorted(options)
    chosen = data.draw(st.lists(st.sampled_from(keys), unique=True, max_size=6)) if keys else []
    bound: dict[str, tuple[str, tuple[str, ...] | None]] = {}
    for key in chosen:
        names = data.draw(st.sampled_from([None, *(2 * sorted(options[key]))]))
        bound[key] = (data.draw(st.sampled_from(_FIGIS)), names)
    desk = _desk_of(B1, **bound)
    whole = _library_form(runs, admitted)
    alone = _library_form(admitted, admitted)
    with_hidden = _library_form(runs, admitted, hidden)
    got = [iq_topics.members(issuers, desk, one, None) for one in (whole, alone, with_hidden)]
    assert got[0] == got[1] == got[2]


def test_r74_a_signal_link_under_a_key_only_the_whole_library_makes_is_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with closing(signal_store.open_db(tmp_path)) as db:
        one = signal_issuers.add_issuer(db, signal_issuers.Form("Example T"), "Example Admin")
        signal_issuers.set_library_key(db, one, "id:x")
    ident = _wrap(monkeypatch, market, "issuer_identities")
    shown, hidden = _rr("fp", "Example P"), _rr("fn", "Example P", "x")
    issuers = _library(shown)
    desk = _desk_of(B1, **{"name:Example P": (FIGI1, ("example p",))})
    want = {
        "industry:Industry A": ("name:Example P",),
        "sector:Sector A1": ("name:Example P",),
    }
    forms = (
        _library_form([shown, hidden], [shown]),
        _library_form([shown], [shown]),
        _library_form([shown, hidden], [shown], [hidden]),
    )
    for form in forms:
        got = iq_topics.members(issuers, desk, form, tmp_path)
        assert (got.by_topic, got.unclassified) == (want, ())
        identities = ident[-1][2]
        assert not [i for i in identities if i.key == "id:x"]
        assert not [i for i in identities if "Example T" in (i.name, *i.aliases)]
    assert len(ident) == 3


def test_b18_f11_members_reads_signal_db_without_writes_or_mkdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    absent = tmp_path / "absent"
    issuers = _library(_rr("fp", "Example P", "p"))
    desk_absent = _desk_of(B1, **{"id:p": (FIGI1, P_NAMES)})
    got_absent = iq_topics.members(issuers, desk_absent, P_PUB, absent)
    assert got_absent.status == "ready"
    assert not absent.exists()

    live = tmp_path / "live"
    with closing(signal_store.open_db(live)) as db:
        one = signal_issuers.add_issuer(
            db, signal_issuers.Form("Example P", ("Signal Alias",)), "Example Admin"
        )
        signal_issuers.set_library_key(db, one, "id:p")
    signal_dir = live / "signal"
    db_file = signal_dir / "signal.db"
    open_calls = _wrap(monkeypatch, signal_store, "open_db")
    desk_live = _desk_of(B1, **{"id:p": (FIGI1, ("example p", "p", "signal alias"))})
    signal_dir.chmod(0o555)
    db_file.chmod(0o444)
    try:
        got = iq_topics.members(issuers, desk_live, P_PUB, live)
    finally:
        signal_dir.chmod(0o700)
        db_file.chmod(0o600)
    assert got.by_topic == A1_BY_P
    assert open_calls and all(kwargs.get("read_only") is True for _, kwargs, _ in open_calls)
    assert not (signal_dir / "signal.db-wal").exists()
    assert not (signal_dir / "signal.db-shm").exists()


def test_b18_f11_toctou_signal_db_appearing_never_triggers_rw_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    race = tmp_path / "race"
    issuers = _library(_rr("fp", "Example P", "p"))
    desk = _desk_of(B1, **{"id:p": (FIGI1, P_NAMES)})
    real_open_db = signal_store.open_db
    real_issuer_identities = market.issuer_identities
    seen_roots: list[Path | None] = []
    open_calls = _wrap(monkeypatch, signal_store, "open_db")

    def race_issuer_identities(
        publication: Any, signal_root: Path | None, pinned: Any = ()
    ) -> tuple[market.MarketIssuer, ...]:
        seen_roots.append(signal_root)
        if not (race / "signal" / "signal.db").exists():
            with closing(real_open_db(race)) as db:
                one = signal_issuers.add_issuer(
                    db, signal_issuers.Form("Example P"), "Example Admin"
                )
                signal_issuers.set_library_key(db, one, "id:p")
        return real_issuer_identities(publication, signal_root, pinned=pinned)

    monkeypatch.setattr(market, "issuer_identities", race_issuer_identities)
    got = iq_topics.members(issuers, desk, P_PUB, race)
    assert got.status == "ready"
    assert got.by_topic == A1_BY_P
    assert seen_roots == [None]
    assert open_calls == []


def test_pre_v7_released_signal_store_returns_zero_links_without_migration(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "signal"
    folder.mkdir()
    with closing(sqlite3.connect(folder / "signal.db")) as db:
        db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.executescript(signal_store.MIGRATIONS[0] + signal_store.MIGRATIONS[1])
        db.execute("INSERT INTO meta VALUES('schema_version', '2')")
        db.commit()

    issuers = _library(_rr("fp", "Example P", "p"))
    desk = _desk_of(B1, **{"id:p": (FIGI1, P_NAMES)})
    got = iq_topics.members(issuers, desk, P_PUB, tmp_path)
    assert got.status == "ready"
    assert got.by_topic == A1_BY_P
    assert not (folder / "signal.db-wal").exists()
    assert not (folder / "signal.db-shm").exists()
    with closing(sqlite3.connect(folder / "signal.db")) as db:
        rows = db.execute("SELECT key, value FROM meta").fetchall()
    assert rows == [("schema_version", "2")]


def test_corrupt_v7_signal_store_missing_issuers_fails_closed(tmp_path: Path) -> None:
    folder = tmp_path / "signal"
    folder.mkdir()
    with closing(sqlite3.connect(folder / "signal.db")) as db:
        db.execute("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        for script in signal_store.MIGRATIONS[:7]:
            db.executescript(script)
        db.execute("INSERT INTO meta VALUES('schema_version', '7')")
        db.execute("INSERT INTO meta VALUES('schema_hash', ?)", (signal_store.scripts_hash(7),))
        db.execute("DROP TABLE issuers")
        db.commit()

    issuers = _library(_rr("fp", "Example P", "p"))
    desk = _desk_of(B1, **{"id:p": (FIGI1, P_NAMES)})
    got = iq_topics.members(issuers, desk, P_PUB, tmp_path)
    assert got.status == "unavailable"
