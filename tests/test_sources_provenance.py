"""Exercise the launch checker with a complete answer and independently hashed inputs."""

import re
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from time import perf_counter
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
        if "shared.md" in pinned:
            sources["shared.md"] = UPSTREAM["CP-2"]
        current = replace(
            task,
            instructions=instructions,
            sources=sources,
            handoffs={**UPSTREAM, "CP-5Q1": b"audit"},
        )
        issuer = sha256(sources["annual.txt"]).hexdigest()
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
    assert cpos_launch._source_lines(text) == (["- CP-2"], ["- CP-2"])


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


CONFLICT = "Correct the conflicting sha256 for CP-2 in ## Sources."
OTHER_ROWS = f"- CP-1 {ONE}\n- CP-2A {STRESS}"
FILING = sha256(b"filing").hexdigest()


@pytest.mark.parametrize(
    ("header", "row"),
    [
        ("Producer | sha256 | Use\n---|---|---", "CP-2 | {} | compare"),
        ("| Module | sha256 | Use |\n| --- | --- | --- |", "| CP-2 | {} | compare |"),
        ("| Handoff | sha256 |\n- | ---", "| CP-2 | {} |"),
        (
            "| Module | Document | sha256 | Use |\n| --- | --- | --- | --- |",
            "| CP-2 | Credit metrics | {} | Based on CP-1 |",
        ),
        ("| sha256 | Producer | Use |\n| --- | --- | --- |", "| {} | CP-2 | compare |"),
        ("Upstream | sha256 | Use\n- | --- | ---", "CP-2 | {} | compare"),
        ("Code | sha256 | Use\n| :--- | :---: | ---: |", "CP-2 | {} | compare"),
    ],
)
def test_named_upstream_headers_accept_valid_and_catch_conflicts(
    review: Review, header: str, row: str
) -> None:
    assert review(f"{OTHER_ROWS}\n{header}\n{row.format(TWO)}") == ()
    conflict = row.format(ONE).replace("compare", f"compare {TWO}")
    assert review(f"{ROWS}\n{header}\n{conflict}") == (CONFLICT,)


def test_non_owner_column_before_sha256_cannot_supply_or_mask_producer(review: Review) -> None:
    separator = "| --- | --- | --- |"
    missing = f"| Source | Use | sha256 |\n{separator}\n| None | Based on CP-2 | {TWO} |"
    assert review(f"{OTHER_ROWS}\n{missing}") == (MISSING,)
    masked = f"| Use | Producer | sha256 |\n{separator}\n| Compare CP-1 | CP-2 | {ONE} |"
    assert review(f"{ROWS}\n{masked}") == (CONFLICT,)


@pytest.mark.parametrize(
    ("name", "entry"),
    [
        (
            "CP-2.pdf",
            (
                "| Source | Document | Document date | sha256 | Use |\n"
                "| --- | --- | --- | --- | --- |\n"
                "| CP-2.pdf | Annual report | 2025 | {} | Revenue |"
            ),
        ),
        ("CP-2.pdf", "- CP-2.pdf — {}"),
        ("CP-2.pdf", "- _CP-2.pdf_ — {}"),
        ("CP-2_annual.pdf", "| CP-2_annual.pdf | Annual report | 2025 | {} | Revenue |"),
        ("CP-1A-q3.xlsx", "- CP-1A-q3.xlsx: {}"),
        (
            "CP-2 annual report.pdf",
            "| CP-2 annual report.pdf | Annual report | 2025 | {} | Revenue |",
        ),
        ("filings/CP-2", "- filings/CP-2 — {}"),
        ("filings/CP-2", "| filings/CP-2 | {} |"),
    ],
)
def test_pinned_issuer_filename_does_not_conflict_with_handoff(
    review: Review, name: str, entry: str
) -> None:
    assert review(f"{ROWS}\n\n{entry.format(FILING)}", pinned=(name,)) == ()
    assert review(f"{OTHER_ROWS}\n{entry.format(TWO)}", pinned=(name,)) == (MISSING,)


@pytest.mark.parametrize(
    "entry",
    [
        "- CP-2. {}",
        "- `CP-2` {}",
        "- CP-2: {}",
        "- _CP-2_ {}",
        "- **CP-2** {}",
        "- (CP-2) {}",
        "Producer | sha256 | Use\n---|---|---\nCP-2. | {} | note",
    ],
)
def test_producer_punctuation_still_matches_when_similar_filename_is_pinned(
    review: Review, entry: str
) -> None:
    assert review(f"{OTHER_ROWS}\n{entry.format(TWO)}", pinned=("CP-2.pdf",)) == ()
    assert review(f"{ROWS}\n{entry.format(ONE)}", pinned=("CP-2.pdf",)) == (CONFLICT,)


@pytest.mark.parametrize("name", ["CP-2.pdf.old", "CP-2.md", "CP-2_suffix", "file.CP-2"])
def test_unpinned_filename_cannot_supply_producer(review: Review, name: str) -> None:
    assert review(f"{OTHER_ROWS}\n- {name} {TWO}") == (MISSING,)


def test_required_code_takes_priority_over_identical_pin(review: Review) -> None:
    assert review(ROWS, pinned=("CP-2",)) == ()


@pytest.mark.parametrize("label", ["sha256", "`sha256`"])
def test_data_row_with_sha256_cell_is_not_treated_as_header(review: Review, label: str) -> None:
    assert review(f"{OTHER_ROWS}\n| CP-2 | {label} | {TWO} |") == ()
    assert review(f"{ROWS}\n| CP-2 | {label} | {ONE} |") == (CONFLICT,)
    table = (
        "| Producer | Label | sha256 | Use |\n"
        "| --- | --- | --- | --- |\n"
        f"| CP-2 | {label} | {ONE} | note |\n"
        f"| CP-1 | digest | {ONE} | note |"
    )
    assert review(f"- CP-2 {TWO}\n- CP-2A {STRESS}\n{table}") == (CONFLICT,)


def test_horizontal_rule_resets_table_headers(review: Review) -> None:
    assert review(f"{OTHER_ROWS}\nsha256 | Producer\n---\n| CP-2 | {TWO} |") == ()


@pytest.mark.parametrize(
    "label", ["Producer", "Module", "Handoff", "Upstream", "Code", "Module code"]
)
@pytest.mark.parametrize(("digest", "issues"), [(ONE, (CONFLICT,)), (TWO, ())])
def test_explicit_producer_precedence(
    review: Review, label: str, digest: str, issues: tuple[str, ...]
) -> None:
    table = (
        f"| Document | {label} | sha256 |\n| --- | --- | --- |\n| Based on CP-1 | CP-2 | {digest} |"
    )
    assert review(f"{OTHER_ROWS}\n{table}") == issues + ((MISSING,) if digest == ONE else ())


@pytest.mark.parametrize("header", ["Document | Source | sha256", "Description | Source | sha256"])
def test_source_precedes_description(review: Review, header: str) -> None:
    assert review(f"{OTHER_ROWS}\n{header}\nBased on CP-1 | CP-2 | {TWO}") == ()


def test_prior_run_digest_attribution(review: Review) -> None:
    prior = sha256(b"filing").hexdigest()
    row = (
        "| prior/CP-2.md | Credit metrics (CP-2), earlier run | "
        "2026-09-30 | {} | Prior comparison |"
    )
    pins = ("prior/CP-2.md",)
    assert review(f"{ROWS}\n{row.format(prior)}", pinned=pins) == ()
    assert review(f"{ROWS}\n{row.format(ONE)}", pinned=pins) == (CONFLICT,)
    assert review(f"{OTHER_ROWS}\n{row.format(prior)}", pinned=pins) == (MISSING,)
    assert review(f"{OTHER_ROWS}\n| CP-2.pdf | Filing | {TWO} |", pinned=("CP-2.pdf",)) == (
        MISSING,
    )


@pytest.mark.parametrize(
    ("text", "locator"),
    [
        ("_input-9_", "input-9"),
        ("_input-9/1.response.md_", "input-9/1.response.md"),
        ("**input-9**", "input-9"),
        ("`input-9`", "input-9"),
    ],
)
def test_emphasized_ordinals(review: Review, text: str, locator: str) -> None:
    assert review(f"{ROWS}\n- {text}") == (
        f"Replace `{locator}` in ## Sources with the module code or exact file name.",
    )


@pytest.mark.parametrize(
    "text",
    [
        "_input-9.pdf_",
        "input-9.pdf.",
        "https://host/data-input-2024.htm",
        "cost-input-2024",
    ],
)
def test_filename_boundaries(review: Review, text: str) -> None:
    assert review(f"{ROWS}\n- {text}", pinned=("input-9.pdf",)) == ()


@pytest.mark.parametrize("hidden", [f"<!-- table-id: CP-2:{TWO} -->", f"### CP-2 {TWO}"])
def test_non_evidence_lines(review: Review, hidden: str) -> None:
    assert review(f"{OTHER_ROWS}\n{hidden}") == (MISSING,)


def test_subheading_resets_headers(review: Review) -> None:
    assert review(f"{OTHER_ROWS}\nsha256 | Producer\n### Files\n| CP-2 | {TWO} |") == ()


def test_separator_linear_time() -> None:
    line = " " * 2000 + "|---|" + " " * 2000 + "x"
    start = perf_counter()
    assert not cpos_launch._is_table_separator(line)
    assert perf_counter() - start < 0.1


@pytest.mark.parametrize("separator", ["- | ---", "| :--- | :---: | ---: |"])
def test_separator_preserves_headers(separator: str) -> None:
    lines = ["sha256 | Producer | Use", separator, f"| {TWO} | CP-2 | Notes |"]
    fields = cpos_launch._source_fields(lines, re.compile("CP-2"), None)
    assert list(fields) == [("CP-2", "", "", TWO)]


@pytest.mark.parametrize("item", ["- CP-2\n  sha256:", "- CP-2 (Credit metrics)\n  - sha256:"])
def test_wrapped_list_items(review: Review, item: str) -> None:
    assert review(f"{OTHER_ROWS}\n{item} {TWO}") == ()
    assert review(f"{ROWS}\n{item} {ONE}") == (CONFLICT,)
    assert review(f"{ROWS}\n{item} {TWO}\n- CP-1 {ONE}") == ()


def test_prior_source_role(review: Review) -> None:
    table = (
        "| Source | Document | Document date | sha256 | Use |\n"
        "|---|---|---|---|---|\n"
        "| prior/CP-2.md | Credit metrics (CP-2), earlier run | "
        "2026-09-30 | {} | Prior comparison |"
    )
    pins = ("prior/CP-2.md",)
    assert review(f"{OTHER_ROWS}\n{table.format(TWO)}", pinned=pins) == (MISSING,)
    assert review(f"{ROWS}\n{table.format(FILING)}", pinned=pins) == ()


@pytest.mark.parametrize("column", ["Document", "Source"])
def test_explicit_producer_keeps_pinned_digest(review: Review, column: str) -> None:
    table = f"| Producer | {column} | sha256 |\n|---|---|---|\n| CP-2 | prior/CP-2.md | {FILING} |"
    assert review(f"{ROWS}\n{table}", pinned=("prior/CP-2.md",)) == (CONFLICT,)


def test_shared_digest_counts_for_producer(review: Review) -> None:
    assert review(f"{OTHER_ROWS}\n- CP-2 (shared.md) {TWO}", pinned=("shared.md",)) == ()


@pytest.mark.parametrize("row", ["- prior/CP-2.md (CP-2)", "| prior/CP-2.md | (CP-2) |"])
def test_prior_filename_cannot_supply_current_digest(review: Review, row: str) -> None:
    assert review(f"{OTHER_ROWS}\n{row} {TWO}", pinned=("prior/CP-2.md",)) == (MISSING,)


def test_nested_handoffs(review: Review) -> None:
    assert review(f"- Upstream handoffs\n  - CP-1 {ONE}\n  - CP-2 {TWO}\n  - CP-2A {STRESS}") == ()


def test_nested_sibling_digests(review: Review) -> None:
    assert review(f"{OTHER_ROWS}\n- Upstream\n  - CP-2\n  - {TWO}") == (MISSING,)


def test_indented_followup(review: Review) -> None:
    assert review(f"- CP-1 {ONE}\n  Feeds CP-2 ({TWO})\n- CP-2A {STRESS}") == ()


@pytest.mark.parametrize(
    "line",
    [
        f"  ### CP-2 {TWO}",
        f"## Next <!-- table-id: x -->\n- CP-2 {TWO}",
        f"- archive/CP-2 {TWO}",
        f"- archive\\CP-2 {TWO}",
        f"- CP-2/archive {TWO}",
        f"- CP-2\\archive {TWO}",
    ],
)
def test_non_producer_context(review: Review, line: str) -> None:
    assert MISSING in review(f"{OTHER_ROWS}\n{line}")


@pytest.mark.parametrize(
    ("line", "locator"),
    [
        ("### input-9", "input-9"),
        ("- input-9/my_file.md", "input-9/my_file.md"),
    ],
)
def test_full_ordinal_locator(review: Review, line: str, locator: str) -> None:
    assert review(f"{ROWS}\n{line}") == (
        f"Replace `{locator}` in ## Sources with the module code or exact file name.",
    )


@pytest.mark.parametrize(
    "entry",
    [
        f"- Credit context (CP-2) {TWO}",
        f"| Source | Document | sha256 |\n| --- | --- | --- |\n| Upstream context | CP-2 | {TWO} |",
    ],
)
def test_context_in_handoff_description(review: Review, entry: str) -> None:
    assert review(f"{OTHER_ROWS}\n{entry}") == ()


@pytest.mark.parametrize(
    ("entry", "issues"),
    [
        (f"- CP-2 {TWO}\n  sha256: {ONE}", (CONFLICT,)),
        (f"- CP-2\n  - sha256: {TWO}\n  - sha256: {ONE}", (CONFLICT,)),
        (f"- CP-2 {TWO}\n  superseded {ONE}", (CONFLICT,)),
        (f"- CP-2\n  - Prior comparison: prior/CP-2.md {FILING}\n  - sha256: {TWO}", ()),
        (f"- CP-2\n  - sha256: {TWO}\n  - Prior comparison: prior/CP-2.md {FILING}", ()),
        (f"- CP-2\n  - Prior comparison: prior/CP-2.md {TWO}", (MISSING,)),
        (f"- CP-1 (Foundation)\n  - Use: baseline for CP-2\n  - sha256: {ONE}", ()),
    ],
    ids=["wrapped", "repeated", "superseded", "prior-first", "prior-last", "counterfeit", "use"],
)
def test_handoff_continuations(review: Review, entry: str, issues: tuple[str, ...]) -> None:
    others = f"- CP-2 {TWO}\n- CP-2A {STRESS}" if entry.startswith("- CP-1") else OTHER_ROWS
    assert review(f"{others}\n{entry}", pinned=("prior/CP-2.md",)) == issues


def test_prior_document_fallback(review: Review) -> None:
    table = (
        "| Source | Document | Document date | sha256 | Use |\n"
        "| --- | --- | --- | --- | --- |\n"
        f"| Prior run | prior/CP-2.md, Credit metrics (CP-2) | "
        f"2026-09-30 | {FILING} | Prior comparison |"
    )
    assert review(f"{ROWS}\n{table}", pinned=("prior/CP-2.md",)) == ()


@pytest.mark.parametrize(
    ("body", "issues"),
    [
        (f"- CP-2 {TWO}\n- CP-1 {ONE}\n  - CP-2\n    - sha256: {ONE}", (CONFLICT,)),
        (f"- CP-1 {ONE}\n  - CP-2\n    - sha256: {TWO}", ()),
        (
            (
                f"- Upstream handoffs (CP-1, CP-2)\n  - CP-1\n    - sha256: {ONE}"
                f"\n  - CP-2\n    - sha256: {TWO}"
            ),
            (),
        ),
        (f"- CP-1 {ONE}\n- CP-2 (Credit metrics)\n  sha256: {TWO}, built from annual.txt", ()),
    ],
    ids=["nested-conflict", "nested-valid", "grouped", "wrapped-filename"],
)
def test_nested_digest_ownership(review: Review, body: str, issues: tuple[str, ...]) -> None:
    assert review(f"{body}\n- CP-2A {STRESS}", pinned=("annual.txt",)) == issues


@pytest.mark.parametrize("prefix", ["- ", ""], ids=["bullet", "plain"])
@pytest.mark.parametrize(
    ("current", "prior", "issues"),
    [(TWO, FILING, ()), ("", TWO, (MISSING,))],
    ids=["valid", "counterfeit"],
)
def test_wrapped_prior_digest(
    review: Review, prefix: str, current: str, prior: str, issues: tuple[str, ...]
) -> None:
    body = (
        f"- CP-1 {ONE}\n- CP-2 {current}\n  - Prior comparison: prior/CP-2.md"
        f"\n    {prefix}sha256: {prior}\n- CP-2A {STRESS}"
    )
    assert review(body, pinned=("prior/CP-2.md",)) == issues
