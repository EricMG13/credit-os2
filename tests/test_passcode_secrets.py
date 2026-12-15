"""B3b answer key, part 3 (lands after routes and limits): K3.8 secrets in logs and replies; the
service-wide limit when full (device tokens, locks, refusals that take no place); one count per
kind of refusal and the six-attempt lock on both posts; the shape of a success over HTTP and HTTPS;
email case and spaces; sign-out and the device; the switch off; no-store and no-referrer headers.

The server, requests and accounts come from ``test_passcode_routes``; the clock and hash hooks from
``test_passcode_limits``. A full minute is made cheaply: five wrong sign-ins lock one email, and
each further attempt on it takes a place in the limit without a hash. No network beyond localhost.
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path

import pytest
import test_passcode_routes as rt
from test_invites import TRIGGERS, key_of, prepared, watch_scrypt, write
from test_passcode_limits import hold_clock
from test_passcode_routes import Site
from test_session_renewal import ORIGIN, running

from deploy_workflow.accounts import attempts, invites

BUSY = {"error": "busy"}
LOCKED = {"error": "locked"}
SIGN_IN_FIRST = {"error": "sign in first"}
NEEDS = "SELECT bucket, failed_count, locked_until IS NOT NULL FROM sign_in_attempts"


def serve(tmp_path: Path, environ: dict[str, str], *, switch: bool = True) -> Iterator[Site]:
    with running(tmp_path / "accounts", tmp_path, environ, switch=switch) as server:
        yield Site(server, tmp_path / "accounts")


@pytest.fixture
def site(tmp_path: Path) -> Iterator[Site]:
    yield from serve(tmp_path, {})


@pytest.fixture
def today(tmp_path: Path) -> Iterator[Site]:
    yield from serve(tmp_path, {}, switch=False)


@pytest.fixture(params=[{}, {"CREDIT_OS_HTTPS_ORIGIN": ORIGIN}], ids=["http", "https"])
def anywhere(tmp_path: Path, request: pytest.FixtureRequest) -> Iterator[Site]:
    yield from serve(tmp_path, request.param)


def fill(site: Site, places: int) -> None:
    """Take `places` places in the minute: five wrong sign-ins lock an email; no more hashing."""
    email = rt.fresh_email()
    for _ in range(places):
        rt.sign_in(site, email, rt.new_passcode())


def test_k38_no_log_record_or_reply_holds_a_passcode_code_or_token(
    site: Site, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    typed, chosen, wrong, bad_code = (
        prepared()[0],
        rt.new_passcode(),
        rt.new_passcode(),
        rt.other_code(),
    )
    too_short, locked_email = secrets.token_urlsafe(8)[:11], rt.fresh_email()
    user, (invited, code) = rt.make_user(site), rt.make_invited(site)
    twin, (twin_invited, twin_code) = rt.make_user(site), rt.make_invited(site)
    sent = [rt.Browser(rt.session_for(site, a), rt.device_for(site, a)) for a in (user, twin)]
    replies = [
        rt.sign_in(site, user.email, typed, sent[0]),
        rt.use_invite(site, invited.email, code, chosen, sent[0]),
        rt.sign_in(site, user.email, wrong, sent[0]),
        rt.use_invite(site, invited.email, bad_code, wrong, sent[0]),
        rt.use_invite(site, invited.email, code, too_short, sent[0]),  # 422
        *[rt.sign_in(site, locked_email, wrong, sent[0]) for _ in range(6)],  # five 401, a lock
    ]
    assert replies[4].status == 422 and replies[-1].status == 429
    with site.db() as db:
        write(db, TRIGGERS["sessions"])
    failed = [
        rt.sign_in(site, twin.email, typed, sent[1]),
        rt.use_invite(site, twin_invited.email, twin_code, chosen, sent[1]),
    ]
    assert all(a.status >= 500 and a.cookies == [] for a in failed)
    assert any(record.levelno >= logging.ERROR for record in caplog.records)
    made = [c for a in replies for c in rt.by_name(a).values()]
    secret_texts = [
        typed,
        chosen,
        wrong,
        code,
        bad_code,
        twin_code,
        too_short,
        str(invites.normalise_code(code)),
    ]
    secret_texts += [str(invites.normalise_code(bad_code)), str(invites.normalise_code(twin_code))]
    secret_texts += [v for b in sent for v in (b.session, b.device) if v] + [c[1] for c in made]
    logged = caplog.text + "".join(repr(record.args) for record in caplog.records)
    shown = "".join(
        a.body.decode() + repr([h for h in a.headers if h[0].lower() != "set-cookie"])
        for a in [*replies, *failed]
    )
    for secret in secret_texts:
        assert secret and secret not in logged, "log"
    for secret in secret_texts:  # a token is in a success reply's Set-Cookie, left out of `shown`
        assert secret not in shown, "reply"


def test_a_full_minute_also_refuses_unrecognised_device_tokens_as_busy(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clock(monkeypatch)
    ann, ben = rt.make_user(site), rt.make_user(site)
    mine, theirs, made_up = (
        rt.device_for(site, ann),
        rt.device_for(site, ben),
        secrets.token_urlsafe(32),
    )
    fill(site, 30)
    before, calls = rt.snapshot(site), watch_scrypt(monkeypatch)
    typed = prepared()[0]
    for answer in (
        rt.sign_in(site, ann.email, typed, rt.Browser(None, made_up)),
        rt.sign_in(site, ann.email, typed, rt.Browser(None, theirs)),
        rt.use_invite(site, ann.email, rt.other_code(), typed, rt.Browser(None, mine)),
        rt.use_invite(site, rt.fresh_email(), rt.other_code(), typed, rt.Browser(None, made_up)),
    ):
        assert (answer.status, answer.json) == (429, BUSY)
    assert rt.snapshot(site) == before and calls == []
    assert rt.sign_in(site, ann.email, typed, rt.Browser(None, mine)).status == 200


def test_a_locked_new_browser_bucket_refuses_the_right_passcode_with_any_token_but_its_own(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    ann, ben = rt.make_user(site), rt.make_user(site)
    mine, theirs = rt.device_for(site, ann), rt.device_for(site, ben)
    for _ in range(5):
        assert rt.sign_in(site, ann.email, rt.new_passcode()).status == 401
    calls = watch_scrypt(monkeypatch)
    for token in (None, secrets.token_urlsafe(32), theirs):
        answer = rt.sign_in(site, ann.email, prepared()[0], rt.Browser(None, token))
        assert (answer.status, answer.json) == (429, LOCKED)
    assert calls == []
    assert rt.sign_in(site, ann.email, prepared()[0], rt.Browser(None, mine)).status == 200


def test_refusals_that_take_no_place_keep_their_status_when_the_minute_is_full(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clock(monkeypatch)
    invited, code = rt.make_invited(site)
    user = rt.make_user(site)
    known = rt.device_for(site, user)
    fill(site, 29)

    def statuses() -> list[int]:
        return [
            rt.post(site, "/auth/sign-in", GOOD, extra={"Origin": None}).status,  # 403
            rt.post(site, "/auth/sign-in", {"email": user.email}).status,  # 400
            rt.use_invite(site, invited.email, code, "p" * 5).status,  # 422
            rt.sign_in(site, "not an email", prepared()[0]).status,  # outside the grammar
            rt.sign_in(site, user.email, prepared()[0], rt.Browser(None, known)).status,  # known
        ]

    assert statuses() == [403, 400, 422, 401, 200]
    assert rt.sign_in(site, rt.fresh_email(), rt.new_passcode()).status == 401  # the 30th place
    assert rt.sign_in(site, rt.fresh_email(), rt.new_passcode()).json == BUSY
    assert statuses() == [403, 400, 422, 401, 200]


GOOD = {"email": "ann@example.org", "passcode": "p" * 16}


def run_six(
    site: Site, monkeypatch: pytest.MonkeyPatch, attempt: Callable[[], rt.Answer], bucket: str
) -> list[rt.Answer]:
    """Six attempts: one count in `bucket` after the first, five hashes, five 401, then a lock."""
    calls, answers = watch_scrypt(monkeypatch), []
    for n in range(6):
        answers.append(attempt())
        if n == 0:
            assert (bucket, 1, 0) in rt.rows(site, NEEDS)  # one count, in its own bucket
    assert [a.status for a in answers] == [401] * 5 + [429] and answers[5].json == LOCKED
    assert len(calls) == 5 and (bucket, 5, 1) in rt.rows(site, NEEDS)
    monkeypatch.undo()
    return answers


def test_six_sign_ins_lock_every_kind_of_refusal_alike(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    active, off, (invited, _) = rt.make_user(site), rt.make_user(site), rt.make_invited(site)
    with site.db() as db:
        write(db, "UPDATE accounts SET disabled=1 WHERE id=?", off.id)
    wrong = rt.new_passcode()
    kinds = {  # each differs from a good sign-in in one thing
        "wrong passcode": (active.email, wrong),
        "disabled": (off.email, prepared()[0]),
        "invited": (invited.email, prepared()[0]),
        "unknown": (rt.fresh_email(), prepared()[0]),
    }
    runs = {
        kind: run_six(
            site,
            monkeypatch,
            lambda e=e, p=p: rt.sign_in(site, e, p),
            attempts.new_bucket(key_of(e)),
        )
        for kind, (e, p) in kinds.items()
    }
    assert len({tuple(a.shape for a in run) for run in runs.values()}) == 1


def test_six_invite_attempts_lock_every_kind_of_refusal_alike(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    real, real_code = rt.make_invited(site)
    malformed, _ = rt.make_invited(site)
    kinds = {
        "wrong code": (real.email, rt.other_code()),
        "unknown email": (rt.fresh_email(), real_code),
        "malformed code": (malformed.email, "not-a-code"),
    }
    runs = {
        kind: run_six(
            site,
            monkeypatch,
            lambda e=e, c=c: rt.use_invite(site, e, c, rt.new_passcode()),
            attempts.invite_bucket(key_of(e)),
        )
        for kind, (e, c) in kinds.items()
    }
    assert len({tuple(a.shape for a in run) for run in runs.values()}) == 1


def test_six_invite_attempts_lock_a_disabled_an_expired_and_a_no_invite_account_alike(
    site: Site, monkeypatch: pytest.MonkeyPatch
) -> None:
    off, off_code = rt.make_invited(site)
    old, old_code = rt.make_invited(site)
    bare = rt.make_user(site)  # an account that holds no invite
    with site.db() as db:
        write(db, "UPDATE accounts SET disabled=1 WHERE id=?", off.id)
        write(db, "UPDATE invites SET expires_at=? WHERE account_id=?", rt.PAST, old.id)
    kinds = {
        "disabled": (off.email, off_code),
        "expired": (old.email, old_code),
        "no invite": (bare.email, rt.other_code()),
    }
    runs = {
        kind: run_six(
            site,
            monkeypatch,
            lambda e=e, c=c: rt.use_invite(site, e, c, rt.new_passcode()),
            attempts.invite_bucket(key_of(e)),
        )
        for kind, (e, c) in kinds.items()
    }
    assert len({tuple(a.shape for a in run) for run in runs.values()}) == 1


@pytest.mark.parametrize("path", ["/auth/sign-in", "/auth/invite"])
def test_a_success_has_one_body_and_one_set_of_cookie_flags_over_http_and_https(
    anywhere: Site, path: str
) -> None:
    old = rt.session_for(anywhere, rt.make_user(anywhere), timedelta(minutes=61))
    if path == "/auth/invite":
        who, code = rt.make_invited(anywhere)
        answer = rt.use_invite(anywhere, who.email, code, rt.new_passcode(), rt.Browser(old))
    else:
        who = rt.make_user(anywhere)
        answer = rt.sign_in(anywhere, who.email, prepared()[0], rt.Browser(old))
    base, secure = "__Host-" * anywhere.https, {"Secure"} if anywhere.https else set()
    shown = {"id": who.id, "display_name": who.display_name, "profile_type": "reader"}
    assert (answer.status, answer.json) == (200, {"account": shown})
    jar = rt.by_name(answer)
    assert len(answer.cookies) == 2 and set(jar) == {base + rt.SESSION, base + rt.DEVICE}
    session_flags, device_flags = jar[base + rt.SESSION][2], jar[base + rt.DEVICE][2]
    assert {"HttpOnly", "SameSite=Lax", "Path=/", f"Max-Age={rt.SESSION_AGE}"} <= session_flags
    assert rt.DEVICE_FLAGS <= device_flags
    assert {"Secure"} & session_flags == secure and {"Secure"} & device_flags == secure
    assert rt.gone(anywhere, old)


def test_an_email_in_other_case_and_with_spaces_is_one_account_and_one_bucket(site: Site) -> None:
    user, (invited, code) = rt.make_user(site), rt.make_invited(site)
    assert rt.sign_in(site, f"  {user.email.upper()} ", prepared()[0]).status == 200
    assert rt.use_invite(site, f" {invited.email.upper()}  ", code, rt.new_passcode()).status == 200
    third = rt.make_user(site)
    for typed in (third.email, f" {third.email.upper()} ", third.email.upper()):
        assert rt.sign_in(site, typed, rt.new_passcode()).status == 401
    assert rt.rows(site, "SELECT bucket, failed_count FROM sign_in_attempts") == [
        (attempts.new_bucket(key_of(third.email)), 3)
    ]


def test_sign_out_leaves_the_device_and_its_cookie_alone(site: Site) -> None:
    user = rt.make_user(site)
    browser = rt.Browser(rt.session_for(site, user), rt.device_for(site, user))
    answer = rt.post(site, "/auth/sign-out", None, browser)
    assert answer.status == 204 and [rt.parts(c)[0] for c in answer.cookies] == [rt.SESSION]
    assert rt.rows(site, "SELECT COUNT(*) FROM devices WHERE account_id=?", user.id) == [(1,)]


def test_with_the_switch_off_the_new_posts_are_not_served_and_change_nothing(today: Site) -> None:
    """Today's list fields are proved by tests/test_auth_admin_accounts.py (line 141), left out."""
    admin, user = rt.make_user(today, "admin"), rt.make_user(today)
    invited, code = rt.make_invited(today)
    posts = (
        ("/auth/sign-in", {"email": user.email, "passcode": prepared()[0]}),
        ("/auth/invite", {"email": invited.email, "code": code, "passcode": rt.new_passcode()}),
        ("/auth/accounts", {"name": "Dana", "email": rt.fresh_email(), "profile_type": "reader"}),
        (f"/auth/accounts/{user.id}/reset", None),
    )
    before = rt.snapshot(today)
    for path, body in posts:  # signed out: today's gate refuses them all
        answer = rt.post(today, path, body)
        assert (answer.status, answer.json, answer.cookies) == (401, SIGN_IN_FIRST, []), path
    assert rt.snapshot(today) == before
    browser = rt.Browser(rt.session_for(today, admin))
    before = rt.snapshot(today)  # the Admin's own session row is part of the state now
    for path, body in posts:  # signed in as an Admin: today's server has no such route
        answer = rt.post(today, path, body, browser)
        assert (answer.status, answer.cookies) == (404, []), path
    assert rt.snapshot(today) == before


def test_every_route_and_refusal_says_no_store_and_no_referrer(site: Site) -> None:
    admin, analyst = rt.make_user(site, "admin"), rt.make_user(site, "analyst")
    boss, other = rt.Browser(rt.session_for(site, admin)), rt.Browser(rt.session_for(site, analyst))
    target, (invited, code) = rt.make_user(site), rt.make_invited(site)
    body = {"name": "Dana", "email": rt.fresh_email(), "profile_type": "reader"}
    replies = [
        (200, rt.sign_in(site, target.email, prepared()[0])),
        (401, rt.sign_in(site, target.email, rt.new_passcode())),
        (200, rt.use_invite(site, invited.email, code, rt.new_passcode())),
        (401, rt.use_invite(site, invited.email, code, rt.new_passcode())),
        (204, rt.post(site, "/auth/sign-out", None, rt.Browser(rt.session_for(site, target)))),
        (201, rt.post(site, "/auth/accounts", body, boss)),
        (403, rt.post(site, "/auth/accounts", body, other)),
        (200, rt.post(site, f"/auth/accounts/{target.id}/reset", None, boss)),
        (404, rt.post(site, "/auth/accounts/99999/reset", None, boss)),
        (200, rt.get(site, "/auth/accounts", boss)),
        (401, rt.get(site, "/auth/accounts")),
    ]
    for status, reply in replies:
        found = {k.lower(): v for k, v in reply.headers}
        assert reply.status == status
        assert found["cache-control"] == "no-store" and found["referrer-policy"] == "no-referrer"
