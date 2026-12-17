"""Frozen cases for the Leveraged Loans manifest and skill resolution."""

import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, fields, replace
from hashlib import sha256
from pathlib import Path
from typing import TypeVar

import pytest

from deploy_workflow import method_scripts

LOAN_ID = "leveraged-loans/loan-terms"
LOAN_METHOD = "cp-4-legal-covenant-interpreter"
MARKER = "private-fixture-marker"
VerificationT = TypeVar("VerificationT")


@dataclass(frozen=True)
class FixturePaths:
    root: Path
    skills: Path
    texts: Path


@pytest.fixture
def paths(tmp_path: Path) -> FixturePaths:
    texts = tmp_path / "texts"
    texts.mkdir()
    (texts / "register.json").write_text('{"entries": []}', encoding="utf-8")
    return FixturePaths(tmp_path / "repo", tmp_path / "skills", texts)


def _write_skill(skills: Path, skill_id: str, raw: bytes = b"alpha\n") -> Path:
    skill_file = skills / skill_id / "a.md"
    skill_file.parent.mkdir(parents=True, exist_ok=True)
    skill_file.write_bytes(raw)
    return skill_file


def _write_method(root: Path, raw: bytes) -> Path:
    name = f"{method_scripts.ARCHIVE}skills/{LOAN_METHOD}/SKILL.md"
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


def _verification(
    verification_type: Callable[..., VerificationT],
    reproduction_type: Callable[..., object],
    skill: str,
    pair: object,
) -> VerificationT:
    key_hash = "ab" * 32
    return verification_type(
        skill=skill,
        n=1,
        pair=pair,
        skill_author=11,
        key_sha256=key_hash,
        key_author=12,
        reproduction=reproduction_type(
            pair=pair,
            key_sha256=key_hash,
            output_sha256="cd" * 32,
            passed=True,
            at="2026-12-17T09:00:00+00:00",
        ),
        by=13,
        at="2026-12-17T10:00:00+00:00",
        reason="The independent key was reproduced.",
    )


def _snapshot(root: Path) -> dict[str, bytes | None]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes() if path.is_file() else None
        for path in root.rglob("*")
    }


def test_ll1_shipped_leveraged_loans_is_unavailable_with_four_no_text() -> None:
    import deploy_workflow.iq.plugins

    plugins = deploy_workflow.iq.plugins
    state = plugins.resolve(plugins.LEVERAGED_LOANS, ())

    assert state.plugin == "leveraged-loans"
    assert state.available is False
    assert state.reasons == (
        ("loan-terms", "no_text"),
        ("amendment-check", "no_text"),
        ("sponsor-profile", "no_text"),
        ("loan-relative-value", "no_text"),
    )
    assert tuple((item.name, item.withheld) for item in state.skills) == state.reasons
    assert all(item.status is None and item.label is None for item in state.skills)


def test_ll1_states_on_fixtures(paths: FixturePaths) -> None:
    import deploy_workflow.iq.plugins

    import deploy_workflow.iq.method_skills

    plugins = deploy_workflow.iq.plugins
    ms = deploy_workflow.iq.method_skills
    plugin = plugins.LEVERAGED_LOANS
    sources = plugins.Sources(paths.root, paths.skills, paths.texts, {})
    skill_file = _write_skill(paths.skills, LOAN_ID)
    method_file = _write_method(paths.root, b"method bytes\n")
    skill_hash = ms.skill_digest(paths.skills, LOAN_ID)
    assert skill_hash is not None
    pair = ms.Pair(skill_hash, ms.method_digest(LOAN_METHOD, root=paths.root))
    verification = _verification(ms.Verification, ms.Reproduction, LOAN_ID, pair)

    states = [plugins.resolve(plugin, (verification,), sources)]
    states.append(plugins.resolve(plugin, (), sources))
    skill_file.write_bytes(b"Alpha\n")
    states.append(plugins.resolve(plugin, (verification,), sources))
    skill_file.write_bytes(b"alpha\n")

    method_file.write_bytes(b"Method bytes\n")
    states.append(plugins.resolve(plugin, (verification,), sources))
    _write_method(paths.root, b"Method bytes\n")
    states.append(plugins.resolve(plugin, (verification,), sources))

    withdrawn = replace(
        verification,
        withdrawn=ms.Withdrawal(13, "2026-12-18T10:00:00+00:00", "Withdraw this record."),
    )
    states.append(plugins.resolve(plugin, (withdrawn,), sources))
    skill_file.with_name("linked.md").symlink_to(skill_file)
    states.append(plugins.resolve(plugin, (verification,), sources))

    items = [state.skills[0] for state in states]
    assert all(item.name == "loan-terms" for item in items)
    assert [(item.withheld, item.status, item.label) for item in items] == [
        (None, "verified", "verified"),
        (None, "not_verified", "unverified"),
        (None, "changed_since_verified", "unverified"),
        ("method_refused", None, None),
        (None, "method_changed", "unverified"),
        (None, "not_verified", "unverified"),
        ("skill_refused", None, None),
    ]
    assert [state.available for state in states] == [True, True, True, False, True, True, False]


def test_ll1_an_unverified_skill_is_offered_and_labelled(paths: FixturePaths) -> None:
    import deploy_workflow.iq.plugins

    plugins = deploy_workflow.iq.plugins
    _write_skill(paths.skills, "example/plain")
    plugin = plugins.Plugin("example", "Example", (plugins.MethodSkill("plain"),))
    sources = plugins.Sources(paths.root, paths.skills, paths.texts, {})

    state = plugins.resolve(plugin, (), sources)

    assert state.available is True
    assert state.reasons == ()
    (item,) = state.skills
    assert (item.withheld, item.status, item.label) == (None, "not_verified", "unverified")


def test_ll1_a_text_absent_from_the_register_withholds_the_skill(paths: FixturePaths) -> None:
    import deploy_workflow.iq.plugins

    plugins = deploy_workflow.iq.plugins
    _write_skill(paths.skills, "example/text")
    plugin = plugins.Plugin("example", "Example", (plugins.MethodSkill("text", texts=("t1",)),))
    sources = plugins.Sources(paths.root, paths.skills, paths.texts, {})

    state = plugins.resolve(plugin, (), sources)

    assert state.available is False
    assert state.reasons == (("text", "text_not_registered"),)
    (item,) = state.skills
    assert (item.withheld, item.status, item.label) == ("text_not_registered", None, None)


def test_ll1_a_reapproved_text_unverifies_the_skill(paths: FixturePaths) -> None:
    import deploy_workflow.iq.plugins

    import deploy_workflow.iq.method_skills

    plugins = deploy_workflow.iq.plugins
    ms = deploy_workflow.iq.method_skills
    skill_id = "example/text"
    _write_skill(paths.skills, skill_id)
    plugin = plugins.Plugin("example", "Example", (plugins.MethodSkill("text", texts=("t1",)),))
    raw = b"Text fixture.\n"
    approvals = _approve_text(paths.texts, raw, "D-test-1")
    sources = plugins.Sources(paths.root, paths.skills, paths.texts, approvals)
    skill_hash = ms.skill_digest(paths.skills, skill_id, (("t1", sha256(raw).hexdigest()),))
    assert skill_hash is not None
    pair = ms.Pair(skill_hash, None)
    verification = _verification(ms.Verification, ms.Reproduction, skill_id, pair)
    before = plugins.resolve(plugin, (verification,), sources)
    assert before.available is True
    assert before.skills[0].status == "verified"

    new_approvals = _approve_text(paths.texts, b"text fixture.\n", "D-test-2")
    after = plugins.resolve(plugin, (verification,), replace(sources, approvals=new_approvals))

    assert after.available is True
    assert after.reasons == ()
    (item,) = after.skills
    assert item.withheld is None
    assert (item.status, item.label) == ("changed_since_verified", "unverified")


def test_a_refused_register_withholds_only_skills_that_name_a_text(
    paths: FixturePaths, caplog: pytest.LogCaptureFixture
) -> None:
    import deploy_workflow.iq.plugins

    plugins = deploy_workflow.iq.plugins
    approvals = _approve_text(paths.texts, b"Original fixture.\n", "D-test-1")
    (paths.texts / "t1.md").write_text(MARKER, encoding="utf-8")
    _write_skill(paths.skills, "example/with-text")
    _write_skill(paths.skills, "example/plain")
    plugin = plugins.Plugin(
        "example",
        "Example",
        (plugins.MethodSkill("with-text", texts=("t1",)), plugins.MethodSkill("plain")),
    )
    sources = plugins.Sources(paths.root, paths.skills, paths.texts, approvals)

    with caplog.at_level(logging.DEBUG):
        state = plugins.resolve(plugin, (), sources)

    assert state.available is True
    assert state.reasons == (("with-text", "register_refused"),)
    refused, plain = state.skills
    assert (refused.withheld, refused.status, refused.label) == ("register_refused", None, None)
    assert (plain.withheld, plain.status, plain.label) == (None, "not_verified", "unverified")
    assert MARKER not in caplog.text


def test_a_registered_text_alone_makes_nothing_available(paths: FixturePaths) -> None:
    import deploy_workflow.iq.plugins

    plugins = deploy_workflow.iq.plugins
    approvals = _approve_text(paths.texts, b"Text fixture.\n", "D-test-1")
    sources = plugins.Sources(paths.root, paths.skills, paths.texts, approvals)
    plugin = plugins.Plugin("example", "Example", (plugins.MethodSkill("text", texts=("t1",)),))

    state = plugins.resolve(plugin, (), sources)

    assert state.available is False
    assert state.reasons == (("text", "no_text"),)
    assert state.skills[0].withheld == "no_text"


def test_refused_evidence_is_not_verified_and_logged(
    paths: FixturePaths, caplog: pytest.LogCaptureFixture
) -> None:
    import deploy_workflow.iq.plugins

    import deploy_workflow.iq.method_skills

    plugins = deploy_workflow.iq.plugins
    ms = deploy_workflow.iq.method_skills
    skill_id = "example/plain"
    _write_skill(paths.skills, skill_id, MARKER.encode("utf-8"))
    skill_hash = ms.skill_digest(paths.skills, skill_id)
    assert skill_hash is not None
    valid = _verification(ms.Verification, ms.Reproduction, skill_id, ms.Pair(skill_hash, None))
    invalid = replace(valid, key_author=valid.skill_author)
    plugin = plugins.Plugin("example", "Example", (plugins.MethodSkill("plain"),))
    sources = plugins.Sources(paths.root, paths.skills, paths.texts, {})

    with caplog.at_level(logging.DEBUG):
        state = plugins.resolve(plugin, (invalid,), sources)

    assert state.available is True
    assert state.reasons == ()
    (item,) = state.skills
    assert (item.withheld, item.status, item.label) == (None, "not_verified", "unverified")
    assert any("self_authored" in message and "plain" in message for message in caplog.messages)
    assert MARKER not in caplog.text


def test_no_verification_never_reads_verified(paths: FixturePaths) -> None:
    import deploy_workflow.iq.plugins

    plugins = deploy_workflow.iq.plugins
    _write_skill(paths.skills, "example/first")
    _write_skill(paths.skills, "example/second")
    plugin = plugins.Plugin(
        "example", "Example", (plugins.MethodSkill("first"), plugins.MethodSkill("second"))
    )
    sources = plugins.Sources(paths.root, paths.skills, paths.texts, {})

    state = plugins.resolve(plugin, (), sources)

    assert state.available is True
    assert tuple((item.status, item.label) for item in state.skills) == (
        ("not_verified", "unverified"),
        ("not_verified", "unverified"),
    )


def test_plugins_is_leveraged_loans_alone() -> None:
    import deploy_workflow.iq.plugins

    plugins = deploy_workflow.iq.plugins
    assert plugins.PLUGINS == (plugins.LEVERAGED_LOANS,)
    assert [(plugin.id, plugin.name) for plugin in plugins.PLUGINS] == [
        ("leveraged-loans", "Leveraged Loans")
    ]


def test_a_plugin_carries_skills_only() -> None:
    import deploy_workflow.iq.plugins

    plugins = deploy_workflow.iq.plugins
    assert tuple(field.name for field in fields(plugins.Plugin)) == ("id", "name", "skills")


def test_a_plugin_with_no_skill_is_unavailable_no_content(paths: FixturePaths) -> None:
    import deploy_workflow.iq.plugins

    plugins = deploy_workflow.iq.plugins
    sources = plugins.Sources(paths.root, paths.skills, paths.texts, {})
    state = plugins.resolve(plugins.Plugin("example", "Example"), (), sources)

    assert state.available is False
    assert state.skills == ()
    assert state.reasons == (("example", "no_content"),)


def test_the_shipped_methods_of_the_manifest_have_digests() -> None:
    import deploy_workflow.iq.plugins

    import deploy_workflow.iq.method_skills

    plugins = deploy_workflow.iq.plugins
    ms = deploy_workflow.iq.method_skills
    skills = plugins.LEVERAGED_LOANS.skills
    assert tuple((skill.name, skill.method) for skill in skills) == (
        ("loan-terms", "cp-4-legal-covenant-interpreter"),
        ("amendment-check", "cp-4-legal-covenant-interpreter"),
        ("sponsor-profile", None),
        ("loan-relative-value", "cp-3-relative-value-security-selection"),
    )
    assert all(skill.texts == () for skill in skills)
    for method in {skill.method for skill in skills if skill.method is not None}:
        assert re.fullmatch("[a-f0-9]{64}", ms.method_digest(method)) is not None


def test_resolve_writes_nothing(tmp_path: Path, paths: FixturePaths) -> None:
    import deploy_workflow.iq.plugins

    plugins = deploy_workflow.iq.plugins
    _write_skill(paths.skills, "example/combined")
    _write_method(paths.root, b"Method fixture.\n")
    approvals = _approve_text(paths.texts, b"Text fixture.\n", "D-test-1")
    plugin = plugins.Plugin(
        "example", "Example", (plugins.MethodSkill("combined", LOAN_METHOD, ("t1",)),)
    )
    sources = plugins.Sources(paths.root, paths.skills, paths.texts, approvals)
    before = _snapshot(tmp_path)

    state = plugins.resolve(plugin, (), sources)

    assert state.available is True
    assert state.skills[0].status == "not_verified"
    assert _snapshot(tmp_path) == before
