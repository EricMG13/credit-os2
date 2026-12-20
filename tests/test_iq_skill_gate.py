"""Frozen cases for the pure-Python verification and skill-activation gate (SA-1..SA-8)."""

import json
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone, tzinfo
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow import method_scripts

LOAN_ID = "leveraged-loans/loan-terms"
LOAN_METHOD = "cp-4-legal-covenant-interpreter"
ALPHA_DIGEST = "b6a98d9ce9a2d9149288fa3df42d377c3e42737afdcdaf714e33c0a100b51060"
BETA_DIGEST = "f2c82decdd7181cf98945929a62598db7e6b477e11f6e0eb0ae97020eff151ad"
MARKER = "SECRET_GATE_MARKER"


class _StrSub(str):
    pass


class _BytesSub(bytes):
    pass


class _DatetimeSub(datetime):
    pass


@pytest.fixture
def gate_paths(tmp_path: Path) -> tuple[Path, Path, Path]:
    texts = tmp_path / "texts"
    texts.mkdir()
    (texts / "register.json").write_text('{"entries": []}', encoding="utf-8")
    return tmp_path / "repo", tmp_path / "skills", texts


def _write_skill(skills: Path, skill_id: str, raw: bytes = b"alpha\n") -> Path:
    skill_file = skills / skill_id / "a.md"
    skill_file.parent.mkdir(parents=True, exist_ok=True)
    skill_file.write_bytes(raw)
    return skill_file


def _write_method(root: Path, method: str, raw: bytes) -> Path:
    name = f"{method_scripts.ARCHIVE}skills/{method}/SKILL.md"
    method_file = root / name
    method_file.parent.mkdir(parents=True, exist_ok=True)
    method_file.write_bytes(raw)
    (root / method_scripts.MANIFEST).write_text(
        json.dumps({"files": [{"archive_path": name, "sha256": sha256(raw).hexdigest()}]}),
        encoding="utf-8",
    )
    return method_file


def _approve_text(folder: Path, raw: bytes, approval: str) -> dict[str, tuple[str, str]]:
    notice = b"Synthetic provenance notice.\n"
    text_hash, notice_hash = sha256(raw).hexdigest(), sha256(notice).hexdigest()
    entry = {
        "id": "t1",
        "file": "t1.md",
        "sha256": text_hash,
        "licence": "Apache-2.0",
        "origin": "https://example.invalid/skills",
        "upstream_revision": "fixture-revision",
        "notice_file": "notice.txt",
        "notice_sha256": notice_hash,
        "changes": "Shortened the fixture text.",
        "approved_by": approval,
        "approved_on": "2026-12-17",
    }
    (folder / "t1.md").write_bytes(raw)
    (folder / "notice.txt").write_bytes(notice)
    (folder / "register.json").write_text(json.dumps({"entries": [entry]}), encoding="utf-8")
    return {approval: (text_hash, notice_hash)}


def _verification[T](
    verification_type: Callable[..., T], reproduction: object, skill: str, pair: object
) -> T:
    return verification_type(
        skill=skill,
        n=1,
        pair=pair,
        skill_author=11,
        key_sha256=ALPHA_DIGEST,
        key_author=12,
        reproduction=reproduction,
        by=7,
        at="2026-12-18T10:00:00+00:00",
        reason="The independent key was reproduced.",
    )


def _assert_no_leak(exc: BaseException, *secrets: str) -> None:
    text = f"{exc}\n{exc!r}"
    for secret in secrets:
        assert secret not in text


def test_sa1_find_skill_known_and_unknown() -> None:
    import deploy_workflow.iq.plugins as plugins_mod
    import deploy_workflow.iq.skill_gate as gate

    rv_method = "cp-3-relative-value-security-selection"
    expected = (
        ("leveraged-loans/loan-terms", "loan-terms", LOAN_METHOD),
        ("leveraged-loans/amendment-check", "amendment-check", LOAN_METHOD),
        ("leveraged-loans/sponsor-profile", "sponsor-profile", None),
        ("leveraged-loans/loan-relative-value", "loan-relative-value", rv_method),
    )
    for skill_id, name, method in expected:
        plugin, skill = gate.find_skill(skill_id)
        assert plugin is plugins_mod.LEVERAGED_LOANS
        assert skill == plugins_mod.MethodSkill(name, method, ())

    for valid_unknown in ("unknown-plugin/loan-terms", "leveraged-loans/unknown-skill"):
        with pytest.raises(gate.UnknownSkill) as exc_info:
            gate.find_skill(valid_unknown)
        assert isinstance(exc_info.value, LookupError)
        assert str(exc_info.value) == f"{valid_unknown}: unknown_skill"

    bad_ids: tuple[Any, ...] = (
        "loan-terms",
        "a/b/c",
        "Leveraged-Loans/loan-terms",
        "",
        f"leveraged-loans/{MARKER}",
        "leveraged-loans/secret_marker",
        "leveraged-loans/loan-terms\n",
        None,
        123,
        _StrSub("leveraged-loans/loan-terms"),
    )
    for bad_id in bad_ids:
        with pytest.raises(gate.UnknownSkill) as exc_info:
            gate.find_skill(bad_id)
        assert isinstance(exc_info.value, LookupError)
        assert str(exc_info.value) == "unknown_skill"
        _assert_no_leak(exc_info.value, MARKER, "secret_marker")

    dup_plugins = (
        plugins_mod.Plugin("alpha", "Alpha", (plugins_mod.MethodSkill("first"),)),
        plugins_mod.Plugin("beta", "Beta", (plugins_mod.MethodSkill("dup"),)),
        plugins_mod.Plugin("beta", "Beta Copy", (plugins_mod.MethodSkill("dup"),)),
    )
    with pytest.raises(ValueError, match=r"^duplicate skill id$"):
        gate.find_skill("alpha/first", dup_plugins)
    same_plugin = (
        plugins_mod.Plugin(
            "alpha",
            "Alpha",
            (plugins_mod.MethodSkill("dup"), plugins_mod.MethodSkill("dup")),
        ),
    )
    with pytest.raises(ValueError, match=r"^duplicate skill id$"):
        gate.find_skill(None, same_plugin)  # type: ignore[arg-type]


def test_sa2_shipped_skills_withheld_no_text_and_unknown_skips_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import deploy_workflow.iq.plugins as plugins_mod
    import deploy_workflow.iq.skill_gate as gate

    shipped = (
        "leveraged-loans/loan-terms",
        "leveraged-loans/amendment-check",
        "leveraged-loans/sponsor-profile",
        "leveraged-loans/loan-relative-value",
    )
    for skill_id in shipped:
        assert gate.activation_for(skill_id, ()) == gate.Activation(
            skill_id, False, "no_text", None, None, ()
        )

    def _forbid_resolve(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("sources must not be touched for unknown skills")

    monkeypatch.setattr(plugins_mod, "resolve", _forbid_resolve)
    bad_sources = plugins_mod.Sources(tmp_path / "r", tmp_path / "s", tmp_path / "t", {})
    with pytest.raises(gate.UnknownSkill) as exc_info:
        gate.activation_for("unknown-plugin/loan-terms", (), sources=bad_sources)
    assert str(exc_info.value) == "unknown-plugin/loan-terms: unknown_skill"


def test_sa3_offered_states_allowed_and_labelled(gate_paths: tuple[Path, Path, Path]) -> None:
    import deploy_workflow.iq.method_skills as ms
    import deploy_workflow.iq.plugins as plugins_mod
    import deploy_workflow.iq.skill_gate as gate

    root, skills, texts = gate_paths
    sources = plugins_mod.Sources(root, skills, texts, {})
    skill_file = _write_skill(skills, LOAN_ID)
    _write_method(root, LOAN_METHOD, b"method bytes\n")
    skill_hash = ms.skill_digest(skills, LOAN_ID)
    assert skill_hash is not None
    pair = ms.Pair(skill_hash, ms.method_digest(LOAN_METHOD, root=root))
    repro = ms.Reproduction(pair, ALPHA_DIGEST, BETA_DIGEST, True, "2026-12-18T09:00:00+00:00")
    verification = _verification(ms.Verification, repro, LOAN_ID, pair)
    sibling = _write_skill(skills, "leveraged-loans/amendment-check")
    sibling.with_name("linked.md").symlink_to(sibling)

    results = [gate.activation_for(LOAN_ID, (verification,), sources=sources)]
    results.append(gate.activation_for(LOAN_ID, (), sources=sources))
    skill_file.write_bytes(b"Alpha\n")
    results.append(gate.activation_for(LOAN_ID, (verification,), sources=sources))
    skill_file.write_bytes(b"alpha\n")
    _write_method(root, LOAN_METHOD, b"Method bytes\n")
    results.append(gate.activation_for(LOAN_ID, (verification,), sources=sources))
    withdrawn = replace(
        verification, withdrawn=ms.Withdrawal(7, "2026-12-18T11:00:00+00:00", "Withdraw.")
    )
    results.append(gate.activation_for(LOAN_ID, (withdrawn,), sources=sources))

    assert [(r.allowed, r.withheld, r.status, r.label, r.texts) for r in results] == [
        (True, None, "verified", "verified", ()),
        (True, None, "not_verified", "unverified", ()),
        (True, None, "changed_since_verified", "unverified", ()),
        (True, None, "method_changed", "unverified", ()),
        (True, None, "not_verified", "unverified", ()),
    ]
    assert all(r.skill_id == LOAN_ID for r in results)

    _write_skill(skills, "example/with-text")
    approvals = _approve_text(texts, b"Registered text.\n", "D-test-1")
    skill_def = plugins_mod.MethodSkill("with-text", texts=("t1",))
    text_plugin = (plugins_mod.Plugin("example", "Example", (skill_def,)),)
    text_sources = plugins_mod.Sources(root, skills, texts, approvals)
    assert gate.activation_for(
        "example/with-text", (), plugins=text_plugin, sources=text_sources
    ) == gate.Activation("example/with-text", True, None, "not_verified", "unverified", ("t1",))


def test_sa4_withheld_states_blocked(gate_paths: tuple[Path, Path, Path]) -> None:
    import deploy_workflow.iq.plugins as plugins_mod
    import deploy_workflow.iq.skill_gate as gate

    root, skills, texts = gate_paths
    empty_sources = plugins_mod.Sources(root, skills, texts, {})
    skill_file = _write_skill(skills, LOAN_ID)
    method_file = _write_method(root, LOAN_METHOD, b"method bytes\n")

    skill_file.with_name("linked.md").symlink_to(skill_file)
    symlink_act = gate.activation_for(LOAN_ID, (), sources=empty_sources)
    skill_file.with_name("linked.md").unlink()

    method_file.write_bytes(b"altered method bytes\n")
    method_act = gate.activation_for(LOAN_ID, (), sources=empty_sources)

    text_skill = "example/with-text"
    _write_skill(skills, text_skill)
    skill_def = plugins_mod.MethodSkill("with-text", texts=("t1",))
    text_plugin = (plugins_mod.Plugin("example", "Example", (skill_def,)),)
    unreg_act = gate.activation_for(text_skill, (), plugins=text_plugin, sources=empty_sources)

    approvals = _approve_text(texts, b"Original fixture.\n", "D-test-1")
    (texts / "t1.md").write_text("tampered fixture\n", encoding="utf-8")
    reg_sources = plugins_mod.Sources(root, skills, texts, approvals)
    reg_act = gate.activation_for(text_skill, (), plugins=text_plugin, sources=reg_sources)

    acts = (symlink_act, unreg_act, reg_act, method_act)
    assert [act.withheld for act in acts] == [
        "skill_refused",
        "text_not_registered",
        "register_refused",
        "method_refused",
    ]
    assert all(
        not a.allowed and a.status is None and a.label is None and a.texts == () for a in acts
    )


def test_sa5_build_reproduction_matching_pair() -> None:
    import deploy_workflow.iq.method_skills as ms
    import deploy_workflow.iq.skill_gate as gate

    pair = ms.Pair("a" * 64, "b" * 64)
    at = datetime(2026, 12, 18, 10, 30, 0, tzinfo=timezone(timedelta(hours=1)))
    repro = gate.build_reproduction(gate.RunCapture(pair, pair, b"alpha\n", b"beta\n", True, at))
    assert repro == ms.Reproduction(
        pair, ALPHA_DIGEST, BETA_DIGEST, True, "2026-12-18T09:30:00+00:00"
    )


def test_sa6_build_reproduction_changed_pair_forces_not_passed() -> None:
    import deploy_workflow.iq.method_skills as ms
    import deploy_workflow.iq.skill_gate as gate

    at = datetime(2026, 12, 18, 9, 29, 59, tzinfo=UTC)
    cases = (
        (ms.Pair("a" * 64, "b" * 64), ms.Pair("c" * 64, "b" * 64)),
        (ms.Pair("a" * 64, "b" * 64), ms.Pair("a" * 64, "d" * 64)),
        (ms.Pair("a" * 64, None), ms.Pair("a" * 64, "b" * 64)),
    )
    for pair_before, pair_after in cases:
        repro = gate.build_reproduction(
            gate.RunCapture(pair_before, pair_after, b"alpha\n", b"beta\n", True, at)
        )
        assert repro.pair == pair_before
        assert repro.passed is False
        with pytest.raises(ms.EvidenceRefused) as refused_before:
            ms.evidence(_verification(ms.Verification, repro, LOAN_ID, pair_before))
        assert refused_before.value.code == "not_reproduced"
        with pytest.raises(ms.EvidenceRefused) as refused_after:
            ms.evidence(_verification(ms.Verification, repro, LOAN_ID, pair_after))
        assert refused_after.value.code == "version"


def test_sa7_build_reproduction_never_upgrades_false() -> None:
    import deploy_workflow.iq.method_skills as ms
    import deploy_workflow.iq.skill_gate as gate

    pair = ms.Pair("a" * 64, "b" * 64)
    at = datetime(2026, 12, 18, 9, 30, 0, tzinfo=UTC)
    repro = gate.build_reproduction(gate.RunCapture(pair, pair, b"alpha\n", b"beta\n", False, at))
    assert repro.pair == pair
    assert repro.passed is False


def test_sa8_build_reproduction_rejects_bad_inputs_without_leaking() -> None:
    import deploy_workflow.iq.method_skills as ms
    import deploy_workflow.iq.skill_gate as gate

    pair = ms.Pair("a" * 64, "b" * 64)
    key_secret, out_secret = b"key-secret-marker\n", b"output-secret-marker\n"
    valid_at = datetime(2026, 12, 18, 9, 30, 0, tzinfo=UTC)
    valid = gate.RunCapture(pair, pair, key_secret, out_secret, True, valid_at)
    assert "key-secret-marker" not in repr(valid) and "output-secret-marker" not in repr(valid)
    assert "key_bytes" not in repr(valid) and "output_bytes" not in repr(valid)

    class _RunCaptureSub(gate.RunCapture):
        pass

    class _PairSub(ms.Pair):
        pass

    class _BadTz(tzinfo):
        def utcoffset(self, _dt: datetime | None, /) -> timedelta | None:
            raise ValueError("tz-secret-marker")

    bad_digest, upper_digest, short_digest = "bad-digest-marker", "A" * 64, "a" * 63
    secrets = (
        "key-secret-marker",
        "output-secret-marker",
        "tz-secret-marker",
        bad_digest,
        upper_digest,
        short_digest,
    )
    type_cases: tuple[Any, ...] = (
        None,
        _RunCaptureSub(pair, pair, key_secret, out_secret, True, valid_at),
        replace(valid, pair_before=("a" * 64, None)),  # type: ignore[arg-type]
        replace(valid, pair_after=_PairSub("a" * 64, None)),
        replace(valid, pair_before=ms.Pair(_StrSub("a" * 64), None)),
        replace(valid, pair_after=ms.Pair("a" * 64, _StrSub("b" * 64))),
        replace(valid, key_bytes="key-secret-marker"),  # type: ignore[arg-type]
        replace(valid, key_bytes=bytearray(key_secret)),  # type: ignore[arg-type]
        replace(valid, output_bytes=_BytesSub(out_secret)),
        replace(valid, passed=1),  # type: ignore[arg-type]
        replace(valid, passed=0),  # type: ignore[arg-type]
        replace(valid, at="2026-12-18T09:30:00+00:00"),  # type: ignore[arg-type]
        replace(valid, at=date(2026, 12, 18)),  # type: ignore[arg-type]
        replace(valid, at=_DatetimeSub(2026, 12, 18, 9, 30, tzinfo=UTC)),
    )
    for bad_capture in type_cases:
        with pytest.raises(TypeError) as exc_info:
            gate.build_reproduction(bad_capture)
        _assert_no_leak(exc_info.value, *secrets)

    value_cases: tuple[Any, ...] = (
        replace(valid, pair_before=ms.Pair(short_digest, None)),
        replace(valid, pair_before=ms.Pair(upper_digest, None)),
        replace(valid, pair_after=ms.Pair("a" * 64, short_digest)),
        replace(valid, pair_after=ms.Pair(bad_digest, None)),
        replace(valid, at=datetime(2026, 12, 18, 9, 30, 0)),
        replace(valid, at=datetime(1, 1, 1, 0, 0, tzinfo=timezone(timedelta(hours=1)))),
        replace(valid, at=datetime(2026, 12, 18, 9, 30, tzinfo=_BadTz())),
    )
    for bad_capture in value_cases:
        with pytest.raises(ValueError) as exc_info:
            gate.build_reproduction(bad_capture)
        _assert_no_leak(exc_info.value, *secrets)
