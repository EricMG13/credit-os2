"""Eligibility for the local, canned-response walkthroughs."""

import hashlib
from collections.abc import Sequence
from pathlib import Path

from deploy_vii.context import RunContext, load_context
from deploy_workflow.owners import cpos_custom
from deploy_workflow.run_start import submissions

FILING = Path(__file__).with_name("northbridge-filing.txt")
PORTFOLIO = Path(__file__).with_name("northbridge-portfolio.xlsx")
AGREEMENT = Path(__file__).with_name("northbridge-credit-agreement.txt")
RECOVERY_NOTICE = Path(__file__).with_name("northbridge-restructuring-notice.txt")
RATINGS_MODULES = ("CP-0", "CP-1", "CP-2A", "CP-2G", "CP-2H")
MARKET_MODULES = ("CP-0", "CP-1", "CP-3D")
RECOVERY_MODULES = ("CP-0", "CP-1", "CP-2A", "CP-4", "CP-2G", "CP-4C")


def verify_upload(sources: Path, context: Path) -> str:
    """Bind the canned replies to exactly the synthetic filing in the scheduler drop."""
    files = {p.relative_to(sources) for p in sources.rglob("*") if p.is_file() and p != context}
    allowed = {Path(f.name) for f in (FILING, AGREEMENT, PORTFOLIO, RECOVERY_NOTICE)}
    if Path(FILING.name) not in files or not files <= allowed:
        raise ValueError(
            f"synthetic proof requires exactly one {FILING.name} upload and at most its "
            "workbook, credit agreement and restructuring notice"
        )
    raw = (sources / FILING.name).read_bytes()
    if raw != FILING.read_bytes():
        raise ValueError("uploaded filing differs from the synthetic proof fixture")
    for fixture in (AGREEMENT, PORTFOLIO, RECOVERY_NOTICE):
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
    has_recovery_notice = (sources / RECOVERY_NOTICE.name).is_file()
    if has_recovery_notice and context.run.pathway != "custom":
        raise ValueError("The synthetic restructuring notice belongs to the Recovery walkthrough.")
    if context.run.pathway == "custom":
        selection = cpos_custom.complete(modules, owned=())
        structural = (
            context.run.case_kind == "synthetic"
            and context.identity.issuer_name == "Northbridge Synthetic Group"
            and context.run.as_of == "2025-03-31"
            and selection.modules == ("CP-0", "CP-1", "CP-4")
            and selection.phases == {"CP-4": ("CP-4B",)}
            and context.attachments.legal_documents == "executed"
            and (sources / AGREEMENT.name).is_file()
            and not (sources / PORTFOLIO.name).is_file()
        )
        filing_only = (
            context.run.case_kind == "synthetic"
            and context.identity.issuer_name == "Example Synthetic Group"
            and context.run.as_of == "2025-04-30"
            and selection.modules in (RATINGS_MODULES, MARKET_MODULES)
            and not selection.phases
            and context.attachments.legal_documents == "none"
            and not (sources / AGREEMENT.name).is_file()
            and not (sources / PORTFOLIO.name).is_file()
        )
        recovery = (
            context.run.case_kind == "synthetic"
            and context.identity.issuer_name == "Northbridge Synthetic Group"
            and context.identity.issuer_id == "northbridge-synthetic-group"
            and context.run.as_of == "2025-04-30"
            and selection.modules == RECOVERY_MODULES
            and not selection.phases
            and context.attachments.legal_documents == "executed"
            and has_recovery_notice
            and (sources / AGREEMENT.name).is_file()
            and not (sources / PORTFOLIO.name).is_file()
        )
        if not (recovery or ((structural or filing_only) and not has_recovery_notice)):
            raise ValueError(
                "Custom walkthroughs require the documented Structural priority, "
                "Ratings & triggers, Market-implied risk, or Recovery & fulcrum case."
            )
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
