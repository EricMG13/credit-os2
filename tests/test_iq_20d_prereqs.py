"""HTTP regressions against frozen examples EX-20D-01 and EX-20D-02."""

from unittest.mock import Mock

import pytest
from test_iq_20a_readiness import _attach, _check, _pinned, _request, _update_run
from test_iq_20c_events_http import DECISION, B, _continue, _finish, _path, _results, _start
from test_iq_20c_typed_results import B_RUN, _change, _session, _step
from test_iq_chat_v2_http import P, _j, _poll

from deploy_workflow.iq import chat, typed_results
from proof import iq_scripted_runtime as scripted

pytest_plugins = ["test_iq_20c_events_http", "test_iq_20c_typed_results"]
SKILLS = ["earnings-quality"]
RUN = "run:run:id:iss-b:B1"


def _deps(case):
    return case.server.RequestHandlerClass._routes.iq_chat


def _sid(path):
    return path.rsplit("/", 1)[1]


def _meta(db, key):
    row = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return None if row is None else row[0]


def _edge(db, result, kind):
    return db.execute(
        "SELECT pinned_version, observed_version, review_state FROM result_source_edges "
        "WHERE result_id = ? AND depends_on_kind = ?",
        (result, kind),
    ).fetchone()


def _watch_committed_bumps(case, monkeypatch, source, expected):
    seen = set()
    bump = chat.Waiters.bump

    def record(waiters, sid):
        if sid in expected:
            with _deps(case).store.read() as db:
                edge = _edge(db, expected[sid], source.split(":", 1)[0])
                observed = _meta(db, f"source_observed:{source}")
                if observed is not None and tuple(edge)[1:] == (observed, "needs_review"):
                    seen.add(sid)
        bump(waiters, sid)

    monkeypatch.setattr(chat.Waiters, "bump", record)
    return seen


def _observe_dispatches(case, monkeypatch):
    runner = _deps(case).runner
    start = Mock(wraps=runner.start)
    monkeypatch.setattr(runner, "start", start)
    return start


def _assert_moved(db, result, source, generation):
    pinned, observed, state = _edge(db, result, source.split(":", 1)[0])
    assert observed and observed != pinned and state == "needs_review"
    assert _meta(db, f"source_observed:{source}") == observed
    assert _meta(db, f"source_generation:{source}") == generation
    return observed


@pytest.mark.parametrize(
    ("pinned", "observed", "moves"),
    [(None, None, False), ("fp-1", None, True), ("fp-1", "fp-2", False), ("fp-2", "fp-1", True)],
)
def test_first_observation_reconciles_the_effective_pin(db, pinned, observed, moves):
    matching = _step(db, _session(db).id, "W-B1", B, [("run", B_RUN, "fp-2")])
    if pinned is not None:
        prior = _step(db, _session(db).id, "W-B1", B, [("run", B_RUN, pinned)])
        db.execute(
            "UPDATE result_source_edges SET observed_version = ? WHERE result_id = ?",
            (observed, prior),
        )
    assert typed_results.observation_moved(db, "run", B_RUN, "fp-2") is moves
    if moves:
        assert _meta(db, f"source_observed:{RUN}") is None
        assert _meta(db, f"source_generation:{RUN}") is None
        assert _change(db, "run", B_RUN, "fp-2").advanced_results == (prior,)
    assert _meta(db, f"source_observed:{RUN}") == "fp-2"
    assert _meta(db, f"source_generation:{RUN}") == "1"
    assert _edge(db, matching, "run")["review_state"] == "current"


@pytest.mark.parametrize("refuse_first", [True, False])
def test_ex_20d_01a_fresh_receipt_without_continuing_old_chain(service, monkeypatch, refuse_first):
    case = service
    main, shared = _path(case), _path(case)
    _update_run(case, "B1", "b" * 64, terms_version="DOC-X1")
    for path in (main, shared):
        assert _finish(case, path, _start(case, path, [B], SKILLS), 1)["state"] == "ready"
    old, other = (_results(case, path)[0]["resultId"] for path in (main, shared))
    _update_run(case, "B1", "b" * 64, terms_version="DOC-X2")
    recovery = _start(case, main, [B], SKILLS)
    _j(
        case,
        f"POST {main}/view-first",
        {"chainId": recovery["id"], "point": "direction", "text": "Previous view."},
        201,
    )
    affected = {_sid(main): old, _sid(shared): other}
    bumped = _watch_committed_bumps(case, monkeypatch, RUN, affected)
    starts = _observe_dispatches(case, monkeypatch)
    if refuse_first:
        refusal = _continue(case, main, recovery, status=409)
        assert refusal["error"] == "view_first_required"
        assert refusal["message"] == "Fresh human decision required after source change."
        assert refusal["chain"] == recovery
        assert len(_j(case, f"GET {main}")["messages"]) == 2
        starts.assert_not_called()
        assert bumped == affected.keys()
        for path in (main, shared):
            row = _results(case, path)[0]
            assert (row["reviewState"], row["requiresFreshDecision"]) == ("needs_review", True)
        with _deps(case).store.read() as db:
            _assert_moved(db, old, RUN, "2")

    sent = _continue(case, main, recovery, body={"viewFirst": DECISION})
    assert (sent["status"], sent["stepIdx"], sent["chain"]["steps"][0]["topicKey"]) == (
        "running",
        0,
        B,
    )
    starts.assert_called_once_with(_sid(main), sent["messageId"])
    assert bumped == affected.keys()
    _poll(case, main, 4)
    previous, fresh = _results(case, main)
    assert previous["resultId"] == old and previous["reviewState"] == "needs_review"
    assert not previous["requiresFreshDecision"] and fresh["reviewState"] == "current"
    assert _results(case, shared)[0]["requiresFreshDecision"]
    with _deps(case).store.read() as db:
        fp = _assert_moved(db, old, RUN, "2")
        assert _meta(db, f"fresh_decision:{_sid(main)}:{B}:{fp}") is not None


def test_ex_20d_01b_first_observation_reconciles_existing_pins(service, monkeypatch):
    case = service
    prior, new = _path(case), _path(case)
    _update_run(case, "B1", "b" * 64, terms_version="DOC-X1")
    _finish(case, prior, _start(case, prior, [B], SKILLS), 1)
    old = _results(case, prior)[0]["resultId"]
    # Model a stored result that predates the run observation metadata.
    store = _deps(case).store
    with store.write() as db:
        db.execute(
            "DELETE FROM meta WHERE key IN (?, ?)",
            (f"source_observed:{RUN}", f"source_generation:{RUN}"),
        )
        assert _edge(db, old, "run")["observed_version"] is None
    _update_run(case, "B1", "b" * 64, terms_version="DOC-X2")
    bumped = _watch_committed_bumps(case, monkeypatch, RUN, {_sid(prior): old})
    chain = _start(case, new, [B], SKILLS)
    assert _continue(case, new, chain, body={"viewFirst": DECISION})["status"] == "running"
    assert bumped == {_sid(prior)}
    row = _results(case, prior)[0]
    assert (row["reviewState"], row["requiresFreshDecision"]) == ("needs_review", True)
    with store.read() as db:
        _assert_moved(db, old, RUN, "1")
    _poll(case, new, 2)


def test_ex_20d_01c_pending_run_decision_does_not_mask_file_drift(service, monkeypatch):
    case = service
    path = _path(case)
    _update_run(case, "B1", "b" * 64, terms_version="DOC-X1")
    chain = _finish(case, path, _start(case, path, [B], SKILLS), 1)
    result = _results(case, path)[0]["resultId"]
    _update_run(case, "B1", "b" * 64, terms_version="DOC-X2")
    assert _continue(case, path, chain, status=409)["error"] == "readiness_stale"
    assert _results(case, path)[0]["requiresFreshDecision"]
    assert _results(case, path)[0]["resultVersion"] == 2

    sid = _sid(path)
    _attach(case, sid, _j(case, f"GET {path}")["rev"], "public")
    recovery = _start(case, path, [B], SKILLS)
    store = _deps(case).store
    with store.read() as db:
        assert _edge(db, result, "file")["review_state"] == "current"
    source = f"file:session_files:{sid}"
    bumped = _watch_committed_bumps(case, monkeypatch, source, {sid: result})
    starts = _observe_dispatches(case, monkeypatch)
    assert _continue(case, path, recovery, status=409)["error"] == "view_first_required"
    starts.assert_not_called()
    assert len(_j(case, f"GET {path}")["messages"]) == 2
    assert bumped == {sid}
    row = _results(case, path)[0]
    assert (row["reviewState"], row["requiresFreshDecision"], row["resultVersion"]) == (
        "needs_review",
        True,
        3,
    )
    with store.read() as db:
        _assert_moved(db, result, RUN, "2")
        _assert_moved(db, result, source, "2")


def test_ex_20d_02_running_variant_replay_excludes_idle_variant(v2_service):
    case = v2_service(False)
    script = scripted.Script([scripted.TurnStart("t"), scripted.Barrier("held-step")])
    case.serve(iq_client_factory=scripted.factory(lambda _: script))
    path = _pinned(case, "DOC-X1")
    requests = []
    for query, outcome in (({}, "use_run"), ({"period": "2026Q4"}, "use_run_with_gap")):
        receipt = _check(case, path, P, **query)
        assert receipt["outcome"] == outcome
        requests.append(
            _request("earnings-refresh") | {"readinessReceiptId": receipt["readinessReceiptId"]}
        )
    endpoint = f"POST {path}/chains"
    active, idle = (_j(case, endpoint, req, 201) for req in requests)
    assert _j(case, endpoint, requests[1]) == idle
    body = {"viewFirst": DECISION | {"what_would_change": "New earnings"}}
    sent = _continue(case, path, active, body=body)
    assert sent["status"] == "running" and sent["stepIdx"] == 0
    assert _j(case, endpoint, requests[1], 409)["error"] == "readiness_stale"
    assert _j(case, endpoint, requests[0]) == sent["chain"]
    assert idle in _j(case, f"GET {path}/chains")["chains"]
