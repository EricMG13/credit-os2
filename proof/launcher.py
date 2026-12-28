"""Run CP-OS with a canned Copilot reply for the browser proof."""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import sys
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import patch

from deploy_vii.registry import is_audit_id
from deploy_workflow.credit_os_chips import module_names
from deploy_workflow.owners import cp2g, cpos_forecast
from proof import DUMMY_KEY
from proof.admission import (
    AGREEMENT,
    FILING,
    K3,
    K3_FILING,
    PORTFOLIO,
    RATINGS_MODULES,
    RECOVERY_MODULES,
    RECOVERY_NOTICE,
    verify_case,
    verify_upload,
)

__all__ = ["AGREEMENT", "FILING", "PORTFOLIO", "verify_upload"]

# A browser proof may point the launcher at a copy of the handoffs it has changed (synthetic text
# only); the proof service passes the variable on to this child.
HANDOFFS = Path(os.environ.get("CREDIT_OS_PROOF_HANDOFFS") or Path(__file__).with_name("handoffs"))
STRUCTURAL_SCOPE = "Analysis scope: Core analysis and Structural priority."
CUSTOM_SELECTORS = {
    "CP-2A": {
        "Downside stress": "See the synthetic static stress in T2DS.4.",
        "Break points": "See the synthetic watch levels in T2DS.6.",
    },
    "CP-2G": {"Forward credit path": "See the synthetic case drivers in the forecast inputs."},
    "CP-4": {"Covenant tests and headroom": "See the synthetic agreement's two tested ratios."},
}

NO_DOCUMENT = "Not supplied: no executed governing document"
EDGES = ("From", "Relationship", "Edge type", "To", "Evidence")
EVENTS = (
    "Event date",
    "Date precision",
    "Published",
    "Event",
    "Status",
    "Source",
    "Credit relevance",
)
CHART = ("Test", "Threshold", "Current", "Headroom", "Direction", "Reporting unit")


def _table(head: tuple[str, ...], *rows: tuple[str, ...]) -> str:
    return "\n".join(f"| {' | '.join(cells)} |" for cells in (head, ("---",) * len(head), *rows))


# What a model writes when CP-4's source gate stops it (`cpos_launch._SOURCE_GATE`): front matter
# that says Blocked, a Bottom line that begins `Not assessable: `, the gate register and each fixed
# report selector once with one not-assessable row. It is the reply only for a run that declares no
# legal documents; a run that supplies an agreement gets the canned CP-4 handoff.
BLOCKED_FRONT = ("---", "module_id: CP-4", "module_status: Blocked", "---")
BLOCKED_SECTIONS = {
    "T4.1 Source gate register": _table(
        ("Document", "Status", "Limitation"), (NO_DOCUMENT, "Blocked", "Source gate")
    ),
    "Chart data: covenant headroom": _table(
        (*CHART, "Basis and limitation"), (*[NO_DOCUMENT] * 5, "x", "Not assessable.")
    ),
    "Coverage data": _table(
        ("Field", "Period", "Value", "Unit", "Basis"),
        *(
            (field, "Not assessed", NO_DOCUMENT, unit, "Source gate")
            for field, unit in (
                ("tightest test", "text"),
                ("tightest test level", "x"),
                ("tightest test headroom", "x"),
                ("restricted-payment basket capacity", "US$m"),
                ("debt basket capacity", "US$m"),
                ("MFN", "text"),
                ("blocker (Not assessed)", "yes/no"),
            )
        ),
    ),
    "Covenant baskets": _table(
        ("Basket", "Type", "Floor", "Share of EBITDA", "Ratio test"),
        ("No basket assessed", *(NO_DOCUMENT,) * 4),
    ),
    "Events: Legal": _table(EVENTS, (NO_DOCUMENT,) * len(EVENTS)),
    "Confidence inputs": _table(("Input", "Value"), ("Not assessable", NO_DOCUMENT)),
    "Map: legal entities": _table(EDGES, (NO_DOCUMENT,) * len(EDGES)),
    "Map: intercreditor": _table(EDGES, (NO_DOCUMENT,) * len(EDGES)),
}
BLOCKED_BOTTOM_LINE = (
    "Not assessable: no executed governing document was supplied, so the covenants, their "
    "capacity and headroom and the lenders' protection are not established for this run."
)
BLOCKED_CP4 = "\n".join(
    [
        *(
            "## Findings",
            "",
            "### Bottom line",
            "",
            "Lead: No executed governing document was supplied",
            BLOCKED_BOTTOM_LINE,
            "",
        ),
        *(line for h, t in BLOCKED_SECTIONS.items() for line in (f"### {h}", "", t, "")),
        *("## Calculations", "", "None.", "", "## Gaps", ""),
        _table(("Severity", "Gap"), ("Critical", f"{NO_DOCUMENT}.")),
        "",
        *("## Next module", "", "The orchestrator selects the next module."),
    ]
)


def capital_structure() -> str:
    """The `### Capital structure` section of the canned CP-4 handoff. With no legal documents the
    report's Capital structure goes to CP-3 (`cpos_launch._layout`) and the canned CP-3 has none,
    so its reply carries the canned CP-4 section, read here so the two cannot differ."""
    text = (HANDOFFS / "CP-4.md").read_text(encoding="utf-8")
    section = re.search(r"^### Capital structure\n.*?(?=^#{2,3} )", text, re.MULTILINE | re.DOTALL)
    if section is None:
        raise ValueError("the canned CP-4 handoff has no Capital structure section")
    return section.group().rstrip() + "\n"


def reject_network(*_args: object, **_kwargs: object) -> None:
    raise RuntimeError("outbound network is disabled in the synthetic CP-OS launcher")


def _custom_selectors(module: str, findings: str) -> str:
    sections = "".join(
        f"### {title}\n\n{_table(('Item', 'Reading'), ('Scope', scope))}\n\n"
        for title, scope in CUSTOM_SELECTORS.get(module, {}).items()
    )
    return findings.replace("## Calculations", sections + "## Calculations", 1)


def _carry_basis(findings: str, context: dict[str, Any]) -> str:
    """Cite each handoff except CP-0 in the first Key findings paragraph, or in Bottom line
    when Key findings is absent. Extend the paragraph's final Basis line if one exists. CP-5
    audit handoffs have no module name and are left out; any other unknown module still raises."""
    names = module_names(context.get("run", {}).get("pathway"))
    items = "; ".join(
        f"{names[code]} ({code})"
        for code in context["handoffs"]
        if code != "CP-0" and not is_audit_id(code)
    )
    heading = "Key findings" if "### Key findings" in findings.splitlines() else "Bottom line"
    found = re.search(rf"(?ms)^### {heading}\n+(.+?)(?=\n\n|\Z)", findings)
    if not items or found is None:
        return findings
    paragraph = found[1]
    if paragraph.rpartition("\n")[2].lstrip().startswith("Basis: "):
        joined = f"{paragraph.removesuffix('.')}; {items}"
    else:
        joined = f"{paragraph}\nBasis: {items}"
    return findings[: found.start(1)] + joined + findings[found.end(1) :]


def _layer1_declined_block() -> str:
    reason = "Synthetic fixture declines layer-1 forecast."
    driver = {
        "values": [None, None, None],
        "category": "Analyst Interpretation",
        "rationale": "Declined in synthetic fixture.",
        "limitation": None,
    }
    inputs = {
        "schema_version": "cpos-forecast-inputs/1",
        "base": {key: {"amount": None, "reason": reason} for key in cp2g.OPERAND_METRIC},
        "base_drivers": {key: driver for key in cp2g.DRIVERS},
        "downside_shock": None,
        "years": [
            {"year": year, "start": f"{year - 1}-10-01", "end": f"{year}-09-30"}
            for year in range(2025, 2028)
        ],
        "scope_limits": [reason],
    }
    return f"{cpos_forecast.HEADING}\n\n```json\n{json.dumps(inputs)}\n```\n"


def _maybe_layer1_decline(module: str, findings: str, context: dict[str, Any]) -> str:
    run = context.get("run", {})
    pathway = run.get("pathway")
    requested = tuple(run.get("requested_modules", ()))
    layer1_pathways = {None, "earnings_update", "relative_value", "portfolio_decision", "custom"}
    if (
        module == "CP-1"
        and cpos_forecast.HEADING not in findings
        and pathway in layer1_pathways
        and "CP-2G" not in requested
    ):
        decline = _layer1_declined_block()
        return findings.replace("\n## Calculations", f"\n{decline}\n## Calculations", 1)
    return findings


def canned_handoff(context: dict[str, Any], case: str, *, gated: bool = False) -> str:
    """The synthetic reply for one module: its canned handoff. In a run that declares no legal
    documents (``gated``), CP-4 gets the blocked handoff its source gate requires and CP-3, which
    then owns the report's Capital structure, gets that section as well. The approved CP-4B
    case gets its own findings and scope line."""
    module = context["module_id"]
    if not re.fullmatch(r"CP-[A-Z0-9]+", module):
        raise ValueError("unexpected module in the synthetic request")
    blocked = module == "CP-4" and gated
    structural = module == "CP-4" and context.get("run", {}).get("phase_selection") == {
        "CP-4": ["CP-4B"]
    }
    fixture = "CP-4-structural" if structural else module
    findings = BLOCKED_CP4 if blocked else (HANDOFFS / f"{fixture}.md").read_text(encoding="utf-8")
    overlay = os.environ.get("CREDIT_OS_PROOF_HANDOFF_OVERLAY")
    edits = json.loads(Path(overlay).read_text()).get(module, {}) if overlay else {}
    for old, new in edits.items():
        if findings.count(old) != 1:
            raise ValueError(f"the overlay text for {module} must match once: {old!r}")
        findings = findings.replace(old, new)
    # These Period cells name the simulated assessment. The March walkthrough uses the
    # March portfolio snapshot, while the standalone proof uses April. Keep observation dates.
    if (
        module in {"CP-2", "CP-2D", "CP-3", "CP-3C", "CP-4"}
        and context.get("run", {}).get("as_of") == "2025-03-31"
    ):
        findings = findings.replace("| 2025-04-30 |", "| 2025-03-31 |")
    if structural:
        case += f"\n\n{STRUCTURAL_SCOPE}"
    if tuple(context.get("run", {}).get("requested_modules", ())) in (
        RATINGS_MODULES,
        RECOVERY_MODULES,
    ):
        findings = _custom_selectors(module, findings)
    if module == "CP-3" and gated:
        findings = findings.replace(
            "\n## Calculations", f"\n{capital_structure()}\n## Calculations", 1
        )
    findings = _maybe_layer1_decline(module, findings, context)
    front: tuple[str, ...] = BLOCKED_FRONT if blocked else ()
    if not blocked and findings.startswith("---\n"):
        # A proof variant's own front matter goes to the top of the handoff, above `# CP-n`.
        head, closing, body = findings[4:].partition("\n---\n")
        if closing:
            findings = body
            front = ("---", *head.splitlines(), "---")
    findings = _carry_basis(findings, context)
    sources = [f"- {name} {digest}" for name, digest in context["sources"].items()]
    sources.extend(f"- {name} {entry['sha256']}" for name, entry in context["handoffs"].items())
    # A variant handoff directory (a browser proof's own) may add a module's source table.
    table = HANDOFFS / f"{module}.sources.md"
    if table.is_file():
        sources.extend(("", table.read_text(encoding="utf-8").strip()))
    return "\n".join(
        [
            *front,
            *(f"# {module}", "", "## Request", case, "", "## Sources", "", *sources, "", findings),
        ]
    )


def run_engine(argv: list[str]) -> int:
    from deploy_workflow.context import load_context
    from deploy_workflow.model.adapter import AdapterReply
    from deploy_workflow.model.copilot_adapter import CopilotAdapter
    from deploy_workflow.model.turn import ToolCall, Turn, TurnRequest, Usage
    from deploy_workflow.owners import cpos_launch
    from deploy_workflow.run_expectations import no_legal_documents

    args = cpos_launch._parser().parse_args(argv)
    if os.environ.get("COPILOT_GITHUB_TOKEN") != DUMMY_KEY or not args.config.startswith(
        "copilot-"
    ):
        raise ValueError(
            "synthetic proof requires the browser proof service and a Copilot selection"
        )
    if args.out is None or not args.no_library or not args.live:
        raise ValueError("synthetic proof requires a scheduler output and library ownership")
    submitted_context = load_context(args.context.read_bytes())
    # The scheduler names the reviewed comparison; a first run's is `--approved-history none`.
    choice = args.approved_history or args.prior
    digest = verify_case(args.sources, args.context, submitted_context, args.modules or (), choice)
    gated = no_legal_documents(submitted_context)
    if (args.sources / K3_FILING).is_file():
        source_digests = {
            fixture.name: hashlib.sha256(fixture.read_bytes()).hexdigest()
            for fixture in K3.glob("SYN-K3-*.txt")
            if (args.sources / fixture.name).is_file()
        }
    else:
        source_digests = {FILING.name: digest}
        for fixture in (PORTFOLIO, AGREEMENT, RECOVERY_NOTICE):
            uploaded = args.sources / fixture.name
            if uploaded.is_file():
                source_digests[fixture.name] = hashlib.sha256(fixture.read_bytes()).hexdigest()

    with tempfile.TemporaryDirectory(prefix="credit-os-proof-") as temp:
        prepared = cpos_launch.prepare(
            args.context,
            args.sources,
            Path(temp) / "preview",
            config=args.config,
            cap=args.cap,
            modules=args.modules,
            approved_preset_modules=args.approved_preset_modules,
            prior="none",
            high_modules=cpos_launch.BALANCED_HIGH_MODULES if args.balanced else args.high_modules,
        )
    run = prepared.plan.run

    def complete(_adapter: CopilotAdapter, request: TurnRequest, **_kwargs: object) -> AdapterReply:
        context = json.loads(request.messages[1].text)
        for name, digest in source_digests.items():
            if context["sources"].get(name) != digest:
                raise ValueError(f"CP-OS request did not retain the uploaded {name} digest")
        if context["run"] != run.model_dump(mode="json"):
            raise ValueError("CP-OS request did not retain the submitted run identity")
        text = canned_handoff(context, f"{run.issuer_name} as of {run.as_of}.", gated=gated)
        usage = Usage(
            input_tokens=0,
            cached_read_tokens=0,
            cache_write_tokens=0,
            output_tokens=0,
            reasoning_tokens=0,
        )
        call = ToolCall("synthetic-browser-proof", "write_handoff", {"markdown": text})
        turn = Turn("", (call,), usage, "tool_use", "synthetic", "synthetic", 200, Decimal(0))
        return AdapterReply("ok", turn, None, 200, None, None, 1, 2, usage, Decimal(0))

    with patch.object(CopilotAdapter, "complete", complete):
        return cpos_launch.main(argv)


def main() -> int:
    try:
        with (
            patch.object(socket.socket, "connect", reject_network),
            patch.object(socket.socket, "connect_ex", reject_network),
            patch.object(socket, "getaddrinfo", reject_network),
        ):
            return run_engine(sys.argv[1:])
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
