"""S9a regressions on the production launcher, using T0's offline hybrid run."""

import json
from decimal import Decimal

import pytest
from test_qa_s9_hybrid import AUDITED, CHOSEN, HEAD, LIMIT, ORDER, Hybrid, _audit, _row

from deploy_workflow.credit_os.evidence import instruction_rows, run_hashes
from deploy_workflow.handoff_contract import LegacySignalOrigin, SignalAuthorityRevoked
from deploy_workflow.library_index import assessment_scope, verified_delivery
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos import run_handoffs
from deploy_workflow.owners.cpos_cp5_audit import audit_issues
from deploy_workflow.owners.cpos_launch_prompts import UPSTREAM_SCOPE_NOTE
from deploy_workflow.run_events import ResponseRefused
from deploy_workflow.update_library import run_record


def _run(hybrid: Hybrid, name: str, **options):
    out = hybrid.root / name
    return out, lambda: run_handoffs(
        hybrid.manifest, out, execute=hybrid.answer, check=hybrid.base, events=out, **options
    )


def test_hybrid_delivers_and_publishes_only_modules(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch)
    out, run = _run(hybrid, "prepared")
    (out / "workflow.json").write_bytes(hybrid.manifest.read_bytes())
    assert run().is_file()
    assert tuple(hybrid.calls) == ORDER
    done = json.loads(next(out.glob("completed-*.json")).read_text())
    assert set(done["modules"]) == {"CP-0", "CP-1", "CP-1A", "CP-5"}  # no audit is delivered
    assert set(done["module_execution"]) == set(done["modules"])
    assert "CP-5Q" not in json.dumps(run_record(out, out.name, []))
    assert "CP-5Q" not in json.dumps(instruction_rows(hybrid.plan, out.name, []))
    assert "CP-5Q" not in json.dumps(run_hashes(out, hybrid.plan, []))
    delivered = verified_delivery(out, done)
    ordinary = dict(hybrid.plan, instructions=dict.fromkeys(done["modules"]))
    assert assessment_scope(hybrid.plan, delivered) == assessment_scope(ordinary, delivered)


def test_launcher_rejects_a_fault_on_a_declared_limitation(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch, attempts=2)
    hybrid.fail_audit = "CP-5Q0"
    _, run = _run(hybrid, "refused")
    with pytest.raises(ResponseRefused, match="CP-5Q0") as stopped:
        run()
    assert "limitation" in str(stopped.value).lower()
    assert hybrid.calls == ["CP-0", "CP-5Q0", "CP-5Q0"]


def test_scoped_audits_receive_cp5_note_once(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch)
    start, _, end = UPSTREAM_SCOPE_NOTE.partition("{lines}")
    texts = {
        m: (hybrid.manifest.parent / pin["path"]).read_text()
        for m, pin in hybrid.plan["instructions"].items()
    }
    note = start + texts["CP-5"].split(start)[1].split(end)[0] + end
    assert all(texts[m].count(note) == 1 for m in (*ORDER[1::2], "CP-5"))


def test_custom_estimate_folds_audit_cost_into_cp5(tmp_path, monkeypatch):
    Hybrid(tmp_path, monkeypatch)
    estimate = cpos_launch.prepare(
        tmp_path / "context.json",
        tmp_path / "drop",
        tmp_path / "estimate",
        config="copilot-sol-medium",
        cap=None,
        prior="none",
        modules=CHOSEN,
    ).estimate
    assert estimate is not None
    assert tuple(row.module for row in estimate.rows) == ORDER[::2]
    review = estimate.rows[-1]
    note = "Includes an estimated cost for auditing each of the 3 modules it reviews."
    assert review.figure == Decimal("7.46") and review.measured
    assert review.added == note and "CP-" not in review.added
    assert (estimate.total, estimate.hold, estimate.cap) == (Decimal("8.72"), Decimal("7.17"), 16)
    assert sum(row.figure for row in estimate.rows) == estimate.total


@pytest.mark.parametrize(
    "limitation, quote, refused",
    [
        *((f"- {LIMIT}", q, True) for q in (f"- {LIMIT}", "group figures only.")),
        *(
            (f"Loans{m}bonds", q, True)
            for m in ("--", *"—;…()/,:.!?[")
            for q in ("Loans", f"Loans {m} bonds")
        ),
        *(("No material limitations.", "No material limitations yet.", False), ("1/3", "3", False)),
        *(("Net debt to fiscal 2025.", "Net debt to fiscal 2025Q3.", False), ("0.5x", "5x", False)),
        *(("`A | B` is out.", r"`A \| B` is out.", True), ("pre-**IFRS 16**", "pre-IFRS 16", True)),
        *(("1. Tap", "“1. Tap”.", True), ("- None.", "None is drawn.", False), ("B2", "B", False)),
        *((LIMIT, "Basis: document", False), ("5 bps.", "5 bps", True), ("2025Q3", "2025", False)),
        *(("-$10m", "$10m", False), ("$1,000m", "$1", False), ("BBB-", "BBB+", False)),
        *(("5%", "5 bps", False), ("Q1–Q2", "Q1", False), (LIMIT, LIMIT, True), ("BB", "B", False)),
    ],
)
def test_audit_matches_only_declared_limitations(limitation, quote, refused):
    stated = "Cash was flat." if refused else quote  # a fault needs its passage outside them
    audited = f"### Key findings\n\n{stated}\n\n### Limitations\n\n{limitation}\nBasis: document"
    issues = audit_issues(audited, _audit(_row("Critical", quote)))
    assert (issues and "limitation" in issues[0]) if refused else not issues


MORE = f"{LIMIT} More."


@pytest.mark.parametrize(
    ("stated", "limitation", "quote", "refused"),
    [
        ("Margins rest on group figures only.", LIMIT, "group figures only.", False),
        (MORE, LIMIT, MORE, False),
        (LIMIT, LIMIT, LIMIT, True),  # the whole limitation, repeated elsewhere
        ("Flat.", "It covers 2025 – 2027.", "It covers 2025–2027.", True),
        ("It covers 2025.", "It covers 2025 – 2027.", "It covers 2025", False),
        ("Flat.", "It omits ‘Term Loan B’because of age.", "It omits ‘Term Loan B’", True),
        ("Flat.", "Emissions are in tCO₂.", "Emissions are in tCO2", True),
        ("Emissions are in tCO.", "Emissions are in tCO₂.", "Emissions are in tCO", False),
        ("Flat.", "No covenant data. Headroom is ample.", "No covenant data.", True),
        ("Flat.", "- No covenant data.\n- No lease data.", "No covenant data. ... No lease", True),
        ("| Net debt | 5.1x |", LIMIT, r"\| Net debt \| 5.1x \|", False),
        ("| Net debt | 5.1x |", LIMIT, "Net debt 5.1x", False),
        ("Debt rose. Cash fell. Tax was flat.", LIMIT, "Debt rose ... Tax was flat.", False),
        ("Debt rose, we think.", LIMIT, f"Debt rose ... {LIMIT[:30]}", True),
    ],
)
def test_where_the_passage_stands_decides(stated, limitation, quote, refused):
    audited = f"### Key findings\n\n{stated}\n\n### Limitations\n\n{limitation}\n"
    issues = audit_issues(audited, _audit(_row("Critical", quote)))
    assert (issues and "quotes a limitation" in issues[0]) if refused else not issues


def test_one_message_names_every_quote_that_is_not_word_for_word():
    rows = [
        f"| {n} | {grade} | A finding. | {quote} |"
        for n, grade, quote in (
            (1, "Critical", "Cash dropped"),
            (2, "Major", "Cash was flat"),
            (3, "Major", "Cash was ... broadly flat"),
            (4, "Minor", "Cash dropped"),
        )
    ]
    (issue,) = audit_issues(AUDITED, _audit(*rows))
    assert issue.startswith("Findings 1, 3: the Quoted text is not in the audited handoff word for")


@pytest.mark.parametrize(
    "audit",
    [
        _audit(_row("Critical", LIMIT)).replace(HEAD, HEAD.splitlines()[0]),
        _audit(_row("Critical", LIMIT).strip("| ")),
        _audit("### Unexpected", "Prose outside the table."),
    ],
)
def test_audit_requires_one_table(audit):
    assert audit_issues(AUDITED, audit)
    assert not audit_issues(AUDITED, _audit())


def test_audit_cannot_have_a_legacy_signal_origin(tmp_path, monkeypatch):
    hybrid = Hybrid(tmp_path, monkeypatch)
    fields = ("fingerprint", "request_sha256", "response_sha256", "review_sha256")
    origin = LegacySignalOrigin(run_id="earlier", **dict.fromkeys(fields, "a" * 64))
    _, run = _run(hybrid, "legacy", legacy_signal_origins={"CP-5Q0": origin})
    with pytest.raises(SignalAuthorityRevoked, match="signal_authority_legacy_origin_invalid"):
        run()
    assert hybrid.calls == []
