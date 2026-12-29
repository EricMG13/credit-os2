"""Exercise the launch checker with a complete answer and independently hashed inputs."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from typing import Protocol

import pytest
from test_cpos_launch import answer, good_task

from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch_prompts import SOURCES_PROVENANCE_CONTRACT

MARKER = "Sources provenance contract v1"
UPSTREAM = {"CP-1": b"foundation", "CP-2": b"metrics", "CP-2A": b"stress"}
ONE, TWO, STRESS = (sha256(raw).hexdigest() for raw in UPSTREAM.values())
ROWS = f"- CP-1 {ONE}\n- CP-2 {TWO}\n- CP-2A {STRESS}"
MISSING = "List the current CP-2 handoff with its exact sha256."


class Review(Protocol):
    def __call__(
        self,
        body: str,
        instructions: str | bytes = MARKER.encode(),
        *,
        pinned: tuple[str, ...] = (),
        heading: str = "## Sources",
        outside: str = "",
    ) -> tuple[str, ...]: ...


@pytest.fixture
def review(tmp_path: Path) -> Review:
    prepared, task, context = good_task(tmp_path, "CP-4")
    template = answer(context, list(prepared.plan.layout.routes))
    request = template.partition("## Sources")[0]
    findings = template.partition("## Findings")[2]
    issuer = sha256(task.sources["annual.txt"]).hexdigest()
    check = cpos_launch.checker(prepared.layout)

    def validate(
        body: str,
        instructions: str | bytes = MARKER.encode(),
        *,
        pinned: tuple[str, ...] = (),
        heading: str = "## Sources",
        outside: str = "",
    ) -> tuple[str, ...]:
        sources = {**task.sources, **dict.fromkeys(pinned, b"filing")}
        current = replace(
            task,
            instructions=instructions,
            sources=sources,
            handoffs={**UPSTREAM, "CP-5Q1": b"audit"},
        )
        sources_text = f"{heading}\n\n- annual.txt {issuer}\n\n{body}"
        raw = f"{request}{outside}\n\n{sources_text}\n\n## Findings{findings}"
        return check(current, raw.encode())

    return validate


def test_new_instructions_include_versioned_rule(tmp_path: Path) -> None:
    prepared, _, _ = good_task(tmp_path, "CP-4")
    assert SOURCES_PROVENANCE_CONTRACT == MARKER
    for pin in prepared.plan.instructions.values():
        head = (tmp_path / "out" / pin.path).read_text().partition(cpos_launch.METHOD_MARK)[0]
        assert f"{MARKER}." in head
        assert "stable producer module code" in head
        assert "input-<n>/..." in head


@pytest.mark.parametrize(
    "entry",
    [
        f"| CP-2 | Credit metrics | 2025-12-31 | {TWO} | Based on CP-1 |",
        f"| Upstream | Credit metrics (CP-2) | `{TWO}` | CP-2A |",
        f"| `CP-2` | {TWO} |",
        f"| **CP-2** | {TWO} |",
        f"- **CP-2**: sha256 `{TWO}` (CP-1 baseline)",
        f"* Credit metrics (CP-2) - {TWO}",
        f"1. CP-2 ({TWO})",
        f"### Upstream\n\n#### Metrics\n\n- _CP-2_ {TWO}",
    ],
)
def test_valid_entries_and_audit_exemption(review: Review, entry: str) -> None:
    assert review(f"- CP-1 {ONE}\n- CP-2A {STRESS}\n\n{entry}") == ()


@pytest.mark.parametrize(
    "body",
    [
        f"| CP-1 | {TWO} | CP-2 |\n| CP-2 | {ONE} | CP-1 |",
        f"| CP-2A | {TWO} |\n| CP-2 | {STRESS} |",
        f"- CP-1: {TWO} (replaces CP-2)",
        f"- CP-1: {TWO} | CP-2",
        f"- CP-20 {TWO}",
        f"- CP-2A {TWO}",
        f"- CP-2 {TWO}F",
        f"- CP-2 0{TWO}",
        f"- CP-2\n- {TWO}",
        f"## Request\n- CP-2 {TWO}",
        f"# Other\n- CP-2 {TWO}",
        f"```md\n## Sources\n- CP-2 {TWO}\n```",
    ],
)
def test_missing_pair(review: Review, body: str) -> None:
    assert MISSING in review(body, MARKER)


def test_fenced_headings_do_not_change_scope() -> None:
    text = "~~~md\n## Sources\n~~~\n## Sources\n```md\n## Other\ninput-9\n```\n- CP-2\n# End"
    assert cpos_launch._source_lines(text) == ["- CP-2"]


def test_missing_sources_and_fenced_heading(review: Review) -> None:
    assert MISSING in review(ROWS, heading="## Evidence")
    assert MISSING in review(ROWS.replace(TWO, ""), outside=TWO)
    assert MISSING in review(ROWS, heading="```md\n## Sources\n```")


def test_ordinals_are_scoped_and_deduplicated(review: Review) -> None:
    issues = review(
        f"{ROWS}\n### Files\n- input-9\n- input-9/1.response.md\n- input-9",
        outside="input-1",
        pinned=("input-9.pdf",),
    )
    assert len(issues) == 2
    assert "`input-9`" in issues[0]
    assert "`input-9/1.response.md`" in issues[1]


def test_exact_pinned_filenames(review: Review) -> None:
    pinned = ("input-9.pdf", "input-9", "input-9/1.response.md")
    assert review(f"{ROWS}\n- " + "\n- ".join(pinned), pinned=pinned) == ()
    assert review(f"{ROWS}\n- input-9.pdf", pinned=("input-9.pdf",)) == ()
    assert "`input-9`" in review(f"{ROWS}\n- input-9.pdf.old", pinned=("input-9.pdf",))[0]


@pytest.mark.parametrize("instructions", [b"old", "old"])
def test_legacy_document_wide_digest_check(review: Review, instructions: str | bytes) -> None:
    body = f"- input-9 {ONE}\n- CP-1 {TWO}"
    assert review(body, instructions, outside=STRESS) == ()
    assert review(body.replace(TWO, ""), instructions, outside=STRESS) == (MISSING,)


@pytest.mark.parametrize(
    "row",
    [
        f"| CP-2 | {ONE} | compare {TWO} |",
        f"| CP-3 | {TWO} | see CP-2 |",
        f"| CP-1 | {TWO} |",
    ],
)
def test_conflicting_rows_after_valid_pairs(review: Review, row: str) -> None:
    assert any("conflicting sha256" in issue for issue in review(f"{ROWS}\n{row}"))


def test_use_cannot_supply_digest(review: Review) -> None:
    assert MISSING in review(ROWS.replace(f"- CP-2 {TWO}", f"| CP-2 | {ONE} | compare {TWO} |"))


def test_named_columns_bind_producer_and_digest(review: Review) -> None:
    header = "| Source | Document | Document date | sha256 | Use |\n| --- | --- | --- | --- | --- |"
    row = (
        f"| Upstream handoff | Financial metrics (CP-2) | 2025 | `{TWO}` | Built on CP-1 baseline |"
    )
    assert review(ROWS.replace(f"- CP-2 {TWO}", f"{header}\n{row}")) == ()
    assert MISSING in review(
        ROWS.replace(f"- CP-2 {TWO}", f"{header}\n{row.replace(TWO, ONE)} {TWO}")
    )
    assert MISSING in review(
        ROWS.replace(f"- CP-2 {TWO}", f"{header}\n{row.replace('CP-2', 'CP-3')}")
    )


@pytest.mark.parametrize("hidden", [f"<!-- {TWO} -->", f"<!--\n{TWO}\n-->"])
def test_hidden_digest(review: Review, hidden: str) -> None:
    assert MISSING in review(ROWS.replace(TWO, hidden))


def test_hidden_ordinal(review: Review) -> None:
    assert review(f"{ROWS}\n<!-- input-9 -->\n<!--\ninput-8\n-->") == ()


@pytest.mark.parametrize("punctuation", [".", ",", ";", ":", ")"])
def test_pinned_filename_with_punctuation(review: Review, punctuation: str) -> None:
    assert review(f"{ROWS}\n- input-9.pdf{punctuation}", pinned=("input-9.pdf",)) == ()


def test_text_instructions_without_dataclass(tmp_path: Path) -> None:
    prepared, task, context = good_task(tmp_path, "CP-4")
    raw = answer(context, list(prepared.plan.layout.routes)).encode()
    current = SimpleNamespace(**vars(task))
    current.instructions = MARKER
    assert tuple(cpos_launch._handoff_source_issues(current, raw.decode())) == ()
    assert cpos_launch.checker(prepared.layout)(current, raw) == ()
