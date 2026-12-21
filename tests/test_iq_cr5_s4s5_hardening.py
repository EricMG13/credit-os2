"""Causal regression tests for CR5-01, CR5-02, and CR5-05."""

import errno
import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import cast

import pytest

from deploy_workflow.iq import alerts, monitors, plugins, third_party, values
from deploy_workflow.iq.alerts_schema import create_tables
from deploy_workflow.iq.feeds import Feed, Obligation, Observation, ReadFailed, ReadOk, SeriesId

LIVE = frozenset({"recorded_feed"})
SERIES_P = SeriesId("recorded_feed", "Example P", "leverage", "x", None)
SERIES_Q = SeriesId("recorded_feed", "Example Q", "coverage", "x", None)


def _at(day_num: int, hour: int = 9, second: int = 0) -> datetime:
    return datetime(2026, 12, day_num, hour, second=second, tzinfo=UTC)


def _day(day_num: int) -> date:
    return date(2026, 12, day_num)


class _DailySchedule:
    def next_obligation(
        self, last_data_date: date | None, set_at: datetime, last_success_at: datetime | None
    ) -> Obligation:
        del last_success_at
        if last_data_date is not None:
            due = last_data_date + timedelta(days=1)
            return Obligation(due, datetime.combine(due, time(18, tzinfo=UTC)))
        first = datetime.combine(set_at.date(), time(18, tzinfo=UTC))
        if first <= set_at:
            first += timedelta(days=1)
        return Obligation(first.date(), first)


class _StalePolicy:
    def is_stale(self, view: object) -> bool:
        return getattr(view, "freshness", None) in {"overdue", "read_failed"}


def _dated_feed() -> Feed:
    return Feed("recorded_feed", "Recorded feed", "dated", _DailySchedule(), _StalePolicy())


@contextmanager
def _write(db: sqlite3.Connection) -> Iterator[None]:
    db.execute("BEGIN IMMEDIATE")
    with db:
        yield


def _open_db(tmp_path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(tmp_path / "alerts.sqlite", timeout=10, isolation_level=None)
    db.execute("PRAGMA foreign_keys = ON")
    with _write(db):
        create_tables(db)
    return db


def _snapshot(db: sqlite3.Connection) -> tuple[list[tuple[object, ...]], ...]:
    return (
        db.execute("SELECT * FROM monitors ORDER BY id").fetchall(),
        db.execute("SELECT * FROM monitor_state ORDER BY monitor_id").fetchall(),
        db.execute("SELECT * FROM observations ORDER BY id").fetchall(),
        db.execute("SELECT * FROM alerts ORDER BY id").fetchall(),
        db.execute("SELECT * FROM receipts ORDER BY id").fetchall(),
    )


def _new_mon(owner: int, issuer: str, series: SeriesId, threshold: str) -> alerts.NewMonitor:
    return alerts.NewMonitor(owner, 12, 23, 3, issuer, "s1", series, "above", threshold)


def _eval_in_tx(
    db: sqlite3.Connection,
    monitor: monitors.Monitor,
    reading: ReadOk | ReadFailed,
    now: datetime,
) -> monitors.Evaluation:
    return monitors.evaluate(
        monitor,
        alerts.state_of(db, monitor.id),
        alerts.known_values(db, monitor.id),
        reading,
        _dated_feed(),
        now,
        live=LIVE,
    )


def test_cr5_01_empty_recorded_cross_monitor_evaluation_refused(tmp_path: Path) -> None:
    t0 = _at(14, 8)
    late = _at(15, 18, 1)
    with closing(_open_db(tmp_path)) as db:
        with _write(db):
            mon_q, _ = alerts.add_monitor(
                db,
                _new_mon(1, "id:q", SERIES_Q, "50.0"),
                _dated_feed(),
                ReadOk((Observation(SERIES_Q, _day(14), "42.75"),), t0),
                now=t0,
                live=LIVE,
            )
            mon_p, _ = alerts.add_monitor(
                db,
                _new_mon(1, "id:p", SERIES_P, "5.0"),
                _dated_feed(),
                ReadOk((Observation(SERIES_P, _day(14), "4.0"),), t0),
                now=t0,
                live=LIVE,
            )
            db.execute(
                """
                INSERT INTO covers (owner_id, cover_id, topic_ids, issuer_keys, starts, ends,
                                    set_by, set_at, state, rev)
                VALUES (1, 2, '[1]', '["id:p"]', ?, ?, 1, ?, 'active', 1)
                """,
                (_at(14, 0).isoformat(), _at(21, 0).isoformat(), _at(12, 0).isoformat()),
            )
        with _write(db):
            q_eval = _eval_in_tx(db, mon_q, ReadFailed("source_error", late), late)
        assert q_eval.recorded == ()
        assert q_eval.alerts[0].last_value == "42.75"
        before = _snapshot(db)
        with pytest.raises(values.InvalidValue) as refused, _write(db):
            alerts.record_evaluation(db, mon_p.id, 0, q_eval)
        assert refused.value.field == "monitor"
        with pytest.raises(values.InvalidValue) as repro_b, _write(db):
            alerts.record_evaluation(
                db, mon_p.id, 0, monitors.Evaluation(q_eval.alerts, q_eval.state, q_eval.recorded)
            )
        assert repro_b.value.field == "monitor"
        known_p = alerts.known_values(db, mon_p.id)
        fail, feed = ReadFailed("source_error", late), _dated_feed()
        for bad_state in (alerts.state_of(db, mon_q.id), q_eval.state):
            with pytest.raises(values.InvalidValue) as repro_a:
                monitors.evaluate(mon_p, bad_state, known_p, fail, feed, late, live=LIVE)
            assert repro_a.value.field == "monitor"
        assert _snapshot(db) == before
        assert alerts.state_of(db, mon_p.id).last_value == "4.0"


def test_cr5_01_same_series_different_threshold_evaluation_refused(tmp_path: Path) -> None:
    t0 = _at(14, 8)
    t1 = _at(15, 9)
    with closing(_open_db(tmp_path)) as db:
        with _write(db):
            mon_low, _ = alerts.add_monitor(
                db,
                _new_mon(1, "id:p", SERIES_P, "5.0"),
                _dated_feed(),
                ReadOk((Observation(SERIES_P, _day(14), "4.0"),), t0),
                now=t0,
                live=LIVE,
            )
            mon_high, _ = alerts.add_monitor(
                db,
                _new_mon(1, "id:p", SERIES_P, "50.0"),
                _dated_feed(),
                ReadOk((Observation(SERIES_P, _day(14), "4.0"),), t0),
                now=t0,
                live=LIVE,
            )
        with _write(db):
            low_eval = _eval_in_tx(
                db, mon_low, ReadOk((Observation(SERIES_P, _day(15), "10.0"),), t1), t1
            )
        assert [a.kind for a in low_eval.alerts] == ["crossed"]
        before = _snapshot(db)
        with pytest.raises(values.InvalidValue) as refused, _write(db):
            alerts.record_evaluation(db, mon_high.id, 0, low_eval)
        assert refused.value.field == "monitor"
        assert _snapshot(db) == before


def test_cr5_01_cross_series_still_raises_observations_first(tmp_path: Path) -> None:
    t0 = _at(14, 8)
    t1 = _at(14, 9)
    with closing(_open_db(tmp_path)) as db:
        with _write(db):
            mon_p, _ = alerts.add_monitor(
                db,
                _new_mon(1, "id:p", SERIES_P, "5.0"),
                _dated_feed(),
                ReadOk((), t0),
                now=t0,
                live=LIVE,
            )
            mon_q, _ = alerts.add_monitor(
                db,
                _new_mon(1, "id:q", SERIES_Q, "5.0"),
                _dated_feed(),
                ReadOk((), t0),
                now=t0,
                live=LIVE,
            )
        with _write(db):
            p_eval = _eval_in_tx(
                db, mon_p, ReadOk((Observation(SERIES_P, _day(14), "6.0"),), t1), t1
            )
        before = _snapshot(db)
        with pytest.raises(values.InvalidValue) as refused, _write(db):
            alerts.record_evaluation(db, mon_q.id, 0, p_eval)
        assert refused.value.field == "observations"
        assert _snapshot(db) == before


@pytest.mark.parametrize("bad_id", [False, True, 0, -1, 2**63, "1"])
def test_cr5_01_invalid_evaluation_monitor_id_refused_and_three_arg_kept(
    tmp_path: Path, bad_id: object
) -> None:
    t0 = _at(14, 8)
    with closing(_open_db(tmp_path)) as db:
        with _write(db):
            mon_p, _ = alerts.add_monitor(
                db,
                _new_mon(1, "id:p", SERIES_P, "5.0"),
                _dated_feed(),
                ReadOk((), t0),
                now=t0,
                live=LIVE,
            )
            state = alerts.state_of(db, mon_p.id)
        three_arg = monitors.Evaluation((), state, ())
        assert three_arg.monitor_id is None
        with _write(db):
            assert alerts.record_evaluation(db, mon_p.id, 0, three_arg) == ()
        unbound = monitors.Evaluation((), monitors.MonitorState(1, *(None,) * 9), ())
        with pytest.raises(values.InvalidValue) as unbound_err, _write(db):
            alerts.record_evaluation(db, mon_p.id, 1, unbound)
        assert unbound_err.value.field == "monitor"
        mismatched = monitors.Evaluation(
            (),
            replace(state, rev=1, monitor_id=mon_p.id + 1),
            (),
            mon_p.id,
        )
        with pytest.raises(values.InvalidValue) as mismatch_err, _write(db):
            alerts.record_evaluation(db, mon_p.id, 1, mismatched)
        assert mismatch_err.value.field == "monitor"
        bad_eval = monitors.Evaluation((), alerts.state_of(db, mon_p.id), (), cast(int, bad_id))
        with pytest.raises(values.InvalidValue) as refused, _write(db):
            alerts.record_evaluation(db, mon_p.id, 1, bad_eval)
        assert refused.value.field == "monitor_id"
        bad_mon, ok, feed = replace(mon_p, id=cast(int, bad_id)), ReadOk((), t0), _dated_feed()
        forged_state = replace(state)
        object.__setattr__(forged_state, "monitor_id", bad_id)
        for call_fn in (
            lambda: monitors.evaluate(bad_mon, state, {}, ok, feed, t0, live=LIVE),
            lambda: replace(state, monitor_id=cast(int, bad_id)),
            lambda: monitors.evaluate(mon_p, forged_state, {}, ok, feed, t0, live=LIVE),
        ):
            with pytest.raises(values.InvalidValue) as err:
                call_fn()
            assert err.value.field == "monitor_id"
        with pytest.raises(values.InvalidValue) as rec_state_err, _write(db):
            alerts.record_evaluation(db, mon_p.id, 1, monitors.Evaluation((), forged_state, ()))
        assert rec_state_err.value.field == "monitor_id"


def test_cr5_02_delayed_reading_older_than_last_attempt_is_refused() -> None:
    feed = _dated_feed()
    mon = monitors.Monitor(
        1, 1, 2, 3, 1, "id:p", "s1", SERIES_P, "above", "5.0", _at(14, 8), "active", 1
    )
    state = monitors.initial_state(mon, feed)
    known: dict[date, str] = {}

    first = monitors.evaluate(
        mon,
        state,
        known,
        ReadOk((Observation(SERIES_P, _day(14), "4.0"),), _at(14, 9)),
        feed,
        _at(14, 9),
        live=LIVE,
    )
    known.update((p.as_of, p.value) for p in first.recorded)
    second = monitors.evaluate(
        mon,
        first.state,
        known,
        ReadOk((Observation(SERIES_P, _day(15), "6.0"),), _at(14, 11)),
        feed,
        _at(14, 11),
        live=LIVE,
    )
    known.update((p.as_of, p.value) for p in second.recorded)

    with pytest.raises(values.InvalidValue) as ok_err:
        monitors.evaluate(
            mon,
            second.state,
            known,
            ReadOk((Observation(SERIES_P, _day(15), "4.0"),), _at(14, 10)),
            feed,
            _at(14, 12),
            live=LIVE,
        )
    assert ok_err.value.field == "reading"

    with pytest.raises(values.InvalidValue) as fail_err:
        monitors.evaluate(
            mon,
            second.state,
            known,
            ReadFailed("source_error", _at(14, 10)),
            feed,
            _at(14, 12),
            live=LIVE,
        )
    assert fail_err.value.field == "reading"


def test_cr5_02_equal_timestamp_reading_is_preserved() -> None:
    feed = _dated_feed()
    mon = monitors.Monitor(
        1, 1, 2, 3, 1, "id:p", "s1", SERIES_P, "above", "5.0", _at(14, 8), "active", 1
    )
    state = monitors.initial_state(mon, feed)
    first = monitors.evaluate(
        mon,
        state,
        {},
        ReadOk((Observation(SERIES_P, _day(14), "4.0"),), _at(15, 9)),
        feed,
        _at(15, 9),
        live=LIVE,
    )
    known = {p.as_of: p.value for p in first.recorded}
    split = monitors.evaluate(
        mon,
        first.state,
        known,
        ReadOk((Observation(SERIES_P, _day(15), "4.2"),), _at(15, 9)),
        feed,
        _at(15, 9),
        live=LIVE,
    )
    assert split.state.last_data_date == _day(15)
    assert split.state.last_value == "4.2"
    same_fail = monitors.evaluate(
        mon,
        split.state,
        known,
        ReadFailed("source_error", _at(15, 9)),
        feed,
        _at(15, 9),
        live=LIVE,
    )
    assert same_fail.state.last_attempt_failed == "source_error"


def _write_overlong_register(folder: Path, filename: str) -> dict[str, tuple[str, str]]:
    text = b"sample text\n"
    notice = b"sample notice\n"
    (folder / "notice.txt").write_bytes(notice)
    text_hash = hashlib.sha256(text).hexdigest()
    notice_hash = hashlib.sha256(notice).hexdigest()
    entry = {
        "id": "reference",
        "file": filename,
        "sha256": text_hash,
        "licence": "Apache-2.0",
        "origin": "https://example.invalid/ref",
        "upstream_revision": "v1",
        "notice_file": "notice.txt",
        "notice_sha256": notice_hash,
        "changes": "None.",
        "approved_by": "D-test",
        "approved_on": "2026-12-17",
    }
    (folder / "register.json").write_text(json.dumps({"entries": [entry]}), encoding="utf-8")
    return {"D-test": (text_hash, notice_hash)}


def test_cr5_05_overlong_register_path_is_refused(tmp_path: Path) -> None:
    folder = tmp_path / "third_party"
    folder.mkdir()
    approvals = _write_overlong_register(folder, "a" * 300 + ".md")
    with pytest.raises(third_party.RegisterRefused) as refused:
        third_party.load(folder, approvals=approvals)
    assert refused.value.code == "path"
    assert refused.value.entry == "reference"

    skills = tmp_path / "skills"
    skill_file = skills / "demo/s1/a.md"
    skill_file.parent.mkdir(parents=True)
    skill_file.write_bytes(b"skill\n")
    sources = plugins.Sources(tmp_path / "repo", skills, folder, approvals)
    plugin = plugins.Plugin("demo", "Demo", (plugins.MethodSkill("s1", None, ("reference",)),))
    state = plugins.resolve(plugin, (), sources)
    assert state.available is False
    assert state.skills[0].withheld == "register_refused"


def test_cr5_05_unexpected_oserror_in_path_info_is_reraised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "third_party"
    folder.mkdir()
    approvals = _write_overlong_register(folder, "ref.md")
    (folder / "ref.md").write_bytes(b"sample text\n")

    def boom(self: Path) -> object:
        raise PermissionError(errno.EACCES, "Permission denied", str(self))

    monkeypatch.setattr(Path, "lstat", boom)
    with pytest.raises(PermissionError):
        third_party.load(folder, approvals=approvals)
