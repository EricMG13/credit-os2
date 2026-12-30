"""Serve a sealed synthetic Overview and Snapshot run for the P4-08 Chrome proof."""

from __future__ import annotations

import argparse
import json
import os
import re
import signal
import sys
from contextlib import closing, suppress
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from importlib import import_module
from itertools import combinations
from pathlib import Path
from threading import Thread
from types import FrameType
from typing import Any

from deploy_vii.registry import audited
from deploy_workflow import (
    analysis_projection,
    cp2_scorecard,
    handoff_contract,
    library_index,
    method_specs,
    update_library,
)
from deploy_workflow.accounts import entitlements, invites, sessions, store
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import inputs, install
from deploy_workflow.iq import store as iq_store
from deploy_workflow.owners.cpos_launch_prompts import (
    GROUNDING_REVIEW_BLOCK,
    document_coverage_block,
)
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.publications import (
    CoverageOwnerDto,
    DelivRevisionDto,
    UserFeatureGrantDto,
)
from react_frontend import _is_inside, make_server
from tests import library_fixtures as fixtures
from tests import test_ae1_primary_scoring_valuation_answer_key as ae1

OWNER_NAME = "Example Owner"
PEOPLE = {"admin": "Example Admin", "owner": OWNER_NAME, "other": "Other Analyst"}
SOURCE = Path(__file__).with_name("iq-proof-p4-northbridge-source.txt")
OFFERING = "Preliminary Offering Memorandum for Northbridge Holdings plc."
AUDIT = "We have audited the consolidated financial statements for the last two fiscal years."
TERMS = "Summary of Principal Terms: both tranches have five-year tenors."
TALK = (
    "Price talk: the first-lien loan is S+325–350 at 99.0–99.5 "
    "and the senior unsecured bond is OAS 410–435 bps."
)
REVENUE = "FY2025 revenue was GBP 1,234.5 million, against GBP 1,180.0 million in FY2024."
DEBT = "FY2025 total debt was GBP 1,450.0 million, against GBP 1,380.0 million in FY2024."
FINAL_PRICING = "Final pricing is pending."
AGREEMENT = "Executed credit agreement is pending."
ALLOCATIONS = "Allocation sizes were not supplied."
LOAN, BOND = "1L Loan", "Sr Unsecured Bond"
FACILITY_LABELS = {"1l-loan": LOAN, "unsecured-bond": BOND}
FINANCIAL_HEADER = "| Line item | FY2025 | FY2024 | Unit | Basis | Source |"
REVENUE_ROW = f"| Revenue | 1,234.5 | 1,180.0 | GBP millions | Reported | {SOURCE.name} |"
DEBT_ROW = f"| Total Debt | 1,450.0 | 1,380.0 | GBP millions | Reported | {SOURCE.name} |"
SCORE_HEADER = "| Factor | Level | Basis |"
CREDIT_VIEW = "Northbridge's credit risk is satisfactory under the supplied credit rubric."
MISSING_ASSESSMENTS = "The supplementary credit assessment pack was not supplied."
SCORE_BASES = {
    "Scale": "FY2025 adjusted EBITDA was GBP 351.2 million.",
    "Market position": "Market share is stable across the core product categories.",
    "Barriers to entry": "Technical qualifications protect the installed aftermarket base.",
    "Leverage": "FY2025 net leverage was 4.08x.",
    "Free cash flow": "Operating cash flow covered capital spending in FY2025.",
    "Liquidity": "Cash and the undrawn revolving facility cover near-term debt service.",
    "Maturity profile": "The first material contractual maturity is in FY2027.",
    "Interest cover": "FY2025 reported EBITDA was 5.1x cash interest paid.",
    "Financial policy": "The sponsor targets a balance between reinvestment and distributions.",
}
UNVERIFIED_FACTOR = "Market position"


def _table(header: str, *rows: str) -> str:
    divider = "|" + "---|" * (header.count("|") - 1)
    return "\n".join((header, divider, *rows))


def _score_rows() -> list[str]:
    return [
        f"| {name} | 3 | {SCORE_BASES[name]} |"
        if name in SCORE_BASES
        else f"| {name} | Not scored | {MISSING_ASSESSMENTS} |"
        for name in cp2_scorecard.FACTORS
    ]


def _assessment_rows() -> list[str]:
    return [
        f"| {name} | Not assessed | {MISSING_ASSESSMENTS} |" for name in cp2_scorecard.ASSESSMENTS
    ]


def _interrupt(_signum: int, _frame: FrameType | None) -> None:
    raise KeyboardInterrupt


def _citation(excerpt: str) -> dict[str, str]:
    return {"source": SOURCE.name, "excerpt": excerpt}


def _document_coverage() -> dict[str, object]:
    return {
        "version": 1,
        "facts": {
            "core_1": _citation(OFFERING),
            "core_2": _citation(AUDIT),
            "core_3": _citation(TERMS),
            "core_4": _citation(TALK),
            "supporting_1": None,
            "supporting_2": None,
            "supporting_3": None,
            "supporting_4": None,
            "solvency_financials": _citation(REVENUE),
            "solvency_capital_structure": _citation(DEBT),
        },
    }


def _grounding_review() -> dict[str, object]:
    # Retained synthetic CP-5 decisions over this fixture's complete authored scope.
    # The credit rubric source independently omits the market-position row.
    score_reviews = []
    for name, row in zip(cp2_scorecard.FACTORS, _score_rows(), strict=True):
        if name == UNVERIFIED_FACTOR:
            score_reviews.append({"claim": row, "verdict": "unverified"})
        elif name in SCORE_BASES:
            score_reviews.append({"claim": row, "verdict": "verified", **_citation(row)})
        else:
            score_reviews.append({"claim": row, "verdict": "insufficient_info"})
    score_reviews.extend(
        {"claim": row, "verdict": "insufficient_info"} for row in _assessment_rows()
    )
    verified = {
        "CP-0": (OFFERING, AUDIT),
        "CP-1": (REVENUE_ROW, DEBT_ROW),
        "CP-2": (CREDIT_VIEW,),
        "CP-3": (TALK,),
        "CP-4": (TERMS,),
    }
    claims = {
        module: [{"claim": row, "verdict": "verified", **_citation(row)} for row in rows]
        for module, rows in verified.items()
    }
    claims["CP-2"].extend(score_reviews)
    claims["CP-3"].extend(
        (
            {"claim": FINAL_PRICING, "verdict": "expected_absence"},
            {"claim": ALLOCATIONS, "verdict": "insufficient_info"},
        )
    )
    claims["CP-4"].append({"claim": AGREEMENT, "verdict": "expected_absence"})
    return {
        "version": 1,
        "modules": {module: {"complete": True, "claims": rows} for module, rows in claims.items()},
    }


def _handoff(body: str, *, blockers: tuple[dict[str, str], ...] = (), **fields: object) -> str:
    front_matter = {"readiness_blockers": blockers, **fields}
    lines = "\n".join(f"{key}: {json.dumps(value)}" for key, value in front_matter.items())
    return f"---\n{lines}\n---\n{body}"


def _pending_handoff(finding: str, gaps: tuple[str, ...], blocker: dict[str, str]) -> str:
    gap_text = "\n\n".join(gaps)
    return _handoff(
        f"## Findings\n{finding}\n\n## Gaps\n{gap_text}\n\n## Sources\n- {SOURCE.name}\n",
        blockers=(blocker,),
    )


def _proof_handoffs() -> dict[str, str]:
    """Author the closed AE-1 scope with 16 assessable units for this publication proof."""
    income = _table(FINANCIAL_HEADER, REVENUE_ROW)
    balance = _table(FINANCIAL_HEADER, DEBT_ROW)
    scorecard = _table(SCORE_HEADER, *_score_rows())
    assessment = _table("| Assessment | View | Basis |", *_assessment_rows())
    return {
        "CP-0": _handoff(
            f"## Findings\n{OFFERING}\n\n{AUDIT}\n\n## Sources\n- {SOURCE.name}\n",
            document_coverage=_document_coverage(),
        ),
        "CP-1": _handoff(
            f"## Findings\n### T4.4 Income statement\n{income}\n\n"
            f"### T4.6 Balance sheet\n{balance}\n\n## Sources\n- {SOURCE.name}\n"
        ),
        "CP-2": _handoff(
            f"## Findings\n### Bottom line\n{CREDIT_VIEW}\n\n"
            f"### T2.13 - Credit scorecard\n{scorecard}\n\n"
            f"### T2.14 - Credit assessment\n{assessment}\n\n## Sources\n- {SOURCE.name}\n"
        ),
        "CP-3": _pending_handoff(
            TALK,
            (FINAL_PRICING, ALLOCATIONS),
            {
                "id": "final-pricing",
                "item": "Final pricing pending",
                "severity": "conditional",
                "module": "CP-3",
                "locator": "Gaps",
            },
        ),
        "CP-4": _pending_handoff(
            f"### Provisional Terms\n{TERMS}",
            (AGREEMENT,),
            {
                "id": "executed-agreement",
                "item": "Executed credit agreement pending",
                "severity": "conditional",
                "module": "CP-4",
                "locator": "Gaps",
            },
        ),
        "CP-5": _handoff(
            "## Findings\nThe independent review covers each pinned analytical handoff.\n",
            grounding_review=_grounding_review(),
        ),
    }


def _valuation_market(issuer: str) -> bytes:
    loan = ae1._loan_subject()
    bond = ae1._bond_subject()
    subjects = (loan, "1l-loan", ae1._loan_talk()), (bond, "unsecured-bond", ae1._bond_talk())
    market = {
        "schema": "valuation-market/1",
        "issuer_id": issuer,
        "observation_date": "2026-03-25",
        "source": "Synthetic Northbridge desk observations",
        "subjects": [
            {
                **replace(
                    subject, issuer_id=issuer, instrument_id=FACILITY_LABELS[facility]
                ).to_dict(),
                "facility_id": facility,
                "primary_talk": talk.to_dict(),
            }
            for subject, facility, talk in subjects
        ],
        "peers": [
            *(peer.to_dict() for peer in ae1._loan_universe()),
            *(
                replace(peer, instrument_id=f"bond-{peer.instrument_id}").to_dict()
                for peer in ae1._peers(bond, ae1.BOND_SPREADS)
            ),
        ],
    }
    return json.dumps(market).encode()


def _bind_market_context(context: dict[str, Any]) -> None:
    primary = ae1._primary_context()
    context["deal_terms"] = [
        {**term, "instrument": FACILITY_LABELS[term["facility_id"]]}
        for term in primary["deal_terms"]
    ]
    context["quotes"] = primary["quotes"]


def _check_publication(record: dict[str, Any]) -> None:
    trust = record["trust_strip"]
    evidence, grounding, readiness = (trust[key] for key in ("evidence", "grounding", "readiness"))
    assert trust["legacy_archive"] is False
    assert (evidence["deal_stage"], evidence["band"], evidence["solvency_core_ok"]) == (
        "marketed",
        "Preliminary",
        True,
    )
    counts = ("core_present", "core_due", "supp_present", "supp_due")
    assert tuple(evidence[key] for key in counts) == (4, 4, 0, 4)
    assert (grounding["band"], grounding["verified_assessable"], grounding["assessable"]) == (
        "Strong",
        15,
        16,
    )
    assert (grounding["expected_absences"], grounding["insufficient_info_disclosures"]) == (2, 2)
    errors = ("critical_errors", "material_errors", "minor_errors")
    assert tuple(grounding[key] for key in errors) == (0, 0, 0)
    assert (readiness["band"], readiness["blocking_count"], readiness["conditional_count"]) == (
        "Conditional",
        0,
        2,
    )
    blockers = readiness["blockers"]
    assert len(blockers) == 2
    assert {(item["module"], item["item"], item["severity"]) for item in blockers} == {
        ("CP-3", "Final pricing pending", "conditional"),
        ("CP-4", "Executed credit agreement pending", "conditional"),
    }

    proposals = record["tranche_proposals"]
    assert [proposal["instrument_id"] for proposal in proposals] == [LOAN, BOND]
    expected_values = ((5, "1.666667", "43.333333"), (4, "20", "45"))
    for proposal, (peers, tight, wide) in zip(proposals, expected_values, strict=True):
        score, value = proposal["credit_score"], proposal["valuation"]
        assert proposal["uncapped_call"] == "Hold"
        assert (score["status"], score["composite_score"], score["scored_count"]) == (
            "Provisional",
            "3.00",
            9,
        )
        assert (value["valuation_band"], value["wide_band"]) == ("Fair", "Cheap")
        # Exact AE-1 spreads imply medians of 340 and 390 bps against the sealed talk endpoints.
        differences = tuple(
            Decimal(value[key]).quantize(Decimal("0.000001"))
            for key in ("spread_diff_bps", "wide_diff_bps")
        )
        assert (value["peer_issuer_count"], *differences) == (peers, Decimal(tight), Decimal(wide))


def _published_run(db_dir: Path, folder: str, seal: str) -> inputs.RunRef:
    with closing(library_store.open_db(db_dir, read_only=True)) as db:
        row = library_store.get_run_row(db, folder)
        payload = library_store.get_run_payload(db, folder)
        if row is None or payload is None or row["delivery_sha256"] != seal:
            raise ValueError("The sealed proof run did not reach library.db")
        summary = json.loads(row["run_summary_json"])
        record = payload["run"]
        if record["publicationVerified"] is not True:
            raise ValueError("The library did not verify the proof run")
        if row["case_kind"] == "synthetic":
            _check_publication(record)
        else:
            assert record["deal_hold"] == "Deal fields for new-issue runs are not released yet."
            assert "trust_strip" not in record and "tranche_proposals" not in record
        run = inputs.RunRef(
            folder=folder,
            issuer_id=row["issuer_id"],
            name=row["recorded_name"],
            as_of=row["as_of"],
            published_at=row["published_at"],
            digest=seal,
            case_kind=row["case_kind"],
            label=inputs.label_for(row["case_kind"], checked=True),
        )
        issuer = inputs.issuer_of(folder, [run])
        if issuer.key != row["issuer_key"] or issuer.key != summary["issuerKey"]:
            raise ValueError("The Library and IQ issuer identities differ")
    return run


def _pin_input(run: Path, raw: bytes) -> dict[str, str]:
    digest = fixtures.sha(raw)
    relative = f"inputs/{digest}"
    fixtures.put(run / relative, raw)
    return {"path": relative, "sha256": digest}


def _pin_requests(
    run: Path, workflow: dict[str, Any], handoffs: dict[str, str]
) -> dict[str, dict[str, str]]:
    """Pin each synthetic handoff to the request and instructions the Library verifies."""
    identity = workflow["run"]
    pins: dict[str, dict[str, str]] = {}
    sources = {name: pin["sha256"] for name, pin in workflow["sources"].items()}
    reviewed = audited(tuple(handoffs))
    instructions = workflow["instructions"]
    for module, answer in handoffs.items():
        method = method_specs.method_text(module, identity["pathway"], reduced=True)
        prelude = {
            "CP-0": document_coverage_block("marketed"),
            "CP-5": GROUNDING_REVIEW_BLOCK,
        }.get(module, "")
        sent = f"{prelude}{method_specs.METHOD_MARK}{method}\n"
        request_inputs = {
            "run": identity,
            "module_id": module,
            "instructions": sent,
            "sources": sources,
            "handoffs": {key: pins[key]["sha256"] for key in reviewed} if module == "CP-5" else {},
            "retained_response_sha256": None,
        }
        prefix = f"requests/{module}/{handoff_contract.request_fingerprint(request_inputs)}/1"
        path = f"{prefix}.response.md"
        pins[module] = {"path": path, "sha256": fixtures.put(run / path, answer.encode())}
        request = {**request_inputs, "attempt": 1, "feedback": []}
        fixtures.put(run / f"{prefix}.request.json", json.dumps(request).encode())
        relative = f"instructions/{module}.md"
        digest = fixtures.put(run / relative, sent.encode())
        instructions[module] = {"path": relative, "sha256": digest}
    return pins


def _seal_inputs(
    run: Path,
    handoffs: dict[str, str],
    context: bytes,
    market: bytes,
    original_sources: tuple[tuple[str, Path], ...],
) -> None:
    _, workflow, _ = library_index.workflow_run(run)
    context_pin = _pin_input(run, context)
    workflow["sources"] = {
        **{
            name: {**_pin_input(run, path.read_bytes()), "path": name}
            for name, path in original_sources
        },
        "context": {**context_pin, "path": "context.json"},
        SOURCE.name: _pin_input(run, SOURCE.read_bytes()),
    }
    workflow["valuation_market"] = _pin_input(run, market)
    pins = _pin_requests(run, workflow, handoffs)
    workflow_sha = fixtures.put(run / "workflow.json", json.dumps(workflow).encode())
    fixtures.rewrite_manifest(run, lambda manifest: manifest.update(handoffs=pins))
    fixtures.rewrite_completion(
        run,
        lambda completion: completion.update(
            modules={module: pin["path"] for module, pin in pins.items()},
            workflow_sha256=workflow_sha,
        ),
    )


def _publish_run(root: Path, case_kind: str = "synthetic") -> inputs.RunRef:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
    cases = import_module("credit_snapshot_case")
    engine = Layout(root).engine
    case = cases.CASES["full"]
    handoffs = _proof_handoffs()
    folder = fixtures.make_run(
        engine,
        case.run_id,
        issuer_id=case.issuer_id,
        issuer_name=case.issuer_name,
        as_of=case.as_of,
        pathway=case.pathway,
        case_kind=case_kind,
        modules=tuple(handoffs),
        answers=handoffs,
        report_page=False,
        settled=(),
    )
    cases.build_stores(engine, case.run_id, references=case.references)
    context = json.loads(cases.context_bytes(as_of=case.as_of, pathway=case.pathway))
    context["run"].update(run_type="primary", deal_stage="marketed", case_kind=case_kind)
    context["attachments"]["legal_documents"] = "summary_terms"
    _bind_market_context(context)
    _seal_inputs(
        folder,
        handoffs,
        json.dumps(context).encode(),
        _valuation_market(case.issuer_id),
        case.sources,
    )
    publication = update_library.update_library(engine)
    if publication.excluded:
        raise ValueError(f"Proof fixture publication excluded: {publication.excluded}")
    seal: object = library_index.report_completion(folder).get("delivery_sha256")
    if not isinstance(seal, str) or re.fullmatch(r"[0-9a-f]{64}", seal) is None:
        raise ValueError("The proof run has no delivery seal")
    return _published_run(engine / "library", folder.name, seal)


def _mint_accounts(accounts: Path, now: datetime) -> tuple[dict[str, int], dict[str, str]]:
    ids: dict[str, int] = {}
    tokens: dict[str, str] = {}
    with closing(store.open_db(accounts)) as db:
        for role, name in PEOPLE.items():
            account, _ = invites.create_account(
                db,
                name=name,
                email=f"{role}@example.org",
                profile_type="admin" if role == "admin" else "analyst",
                now=now,
            )
            ids[role] = account.id
            tokens[role] = sessions.mint_session(db, account.id, now=now)
    return ids, tokens


def _seed_iq(accounts: Path, run: inputs.RunRef, owner_id: int, now: datetime) -> None:
    # Keep the analyst's Desk view input separate from the sealed Library publication.
    iq_store.Store(accounts)
    issuer = inputs.issuer_of(run.folder, [run])
    with install.connect(accounts / iq_store.FILE) as db, store.write_transaction(db):
        db.execute("INSERT INTO topics (key, rev, kind) VALUES (?, 1, 'issuer')", (issuer.key,))
        db.execute(
            """INSERT INTO inputs (topic_id, kind, author_id, text, grade, run_id, run_as_of,
                                   run_digest, run_case_kind, label, state, committed_at, rev)
               SELECT id, 'recommendation', ?, ?, 'Modest OW', ?, ?, ?, ?,
                      'public', 'published', ?, 1
               FROM topics WHERE key = ?""",
            (
                owner_id,
                "The balance sheet supports the desk's Modest OW view.",
                run.folder,
                run.as_of,
                run.digest,
                run.case_kind,
                store.utc_text(now),
                issuer.key,
            ),
        )


def _seed_host(
    host: Path, root: Path, run: inputs.RunRef, ids: dict[str, int], now: datetime
) -> str:
    issuer_id = run.issuer_id
    if not issuer_id:
        raise ValueError("The proof run lacks an issuer ID")
    stamp = store.utc_text(now)
    owner, admin = ids["owner"], ids["admin"]
    draft = DelivRevisionDto(
        id=None,
        issuer_id=issuer_id,
        run_folder=run.folder,
        run_digest=run.digest,
        owner_id=owner,
        mnpi_label="private",
        entitlement_scope="deal",
        state="draft",
        base_version=0,
        version=1,
        supersedes_id=None,
        analyst_state_json=json.dumps({"analystName": OWNER_NAME}),
        html_sha256="",
        created_at=stamp,
    )
    with closing(open_host_private(host, shared_root=root)) as db, store.write_transaction(db):
        entitlements.set_coverage_owner(db, CoverageOwnerDto(issuer_id, owner, admin, stamp))
        entitlements.grant_feature(
            db, UserFeatureGrantDto(owner, "deliverables_publish", True, admin, stamp)
        )
        saved = entitlements.save_draft(
            db, draft, base_version=0, analyst_state_json=draft.analyst_state_json
        )
    if saved.id is None:
        raise ValueError("The proof draft was not assigned a revision ID")
    return saved.id


def _validate_dirs(parser: argparse.ArgumentParser, folders: tuple[Path, ...]) -> None:
    for folder in folders:
        if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
            parser.error("The proof requires four empty directories")
    pairs = list(combinations(folders, 2))
    if any(a.is_relative_to(b) or b.is_relative_to(a) for a, b in pairs):
        parser.error("The proof directories must not overlap")
    for folder in folders:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(_is_inside(a, b) or _is_inside(b, a) for a, b in pairs):
        parser.error("The proof directories must not overlap")


def main() -> None:
    """Seed the throwaway stores and announce the signed-in loopback server."""
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("--root", "--accounts-dir", "--host-private-dir", "--shared-catalog-dir"):
        parser.add_argument(flag, type=Path, required=True)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--public-case", action="store_true")
    parser.add_argument("--web", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    accounts = args.accounts_dir.resolve()
    host = args.host_private_dir.resolve()
    catalog = args.shared_catalog_dir.resolve()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be from 0 to 65535")
    _validate_dirs(parser, (root, accounts, host, catalog))
    signal.signal(signal.SIGTERM, _interrupt)
    for key in tuple(os.environ):
        if key.endswith("_API_KEY") or key in {"COPILOT_USE_GH_LOGIN", "COPILOT_GITHUB_TOKEN"}:
            os.environ.pop(key)
    now = datetime.now(UTC)
    if args.public_case:
        run = _publish_run(root, "public")
    else:
        analysis_projection.RELEASE_PRIMARY_DEALS = True
        run = _publish_run(root)
    ids, tokens = _mint_accounts(accounts, now)
    _seed_iq(accounts, run, ids["owner"], now)
    revision_id = _seed_host(host, root, run, ids, now)
    with make_server(
        root,
        web=args.web,
        port=args.port,
        environ={},
        sign_in=True,
        accounts_dir=accounts,
        host_private_dir=host,
        shared_catalog_dir=catalog,
    ) as server:
        data = {
            "endpoint": f"http://127.0.0.1:{server.server_address[1]}/",
            "tokens": tokens,
            "folder": run.folder,
            "revisionId": revision_id,
            "runDigest": run.digest,
            "caseKind": run.case_kind,
        }
        print(json.dumps(data), flush=True)
        # HTTP only. No scheduler or Signal polling loop is needed for this journey.
        if not args.public_case:
            server.serve_forever()
            return
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            if sys.stdin.buffer.read(1):
                analysis_projection.RELEASE_PRIMARY_DEALS = True
                print("ready", flush=True)
                sys.stdin.buffer.read(1)
        finally:
            server.shutdown()
            worker.join()


if __name__ == "__main__":
    with suppress(KeyboardInterrupt):
        main()
