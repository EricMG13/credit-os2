"""Causal tests for 40A publication authority and the HTTP composition root."""

import hashlib
import json
import secrets
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial

import pytest

import react_frontend
from deploy_workflow.accounts import entitlements, sessions, store
from deploy_workflow.iq import claims_policy
from deploy_workflow.iq import publication_authority as authority
from deploy_workflow.storage_core.publications import UserFeatureGrantDto

pytest_plugins = ["test_iq_10b_e2e_controls"]

_ACTIVATION = "/admin/publication-activation"
_VENUE = "d04a-isolated-proof"
_BUILD = "a" * 40

_VECTORS = (
    (
        "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
        "",
        (
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
            "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
        ),
    ),
    (
        "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
        "72",
        (
            "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
            "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"
        ),
    ),
    (
        "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
        "af82",
        (
            "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac"
            "18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"
        ),
    ),
)


@pytest.mark.parametrize(("public", "message", "signature"), _VECTORS)
def test_ex_40a_01_rfc_vectors(public, message, signature):
    key, body, signed = map(bytes.fromhex, (public, message, signature))
    verify = authority.verify_ed25519
    assert verify(key, body, signed)
    assert not verify(key, body + b"!", signed)
    assert not verify(key, body, bytes([signed[0] ^ 1]) + signed[1:])
    assert not verify(
        key,
        body,
        signed[:32] + (2**252 + 27742317777372353535851937790883648493).to_bytes(32, "little"),
    )
    assert not verify(bytes([255]) * 32, body, signed)
    assert not verify(key, body, bytes([255]) * 32 + signed[32:])
    assert not verify(key[:-1], body, signed)
    assert not verify(key, body, signed[:-1])


def _encode(point):
    x, y, z, _ = point
    inverse = pow(z, -1, authority._P)
    x, y = x * inverse % authority._P, y * inverse % authority._P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


class ProofKey:
    """Ephemeral RFC 8032 signer for isolated offline fixtures."""

    def __init__(self):
        hashed = hashlib.sha512(secrets.token_bytes(32)).digest()
        self.scalar = int.from_bytes(hashed[:32], "little") & ((1 << 254) - 8) | (1 << 254)
        self.prefix = hashed[32:]
        self.public = _encode(authority._multiply(authority._BASE, self.scalar))
        self.config = authority.PublicationConfig(
            _BUILD, _VENUE, hashlib.sha256(self.public).hexdigest()
        )

    def envelope(self, authors, audience, **changes):
        payload = {
            "version": "1",
            "state": "d04a_controlled_proof",
            "policy_digest": claims_policy.SHIPPED_V2.policy_digest,
            "build_sha": _BUILD,
            "venue": _VENUE,
            "allowed_authors": list(authors),
            "allowed_audience": list(audience),
            "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        } | changes
        body = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode()
        nonce = int.from_bytes(hashlib.sha512(self.prefix + body).digest(), "little") % authority._L
        nonce_point = _encode(authority._multiply(authority._BASE, nonce))
        challenge = int.from_bytes(
            hashlib.sha512(nonce_point + self.public + body).digest(), "little"
        )
        response = (nonce + challenge * self.scalar) % authority._L
        return {
            "signed_payload": payload,
            "public_key_hex": self.public.hex(),
            "signature_hex": (nonce_point + response.to_bytes(32, "little")).hex(),
        }


def configure(wave, monkeypatch, *, scenario=None, catalog=None):
    wave.root.mkdir(exist_ok=True)
    key = ProofKey()
    make_server = react_frontend.make_server
    options = {"publication_config": key.config}
    if catalog is not None:
        options["shared_catalog_dir"] = catalog
    with monkeypatch.context() as patch:
        patch.setattr(react_frontend, "make_server", partial(make_server, **options))
        wave.start(scenario)
    return key


def activate_wave(wave, monkeypatch, *, include_other=False):
    key = configure(wave, monkeypatch)
    readers = [wave.owner.id]
    if include_other:
        with closing(store.open_db(wave.accounts)) as db:
            readers.extend(
                account.id for account in store.list_accounts(db) if account.id not in readers
            )
    wave.post(_ACTIVATION, key.envelope([wave.owner.id], readers))
    return key


def _create(wave, **options):
    draft = wave.post(
        "/notes", {"title": "Credit view", "text": "Maturities staggered."} | options, status=201
    )
    return f"/notes/{draft['id']}", {"rev": draft["rev"], "operation_id": f"op-{draft['id']}"}


def _host(wave):
    return closing(entitlements.open_host_private(wave.host, shared_root=wave.root))


def test_ex_40a_02_default_is_held(wave):
    wave.root.mkdir()
    wave.start()
    path, request = _create(wave)
    preview = wave.post(path + "/publish-preview", {"rev": request["rev"]})
    assert wave.call("GET", f"/iq{path}/publish-preview?rev={request['rev']}") == preview
    assert not preview["eligible"]
    assert preview["authorityState"] == "held"
    assert preview["authorityReasons"] == ["owner_decisions_pending"]
    assert wave.post(path + "/publish", request, status=422) == {"error": "owner_decisions_pending"}
    assert wave.rows("SELECT COUNT(*) FROM pub_operations") == [(0,)]
    with _host(wave) as db:
        assert db.execute("SELECT COUNT(*) FROM note_publications").fetchone()[0] == 0


def test_get_publish_preview_matches_post_under_active_grant(wave, monkeypatch):
    activate_wave(wave, monkeypatch, include_other=True)
    path, request = _create(wave)
    route = f"/iq{path}/publish-preview"
    query = f"{route}?rev={request['rev']}"
    audience = wave.post(path + "/publish-preview", request)["intendedAudience"]
    first, second = audience[:2]
    payload = {"rev": request["rev"], "intended_audience": [first, second]}
    for flag, eligible in (("1", True), ("true", True), ("0", False), ("false", False)):
        body = payload | {"eligible_rows_only": eligible}
        expected = wave.call("POST", route, body)
        base = f"{query}&eligible_rows_only={flag}&intended_audience={first}"
        assert wave.call("GET", f"{base},{second}") == expected
        assert wave.call("GET", f"{base}&intended_audience={second}") == expected
    assert wave.rows("SELECT COUNT(*) FROM pub_operations") == [(0,)]
    with _host(wave) as db:
        assert db.execute("SELECT COUNT(*) FROM note_publications").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("query", "status", "error"),
    [
        ("", 400, "invalid_request"),
        ("rev=0", 400, "invalid_request"),
        ("rev=1&rev=1", 400, "invalid_request"),
        ("rev=1&eligible_rows_only=maybe", 400, "invalid_request"),
        ("rev=1&intended_audience=", 422, "audience_not_in_grant"),
        ("rev=1&intended_audience=1,1", 422, "audience_not_in_grant"),
    ],
)
def test_get_publish_preview_rejects_invalid_query(wave, query, status, error):
    wave.root.mkdir()
    wave.start()
    path, _ = _create(wave)
    assert wave.call("GET", f"/iq{path}/publish-preview?{query}", status=status) == {"error": error}


def _ordinary_author(wave):
    with closing(store.open_db(wave.accounts)) as db:
        account = next(
            account for account in store.list_accounts(db) if account.id != wave.owner.id
        )
        with store.write_transaction(db):
            db.execute("UPDATE accounts SET profile_type='analyst' WHERE id=?", (account.id,))
        token = sessions.mint_session(db, account.id, now=datetime.now(UTC))
    with _host(wave) as db, db:
        entitlements.grant_feature(
            db,
            UserFeatureGrantDto(
                account.id, "iq_research_notes", True, wave.owner.id, datetime.now(UTC).isoformat()
            ),
        )
    return account.id, token


@pytest.mark.parametrize("explicit", [False, True])
def test_unknown_intended_recipient_blocks_preview_and_commit(wave, monkeypatch, explicit):
    key = configure(wave, monkeypatch)
    unknown = 987654
    audience = [wave.owner.id, unknown]
    wave.post(_ACTIVATION, key.envelope([wave.owner.id], audience))
    path, request = _create(wave)
    if explicit:
        request |= {"intended_audience": audience}
    preview = wave.post(path + "/publish-preview", request)
    assert preview["intendedAudience"] == audience
    assert [row["id"] for row in preview["availableAudience"]] == [wave.owner.id]
    assert not preview["eligible"]
    assert preview["blockingReasons"] == [
        {
            "code": "unresolved_recipient",
            "subject": "audience",
            "message": "Every intended recipient must resolve to an identifiable account "
            "before publication.",
        }
    ]
    assert wave.post(path + "/publish", request, status=422) == {"error": "unresolved_recipient"}
    assert not wave.rows("SELECT status FROM pub_operations")
    selected = request | {"intended_audience": [wave.owner.id]}
    assert wave.post(path + "/publish", selected)["publicationStatus"] == "published"


def test_operation_ids_are_author_scoped_and_legacy_prefix_is_reserved(wave, monkeypatch):
    key = configure(wave, monkeypatch)
    other, token = _ordinary_author(wave)
    wave.post(_ACTIVATION, key.envelope([wave.owner.id, other], [wave.owner.id, other]))
    path, request = _create(wave)
    reserved = request | {"operation_id": "legacy:reserved"}
    for action in ("/publish-preview", "/publish"):
        assert wave.post(path + action, reserved, status=400) == {"error": "invalid_request"}
    draft = wave.post(
        "/notes", {"title": "Other", "text": "Different draft."}, token=token, status=201
    )
    publications = (
        wave.post(path + "/publish", request),
        wave.post(f"/notes/{draft['id']}/publish", request | {"rev": draft["rev"]}, token=token),
    )
    assert [row["replayed"] for row in publications] == [False, False]
    assert [row["publicationReceipt"]["trace"]["operationId"] for row in publications] == [
        request["operation_id"]
    ] * 2
    assert len(wave.rows("SELECT DISTINCT operation_id FROM pub_operations")) == 2
    # An edition recorded before namespacing still accepts the same request.
    with wave.deps.store.write() as db:
        db.execute(
            "UPDATE pub_operations SET operation_id=? WHERE actor_id=?",
            (request["operation_id"], wave.owner.id),
        )
    assert wave.post(path + "/publish", request) == publications[0] | {"replayed": True}


@pytest.mark.parametrize(
    "changes",
    [
        {"state": "d04b_named_pilot"},
        {"state": "wider_availability"},
        {"build_sha": "b" * 40},
        {"venue": "other"},
        {"expires_at": "2020-01-01T00:00:00Z"},
        {"policy_digest": "b" * 64},
    ],
)
def test_ex_40a_03_04_reject_scope_changes(wave, monkeypatch, changes):
    key = configure(wave, monkeypatch)
    envelope = key.envelope([wave.owner.id], [wave.owner.id], **changes)
    refused = wave.post(_ACTIVATION, envelope, status=422)
    if "state" in changes:
        assert refused == {"error": "authority_state_not_permitted"}
    with _host(wave) as db:
        assert db.execute("SELECT COUNT(*) FROM adm_audit_log").fetchone()[0] == 0


def test_ex_40a_03_04_ordinary_author_and_atomic_admin_audit(wave, monkeypatch):
    key = configure(wave, monkeypatch)
    actor, token = _ordinary_author(wave)
    signed = key.envelope([actor], [actor])
    assert wave.post(_ACTIVATION, signed, token=token, status=403) == {"error": "forbidden"}
    assert wave.post(_ACTIVATION + "/revoke", {}, token=token, status=403) == {"error": "forbidden"}
    wave.post(_ACTIVATION, signed["signed_payload"], status=422)
    wave.post(_ACTIVATION, ProofKey().envelope([actor], [actor]), status=422)
    wave.post(_ACTIVATION, signed)
    path, request = _create(wave)
    assert wave.post(path + "/publish", request, status=422)["error"] == "owner_decisions_pending"
    draft = wave.post(
        "/notes", {"title": "Analyst", "text": "No figures."}, token=token, status=201
    )
    action = f"/notes/{draft['id']}/publish"
    body = {"rev": draft["rev"], "operation_id": "analyst-author"}
    assert (
        wave.post(action, body | {"intended_audience": [wave.owner.id]}, token=token, status=422)[
            "error"
        ]
        == "audience_not_in_grant"
    )
    check = wave.post(action + "-preview", body, token=token)
    assert check["authorityState"] == "d04a_controlled_proof" and check["eligible"]
    assert check["intendedAudience"] == [actor]
    assert check["availableAudience"][0]["id"] == actor
    assert wave.post(action, body, token=token)["publicationStatus"] == "published"
    assert not claims_policy.SHIPPED_V2.approved
    with _host(wave) as db:
        db.execute(
            "CREATE TRIGGER fail_audit BEFORE INSERT ON adm_audit_log "
            "BEGIN SELECT RAISE(ABORT, 'test rollback'); END"
        )
        with pytest.raises(sqlite3.IntegrityError):
            authority.revoke_activation(db, actor_id=wave.owner.id, now=datetime.now(UTC))
        raw = db.execute(
            "SELECT value_json FROM adm_settings WHERE key=?", (authority.ACTIVATION_KEY,)
        )
        assert json.loads(raw.fetchone()[0]) == signed
        db.execute("DROP TRIGGER fail_audit")
    wave.post(_ACTIVATION + "/revoke", {})
    with _host(wave) as db:
        assert (
            db.execute(
                "SELECT COUNT(*) FROM adm_audit_log WHERE target=?", (authority.ACTIVATION_KEY,)
            ).fetchone()[0]
            == 2
        )
    assert wave.post(action, body | {"operation_id": "new"}, token=token, status=409)
    assert wave.post(path + "/publish", request, status=422)["error"] == "owner_decisions_pending"


def test_revoked_activation_envelope_cannot_be_replayed(wave, monkeypatch):
    key = configure(wave, monkeypatch)
    audience = [wave.owner.id]
    signed = key.envelope(audience, audience)
    assert wave.post(_ACTIVATION, signed) == {"authorityState": "d04a_controlled_proof"}

    with _host(wave) as db:
        db.execute(
            "CREATE TRIGGER fail_audit BEFORE INSERT ON adm_audit_log "
            "BEGIN SELECT RAISE(ABORT, 'test rollback'); END"
        )
        assert wave.post(_ACTIVATION + "/revoke", {}, status=503) == {"error": "notes_unavailable"}
        revoked = db.execute(
            "SELECT value_json FROM adm_settings WHERE key = ?",
            ("iq_publication_revoked_envelopes",),
        ).fetchone()
        assert revoked is None
        assert authority.active_grant(db, config=key.config, now=datetime.now(UTC)) is not None
        db.execute("DROP TRIGGER fail_audit")

    assert wave.post(_ACTIVATION + "/revoke", {}) == {"revoked": True}
    uppercase = signed | {
        "public_key_hex": signed["public_key_hex"].upper(),
        "signature_hex": signed["signature_hex"].upper(),
    }
    assert uppercase != signed
    for replay in (signed, uppercase):
        assert wave.post(_ACTIVATION, replay, status=422) == {"error": "authority_revoked"}

    expires_at = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    fresh = key.envelope(audience, audience, expires_at=expires_at)
    assert wave.post(_ACTIVATION, fresh) == {"authorityState": "d04a_controlled_proof"}
    assert wave.post(_ACTIVATION, signed, status=422) == {"error": "authority_revoked"}


def _seed_setting(db, key, raw):
    db.execute(
        "INSERT OR REPLACE INTO adm_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
        (key, raw, store.utc_text(datetime.now(UTC))),
    )


def _signed_digest(signed):
    return hashlib.sha256(authority.canonical_json(signed).encode("ascii")).hexdigest()


def test_superseded_activation_envelopes_cannot_be_replayed(wave, monkeypatch):
    key = configure(wave, monkeypatch)
    audience = [wave.owner.id]
    first = key.envelope(audience, audience)
    expiry = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    second = key.envelope(audience, audience, expires_at=expiry)
    activated = {"authorityState": "d04a_controlled_proof"}

    assert wave.post(_ACTIVATION, first) == activated
    assert wave.post(_ACTIVATION, second) == activated
    assert wave.post(_ACTIVATION, second) == activated
    assert wave.post(_ACTIVATION, first, status=422) == {"error": "authority_revoked"}
    with _host(wave) as db:
        row = db.execute(
            "SELECT value_json FROM adm_settings WHERE key = ?", (authority.REVOKED_ENVELOPES_KEY,)
        ).fetchone()
        assert json.loads(row[0]) == [_signed_digest(first)]
        grant = authority.active_grant(db, config=key.config, now=datetime.now(UTC))
        assert grant is not None and grant.expires_at == datetime.fromisoformat(expiry)

    assert wave.post(_ACTIVATION + "/revoke", {}) == {"revoked": True}
    for signed in (first, second):
        assert wave.post(_ACTIVATION, signed, status=422) == {"error": "authority_revoked"}


@pytest.mark.parametrize("historical_action", ["revoke", "record"])
def test_pre_upgrade_activation_audit_blocks_replay(wave, monkeypatch, caplog, historical_action):
    key = configure(wave, monkeypatch)
    audience = [wave.owner.id]
    now = datetime.now(UTC)
    stamp = store.utc_text(now)
    old = key.envelope(audience, audience)
    fresh = key.envelope(audience, audience, expires_at=(now + timedelta(hours=2)).isoformat())
    marker = {"revoked": True, "revoked_at": stamp}
    current = marker if historical_action == "revoke" else fresh
    old_json = authority.canonical_json(old)
    current_json = authority.canonical_json(current)
    with _host(wave) as db, db:
        _seed_setting(db, authority.ACTIVATION_KEY, current_json)
        db.execute(
            """INSERT INTO adm_audit_log
               (actor_id, action, target, before_json, after_json, reason, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                wave.owner.id,
                f"publication_activation_{historical_action}",
                authority.ACTIVATION_KEY,
                old_json,
                current_json,
                "IQ controlled publication proof",
                stamp,
            ),
        )
    assert wave.post(_ACTIVATION, old, status=422) == {"error": "authority_revoked"}
    with _host(wave) as db, db:
        _seed_setting(db, authority.ACTIVATION_KEY, old_json)
        assert authority.active_grant(db, config=key.config, now=now) is None
        _seed_setting(db, authority.ACTIVATION_KEY, current_json)
    assert "Stored publication activation is revoked by history." in caplog.messages
    assert wave.post(_ACTIVATION, fresh) == {"authorityState": "d04a_controlled_proof"}
    with _host(wave) as db:
        row = db.execute(
            "SELECT value_json FROM adm_settings WHERE key = ?", (authority.REVOKED_ENVELOPES_KEY,)
        ).fetchone()
        assert json.loads(row[0]) == [_signed_digest(old)]


@pytest.mark.parametrize(
    ("raw_register", "refusal"),
    [
        (None, "authority_revoked"),
        ("corrupt", "invalid_activation"),
        ('["not-hex"]', "invalid_activation"),
    ],
)
def test_active_grant_fails_closed_for_revoked_or_invalid_register(
    wave, monkeypatch, raw_register, refusal
):
    key = configure(wave, monkeypatch)
    audience = [wave.owner.id]
    signed = key.envelope(audience, audience)
    assert wave.post(_ACTIVATION, signed) == {"authorityState": "d04a_controlled_proof"}
    now = datetime.now(UTC)
    with _host(wave) as db:
        with db:
            db.execute("PRAGMA ignore_check_constraints = ON")
            if raw_register is None:
                raw_register = json.dumps([_signed_digest(signed)])
            _seed_setting(db, authority.REVOKED_ENVELOPES_KEY, raw_register)
            db.execute("PRAGMA ignore_check_constraints = OFF")
        assert authority.active_grant(db, config=key.config, now=now) is None
        with pytest.raises(authority.ActivationRefused, match=f"^{refusal}$"):
            authority.record_activation(
                db, signed, actor_id=wave.owner.id, config=key.config, now=now
            )


@pytest.mark.parametrize("corrupt_activation", [False, True])
def test_emergency_revoke_rebuilds_corrupt_register(wave, monkeypatch, caplog, corrupt_activation):
    key = configure(wave, monkeypatch)
    audience = [wave.owner.id]
    first = key.envelope(audience, audience)
    expiry = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    second = key.envelope(audience, audience, expires_at=expiry)
    wave.post(_ACTIVATION, first)
    wave.post(_ACTIVATION, second)
    with _host(wave) as db, db:
        db.execute("PRAGMA ignore_check_constraints = ON")
        _seed_setting(db, authority.REVOKED_ENVELOPES_KEY, "corrupt")
        if corrupt_activation:
            _seed_setting(db, authority.ACTIVATION_KEY, "corrupt")

    assert wave.post(_ACTIVATION + "/revoke", {}) == {"revoked": True}
    revoked = (first, second)
    with _host(wave) as db:
        raw, stamp = db.execute(
            "SELECT value_json, updated_at FROM adm_settings WHERE key = ?",
            (authority.ACTIVATION_KEY,),
        ).fetchone()
        assert json.loads(raw) == {"revoked": True, "revoked_at": stamp}
        before, after = db.execute(
            "SELECT before_json, after_json FROM adm_audit_log WHERE target = ? AND action = ?",
            (authority.ACTIVATION_KEY, "publication_activation_revoke"),
        ).fetchone()
        assert before == ("corrupt" if corrupt_activation else authority.canonical_json(second))
        assert after == raw
        row = db.execute(
            "SELECT value_json FROM adm_settings WHERE key = ?", (authority.REVOKED_ENVELOPES_KEY,)
        ).fetchone()
        assert json.loads(row[0]) == sorted(_signed_digest(envelope) for envelope in revoked)
    for envelope in revoked:
        assert wave.post(_ACTIVATION, envelope, status=422) == {"error": "authority_revoked"}
    malformed = "Existing publication activation value was malformed during revoke."
    malformed_register = "Existing publication revocation register was malformed during revoke."
    assert (malformed in caplog.messages) is corrupt_activation
    assert malformed_register in caplog.messages


@pytest.mark.parametrize("venue", ["production", "desk", "unconfigured"])
def test_ex_40a_04_forbidden_venues(wave, monkeypatch, venue):
    key = configure(wave, monkeypatch)
    config = replace(key.config, venue=venue)
    with (
        _host(wave) as db,
        pytest.raises(authority.ActivationRefused, match="authority_venue_mismatch"),
    ):
        authority.record_activation(
            db,
            key.envelope([wave.owner.id], [wave.owner.id], venue=venue),
            config=config,
            actor_id=wave.owner.id,
            now=datetime.now(UTC),
        )
