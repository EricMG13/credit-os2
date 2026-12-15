"""B3b answer key, part 2 (lands after routes): K3.5 (a post from outside the page), K3.4's 422 and
six-wrong-codes lock, the body-shape 400s, the email-outside-the-grammar 401, what a 401 leaves
behind, K3.9 (thirty a minute, sixty-one seconds), K3.11 (five at once), K3.12 (a reset during the
hash), the clock read again before step 3, and an error inside step 3. K3.8 is in
``test_passcode_secrets.py``.

The server, requests and accounts come from ``test_passcode_routes``. The clock of the routes is
``passcode_routes.utc_now``, replaced here where a row needs a held or moving time. No thread
count above five; no loop above 31. No network beyond the test's own localhost server.
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import test_passcode_routes as rt
from test_invites import TRIGGERS, key_of, prepared, watch_scrypt, write
from test_passcode_routes import Site
from test_session_renewal import running

from deploy_workflow.accounts import attempts, invites
from react_frontend import passcode_routes

BUSY = {"error": "busy"}
GOOD = {"email": "ann@example.org", "passcode": "p" * 16}
GOOD_INVITE = GOOD | {"code": "7K3M-9QWX-2HPD"}


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    with running(tmp_path / "accounts", tmp_path, {}) as server:
        yield Site(server, tmp_path / "accounts")


def hold_clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[timedelta], None]:
    """Hold the routes' clock at one time; the returned function moves it forward."""
    now = [datetime.now(UTC)]
    monkeypatch.setattr(passcode_routes, "utc_now", lambda: now[0])
    return lambda step: now.__setitem__(0, now[0] + step)


def cases() -> Iterator[Any]:
    for path, good in (("/auth/sign-in", GOOD), ("/auth/invite", GOOD_INVITE)):
        yield pytest.param(path, json.dumps(good).encode(), "?x=1", id=f"{path}-query")
        yield pytest.param(path, json.dumps(good | {"extra": "x"}).encode(), "", id=f"{path}-extra")
        for key in good:
            yield pytest.param(
                path,
                json.dumps({k: v for k, v in good.items() if k != key}).encode(),
                "",
                id=f"{path}-no-{key}",
            )
            for label, value in (("int", 1), ("null", None), ("list", ["a"]), ("bool", True)):
                body = json.dumps(good | {key: value}).encode()
                yield pytest.param(path, body, "", id=f"{path}-{key}-{label}")
            body = json.dumps(good | {key: good[key] + "\ud800"}).encode()  # a lone surrogate
            yield pytest.param(path, body, "", id=f"{path}-{key}-surrogate")
        for label, raw in (
            ("empty", b"{}"),
            ("array", b"[]"),
            ("string", b'"x"'),
            ("null", b"null"),
            ("cut", b"{"),
        ):
            yield pytest.param(path, raw, "", id=f"{path}-{label}")


@pytest.mark.parametrize(("path", "body", "query"), list(cases()))
def test_a_body_that_is_not_exactly_the_named_text_keys_is_400_and_costs_nothing(
    site: Site, monkeypatch: pytest.MonkeyPatch, path: str, body: bytes, query: str
) -> None:
    before, calls = rt.snapshot(site), watch_scrypt(monkeypatch)
    answer = rt.post(site, path + query, body)
    assert answer.status == 400 and answer.cookies == []
    assert rt.snapshot(site) == before and calls == []


@pytest.mark.parametrize("path", ["/auth/sign-in", "/auth/invite"])
@pytest.mark.parametrize(
    "extra",
    [{"Origin": None}, {"Origin": "http://evil.example"}, {"Sec-Fetch-Site": "cross-site"}],
    ids=["no-origin", "foreign-origin", "cross-site"],
)
def test_k35_a_post_from_outside_the_page_is_403_and_counts_nothing(
    site: Site, monkeypatch: pytest.MonkeyPatch, path: str, extra: dict[str, str | None]
) -> None:
    if path == "/auth/invite":  # right code and right passcode: only the origin rule can refuse
        account, code = rt.make_invited(site)
        body = {"email": account.email, "code": code, "passcode": prepared()[0]}
    else:
        body = {"email": rt.make_user(site).email, "passcode": prepared()[0]}
    before, calls = rt.snapshot(site), watch_scrypt(monkeypatch)
    answer = rt.post(site, path, body, extra=extra)
    assert answer.status == 403 and answer.cookies == []
    assert rt.snapshot(site) == before and calls == []


@pytest.mark.parametrize("path", ["/auth/sign-in", "/auth/invite"])
def test_an_email_outside_the_grammar_is_the_ordinary_401_with_no_count_and_no_hash(
    site: Site, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    def attempt(email: str) -> rt.Answer:
        return rt.post(site, path, (GOOD_INVITE if "invite" in path else GOOD) | {"email": email})

    baseline = attempt(rt.fresh_email())  # grammatical but unknown: counted and hashed once
    assert baseline.status == 401
    before, calls = rt.snapshot(site), watch_scrypt(monkeypatch)
    for bad in ("not an email", "a@b", "café@example.org", "x" * 300 + "@example.org", ""):
        assert attempt(bad).shape == baseline.shape, bad
    assert rt.snapshot(site) == before and calls == []


def test_a_401_leaves_invite_passcode_sessions_devices_and_the_session_sent_as_they_were(
    site: Site,
) -> None:
    holder = rt.make_user(site)
    browser = rt.Browser(rt.session_for(site, holder), rt.device_for(site, holder))
    invited, _ = rt.make_invited(site)
    expired, expired_code = rt.make_invited(site)
    with site.db() as db:
        write(db, "UPDATE invites SET expires_at=? WHERE account_id=?", rt.PAST, expired.id)
    gone, gone_code = rt.make_invited(site)
    off = rt.make_user(site)
    with site.db() as db:
        write(db, "UPDATE accounts SET disabled=1 WHERE id IN (?, ?)", gone.id, off.id)
    before = rt.snapshot(site, 4)
    sent = [
        rt.sign_in(site, off.email, prepared()[0], browser),
        rt.sign_in(site, invited.email, prepared()[0], browser),
        rt.use_invite(site, gone.email, gone_code, rt.new_passcode(), browser),
        rt.use_invite(site, rt.fresh_email(), rt.other_code(), rt.new_passcode(), browser),
        rt.sign_in(site, holder.email, rt.new_passcode(), browser),
        rt.sign_in(site, rt.fresh_email(), prepared()[0], browser),
        rt.use_invite(site, invited.email, rt.other_code(), rt.new_passcode(), browser),
        rt.use_invite(site, expired.email, expired_code, rt.new_passcode(), browser),
    ]
    assert {a.status for a in sent} == {401}
    assert all(a.cookies == [] for a in sent)  # a 401 sets no cookie, whatever the browser sent
    assert rt.snapshot(site, 4) == before  # the five things, in the four tables that hold them
    assert rt.me(site, str(browser.session))["id"] == holder.id


@pytest.mark.parametrize(("length", "error"), [(11, "too short"), (1025, "too long")])
@pytest.mark.parametrize("who", ["real", "unknown", "grammar"])
def test_k34_a_passcode_outside_the_rule_is_422_before_the_email_and_counts_nothing(
    site: Site, monkeypatch: pytest.MonkeyPatch, length: int, error: str, who: str
) -> None:
    invited, code = rt.make_invited(site)
    email = {"real": invited.email, "unknown": rt.fresh_email(), "grammar": "not an email"}[who]
    before, calls = rt.snapshot(site), watch_scrypt(monkeypatch)
    answer = rt.use_invite(site, email, code, "p" * length)
    assert (answer.status, answer.json) == (422, {"error": f"passcode {error}"})
    assert rt.snapshot(site) == before and calls == []  # the invite survives; nothing counted


def test_k34_six_wrong_codes_lock_the_invite_bucket(site: Site) -> None:
    invited, code = rt.make_invited(site)
    wrong = rt.other_code()
    statuses = [
        rt.use_invite(site, invited.email, wrong, rt.new_passcode()).status for _ in range(6)
    ]
    assert statuses == [401] * 5 + [429]
    assert (
        rt.use_invite(site, invited.email, code, rt.new_passcode()).status == 429
    )  # right code too
    found = rt.rows(
        site, "SELECT bucket, failed_count, locked_until IS NOT NULL FROM sign_in_attempts"
    )
    assert found == [(attempts.invite_bucket(key_of(invited.email)), 5, 1)]


def test_k39_thirty_attempts_a_minute_from_both_posts_then_busy_and_a_known_browser_is_served(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clock(monkeypatch)
    known = rt.make_user(site)
    device = rt.device_for(site, known)
    for _ in range(15):  # 15 of each: the one limit counts both posts together
        assert rt.sign_in(site, rt.fresh_email(), rt.new_passcode()).status == 401
        assert (
            rt.use_invite(site, rt.fresh_email(), rt.other_code(), rt.new_passcode()).status == 401
        )
    before, calls = rt.snapshot(site), watch_scrypt(monkeypatch)
    for answer in (
        rt.sign_in(site, rt.fresh_email(), rt.new_passcode()),
        rt.use_invite(site, rt.fresh_email(), rt.other_code(), rt.new_passcode()),
    ):
        assert (answer.status, answer.json) == (429, BUSY) and answer.cookies == []
    assert rt.snapshot(site) == before and calls == []  # no row, no hash
    served = rt.sign_in(site, known.email, prepared()[0], rt.Browser(None, device))
    assert served.status == 200


def test_k39_a_place_is_free_again_after_sixty_one_seconds(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    move = hold_clock(monkeypatch)
    for _ in range(30):
        assert rt.sign_in(site, rt.fresh_email(), rt.new_passcode()).status == 401
    assert rt.sign_in(site, rt.fresh_email(), rt.new_passcode()).json == BUSY
    move(timedelta(seconds=61))
    assert rt.sign_in(site, rt.fresh_email(), rt.new_passcode()).status == 401


def test_k311_five_wrong_sign_ins_at_once_are_five_401s_and_a_lock_and_the_sixth_is_429(
    site: Site,
) -> None:
    user = rt.make_user(site)
    barrier, statuses = threading.Barrier(5), []

    def attempt() -> None:
        barrier.wait(timeout=20)
        statuses.append(rt.sign_in(site, user.email, rt.new_passcode()).status)

    threads = [threading.Thread(target=attempt) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    assert not any(thread.is_alive() for thread in threads)
    assert statuses == [401] * 5
    found = rt.rows(
        site, "SELECT bucket, failed_count, locked_until IS NOT NULL FROM sign_in_attempts"
    )
    assert found == [(attempts.new_bucket(key_of(user.email)), 5, 1)]
    sixth = rt.sign_in(site, user.email, rt.new_passcode())
    assert (sixth.status, sixth.json) == (429, {"error": "locked"})


def on_first_hash(monkeypatch: pytest.MonkeyPatch, action: Callable[[], None]) -> None:
    """Run `action` when the next request first hashes: after the gate and step 1, before step 3."""
    real, done = hashlib.scrypt, []

    def scrypt(password: bytes, **kwargs: Any) -> bytes:
        if not done:
            done.append(1)  # set first: the action may hash too
            action()
        return real(password, **kwargs)

    monkeypatch.setattr(hashlib, "scrypt", scrypt)


def reset_during_first_hash(
    site: Site, monkeypatch: pytest.MonkeyPatch, admin: Any, target: Any
) -> list[str]:
    """The first hash of the next request first runs an Admin reset of `target`; the new code."""
    code = [""]

    def reset() -> None:
        with site.db() as db:
            now = datetime.now(UTC)
            code[0] = invites.reset_as_admin(db, admin.id, target.id, now=now)[1].code

    on_first_hash(monkeypatch, reset)
    return code


def test_k312_a_reset_during_the_hash_beats_a_correct_sign_in(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin, user = rt.make_user(site, "admin"), rt.make_user(site)
    reset_during_first_hash(site, monkeypatch, admin, user)
    answer = rt.sign_in(site, user.email, prepared()[0])
    assert (answer.status, answer.json) == (401, rt.NOT_RECOGNISED) and answer.cookies == []
    live = "SELECT COUNT(*) FROM sessions WHERE account_id=? AND expires_at != created_at"
    assert rt.rows(site, live, user.id) == [(0,)]
    monkeypatch.undo()
    assert rt.sign_in(site, user.email, prepared()[0]).status == 401  # the old passcode is gone


def test_k312_a_reset_during_the_hash_beats_a_correct_invite_and_the_new_code_works(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = rt.make_user(site, "admin")
    invited, code = rt.make_invited(site)
    fresh = reset_during_first_hash(site, monkeypatch, admin, invited)
    answer = rt.use_invite(site, invited.email, code, prepared()[0])
    assert (answer.status, answer.json) == (401, rt.INVITE_REFUSED) and answer.cookies == []
    assert rt.rows(site, "SELECT passcode_hash IS NULL FROM accounts WHERE id=?", invited.id) == [
        (1,)
    ]
    monkeypatch.undo()
    assert rt.use_invite(site, invited.email, fresh[0], prepared()[0]).status == 200


def test_an_invite_that_expires_during_the_hash_is_refused_and_counted_once(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    invited, code = rt.make_invited(site)
    move = hold_clock(monkeypatch)
    on_first_hash(monkeypatch, lambda: move(invites.VALID_FOR + timedelta(hours=1)))
    before = rt.snapshot(site, 4)
    answer = rt.use_invite(site, invited.email, code, rt.new_passcode())
    assert (answer.status, answer.json) == (401, rt.INVITE_REFUSED) and answer.cookies == []
    assert rt.snapshot(site, 4) == before
    assert rt.rows(site, "SELECT failed_count FROM sign_in_attempts") == [(1,)]


def test_a_sign_in_that_takes_two_hours_makes_its_session_at_the_later_time(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = rt.make_user(site)
    move = hold_clock(monkeypatch)
    start = passcode_routes.utc_now()
    on_first_hash(monkeypatch, lambda: move(timedelta(hours=2)))
    assert rt.sign_in(site, user.email, prepared()[0]).status == 200
    made = rt.rows(site, "SELECT created_at FROM sessions WHERE account_id=?", user.id)
    assert [datetime.fromisoformat(row[0]) for row in made] == [start + timedelta(hours=2)]


@pytest.mark.parametrize("path", ["/auth/sign-in", "/auth/invite"])
def test_an_error_in_step_3_is_no_success_and_changes_nothing_but_the_count(
    site: Site, path: str
) -> None:
    holder = rt.make_user(site)
    old = rt.session_for(site, holder)
    invited, code = rt.make_invited(site)
    body = {"email": holder.email, "passcode": prepared()[0]}
    if path == "/auth/invite":
        body = {"email": invited.email, "code": code, "passcode": prepared()[0]}
    with site.db() as db:
        write(db, TRIGGERS["sessions"])  # the insert of the new session fails
    before = rt.snapshot(site, 4)
    answer = rt.post(site, path, body, rt.Browser(old))
    assert not 200 <= answer.status < 300 and answer.cookies == []
    assert rt.snapshot(site, 4) == before  # the old session, the invite and the passcode stand
    assert rt.rows(site, "SELECT failed_count FROM sign_in_attempts") == [(1,)]  # still counted
