"""Eligibility for the two local, canned-response walkthroughs."""

import hashlib
from collections.abc import Sequence
from pathlib import Path

from deploy_vii.context import RunContext, load_context
from deploy_workflow.owners import cpos_custom
from deploy_workflow.run_start import submissions

FILING = Path(__file__).with_name("northbridge-filing.txt")
PORTFOLIO = Path(__file__).with_name("northbridge-portfolio.xlsx")
AGREEMENT = Path(__file__).with_name("northbridge-credit-agreement.txt")


def verify_upload(sources: Path, context: Path) -> str:
    """Bind the canned replies to exactly the synthetic filing in the scheduler drop."""
    files = {p.relative_to(sources) for p in sources.rglob("*") if p.is_file() and p != context}
    allowed = {Path(f.name) for f in (FILING, AGREEMENT, PORTFOLIO)}
    if Path(FILING.name) not in files or not files <= allowed:
        raise ValueError(
            f"synthetic proof requires exactly one {FILING.name} upload and at most its "
            "workbook and credit agreement"
        )
    raw = (sources / FILING.name).read_bytes()
    if raw != FILING.read_bytes():
        raise ValueError("uploaded filing differs from the synthetic proof fixture")
    for fixture in (AGREEMENT, PORTFOLIO):
        if (
            Path(fixture.name) in files
            and (sources / fixture.name).read_bytes() != fixture.read_bytes()
        ):
            raise ValueError(f"uploaded {fixture.name} differs from the synthetic proof fixture")
    return hashlib.sha256(raw).hexdigest()


def verify_case(
    sources: Path,
    context_path: Path,
    context: RunContext,
    modules: Sequence[str],
    prior: str,
) -> str:
    if prior != "none":
        raise ValueError("Walkthroughs require a first run with no earlier comparison.")
    if context.run.pathway not in {"credit_snapshot", "custom"}:
        raise ValueError("This pathway is for exploration only. Choose Full for a walkthrough.")
    digest = verify_upload(sources, context_path)
    if context.run.pathway == "custom":
        selection = cpos_custom.complete(modules, owned=())
        if not (
            context.run.case_kind == "synthetic"
            and context.identity.issuer_name == "Northbridge Synthetic Group"
            and context.run.as_of == "2025-03-31"
            and selection.modules == ("CP-0", "CP-1", "CP-4")
            and selection.phases == {"CP-4": ("CP-4B",)}
            and context.attachments.legal_documents == "executed"
            and (sources / AGREEMENT.name).is_file()
            and not (sources / PORTFOLIO.name).is_file()
        ):
            raise ValueError("Custom walkthroughs require the documented Structural priority case.")
    return digest


def submission_blocker(sources: Path, answers: submissions.Answers, prior: str) -> str:
    context = load_context(submissions.context_bytes(answers))
    try:
        verify_case(sources, sources / "context.json", context, answers["modules"], prior)
    except OSError:
        return "The walkthrough files changed. Review the files again."
    except ValueError as error:
        return str(error)
    return ""
