"""Frozen K14 examples through chain admission, dispatch, and settlement."""

import asyncio
import json
from contextlib import closing
from decimal import Decimal
from types import SimpleNamespace

import pytest
from test_iq_20c_events_http import (
    A,
    B,
    C,
    D,
    E,
    F,
    _add_unlinked,
    _continue,
    _finish,
    _path,
    _results,
    _set_authority,
)
from test_iq_30a_cohort_compare import DESK_REDACTION_CASES, FX6_FORBIDDEN_TOKENS, UNAVAILABLE
from test_iq_chat_v2_http import NOW, _j, _poll, _receipts

from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.iq import chains, chat, memory, runner, turn_prepare, typed_results
from deploy_workflow.iq import chains_plan as cp
from deploy_workflow.iq import cohort_compare as cc
from proof import iq_scripted_runtime as sdk
from react_frontend import iq_chat_v2

pytest_plugins = ["test_iq_20c_events_http"]
MEMBERS = (A, B, C)
SKILLS = ("earnings-quality", "liquidity", "compare-issuers")
ORDER = "Assess Ash, Birch, Cedar."
ORDERING = {"order_of_names": ORDER}
DESK_PHRASES = (
    "Peer 3Y DM: 417.25; Peer Basis = 412.50 | DM vs Peer: +61.53\n"
    "RV Signal: CHEAP. host order: D, A, F, B, E, C; desk rank: 1. Keep this evidence.\n"
    "_CHEAP_ RV_CHEAP"
)
DESK_OUTPUT_TOKENS = (
    *FX6_FORBIDDEN_TOKENS,
    "417.25",
    "412.50",
    "137.46",
    "desk rank",
    "_CHEAP_",
    "RV_CHEAP",
)
CLEAN_PARENT_ANSWERS = ("Liquidity: USD 120m.\nCash is available.", "Leverage is 4.5x.")


def _assert_no_desk_text(text):
    for token in DESK_OUTPUT_TOKENS:
        assert token.casefold() not in text.casefold(), token
    assert cc.contains_desk_text(text) is False


def _set_joint_parent_answers(case, chain, contaminated):
    with _deps(case).store.write() as db:
        db.executemany(
            "UPDATE typed_results SET payload_json = json_set(payload_json, '$.body', ?) "
            "WHERE chain_id = ? AND step_id = ?",
            (
                (answer, chain["id"], f"step-{idx}")
                for idx, answer in enumerate((contaminated, *CLEAN_PARENT_ANSWERS), start=3)
            ),
        )


def _assert_quarantined_parent_answers(payload):
    assert [(parent["stepId"], parent["answer"]) for parent in payload["parentResults"]] == [
        ("step-3", "[redacted]"),
        ("step-4", CLEAN_PARENT_ANSWERS[0]),
        ("step-5", CLEAN_PARENT_ANSWERS[1]),
    ]


def _deps(case):
    return case.server.RequestHandlerClass._routes.iq_chat


def _rows(case, sql, *values):
    with _deps(case).store.read() as db:
        return [tuple(row) for row in db.execute(sql, values)]


def _started(case, *, count=6, mode="guided"):
    path = _path(case)
    body = {"mode": mode, "skills": list(SKILLS), "topics": list(MEMBERS)}
    body |= _receipts(case, path, *MEMBERS)
    chain = _j(case, f"POST {path}/chains", body, 201)
    return path, _finish(case, path, chain, count) if count else chain


def _chain(case, path, chain):
    return next(ch for ch in _j(case, f"GET {path}/chains")["chains"] if ch["id"] == chain["id"])


def _order(case, path, chain, text=ORDER, subject=cc.JOINT_SUBJECT):
    return _j(
        case,
        f"POST {path}/view-first",
        {
            "point": "order_of_names",
            "text": text,
            "chainId": chain["id"],
            "subjectKey": subject,
        },
        201,
    )["id"]


def _attempt_key(kind, chain, mid):
    return f"chain_joint_{kind}:{chain['id']}:6:{mid}"


def _attempt(case, kind, chain, mid):
    [(encoded,)] = _rows(
        case, "SELECT value FROM meta WHERE key = ?", _attempt_key(kind, chain, mid)
    )
    return json.loads(encoded)


def _assert_attempt_pins_removed(case, chain, mid):
    for kind in ("parents", "order"):
        key = _attempt_key(kind, chain, mid)
        assert _rows(case, "SELECT 1 FROM meta WHERE key = ?", key) == []


def _hold_count(case):
    return _rows(case, "SELECT count(*) FROM holds")[0][0]


@pytest.mark.parametrize("mode", ["auto", "guided", "grill"])
@pytest.mark.parametrize("width", [2, 3])
def test_canonical_expansion_in_all_modes(mode, width):
    topics = MEMBERS[:width][::-1]
    spec = cp.ChainSpec(SKILLS, topics, mode, Decimal(1), Decimal(50))
    plan = cp.plan_chain(spec)
    implied = cp.plan_chain(
        cp.ChainSpec(SKILLS[:-1], topics, mode, Decimal(1), Decimal(50), include_cohort_step=True)
    )
    assert plan == implied
    assert len(plan.steps) == 2 * width + 1
    assert [(s.skill_id, s.topic_key) for s in plan.steps[:-1]] == [
        (skill, issuer) for skill in SKILLS[:-1] for issuer in MEMBERS[:width]
    ]
    joint = plan.steps[-1]
    assert (joint.skill_id, joint.topic_key, joint.depends_on, joint.required_points) == (
        "compare-issuers",
        None,
        tuple(range(width, 2 * width)),
        ("order_of_names",),
    )
    assert cp._validate_plan(plan) == plan.steps
    changed = (
        (*plan.steps[:-1], joint._replace(depends_on=(width,))),
        (*plan.steps[:-1], joint._replace(required_points=("direction",))),
        (*plan.steps[:-1], joint._replace(skill_id="frame-question")),
        (
            *plan.steps[:-2],
            joint._replace(idx=2 * width - 1, depends_on=(0,)),
            plan.steps[-2]._replace(idx=2 * width),
        ),
        (*plan.steps[:-1], joint._replace(idx=2 * width - 1), joint),
    )
    for steps in changed:
        key = cp._plan_key(steps, plan.mode, plan.thesis_version_id, plan.evidence_outcome)
        with pytest.raises((TypeError, ValueError)):
            cp._validate_plan(plan._replace(steps=steps, plan_key=key))
    with pytest.raises(ValueError, match="plan key"):
        cp._validate_plan(plan._replace(plan_key="0" * 64))


@pytest.mark.parametrize("flag_form", [False, True])
def test_http_activation_requires_readiness_even_for_frame_question(service, flag_form):
    path = _path(service)
    body = {"skills": ["frame-question"], "topics": [A, B], "mode": "guided"}
    if flag_form:
        body["includeCohortStep"] = True
    else:
        body["skills"].append("compare-issuers")
    for suffix in ("chains/plan", "chains"):
        _j(service, f"POST {path}/{suffix}", body, 409)
    body.update(_receipts(service, path, A, B))
    plan = _j(service, f"POST {path}/chains/plan", body)
    chain = _j(service, f"POST {path}/chains", body, 201)
    assert [(s["topicKey"], s["dependsOn"]) for s in plan["steps"]] == [
        (A, []),
        (B, []),
        (None, [0, 1]),
    ]
    assert chain["planKey"] == plan["planKey"]
    assert _rows(
        service, "SELECT value FROM meta WHERE key=?", f"chain_cohort_members:{chain['id']}"
    ) == [(json.dumps([A, B]),)]


def test_http_rejects_single_duplicate_alias_and_admitted_watchlist_topics(service, tmp_path):
    path = _path(service)
    owner = service.sessions["admin"][0]
    watch = WatchlistStore(service.folder).create(
        owner,
        {"name": "Core", "kind": "issuers", "items": ["Ash"]},
        now=NOW,
    )
    watch_key = f"watchlist:{watch['id']}"
    assert watch_key in {item["key"] for item in _j(service, "GET /topics")["watchlists"]}
    for topics in ([A], [A, A], [A, "name:Ash", B], [A, watch_key]):
        body = {"skills": list(SKILLS), "topics": topics, "mode": "guided"}
        for suffix in ("chains/plan", "chains"):
            _j(service, f"POST {path}/{suffix}", body, 400)
    _j(
        service,
        f"POST {path}/chains/plan",
        {"skills": ["compare-issuers"], "topics": [A], "mode": "guided"},
        400,
    )
    unlinked = _add_unlinked(service, tmp_path)
    assert unlinked in {item["key"] for item in _j(service, "GET /topics")["issuers"]}
    for unknown in (unlinked, "id:absent"):
        body = {"skills": list(SKILLS), "topics": [A, unknown], "mode": "guided"}
        for suffix in ("chains/plan", "chains"):
            assert _j(service, f"POST {path}/{suffix}", body, 404) == UNAVAILABLE


@pytest.mark.parametrize(
    "contaminated",
    [
        "Rank by DM vs Peer: D, A, F",
        "_CHEAP_",
        "RV_CHEAP",
        "391.83",
        "+47.29",
        "Legacy list Q",
        "Sector and rating",
    ],
)
def test_joint_waits_for_its_own_order_and_refuses_contamination(service, contaminated):
    path, chain = _started(service)
    assert chain["state"] != "ready"
    assert len(_results(service, path)) == 6
    assert chain["steps"][6]["messageId"] is None
    _order(service, path, chain, subject=A)
    paused = _continue(service, path, chain, status=409)
    assert paused["error"] == "view_first_required"
    assert paused["topicKey"] == "cohort:W-J"
    before = _hold_count(service)
    messages_sql = "SELECT id FROM messages WHERE session_id = ? ORDER BY seq"
    messages = _rows(service, messages_sql, chain["sessionId"])
    _continue(
        service,
        path,
        paused["chain"],
        body={
            "viewFirst": {
                "order_of_names": contaminated,
            }
        },
        status=400,
    )
    assert _hold_count(service) == before
    assert _rows(service, messages_sql, chain["sessionId"]) == messages
    assert _chain(service, path, chain)["steps"][6]["messageId"] is None
    assert len(_results(service, path)) == 6


def _parent_requests(case, path):
    return [
        {key: row[key] for key in ("resultId", "resultVersion")}
        for row in _results(case, path)[3:6]
    ]


@pytest.mark.parametrize("issue", ["wrong", "version", "missing", "duplicate"])
def test_joint_rejects_each_mismatched_expected_parent_list(service, issue):
    path, chain = _started(service)
    parents = _parent_requests(service, path)
    if issue == "wrong":
        parents[1]["resultId"] = "bad"
    elif issue == "version":
        parents[1]["resultVersion"] += 1
    elif issue == "missing":
        parents.pop(1)
    else:
        parents[1] = parents[0]
    before = _hold_count(service)
    _continue(
        service, path, chain, body={"viewFirst": ORDERING, "expectedParents": parents}, status=409
    )
    assert _hold_count(service) == before
    assert _chain(service, path, chain)["steps"][6]["messageId"] is None


def _replace_parent_with_duplicate(case, chain):
    cid = chain["id"]
    with _deps(case).store.write() as db:
        db.execute(
            """UPDATE typed_results SET step_id = 'step-3', message_id = (
                   SELECT message_id FROM iq_chain_steps WHERE chain_id = :cid AND idx = 3
               )
               WHERE chain_id = :cid AND step_id = 'step-4'""",
            {"cid": cid},
        )


def test_joint_rejects_duplicate_dependency_without_expected_parents(service):
    path, chain = _started(service)
    _replace_parent_with_duplicate(service, chain)
    before = _hold_count(service)
    _continue(service, path, chain, body={"viewFirst": ORDERING}, status=409)
    assert _hold_count(service) == before
    assert _chain(service, path, chain)["steps"][6]["messageId"] is None


def _hold_joint(case, path, chain, monkeypatch, **body):
    with monkeypatch.context() as pause:
        pause.setattr(_deps(case).runner, "start", lambda *_: None)
        return _continue(case, path, chain, body={"viewFirst": ORDERING, **body})


def _begin(case, mid):
    with _deps(case).store.write() as db:
        generation = chat.acquire_generation(db, mid)
        assert generation is not None and chat.begin_send(db, mid, generation, 8, now=NOW)
        chat.append_text(db, mid, "Joint answer. DM vs Peer +61.53.", now=NOW)


def _settle(case, path, mid, state="complete"):
    return _deps(case).runner._last_act(mid, path.rsplit("/", 1)[-1], runner._End(state))


@pytest.mark.parametrize("corruption", ["duplicate", "swapped", "source_metadata"])
def test_joint_corrupt_parent_pins_commit_turn_once(service, monkeypatch, corruption):
    path, chain = _started(service)
    mid = _hold_joint(service, path, chain, monkeypatch)["messageId"]
    parents = _attempt(service, "parents", chain, mid)
    if corruption == "duplicate":
        parents[1] = parents[0]
    elif corruption == "swapped":
        parents[0][2], parents[1][2] = parents[1][2], parents[0][2]
    key = _attempt_key("parents", chain, mid)
    value = json.dumps(parents)
    if corruption == "source_metadata":
        key, value = f"typed_result_step_start:{mid}", "[]"
    with _deps(service).store.write() as db:
        updated = db.execute(
            "UPDATE meta SET value = ? WHERE key = ?",
            (value, key),
        )
        assert updated.rowcount == 1
    _begin(service, mid)
    assert _settle(service, path, mid) == "complete"
    assert _settle(service, path, mid) is None
    _assert_attempt_pins_removed(service, chain, mid)
    assert _rows(service, "SELECT id FROM typed_results WHERE message_id = ?", mid) == []
    settled = _chain(service, path, chain)
    assert (settled["state"], settled["steps"][6]["state"], settled["steps"][6]["cause"]) == (
        "failed",
        "failed",
        "invalid_parent_pins",
    )
    assert _rows(service, "SELECT state FROM messages WHERE id = ?", mid) == [("complete",)]


def _drift(case, chain):
    with _deps(case).store.write() as db:
        db.execute(
            "UPDATE result_source_edges SET depends_on_kind = 'document', "
            "depends_on_key = 'only-parent' WHERE result_id = ("
            "SELECT id FROM typed_results WHERE chain_id = ? AND step_id = 'step-4') "
            "AND depends_on_kind = 'run'",
            (chain["id"],),
        )
        typed_results.propagate_source_change(
            db,
            source_kind="document",
            source_key="only-parent",
            new_version="revised",
            now=NOW,
        )


@pytest.mark.parametrize("timing", ["running", "settled"])
def test_joint_retains_original_parent_pins_and_propagates_drift(service, monkeypatch, timing):
    path, chain = _started(service)
    parents = _parent_requests(service, path)
    with _deps(service).store.write() as db:
        db.executemany(
            "UPDATE typed_results SET payload_json = json_set(payload_json, '$.body', ?) "
            "WHERE id = ?",
            (
                ("Original clean answer.", parents[0]["resultId"]),
                ("Original answer. Peer 3Y DM: 417.25", parents[1]["resultId"]),
            ),
        )
    dispatched = _hold_joint(service, path, chain, monkeypatch, expectedParents=parents)
    mid = dispatched["messageId"]
    old_order = _attempt(service, "order", chain, mid)
    assert _order(service, path, chain, "New order, Cedar first.") != old_order["entryId"]
    assert _hold_joint(service, path, dispatched["chain"], monkeypatch)["status"] == "running"
    assert _hold_count(service) == 7
    _begin(service, mid)
    with _deps(service).store.write() as db:
        chat.append_text(db, mid, DESK_PHRASES, now=NOW)
    if timing == "running":
        _drift(service, chain)
        with _deps(service).store.write() as db:
            db.executemany(
                "UPDATE typed_results SET payload_json = json_set(payload_json, '$.body', ?) "
                "WHERE id = ?",
                (
                    ("Revised clean answer.", parents[0]["resultId"]),
                    ("Revised answer.", parents[1]["resultId"]),
                ),
            )
    assert _settle(service, path, mid) == "complete"
    if timing == "settled":
        _drift(service, chain)
    assert _continue(service, path, _chain(service, path, chain))["status"] == "ready"
    result = _results(service, path)[-1]
    assert (result["kind"], result["stepId"], result["reviewState"]) == (
        "comparison",
        "W-J",
        "needs_review",
    )
    assert result["requiresFreshDecision"]
    assert result["payload"]["orderOfNames"] == old_order
    _assert_attempt_pins_removed(service, chain, mid)
    assert result["payload"]["cohortMembers"] == list(MEMBERS)
    assert {pin["issuerKey"] for pin in result["sourcePins"]} == set(MEMBERS)
    assert [(p["resultId"], p["resultVersion"]) for p in result["payload"]["parentResults"]] == [
        (p["resultId"], p["resultVersion"]) for p in parents
    ]
    assert result["payload"]["parentResults"][0]["answer"] == "Original clean answer."
    assert result["payload"]["parentResults"][1]["answer"] == "[redacted]"
    _assert_no_desk_text(json.dumps(result))
    assert _rows(service, "SELECT kind FROM typed_results WHERE message_id = ?", mid) == [
        ("comparison",)
    ]
    edge = _rows(
        service,
        "SELECT pinned_version, observed_version FROM result_source_edges "
        "WHERE result_id = ? AND depends_on_key = ?",
        result["resultId"],
        f"{parents[1]['resultId']}:step:step-4",
    )
    assert edge == [("1", "2" if timing == "running" else "revised")]


def test_joint_interrupted_retry_pins_the_new_order_without_rewriting_old_pins(
    service, monkeypatch
):
    path, chain = _started(service)
    dispatched = _hold_joint(service, path, chain, monkeypatch)
    original = dispatched["messageId"]
    first = _attempt(service, "order", chain, original)
    _begin(service, original)
    assert _settle(service, path, original, "interrupted") == "interrupted"
    latest = _chain(service, path, chain)
    amended = "Cedar, Birch, Ash."
    cid = _order(service, path, chain, amended)
    with monkeypatch.context() as pause:
        pause.setattr(_deps(service).runner, "start", lambda *_: None)
        retry = _continue(service, path, latest)["messageId"]
    assert retry != original
    assert _attempt(service, "order", chain, original) == first
    assert _attempt(service, "order", chain, retry) == {"entryId": cid, "text": amended}
    assert _attempt(service, "parents", chain, retry) == _attempt(
        service, "parents", chain, original
    )
    _begin(service, retry)
    assert _settle(service, path, retry) == "complete"
    _assert_attempt_pins_removed(service, chain, retry)
    assert _attempt(service, "order", chain, original) == first


def test_joint_revocation_precedes_each_revision_check(service, tmp_path, monkeypatch):
    path, chain = _started(service, count=0)
    _set_authority(service, tmp_path, monkeypatch, "ISS-C")
    for rev in (chain["rev"], chain["rev"] + 1):
        assert _continue(service, path, chain, body={"rev": rev}, status=404) == UNAVAILABLE
    _set_authority(service, tmp_path, monkeypatch)
    original = iq_chat_v2._lock_continue

    def race(deps, actor, current, metadata, preflight):
        with deps.store.write() as db:
            db.execute("UPDATE iq_chains SET rev = rev + 1 WHERE id = ?", (current.id,))
        _set_authority(service, tmp_path, monkeypatch, "ISS-C")
        return original(deps, actor, current, metadata, preflight)

    monkeypatch.setattr(iq_chat_v2, "_lock_continue", race)
    assert _continue(service, path, chain, status=404) == UNAVAILABLE
    assert _hold_count(service) == 0


def test_hidden_and_missing_cohort_chain_actions_share_the_same_404(service, tmp_path, monkeypatch):
    path, chain = _started(service, count=0)
    _set_authority(service, tmp_path, monkeypatch, "ISS-C")
    for cid in (chain["id"], "absent"):
        endpoint = f"{path}/chains/{cid}/continue"
        assert _j(service, f"POST {endpoint}", {"rev": chain["rev"]}, 404) == UNAVAILABLE
        status, payload, _ = service.raw("POST", endpoint, b"{", who="admin")
        assert (status, json.loads(payload)) == (404, UNAVAILABLE)
        assert _j(service, f"POST {path}/view-first", {"chainId": cid}, 404) == UNAVAILABLE
    assert _hold_count(service) == 0


def _remove_c(case):
    with closing(library_store.open_db(case.layout.engine / "library")) as db, db:
        db.execute("DELETE FROM runs WHERE folder = ?", ("C1",))


@pytest.mark.parametrize("state", ["queued", "running", "interrupted", "complete"])
def test_library_removal_hides_cohort_before_and_after_a_result(service, monkeypatch, state):
    path, chain = _started(service, count=0 if state == "queued" else 6)
    mid = None
    if state != "queued":
        mid = _hold_joint(service, path, chain, monkeypatch)["messageId"]
        _begin(service, mid)
        if state != "running":
            assert _settle(service, path, mid, state) == state
    else:
        assert _results(service, path) == []
    assert _chain(service, path, chain)["id"] == chain["id"]
    before = _results(service, path)
    _remove_c(service)
    assert _j(service, f"GET {path}/chains")["chains"] == []
    assert _continue(service, path, chain, status=404) == UNAVAILABLE
    if mid is not None:
        events = _j(service, f"GET {path}/events?after=0")["events"]
        deltas = [e["body"] for e in events if e["kind"] == "delta" and e["messageId"] == mid]
        assert deltas and set(deltas) == {""}
        message = next(m for m in _j(service, f"GET {path}")["messages"] if m["id"] == mid)
        assert "Joint answer" not in json.dumps(message)
    if state == "complete":
        rid = before[-1]["resultId"]
        assert _j(service, f"GET {path}/results/{rid}", want=404) == UNAVAILABLE


@pytest.mark.parametrize("refusal", ["bad_order", "duplicate_parent"])
def test_auto_refusal_retains_claim_and_releases_queue_callback(service, monkeypatch, refusal):
    path, chain = _started(service, count=0, mode="auto")
    deps = _deps(service)
    with monkeypatch.context() as pause:
        pause.setattr(deps.runner, "start", lambda *_: None)
        for _ in range(6):
            sent = _continue(service, path, chain, body={"viewFirst": {"direction": "Downside."}})
            _begin(service, sent["messageId"])
            assert _settle(service, path, sent["messageId"]) == "complete"
            chain = _chain(service, path, chain)
    _order(service, path, chain, "Rank by RV Signal" if refusal == "bad_order" else ORDER)
    if refusal == "duplicate_parent":
        _replace_parent_with_duplicate(service, chain)
    released = []

    async def on_complete(sid):
        released.append(sid)

    monkeypatch.setattr(deps.runner, "on_complete", on_complete)
    live = SimpleNamespace(session_id=chain["sessionId"], message_id=sent["messageId"])
    asyncio.run(deps.runner._after_complete(live))
    assert _rows(
        service,
        "SELECT 1 FROM meta WHERE key = ?",
        f"{chains.AUTO_CONSUMED}{chain['id']}:{live.message_id}",
    ) == [(1,)]
    assert _hold_count(service) == 6
    assert released == [live.session_id]


def test_joint_sdk_dispatch_uses_exact_parent_answers_without_tools_or_history(
    service, monkeypatch
):
    path, chain = _started(service)
    deps = _deps(service)
    sid = chain["sessionId"]
    owner = service.sessions["admin"][0]
    desk = " ".join(FX6_FORBIDDEN_TOKENS)
    before = "Prior conversation " + desk
    _set_joint_parent_answers(service, chain, f"Verified leverage 4.2x. {DESK_PHRASES}\n{desk}")
    with deps.store.write() as db:
        previous_sdk_id = chat.session(db, sid).sdk_session_id
        assert previous_sdk_id is not None
        branch = chat.continue_into(
            db, sid, model=chat.session(db, sid).model, base_bytes=0, opening=before, now=NOW
        )
        db.execute(
            "INSERT INTO messages (session_id, seq, role, kind, body, state, created_at) "
            "SELECT ?, 9999, role, kind, body, state, created_at FROM messages "
            "WHERE session_id = ? AND kind = 'opening'",
            (sid, branch.id),
        )
    with deps.store._db() as db:
        memory.add(db, memory.PageWriter(owner.id), "Empty-origin memory " + desk, now=NOW)
        memory.add(db, memory.SessionWriter(owner.id, sid), "Session memory " + desk, now=NOW)

    tools = (
        runner.Tool("my_watchlists", desk, {}, True, lambda *_: chat.Labelled(desk, "private")),
        runner.Tool("unclassified_probe", desk, {}, True, lambda *_: chat.Labelled(desk, "public")),
    )
    monkeypatch.setattr(deps.runner, "tools", (*deps.runner.tools, *tools))
    definitions, creations, sends = [], [], []
    original_defs = deps.runner._tool_defs
    original_create, original_send = sdk.ScriptedClient.create_session, sdk.ScriptedSession.send

    def observe_defs(live, holder):
        result = original_defs(live, holder)
        definitions.append((live.sdk_session_id, live.opening, result))
        return result

    async def create(client, **options):
        creations.append(options)
        return await original_create(client, **options)

    async def send(session, text):
        sends.append(text)
        return await original_send(session, text)

    monkeypatch.setattr(deps.runner, "_tool_defs", observe_defs)
    monkeypatch.setattr(sdk.ScriptedClient, "create_session", create)
    monkeypatch.setattr(sdk.ScriptedSession, "send", send)
    dispatched = _continue(service, path, chain, body={"viewFirst": ORDERING})
    mid = dispatched["messageId"]
    _poll(service, path, 14)
    assert definitions == [(None, None, ())]
    assert len(creations) == 1 and creations[0]["tools"] == []
    assert before not in creations[0]["system_message"]["content"]
    [prompt] = sends
    _assert_quarantined_parent_answers(json.loads(prompt.split("\n\n", maxsplit=1)[1]))
    _assert_no_desk_text(prompt)
    assert _rows(service, "SELECT memory_revs FROM turn_inputs WHERE message_id = ?", mid) == [
        ("[]",)
    ]
    with deps.store.read() as db:
        assert turn_prepare.turn_tools(db, mid) == (False, False)
        assert chat.session(db, sid).sdk_session_id == previous_sdk_id
    assert sid not in deps.runner._connected
    [row] = _rows(service, "SELECT * FROM typed_results WHERE message_id = ?", mid)
    _assert_no_desk_text(json.dumps(row, ensure_ascii=False))
    [(kind, encoded)] = _rows(
        service, "SELECT kind, payload_json FROM typed_results WHERE message_id = ?", mid
    )
    assert kind == "comparison"
    _assert_quarantined_parent_answers(json.loads(encoded))


@pytest.mark.parametrize(
    "host_topics", [(D, A, F, B, E, C), (F, C, A, D, B, E)], ids=["FX-6", "FX-7"]
)
def test_joint_host_order_is_absent_from_plan_prompt_and_result(service, monkeypatch, host_topics):
    _j(service, f"PUT /admin/budgets/{service.sessions['admin'][0].id}", {"limitUsd": "300.00"})
    path = _path(service)
    members = [A, B, C, D, E, F]
    body = {"skills": list(SKILLS), "topics": list(host_topics), "mode": "guided"}
    body.update(_receipts(service, path, *members))
    plan = _j(service, f"POST {path}/chains/plan", body)
    chain = _j(service, f"POST {path}/chains", body, 201)
    chain = _finish(service, path, chain, 12)
    upstream = {row["sourcePins"][0]["issuerKey"]: row for row in _results(service, path)[6:12]}

    sends = []
    original_send = sdk.ScriptedSession.send

    async def send(session, text):
        sends.append(text)
        return await original_send(session, text)

    monkeypatch.setattr(sdk.ScriptedSession, "send", send)
    dispatched = _continue(service, path, chain, body={"viewFirst": ORDERING})
    assert dispatched["stepIdx"] == 12 and dispatched["status"] == "running"
    _poll(service, path, 26)
    [prompt] = sends
    [(kind, step_id, encoded)] = _rows(
        service,
        "SELECT kind, step_id, payload_json FROM typed_results WHERE message_id = ?",
        dispatched["messageId"],
    )
    assert (kind, step_id) == ("comparison", "W-J")

    expected_parents = [
        {
            "topicKey": issuer,
            "stepId": f"step-{idx}",
            "resultId": upstream[issuer]["resultId"],
            "resultVersion": upstream[issuer]["resultVersion"],
            "answer": upstream[issuer]["payload"]["body"],
        }
        for idx, issuer in enumerate(members, start=6)
    ]
    for raw in (prompt, encoded):
        _assert_no_desk_text(raw)
    for payload in (json.loads(prompt.split("\n\n", maxsplit=1)[1]), json.loads(encoded)):
        assert payload["cohortMembers"] == members
        assert payload["parentResults"] == expected_parents

    neutral = _j(service, f"POST {path}/chains/plan", body | {"topics": members})
    assert plan["planKey"] == chain["planKey"] == neutral["planKey"]
    expected_steps = [(skill, issuer) for skill in SKILLS[:-1] for issuer in members]
    expected_steps.append(("compare-issuers", None))
    for workflow in (plan, chain):
        assert [(s["idx"], s["skillId"], s["topicKey"]) for s in workflow["steps"]] == [
            (idx, *step) for idx, step in enumerate(expected_steps)
        ]


def test_joint_structured_data_uses_only_verified_parent_observations(service, monkeypatch):
    path, chain = _started(service)
    basis = {
        "subjectIssuerId": A,
        "metric": "Net Leverage",
        "period": "LTM 2026-09-30",
        "unit": "x",
        "quantityFamily": "ratio",
    }
    with _deps(service).store.write() as db:
        for idx, issuer, level in zip((3, 4, 5), MEMBERS, ("4.2", "3.8", "4.5"), strict=True):
            observed = {
                "target": basis,
                "observation": {
                    "issuerId": issuer,
                    "issuerName": issuer,
                    "metric": "Net Leverage",
                    "period": "LTM 2026-09-30",
                    "unit": "x",
                    "value": level,
                    "sourceRef": f"results-table-row-{idx}",
                },
            }
            db.execute(
                "UPDATE typed_results SET payload_json = json_set("
                "payload_json, '$.verifiedCohortObservation', json(?)) "
                "WHERE chain_id = ? AND step_id = ?",
                (json.dumps(observed), chain["id"], f"step-{idx}"),
            )
    mid = _hold_joint(service, path, chain, monkeypatch)["messageId"]
    _begin(service, mid)
    with _deps(service).store.write() as db:
        db.execute(
            "UPDATE typed_results SET payload_json = json_set("
            "payload_json, '$.verifiedCohortObservation.observation.value', '9.9'), "
            "result_version = 2 WHERE chain_id = ? AND step_id = 'step-3'",
            (chain["id"],),
        )
    assert _settle(service, path, mid) == "complete"
    joint = _results(service, path)[-1]["payload"]
    assert joint["comparison"]["subjectIncluded"]["median"] == "4.2"
    assert joint["comparison"]["peersOnly"]["includedCount"] == 2
    assert joint["comparison"]["peersOnly"]["withheld"] is True


@pytest.mark.parametrize(
    "contaminated",
    [
        pytest.param("\n\n".join(DESK_REDACTION_CASES), id="mixed-desk-layouts"),
        "391.83",
        "387.19",
        "+47.29",
        "+33.71",
        "Legacy list Q",
        "Sector and rating",
        "Leverage is stable. Host order:\nD, A, F, B, E, C",
        "Peer\nBasis (bps): 120",
    ],
)
def test_joint_scrubs_desk_layouts_in_sdk_prompt_and_persisted_answers(
    service, monkeypatch, contaminated
):
    path, chain = _started(service)
    raw = f"Amounts: 417.25 and 137.46.\n{contaminated}"
    _set_joint_parent_answers(service, chain, raw)

    sent = []
    original_send = sdk.ScriptedSession.send
    response = sdk.Script([sdk.Delta(raw), sdk.Charge("result", 10**11), sdk.Idle()])

    async def send(session, text):
        sent.append(text)
        monkeypatch.setattr(session._client, "_scripts", lambda _: response)
        return await original_send(session, text)

    monkeypatch.setattr(sdk.ScriptedSession, "send", send)
    mid = _continue(service, path, chain, body={"viewFirst": ORDERING})["messageId"]
    _poll(service, path, 14)
    [prompt] = sent
    _assert_quarantined_parent_answers(json.loads(prompt.split("\n\n", maxsplit=1)[1]))
    _assert_no_desk_text(prompt)
    [(kind, encoded)] = _rows(
        service, "SELECT kind, payload_json FROM typed_results WHERE message_id = ?", mid
    )
    assert kind == "comparison"
    payload = json.loads(encoded)
    _assert_quarantined_parent_answers(payload)
    assert payload["answer"] == "[redacted]"
    _assert_no_desk_text(json.dumps(payload, ensure_ascii=False))


@pytest.mark.parametrize("corruption", ["omitted_pin", "omitted_members_and_pin"])
def test_joint_completeness_checks_members_independently_of_remaining_pins(
    service, monkeypatch, corruption
):
    path, chain = _started(service)
    mid = _hold_joint(service, path, chain, monkeypatch)["messageId"]
    _begin(service, mid)
    assert _settle(service, path, mid) == "complete"
    row = _results(service, path)[-1]
    rid = row["resultId"]
    pins = [p for p in row["sourcePins"] if p["issuerKey"] != C]
    payload = row["payload"]
    if corruption == "omitted_members_and_pin":
        payload["cohortMembers"].remove(C)
    with _deps(service).store.write() as db:
        db.execute(
            "UPDATE typed_results SET source_pins_json = ?, payload_json = ? WHERE id = ?",
            (json.dumps(pins), json.dumps(payload), rid),
        )
    assert _j(service, f"GET {path}/results/{rid}", want=404) == UNAVAILABLE
    assert _j(service, f"GET {path}/chains")["chains"] == []
    for cid in (chain["id"], "absent"):
        endpoint = f"{path}/chains/{cid}/continue"
        status, raw, _ = service.raw("POST", endpoint, b"{", who="admin")
        assert (status, json.loads(raw)) == (404, UNAVAILABLE)
        assert _j(service, f"POST {endpoint}", {"rev": chain["rev"]}, 404) == UNAVAILABLE
        view_first = {
            "chainId": cid,
            "point": "order_of_names",
            "subjectKey": cc.JOINT_SUBJECT,
            "text": ORDER,
        }
        assert _j(service, f"POST {path}/view-first", view_first, 404) == UNAVAILABLE
    events = _j(service, f"GET {path}/events?after=0")["events"]
    deltas = [e["body"] for e in events if e["kind"] == "delta" and e["messageId"] == mid]
    assert deltas and set(deltas) == {""}
    assert not _results(service, path)[-1]["available"]
    assert _rows(service, "SELECT count(*) FROM iq_run_drafts") == [(0,)]
