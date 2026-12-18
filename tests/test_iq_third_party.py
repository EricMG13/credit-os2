"""Frozen cases for the IQ third-party text register."""

import hashlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Protocol

import pytest

TEXT = b"paperlantern tells the reader to keep a separate list.\n"
NOTICE = b"coppernotebook records where the example came from.\n\n"


@dataclass
class RegisterFiles:
    folder: Path
    entries: list[dict[str, str]]
    approvals: dict[str, tuple[str, str]]

    @property
    def manifest(self) -> Path:
        return self.folder / "register.json"

    def add_entry(self, entry_id: str) -> dict[str, str]:
        first = entry_id == "reference"
        suffix = "md" if first else "txt"
        entry = {
            "id": entry_id,
            "file": f"{entry_id}.md",
            "sha256": hashlib.sha256(TEXT).hexdigest(),
            "licence": "Apache-2.0",
            "origin": f"https://example.invalid/{entry_id}",
            "upstream_revision": "sample-v1",
            "notice_file": f"notices/{entry_id}.{suffix}",
            "notice_sha256": hashlib.sha256(NOTICE).hexdigest(),
            "changes": "Kept the example only.",
            "approved_by": "D-test" if first else "D-test-supplement",
            "approved_on": "2026-12-17",
        }
        (self.folder / entry["file"]).write_bytes(TEXT)
        notice = self.folder / entry["notice_file"]
        notice.parent.mkdir(exist_ok=True)
        notice.write_bytes(NOTICE)
        self.entries.append(entry)
        self.approve(entry)
        self.write()
        return entry

    def approve(self, entry: dict[str, str]) -> None:
        self.approvals[entry["approved_by"]] = (entry["sha256"], entry["notice_sha256"])

    def write(self) -> None:
        self.manifest.write_text(json.dumps({"entries": self.entries}), encoding="utf-8")

    def update(self, field: str, value: str) -> None:
        self.entries[0][field] = value
        self.write()


@pytest.fixture
def register_files(tmp_path: Path) -> RegisterFiles:
    folder = tmp_path / "third_party"
    folder.mkdir()
    files = RegisterFiles(folder, [], {})
    files.add_entry("reference")
    return files


@dataclass(frozen=True)
class RefusalCase:
    name: str
    code: str
    prepare: Callable[[RegisterFiles], None]
    use_shipped_approvals: bool = False


class RegisterLoader(Protocol):
    def __call__(self, folder: Path, *, approvals: dict[str, tuple[str, str]] = ...) -> object: ...


def field_case(name: str, code: str, field: str, value: str) -> RefusalCase:
    return RefusalCase(name, code, lambda files: files.update(field, value))


def record_refusal(
    load: RegisterLoader, refused: type[ValueError], files: RegisterFiles, case: RefusalCase
) -> ValueError:
    case.prepare(files)
    with pytest.raises(refused) as caught:
        if case.use_shipped_approvals:
            load(files.folder)
        else:
            load(files.folder, approvals=files.approvals)
    assert getattr(caught.value, "code", None) == case.code
    return caught.value


def change_file(files: RegisterFiles, field: str) -> None:
    path = files.folder / files.entries[0][field]
    path.write_bytes(path.read_bytes()[:-1] + b"!")


def replace_path(files: RegisterFiles, *, field: str, variant: str) -> None:
    outside = files.folder.parent / "x.md"
    outside.write_bytes(TEXT if field == "file" else NOTICE)
    if variant == "parent":
        value = "../x.md"
    elif variant == "absolute":
        value = outside.as_posix()
    elif variant == "symlink":
        (files.folder / "link.md").symlink_to(outside)
        value = "link.md"
    elif variant == "linked-directory":
        (files.folder / "link").symlink_to(outside.parent, target_is_directory=True)
        value = "link/x.md"
    else:
        invalid_suffix = files.folder / "x.csv"
        invalid_suffix.write_bytes(outside.read_bytes())
        value = invalid_suffix.name
    files.update(field, value)


def replace_register_location(files: RegisterFiles, *, variant: str) -> None:
    if variant in {"linked-folder", "missing-folder"}:
        actual = files.folder.with_name("actual-third-party")
        files.folder.rename(actual)
        if variant == "linked-folder":
            files.folder.symlink_to(actual, target_is_directory=True)
        return
    actual = files.folder.parent / "actual-register.json"
    files.manifest.rename(actual)
    if variant == "linked-register":
        files.manifest.symlink_to(actual)
    elif variant == "directory-register":
        files.manifest.mkdir()


def add_unregistered_file(files: RegisterFiles, *, empty: bool = False) -> None:
    if empty:
        entry = files.entries.pop()
        (files.folder / entry["file"]).unlink()
        notice = files.folder / entry["notice_file"]
        notice.unlink()
        notice.parent.rmdir()
        files.write()
    (files.folder / "extra.md").write_bytes(TEXT)


def add_duplicate(files: RegisterFiles, field: str) -> None:
    second = files.add_entry("supplement")
    second[field] = files.entries[0][field]
    files.write()


def alias_text(files: RegisterFiles, variant: str, field: str) -> None:
    first, second = files.entries[0], files.add_entry("supplement")
    original = files.folder / first["file"]
    alias = files.folder / second[field]
    alias.unlink()
    if variant == "case":
        first["file"] = "a.md"
        original.rename(files.folder / "a.md")
        alias = files.folder / "A.md"
        alias.write_bytes(TEXT)
    elif variant == "hard-link":
        alias.hardlink_to(original)
    else:
        alias = original
    second[field] = alias.relative_to(files.folder).as_posix()
    if field == "notice_file":
        second["notice_sha256"] = first["sha256"]
        files.approve(second)
    files.write()


SHIPPED_APPROVALS = RefusalCase(
    "shipped-approvals", "approval", lambda files: None, use_shipped_approvals=True
)
LICENCES = tuple(
    field_case(licence or "blank", "licence", "licence", licence)
    for licence in ("NOASSERTION", "", "MIT")
)
MISSING_APPROVAL = (
    field_case("blank-approval", "approval", "approved_by", ""),
    field_case("invalid-date", "approval", "approved_on", "yesterday"),
)
UNKNOWN_APPROVAL = field_case("unknown-approval", "approval", "approved_by", "D-other")
OTHER_BYTES = (
    field_case("other-text-hash", "approval", "sha256", "0" * 64),
    field_case("other-notice-hash", "approval", "notice_sha256", "0" * 64),
)
CHANGED_TEXT = RefusalCase("changed-text", "hash", lambda files: change_file(files, "file"))
CHANGED_NOTICE = RefusalCase(
    "changed-notice", "notice_hash", lambda files: change_file(files, "notice_file")
)
OUTSIDE_PATHS = tuple(
    RefusalCase(
        f"{field}-{variant}",
        "path",
        partial(replace_path, field=field, variant=variant),
    )
    for field in ("file", "notice_file")
    for variant in ("parent", "absolute", "symlink", "linked-directory", "wrong-suffix")
)
REGISTER_LOCATIONS = tuple(
    RefusalCase(variant, "path", partial(replace_register_location, variant=variant))
    for variant in (
        "linked-folder",
        "linked-register",
        "directory-register",
        "missing-folder",
        "missing-register",
    )
)
UNREGISTERED = (
    RefusalCase("extra-file-with-entry", "unregistered", add_unregistered_file),
    RefusalCase(
        "extra-file-in-empty-register",
        "unregistered",
        lambda files: add_unregistered_file(files, empty=True),
    ),
)
DUPLICATES = (
    RefusalCase("duplicate-id", "duplicate", lambda files: add_duplicate(files, "id")),
    RefusalCase("duplicate-file", "duplicate", lambda files: add_duplicate(files, "file")),
    field_case("text-is-own-notice", "duplicate", "notice_file", "reference.md"),
    *(
        RefusalCase(
            f"{variant}-{field}", "duplicate", partial(alias_text, variant=variant, field=field)
        )
        for variant, field in (
            ("case", "file"),
            ("hard-link", "file"),
            ("hard-link", "notice_file"),
            ("same-path", "notice_file"),
        )
    ),
)
BLANK_PROVENANCE = tuple(
    field_case(f"{field}-{name}", "provenance", field, value)
    for field in ("origin", "upstream_revision", "changes")
    for name, value in (("empty", ""), ("spaces", "   "))
)
REFUSALS = (
    SHIPPED_APPROVALS,
    *LICENCES,
    *MISSING_APPROVAL,
    UNKNOWN_APPROVAL,
    *OTHER_BYTES,
    CHANGED_TEXT,
    CHANGED_NOTICE,
    *OUTSIDE_PATHS,
    *REGISTER_LOCATIONS,
    *UNREGISTERED,
    *DUPLICATES,
    *BLANK_PROVENANCE,
)


def test_t1_shipped_register_is_empty_and_the_notice_is_empty() -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    assert [path.name for path in third_party.FOLDER.iterdir()] == ["register.json"]
    register = third_party.load()
    assert register.texts == ()
    assert third_party.notice_text(register) == ""


@pytest.mark.parametrize("shared_notice", (False, True), ids=("separate", "shared"))
def test_t2_an_approved_entry_loads_and_the_notice_names_it(
    register_files: RegisterFiles, shared_notice: bool
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    second = register_files.add_entry("supplement")
    if shared_notice:
        (register_files.folder / second["notice_file"]).unlink()
        second["notice_file"] = register_files.entries[0]["notice_file"]
        register_files.write()
    register = third_party.load(register_files.folder, approvals=register_files.approvals)

    assert [text.entry.id for text in register.texts] == ["reference", "supplement"]
    assert register.get("reference") == register.texts[0]
    assert register.get("missing") is None
    assert register.texts[0].text == "paperlantern tells the reader to keep a separate list.\n"
    assert register.texts[0].notice == "coppernotebook records where the example came from.\n\n"
    assert third_party.notice_text(register) == (
        "reference\n"
        "Licence: Apache-2.0\n"
        "Origin: https://example.invalid/reference\n"
        "Revision: sample-v1\n"
        "Changes: Kept the example only.\n"
        "\n"
        "coppernotebook records where the example came from.\n"
        "\n"
        "supplement\n"
        "Licence: Apache-2.0\n"
        "Origin: https://example.invalid/supplement\n"
        "Revision: sample-v1\n"
        "Changes: Kept the example only.\n"
        "\n"
        "coppernotebook records where the example came from.\n"
    )


def test_t2_a_fixture_approval_is_not_a_shipped_one(register_files: RegisterFiles) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    record_refusal(third_party.load, third_party.RegisterRefused, register_files, SHIPPED_APPROVALS)


@pytest.mark.parametrize("case", LICENCES, ids=lambda case: case.name)
def test_t3_a_licence_not_approved_is_refused(
    register_files: RegisterFiles, case: RefusalCase
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    record_refusal(third_party.load, third_party.RegisterRefused, register_files, case)


@pytest.mark.parametrize("case", MISSING_APPROVAL, ids=lambda case: case.name)
def test_t4_an_entry_with_no_approval_is_refused(
    register_files: RegisterFiles, case: RefusalCase
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    record_refusal(third_party.load, third_party.RegisterRefused, register_files, case)


def test_t4_an_unknown_approval_is_refused(register_files: RegisterFiles) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    record_refusal(third_party.load, third_party.RegisterRefused, register_files, UNKNOWN_APPROVAL)


@pytest.mark.parametrize("case", OTHER_BYTES, ids=lambda case: case.name)
def test_t4_an_approval_for_other_bytes_is_refused(
    register_files: RegisterFiles, case: RefusalCase
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    record_refusal(third_party.load, third_party.RegisterRefused, register_files, case)


def test_t5_changed_text_bytes_are_refused(register_files: RegisterFiles) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    record_refusal(third_party.load, third_party.RegisterRefused, register_files, CHANGED_TEXT)


def test_t5_changed_notice_bytes_are_refused(register_files: RegisterFiles) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    record_refusal(third_party.load, third_party.RegisterRefused, register_files, CHANGED_NOTICE)


@pytest.mark.parametrize("case", OUTSIDE_PATHS, ids=lambda case: case.name)
def test_t6_a_path_outside_the_folder_is_refused(
    register_files: RegisterFiles, case: RefusalCase
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    error = record_refusal(third_party.load, third_party.RegisterRefused, register_files, case)
    assert getattr(error, "entry", None) == "reference"


@pytest.mark.parametrize("case", REGISTER_LOCATIONS, ids=lambda case: case.name)
def test_t6_a_linked_folder_or_register_is_refused(
    register_files: RegisterFiles, case: RefusalCase
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    error = record_refusal(third_party.load, third_party.RegisterRefused, register_files, case)
    assert getattr(error, "entry", None) == ""


@pytest.mark.parametrize("case", UNREGISTERED, ids=lambda case: case.name)
def test_t7_a_file_in_no_entry_is_refused(register_files: RegisterFiles, case: RefusalCase) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    error = record_refusal(third_party.load, third_party.RegisterRefused, register_files, case)
    assert getattr(error, "entry", None) == "extra.md"


@pytest.mark.parametrize("case", DUPLICATES, ids=lambda case: case.name)
def test_t8_two_entries_with_one_id_are_refused(
    register_files: RegisterFiles, case: RefusalCase
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    record_refusal(third_party.load, third_party.RegisterRefused, register_files, case)


@pytest.mark.parametrize("case", BLANK_PROVENANCE, ids=lambda case: case.name)
def test_t9_blank_provenance_is_refused(register_files: RegisterFiles, case: RefusalCase) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    record_refusal(third_party.load, third_party.RegisterRefused, register_files, case)


def test_t10_shipped_approvals_are_empty() -> None:
    import deploy_workflow.iq.third_party

    assert dict(deploy_workflow.iq.third_party.APPROVALS) == {}


@pytest.mark.parametrize("case", REFUSALS, ids=lambda case: case.name)
def test_no_refusal_carries_the_text(
    register_files: RegisterFiles, case: RefusalCase, caplog: pytest.LogCaptureFixture
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    with caplog.at_level(logging.DEBUG):
        error = record_refusal(third_party.load, third_party.RegisterRefused, register_files, case)
    entry = getattr(error, "entry", None)
    assert isinstance(entry, str)
    assert str(error) == f"{entry}: {case.code}"
    for observed in (str(error), repr(error), caplog.text):
        assert "paperlantern" not in observed
        assert "coppernotebook" not in observed


@pytest.mark.parametrize(
    "variant",
    (
        "not-json",
        "no-entries",
        "unknown-key",
        "missing-key",
        "not-text",
        "id-with-slash",
        "repeated-entries",
        "repeated-entry-key",
    ),
)
def test_a_malformed_register_is_refused(register_files: RegisterFiles, variant: str) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    entry = register_files.entries[0]
    incomplete = entry.copy()
    del incomplete["id"]
    payload = {
        "not-json": "{",
        "no-entries": "{}",
        "unknown-key": json.dumps({"entries": [dict(entry, extra="unknown")]}),
        "missing-key": json.dumps({"entries": [incomplete]}),
        "not-text": json.dumps({"entries": [dict(entry, origin=7)]}),
        "id-with-slash": json.dumps({"entries": [dict(entry, id="with/slash")]}),
        "repeated-entries": '{"entries":[{}],"entries":[]}',
        "repeated-entry-key": '{"entries":[{"origin":7,' + json.dumps(entry)[1:] + "]}",
    }[variant]
    register_files.manifest.write_text(payload, encoding="utf-8")

    with pytest.raises(third_party.RegisterRefused) as caught:
        third_party.load(register_files.folder, approvals=register_files.approvals)
    assert caught.value.code == "register"


@pytest.mark.parametrize(
    ("field", "value", "code"),
    (
        ("licence", "MIT", "licence"),
        ("approved_by", "D-other", "approval"),
        ("origin", "", "provenance"),
    ),
)
def test_no_file_is_opened_before_licence_approval_and_provenance_pass(
    register_files: RegisterFiles, field: str, value: str, code: str
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    for path_field in ("file", "notice_file"):
        (register_files.folder / register_files.entries[0][path_field]).unlink()
    register_files.update(field, value)

    with pytest.raises(third_party.RegisterRefused) as caught:
        third_party.load(register_files.folder, approvals=register_files.approvals)
    assert caught.value.code == code


@pytest.mark.parametrize(
    ("path_field", "hash_field"), (("file", "sha256"), ("notice_file", "notice_sha256"))
)
def test_text_that_is_not_utf8_is_refused(
    register_files: RegisterFiles, path_field: str, hash_field: str
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    entry = register_files.entries[0]
    invalid = b"\xff"
    (register_files.folder / entry[path_field]).write_bytes(invalid)
    register_files.update(hash_field, hashlib.sha256(invalid).hexdigest())
    register_files.approve(entry)

    with pytest.raises(third_party.RegisterRefused) as caught:
        third_party.load(register_files.folder, approvals=register_files.approvals)
    assert caught.value.code == "encoding"
    assert caught.value.__context__ is None
    assert caught.value.__cause__ is None


def test_approved_licences_is_apache_only() -> None:
    import deploy_workflow.iq.third_party

    assert deploy_workflow.iq.third_party.APPROVED_LICENCES == ("Apache-2.0",)


@pytest.mark.parametrize("field", ("file", "notice_file"))
def test_a_physical_duplicate_precedes_hash(register_files: RegisterFiles, field: str) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    alias_text(register_files, "hard-link", field)
    (register_files.folder / "reference.md").write_bytes(b"Changed fixture text.\n")
    with pytest.raises(third_party.RegisterRefused) as caught:
        third_party.load(register_files.folder, approvals=register_files.approvals)
    assert caught.value.code == "duplicate"


@pytest.mark.parametrize(
    ("field", "value"), (("licence", "MIT"), ("approved_by", "D-other"), ("origin", ""))
)
def test_a_physical_duplicate_precedes_the_entry_checks(
    register_files: RegisterFiles, field: str, value: str
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    alias_text(register_files, "hard-link", "file")
    register_files.update(field, value)
    with pytest.raises(third_party.RegisterRefused) as caught:
        third_party.load(register_files.folder, approvals=register_files.approvals)
    assert caught.value.code == "duplicate"


@pytest.mark.parametrize("variant", ("own-notice", "earlier-notice"))
def test_an_aliased_notice_is_a_duplicate_before_the_entry_checks(
    register_files: RegisterFiles, variant: str
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    register_files.update("licence", "MIT")
    folder = register_files.folder
    if variant == "own-notice":
        notice = folder / "notices/reference.md"
        notice.unlink()
        notice.hardlink_to(folder / "reference.md")
    else:
        register_files.add_entry("supplement")
        supplement = folder / "supplement.md"
        supplement.unlink()
        supplement.hardlink_to(folder / "notices/reference.md")
    with pytest.raises(third_party.RegisterRefused) as caught:
        third_party.load(folder, approvals=register_files.approvals)
    assert caught.value.code == "duplicate"


@pytest.mark.parametrize(
    ("invalid_licence", "code", "entry"),
    ((False, "path", "supplement"), (True, "licence", "reference")),
)
def test_a_linked_alias_is_a_path_breach_in_its_own_turn(
    register_files: RegisterFiles, invalid_licence: bool, code: str, entry: str
) -> None:
    import deploy_workflow.iq.third_party

    third_party = deploy_workflow.iq.third_party
    register_files.add_entry("supplement")
    supplement = register_files.folder / "supplement.md"
    supplement.unlink()
    supplement.symlink_to(register_files.folder / "reference.md")
    if invalid_licence:
        register_files.update("licence", "MIT")
    with pytest.raises(third_party.RegisterRefused) as caught:
        third_party.load(register_files.folder, approvals=register_files.approvals)
    assert caught.value.code == code
    assert caught.value.entry == entry
