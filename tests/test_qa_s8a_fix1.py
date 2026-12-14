"""Regression examples for the S8a delivery review."""

import hashlib

import pytest
import test_qa_s8a_status_posture as key

from deploy_workflow.handoff_delivery import HandoffInput
from deploy_workflow.owners.cpos_launch import posture_issues
from proof import launcher


def _assert_posture_passport(report, files, ref_prefix):
    ref = report.call[0].ref_id
    assert ref and ref.startswith(ref_prefix)
    passport = next(passport for passport in report.passports if passport.ref_id == ref)
    fields = {field.name: field.value for field in passport.fields}
    number, line = next(
        (number, line)
        for number, line in enumerate(files["CP-6.md"].decode().splitlines(), 1)
        if line.startswith(key.SIZING_LINE)
    )
    assert (fields["Locator"], fields["Quote"]) == (f"line {number}", line)


@pytest.mark.parametrize("pathway", [key.PORTFOLIO, key.OTHER])
def test_call_cites_the_posture_line(tmp_path, pathway):
    files = key._delivery(tmp_path, pathway)
    _assert_posture_passport(key._report(files), files, "C")


@pytest.mark.parametrize(
    ("pathway", "sizing", "bias", "expected"),
    [
        (key.OTHER, True, "", ("Portfolio posture", "Requires More Work")),
        (key.OTHER, True, "Core Hold", ("Action bias", "Core Hold")),
        (key.PORTFOLIO, True, "Core Hold", ("Portfolio posture", "Requires More Work")),
        (key.PORTFOLIO, False, "Core Hold", ("Action bias", "Core Hold")),
    ],
)
def test_reads_both_lines_in_pathway_order(tmp_path, pathway, sizing, bias, expected):
    def edit(raw):
        if not sizing:
            raw = raw.replace(key.SIZING_LINE, "", 1)
        if not bias:
            return raw
        return raw.replace(
            "### Portfolio posture",
            f"### Decision and greatest uncertainty\n\nLead: The decision\n"
            f"Final Action Bias: {bias}.\n{key.BASIS}\n\n### Portfolio posture",
        )

    report = key._report(key._delivery(tmp_path, pathway, edit))
    assert report.call_withheld is None
    assert [(item.label, item.value_text) for item in report.call] == [expected]


@pytest.mark.parametrize("kind", ["sizing", "bias"])
@pytest.mark.parametrize("second", ["Avoid", "Requires More Work"])
def test_other_pathways_resolve_repeated_lines(tmp_path, kind, second):
    prefix = "Final Sizing Posture:" if kind == "sizing" else "Final Action Bias:"
    line = f"{prefix} Requires More Work."
    write = key._writes(key.OTHER, kind, "Requires More Work", shape="bare")
    files = key._delivery(
        tmp_path, key.OTHER, lambda raw: write(raw).replace(line, f"{line}\n{prefix} {second}.")
    )
    report = key._report(files)
    if second == "Requires More Work":
        assert report.call_withheld is None
        assert report.call[0].value_text == second
    else:
        assert report.call_withheld == "unknown_posture"
        assert report.call_withheld_reason
        assert all(word in report.call_withheld_reason for word in (second, "Requires More Work"))


@pytest.mark.parametrize(
    ("written", "expected"),
    [
        ("Include — with limits", "Include"),
        ("Include, because of limits", "Include"),
        ("Include;", "Include"),
        ("Include (if eligible)", "Include"),
        ("**Include**", "Include"),
        ("*Include*", "Include"),
        ("_Include_", "Include"),
        ("Include: capped", "Include"),
        ("Include - capped", "Include"),
        ("Include only if priced wider", None),
        ("Include-Plus", None),
    ],
)
def test_value_boundaries(tmp_path, written, expected):
    edit = lambda raw: raw.replace(key.SIZING_LINE, f"Final Sizing Posture: {written}.")
    report = key._report(key._delivery(tmp_path, key.PORTFOLIO, edit))
    if expected:
        assert report.call_withheld is None
        assert report.call[0].value_text == expected
    else:
        assert report.call_withheld == "unknown_posture"
        assert report.call_withheld_reason and written in report.call_withheld_reason
        assert "the Committee decision" in report.call_withheld_reason


INCLUDE = "Final Sizing Posture: Include."
AVOID = "Final Sizing Posture: Avoid."
HOLD = "Final Action Bias: Core Hold"


@pytest.mark.parametrize(
    ("heading", "body", "value", "withheld"),
    [
        (
            "### Portfolio posture <!--",
            f"{AVOID}\n{AVOID} --> Draft omitted.\n{INCLUDE}",
            "Include",
            None,
        ),
        ("", f"{INCLUDE[:-1]} <!--\n{AVOID}\n-->", "Include", None),
        ("", f"```md\n{AVOID}\n```\nThe committee met.\n{INCLUDE}", "Include", None),
        ("", f"- Lead: Visible decision\n  {INCLUDE}", "Include", None),
        ("", f"- {INCLUDE}", "Include", None),
        ("", f"{HOLD}\nConfidence: Medium.", "Core Hold", None),
        ("", f"{INCLUDE}\n{INCLUDE}", "Include", None),
        ("", f"{INCLUDE}\n{AVOID}", None, "unknown_posture"),
        ("## Gaps", HOLD + ".", None, "no_posture"),
    ],
    ids=[
        "comment-tail",
        "comment-opener",
        "fence",
        "listed-lead",
        "listed-posture",
        "one-line-bias",
        "same-paragraph-repeat",
        "same-paragraph-conflict",
        "gaps-bias",
    ],
)
def test_posture_reads_visible_findings_lines(tmp_path, heading, body, value, withheld):
    def edit(raw):
        passage = f"{body}\n{key.BASIS}\n\n"
        if heading == "## Gaps":
            return key.SECTION.sub("", raw).replace(f"{heading}\n\n", f"{heading}\n\n{passage}")
        return key.SECTION.sub(f"{heading or '### Portfolio posture'}\n\n{passage}", raw)

    report = key._report(key._delivery(tmp_path, key.PORTFOLIO, edit))
    assert report.call_withheld == withheld
    if value:
        assert report.call[0].value_text == value
        assert report.call[0].ref_id
    elif withheld == "unknown_posture":
        assert report.call_withheld_reason
        assert all(word in report.call_withheld_reason for word in ("Include", "Avoid"))


@pytest.mark.parametrize("case", ["synthetic", "blocked producer", "blocked committee"])
def test_delivered_committee_decides_the_band(tmp_path, monkeypatch, case):
    real_delivery = key.markdown_files

    def deliver(request, base):
        if case == "synthetic":
            run = request.run.model_copy(update={"case_kind": "synthetic"})
            request = request.model_copy(update={"run": run})
        if case == "blocked producer":
            raw = (
                "---\nmodule_id: CP-2\nmodule_status: Blocked\n---\n"
                + launcher.canned_handoff(
                    {"module_id": "CP-2", "sources": {}, "handoffs": {}}, request.run.issuer_name
                )
            ).encode()
            (base / "cp-2.md").write_bytes(raw)
            request.handoffs["CP-2"] = HandoffInput(
                path="cp-2.md", sha256=hashlib.sha256(raw).hexdigest()
            )
        return real_delivery(request, base)

    monkeypatch.setattr(key, "markdown_files", deliver)
    edit = (lambda raw: key.SECTION.sub("", raw)) if case == "blocked producer" else str
    front = key.BLOCKED_FRONT if case == "blocked committee" else ""
    files = key._delivery(tmp_path, key.PORTFOLIO, edit, front)
    report = key._report(files)
    if case == "synthetic":
        _assert_posture_passport(report, files, "S")
        return
    assert report.call_withheld == ("no_posture" if case == "blocked producer" else "blocked")
    assert report.call[0].value_text == "Call withheld"
    assert report.call_withheld_reason and "the Committee decision" in report.call_withheld_reason
    assert "CP-" not in report.call_withheld_reason


def test_proof_launcher_requires_a_sizing_line():
    raw = (launcher.HANDOFFS / "CP-6.md").read_text()
    assert posture_issues("CP-6", raw.replace(key.SIZING_LINE, ""))
    assert not posture_issues(
        "CP-6", raw.replace(key.SIZING_LINE, "Final Sizing Posture: Include only if priced wider.")
    )


def test_unclosed_fixture_front_matter_preserves_findings(tmp_path, monkeypatch):
    body = "---\n## Findings\n\nThe body stays.\n"
    (tmp_path / "CP-6.md").write_text(body)
    monkeypatch.setattr(launcher, "HANDOFFS", tmp_path)
    reply = launcher.canned_handoff({"module_id": "CP-6", "sources": {}, "handoffs": {}}, "Case.")
    assert reply.startswith("# CP-6\n") and reply.endswith(body)
