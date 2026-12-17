"""Frozen cases for method-skill digests and verification evidence."""

import json
from collections.abc import Callable
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from typing import TypeVar

import pytest

from deploy_workflow import method_scripts

SKILL = "leveraged-loans/loan-terms"
METHOD = "example-method"
METHOD_FILE = f"{method_scripts.ARCHIVE}skills/{METHOD}/SKILL.md"
KEY_HASH = "ab" * 32
OUTPUT_HASH = "cd" * 32
VerificationT = TypeVar("VerificationT")


@pytest.fixture
def skill_file(tmp_path: Path) -> Path:
    path = tmp_path / "skills" / SKILL / "a.md"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"alpha\n")
    return path


def _write_manifest(root: Path, raw: bytes, *paths: str) -> None:
    manifest = root / method_scripts.MANIFEST
    manifest.parent.mkdir(parents=True, exist_ok=True)
    file_hash = sha256(raw).hexdigest()
    files = [{"archive_path": path, "sha256": file_hash} for path in paths]
    manifest.write_text(json.dumps({"files": files}), encoding="utf-8")


@pytest.fixture
def method_file(tmp_path: Path) -> Path:
    path = tmp_path / METHOD_FILE
    path.parent.mkdir(parents=True)
    raw = b"Method fixture bytes.\n"
    path.write_bytes(raw)
    _write_manifest(tmp_path, raw, METHOD_FILE)
    return path


def _verification(
    verification_type: Callable[..., VerificationT],
    reproduction_type: Callable[..., object],
    pair: object,
) -> VerificationT:
    return verification_type(
        skill=SKILL,
        n=1,
        pair=pair,
        skill_author=11,
        key_sha256=KEY_HASH,
        key_author=12,
        reproduction=reproduction_type(
            pair=pair,
            key_sha256=KEY_HASH,
            output_sha256=OUTPUT_HASH,
            passed=True,
            at="2026-12-17T09:00:00+00:00",
        ),
        by=13,
        at="2026-12-17T10:00:00+00:00",
        reason="The independent key was reproduced.",
    )


def test_digest_worked_examples(tmp_path: Path, skill_file: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    skills = tmp_path / "skills"
    nested = skill_file.parent / "b"
    nested.mkdir()
    (nested / "c.md").write_bytes(b"beta\n")
    (skill_file.parent / "empty").mkdir()

    skill_hash = "6c6f97242d956b7d2ef42f000091b839ce3a0384cecf9e8eb0ee66bc5025bfe6"
    assert ms.skill_digest(skills, SKILL) == skill_hash
    texts = (("t1", "ae9a6306a205417afddd14316cc1d0d5e04a98f1be10865dce643925ee070ce2"),)
    skill_with_text_hash = "ae86811f3c42507bb4e38afe62adb447dfda4c73eec3a470d0200014abc09a57"
    assert ms.skill_digest(skills, SKILL, texts) == skill_with_text_hash


@pytest.mark.parametrize("location", ["file", "subdirectory", "skill"])
def test_a_symlink_in_the_skill_folder_refuses_it(
    tmp_path: Path, skill_file: Path, location: str
) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    skill = skill_file.parent
    if location == "file":
        (skill / "linked.md").symlink_to(skill_file)
    elif location == "subdirectory":
        target = tmp_path / "outside"
        target.mkdir()
        (target / "other.md").write_bytes(b"outside\n")
        (skill / "linked").symlink_to(target, target_is_directory=True)
    else:
        target = skill.rename(tmp_path / "outside")
        skill.symlink_to(target, target_is_directory=True)

    with pytest.raises(ms.SkillRefused) as refused:
        ms.skill_digest(tmp_path / "skills", SKILL)
    assert refused.value.reason == "symlink"


@pytest.mark.parametrize("linked_root", [False, True])
def test_a_linked_plugin_folder_refuses_its_skills(
    tmp_path: Path, skill_file: Path, linked_root: bool
) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    skills = tmp_path / "skills"
    linked = skills if linked_root else skill_file.parent.parent
    target = linked.rename(tmp_path / "outside")
    linked.symlink_to(target, target_is_directory=True)

    with pytest.raises(ms.SkillRefused) as refused:
        ms.skill_digest(skills, SKILL)
    assert refused.value.reason == "symlink"


def test_a_folder_of_links_is_refused_not_empty(tmp_path: Path, skill_file: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    target = skill_file.rename(tmp_path / "outside.md")
    skill_file.symlink_to(target)

    with pytest.raises(ms.SkillRefused):
        ms.skill_digest(tmp_path / "skills", SKILL)


def test_a_file_that_is_not_md_is_refused(tmp_path: Path, skill_file: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    skill_file.rename(skill_file.with_suffix(".txt"))

    with pytest.raises(ms.SkillRefused) as refused:
        ms.skill_digest(tmp_path / "skills", SKILL)
    assert refused.value.reason == "suffix"


@pytest.mark.parametrize("is_directory", [False, True])
def test_a_top_level_third_party_entry_is_refused(
    tmp_path: Path, skill_file: Path, is_directory: bool
) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    entry = skill_file.parent / "third_party"
    if is_directory:
        entry.mkdir()
        (entry / "a.md").write_bytes(b"reserved directory fixture\n")
    else:
        entry.write_bytes(b"reserved file fixture\n")

    with pytest.raises(ms.SkillRefused) as refused:
        ms.skill_digest(tmp_path / "skills", SKILL)
    assert refused.value.reason == "reserved"


@pytest.mark.parametrize(
    "folder", [None, "skills", "skills/leveraged-loans", f"skills/{SKILL}/empty"]
)
def test_a_folder_with_no_file_has_no_text(tmp_path: Path, folder: str | None) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    if folder is not None:
        (tmp_path / folder).mkdir(parents=True)

    assert ms.skill_digest(tmp_path / "skills", SKILL) is None


def test_method_bytes_that_are_not_registered_are_refused(
    tmp_path: Path, method_file: Path
) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    method_file.write_bytes(b"private-fixture-marker\n")

    with pytest.raises(ms.MethodRefused) as refused:
        ms.method_digest(METHOD, root=tmp_path)
    assert refused.value.reason == "bytes"
    assert "private-fixture-marker" not in str(refused.value)


def test_an_unregistered_method_file_is_refused(tmp_path: Path, method_file: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    (method_file.parent / "extra.md").write_bytes(b"extra method fixture\n")

    with pytest.raises(ms.MethodRefused) as refused:
        ms.method_digest(METHOD, root=tmp_path)
    assert refused.value.reason == "unregistered"


def test_a_missing_registered_file_is_refused(tmp_path: Path, method_file: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    method_file.unlink()

    with pytest.raises(ms.MethodRefused) as refused:
        ms.method_digest(METHOD, root=tmp_path)
    assert refused.value.reason == "missing"


@pytest.mark.usefixtures("method_file")
def test_an_unknown_method_is_refused(tmp_path: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    with pytest.raises(ms.MethodRefused) as refused:
        ms.method_digest("unknown-method", root=tmp_path)
    assert refused.value.reason == "unknown_method"


@pytest.mark.usefixtures("method_file")
@pytest.mark.parametrize("method", ["../x", "a/b", "/x"])
def test_a_method_id_that_climbs_is_refused(tmp_path: Path, method: str) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    with pytest.raises(ms.MethodRefused):
        ms.method_digest(method, root=tmp_path)


def test_a_registered_path_that_climbs_is_refused(tmp_path: Path, method_file: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    path = f"{method_scripts.ARCHIVE}skills/{METHOD}/../{METHOD}/SKILL.md"
    _write_manifest(tmp_path, method_file.read_bytes(), METHOD_FILE, path)

    with pytest.raises(ms.MethodRefused):
        ms.method_digest(METHOD, root=tmp_path)


@pytest.mark.parametrize("link", ["manifest", "method"])
def test_a_linked_manifest_or_method_folder_is_refused(
    tmp_path: Path, method_file: Path, link: str
) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    is_directory = link == "method"
    path = method_file.parent if is_directory else tmp_path / method_scripts.MANIFEST
    target = path.rename(tmp_path / "outside")
    path.symlink_to(target, target_is_directory=is_directory)

    with pytest.raises(ms.MethodRefused):
        ms.method_digest(METHOD, root=tmp_path)


def test_a_linked_archive_directory_is_refused_before_the_manifest_is_read(tmp_path: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    target = tmp_path / "outside"
    target.mkdir()
    (target / "manifest.json").write_bytes(b"not a JSON manifest")
    archive = tmp_path / method_scripts.ARCHIVE
    archive.parent.mkdir(parents=True)
    archive.symlink_to(target, target_is_directory=True)

    with pytest.raises(ms.MethodRefused):
        ms.method_digest(METHOD, root=tmp_path)


def test_a_registered_path_that_is_not_a_file_is_refused(tmp_path: Path, method_file: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    method_file.unlink()
    method_file.mkdir()

    with pytest.raises(ms.MethodRefused) as refused:
        ms.method_digest(METHOD, root=tmp_path)
    assert refused.value.reason == "not_a_file"


@pytest.mark.usefixtures("skill_file", "method_file")
def test_v1_valid_evidence_verifies(tmp_path: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    skill_hash = ms.skill_digest(tmp_path / "skills", SKILL)
    assert skill_hash is not None
    pair = ms.Pair(skill_hash, ms.method_digest(METHOD, root=tmp_path))
    verification = _verification(ms.Verification, ms.Reproduction, pair)

    assert ms.evidence(verification) is None
    assert ms.decide(pair, (verification,)) == "verified"


def test_v2_a_self_authored_key_is_refused() -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    pair = ms.Pair("a" * 64, None)
    valid = _verification(ms.Verification, ms.Reproduction, pair)
    verification = replace(valid, key_author=valid.skill_author)

    with pytest.raises(ms.EvidenceRefused) as refused:
        ms.evidence(verification)
    assert (refused.value.skill, refused.value.n, refused.value.code) == (SKILL, 1, "self_authored")
    with pytest.raises(ms.EvidenceRefused) as decision:
        ms.decide(pair, (verification,))
    assert decision.value.code == "self_authored"


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("key_sha256", "", "key"),
        ("key_sha256", "AB" * 32, "key"),
        ("key_author", 0, "key"),
        ("key_author", -1, "key"),
        ("key_author", True, "key"),
        ("skill_author", 0, "author"),
        ("skill_author", -1, "author"),
        ("skill_author", True, "author"),
    ],
)
def test_v3_a_missing_key_or_author_is_refused(field: str, value: str | int, code: str) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    valid = _verification(ms.Verification, ms.Reproduction, ms.Pair("a" * 64, None))

    with pytest.raises(ms.EvidenceRefused) as refused:
        ms.evidence(replace(valid, **{field: value}))
    assert refused.value.code == code


def test_v4_a_failed_reproduction_is_refused() -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    valid = _verification(ms.Verification, ms.Reproduction, ms.Pair("a" * 64, None))
    reproduction = replace(valid.reproduction, passed=False)

    with pytest.raises(ms.EvidenceRefused) as refused:
        ms.evidence(replace(valid, reproduction=reproduction))
    assert refused.value.code == "not_reproduced"


@pytest.mark.parametrize("changed", ["skill", "method", "key"])
def test_v5_a_reproduction_of_another_version_is_refused(changed: str) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    pair = ms.Pair("a" * 64, "b" * 64)
    valid = _verification(ms.Verification, ms.Reproduction, pair)
    if changed == "key":
        reproduction = replace(valid.reproduction, key_sha256="e" * 64)
    else:
        reproduction = replace(valid.reproduction, pair=replace(pair, **{changed: "e" * 64}))

    with pytest.raises(ms.EvidenceRefused) as refused:
        ms.evidence(replace(valid, reproduction=reproduction))
    assert refused.value.code == "version"


@pytest.mark.parametrize(
    "at",
    [
        "2026-12-17T10:00:01+00:00",
        "2026-12-17T11:00:00+01:00",
        "not a time",
        "2026-12-17T09:00:00",
    ],
    ids=["after", "same-instant", "unreadable", "no-zone"],
)
def test_v6_a_reproduction_not_before_the_approval_is_refused(at: str) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    valid = _verification(ms.Verification, ms.Reproduction, ms.Pair("a" * 64, None))
    reproduction = replace(valid.reproduction, at=at)

    with pytest.raises(ms.EvidenceRefused) as refused:
        ms.evidence(replace(valid, reproduction=reproduction))
    assert refused.value.code == "order"


@pytest.mark.parametrize("output_hash", ["", "c" * 63, "CD" * 32])
def test_v7_a_missing_or_malformed_output_digest_is_refused(output_hash: str) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    valid = _verification(ms.Verification, ms.Reproduction, ms.Pair("a" * 64, None))
    reproduction = replace(valid.reproduction, output_sha256=output_hash)

    with pytest.raises(ms.EvidenceRefused) as refused:
        ms.evidence(replace(valid, reproduction=reproduction))
    assert refused.value.code == "output"


def test_never_verified_is_not_verified() -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    assert ms.decide(ms.Pair("a" * 64, None), ()) == "not_verified"


def test_a_changed_skill_is_changed_since_verified(tmp_path: Path, skill_file: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    skills = tmp_path / "skills"
    previous = ms.skill_digest(skills, SKILL)
    assert previous is not None
    verification = _verification(ms.Verification, ms.Reproduction, ms.Pair(previous, None))
    skill_file.write_bytes(b"Alpha\n")
    current = ms.skill_digest(skills, SKILL)
    assert current is not None and current != previous

    assert ms.decide(ms.Pair(current, None), (verification,)) == "changed_since_verified"


@pytest.mark.usefixtures("skill_file")
def test_a_changed_text_is_changed_since_verified(tmp_path: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    skills = tmp_path / "skills"
    previous = ms.skill_digest(skills, SKILL, (("t1", sha256(b"gamma\n").hexdigest()),))
    assert previous is not None
    verification = _verification(ms.Verification, ms.Reproduction, ms.Pair(previous, None))
    current = ms.skill_digest(skills, SKILL, (("t1", sha256(b"Gamma\n").hexdigest()),))
    assert current is not None and current != previous

    assert ms.decide(ms.Pair(current, None), (verification,)) == "changed_since_verified"


@pytest.mark.usefixtures("skill_file")
def test_a_changed_method_manifest_is_method_changed(tmp_path: Path, method_file: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    skill_hash = ms.skill_digest(tmp_path / "skills", SKILL)
    assert skill_hash is not None
    previous = ms.method_digest(METHOD, root=tmp_path)
    verification = _verification(ms.Verification, ms.Reproduction, ms.Pair(skill_hash, previous))
    raw = b"method fixture bytes.\n"
    method_file.write_bytes(raw)
    _write_manifest(tmp_path, raw, METHOD_FILE)
    current = ms.method_digest(METHOD, root=tmp_path)
    assert current != previous

    assert ms.decide(ms.Pair(skill_hash, current), (verification,)) == "method_changed"


def test_a_withdrawn_verification_is_not_verified() -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    pair = ms.Pair("a" * 64, None)
    valid = _verification(ms.Verification, ms.Reproduction, pair)
    withdrawn = replace(
        valid, withdrawn=ms.Withdrawal(13, "2026-12-18T10:00:00+00:00", "Withdraw this record.")
    )

    assert ms.decide(pair, (withdrawn,)) == "not_verified"


def test_latest_withdrawn_is_not_verified_despite_an_older_live_one() -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    pair = ms.Pair("a" * 64, None)
    older = _verification(ms.Verification, ms.Reproduction, pair)
    withdrawal = ms.Withdrawal(13, "2026-12-18T10:00:00+00:00", "Withdraw this record.")
    newer = replace(older, n=2, withdrawn=withdrawal)

    assert ms.decide(pair, (newer, older)) == "not_verified"
    assert ms.decide(pair, (older, newer)) == "not_verified"


def test_a_later_verification_of_the_new_pair_verifies_again() -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    older = _verification(ms.Verification, ms.Reproduction, ms.Pair("a" * 64, None))
    pair = ms.Pair("b" * 64, None)
    newer = replace(_verification(ms.Verification, ms.Reproduction, pair), n=2)

    assert ms.decide(pair, (older,)) == "changed_since_verified"
    assert ms.decide(pair, (newer, older)) == "verified"


def test_both_changed_reports_the_skill() -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    previous = ms.Pair("a" * 64, "b" * 64)
    verification = _verification(ms.Verification, ms.Reproduction, previous)

    assert ms.decide(ms.Pair("c" * 64, "d" * 64), (verification,)) == "changed_since_verified"


@pytest.mark.usefixtures("skill_file")
def test_a_skill_with_no_method_has_no_method_digest_and_verifies(tmp_path: Path) -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    skill_hash = ms.skill_digest(tmp_path / "skills", SKILL)
    assert skill_hash is not None
    pair = ms.Pair(skill_hash, None)
    verification = _verification(ms.Verification, ms.Reproduction, pair)

    assert verification.reproduction.pair.method is None
    assert ms.decide(pair, (verification,)) == "verified"


def test_two_records_with_one_n_raise() -> None:
    import deploy_workflow.iq.method_skills

    ms = deploy_workflow.iq.method_skills
    pair = ms.Pair("a" * 64, None)
    first = _verification(ms.Verification, ms.Reproduction, pair)
    second = replace(first, reason="A second record with the same number.")

    with pytest.raises(ValueError):
        ms.decide(pair, (first, second))
