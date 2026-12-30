"""List, instantiate, and withdraw declarative IQ starter templates."""

import json
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import timedelta
from sqlite3 import Connection
from typing import NotRequired, Unpack

from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.iq import app_store, connectors
from deploy_workflow.iq.app_catalogue import load_app_catalogue
from deploy_workflow.iq.app_validator import AppCatalogue, MethodEntry
from deploy_workflow.iq.notes import _read_snapshot

_META_KEY = "withdrawn_starter_templates"
_LOAN_GRID = "ll-2-loan-grid"
_RV = "tpl-rv-challenge"
type _Binding = tuple[str, str, str]
type _Block = tuple[str, str, tuple[_Binding, ...]]
_CONTEXT: _Block = ("ctx", "context_selector", (("cohort", "input:cohort", "cohort_ref"),))
_COHORT: _Binding = ("cohort", "block:ctx", "cohort_ref")
_PRELIM: _Binding = ("evidence", "block:ev_prelim", "evidence_ref")


@dataclass(frozen=True)
class _StarterTemplate:
    title: str
    purpose: str
    subject_type: str
    cutoff_policy: str
    output_type: str
    method_id: str
    method_block: str
    blocks: tuple[_Block, ...]
    preferred_field_ids: tuple[str, ...] = ()
    held_clauses: tuple[str, ...] = ()
    method_version: str = "MV-1"


STARTER_TEMPLATES = {
    _RV: _StarterTemplate(
        title="Relative value challenge",
        purpose="Compare spreads across a cohort and record the basis for the comparison.",
        subject_type="cohort",
        cutoff_policy="as_of_date",
        output_type="comparison_matrix",
        method_id="relative-value",
        method_block="cmp",
        blocks=(
            _CONTEXT,
            ("m_spread", "metric", (_COHORT,)),
            ("cmp", "comparison", (("spreads", "block:m_spread", "observation_series"),)),
            ("dst", "draft_destination", (("comparison", "block:cmp", "comparison_table"),)),
        ),
        preferred_field_ids=("oas_bps", "spread_bps"),
    ),
    "tpl-new-issue-review": _StarterTemplate(
        title="New issue review",
        purpose="Review preliminary terms and identify questions for the financing decision.",
        subject_type="instrument",
        cutoff_policy="accepted_utc_inclusive",
        output_type="evidence_brief",
        method_id="frame-question",
        method_block="tbl_terms",
        blocks=(
            _CONTEXT,
            ("ev_prelim", "evidence_link", (_COHORT,)),
            ("tbl_terms", "cited_table", (_COHORT, _PRELIM)),
            (
                "dst",
                "draft_destination",
                (("terms", "block:tbl_terms", "comparison_table"), _PRELIM),
            ),
        ),
        held_clauses=("K3_REAL_DEAL_FIELDS", "K9A_EXECUTED_REPLACEMENT"),
    ),
    "tpl-earnings-decision-review": _StarterTemplate(
        title="Earnings and decision review",
        purpose="Review earnings for the selected period and identify what would change the view.",
        subject_type="period_review",
        cutoff_policy="release_vintage_inclusive",
        output_type="scenario_review",
        method_id="earnings-refresh",
        method_block="scn",
        blocks=(
            _CONTEXT,
            ("m_rev", "metric", (_COHORT,)),
            ("scn", "scenario", (("earnings", "block:m_rev", "observation_series"),)),
            ("dst", "draft_destination", (("scenario", "block:scn", "scenario_ref"),)),
        ),
        preferred_field_ids=("revenue", "revenue_usd"),
    ),
}


def _safe_alternative() -> dict[str, str]:
    return {
        "templateId": _RV,
        "mode": "trial_grid_generic",
        "label": "Use generic 3-row trial grid (does not satisfy V4-K16-14)",
    }


class TemplateMethodHeld(app_store.AppRefused):
    def __init__(self) -> None:
        super().__init__("method_held")
        self.safe_alternative = _safe_alternative()


def _withdrawn_ids(db: Connection) -> set[str]:
    row = db.execute("SELECT value FROM schema_meta WHERE key = ?", (_META_KEY,)).fetchone()
    if row is None:
        return set()
    try:
        ids = json.loads(row[0])
    except (ValueError, TypeError, RecursionError) as error:
        raise app_store.AppUnavailable() from error
    if not isinstance(ids, list) or any(
        not isinstance(item, str) or item not in STARTER_TEMPLATES for item in ids
    ):
        raise app_store.AppUnavailable()
    return set(ids)


def _method_refusal(entry: MethodEntry | None, template: _StarterTemplate) -> str | None:
    if entry is None or not entry.available or entry.verification_status == "held":
        return "method_unavailable"
    if entry.verification_status == "revoked":
        return "method_revoked"
    if (entry.verification_status, entry.method_version) != ("verified", template.method_version):
        return "method_unverified"
    return None


def list_templates(db: Connection, **scope: Unpack[app_store._Scope]) -> dict[str, object]:
    app_store._resolve_authority(scope)
    if not connectors._enabled(scope["actor"]):
        raise app_store.AppForbidden()
    with nullcontext() if db.in_transaction else _read_snapshot(db):
        withdrawn = _withdrawn_ids(db)
        catalogue = load_app_catalogue(db, **scope)
    templates = []
    for key, template in STARTER_TEMPLATES.items():
        if key in withdrawn:
            continue
        refusal = _method_refusal(catalogue.methods.get(template.method_id), template)
        status = "verified" if refusal is None else "unverified_requalification_required"
        templates.append(
            {
                "templateId": key,
                "title": template.title,
                "purpose": template.purpose,
                "methodId": template.method_id,
                "methodVersion": template.method_version,
                "heldClauses": list(template.held_clauses),
                "qualificationStatus": status,
            }
        )
    return {
        "templates": templates,
        "qualificationExamples": [
            {
                "templateId": _LOAN_GRID,
                "title": "Leveraged loans grid (LL-2)",
                "methodId": _LOAN_GRID,
                "status": "unavailable_held",
                "activationAllowed": False,
                "heldReason": (
                    "Pending LL-2 approval, method text, provenance, and integration evidence "
                    "(V4-K16-14)."
                ),
                "safeAlternative": _safe_alternative(),
            }
        ],
    }


def _metric_pin(template: _StarterTemplate, catalogue: AppCatalogue) -> dict[str, object]:
    field = min(
        (field for field in catalogue.capabilities.values() if field.rights.display),
        key=lambda item: (
            item.field_id not in template.preferred_field_ids,
            item.connector_id,
            item.field_id,
        ),
        default=None,
    )
    if field is None:
        raise app_store.AppRefused("no_approved_capability")
    return {
        "connectorId": field.connector_id,
        "descriptorVersion": field.active_version,
        "fieldId": field.field_id,
        "schemaSha256": field.schema_sha256,
    }


def _definition(template: _StarterTemplate, catalogue: AppCatalogue) -> dict[str, object]:
    method = {"methodId": template.method_id, "methodVersion": template.method_version}
    blocks = [
        {
            "blockId": name,
            "kind": kind,
            "order": order,
            "optional": False,
            "capabilityPin": _metric_pin(template, catalogue) if kind == "metric" else None,
            "methodRef": method if name == template.method_block else None,
            "pauseRule": None,
            "display": {"density": "compact", "showWarnings": True},
            "inputBindings": [
                {"slot": slot, "from": source, "expectedKind": port}
                for slot, source, port in bindings
            ],
        }
        for order, (name, kind, bindings) in enumerate(template.blocks)
    ]
    return {
        "schemaVersion": 1,
        "title": template.title,
        "purpose": template.purpose,
        "subjectType": template.subject_type,
        "defaultCutoffPolicy": template.cutoff_policy,
        "audienceRequest": "private",
        "inputs": [
            {"inputId": "cohort", "kind": "cohort_ref", "required": True, "defaultRef": None},
        ],
        "blocks": blocks,
        "outputType": template.output_type,
        "updatePolicy": "manual",
        "suggestedText": "Summarize the findings, evidence gaps and limitations.",
        "essentialDisclosures": {
            "preserveWarnings": True,
            "preserveExclusions": True,
            "preserveLimitations": True,
        },
        "statusTaxonomy": {
            "notAttempted": "Not attempted",
            "refused": "Refused",
            "absentFullSearch": "Absent in fully searched document",
            "unreadableEvidence": "Unreadable evidence",
        },
    }


class _Instantiation(app_store._Scope):
    app_id: str
    operation_id: str
    title: NotRequired[str | None]
    purpose: NotRequired[str | None]
    suggested_text: NotRequired[str | None]


def instantiate_template(
    db: Connection, template_id: str, **request: Unpack[_Instantiation]
) -> dict[str, object]:
    scope: app_store._Scope = {
        "actor": request["actor"],
        "authority": request["authority"],
        "now": request["now"],
    }
    app_store._resolve_authority(scope)
    if not connectors._enabled(scope["actor"]):
        raise app_store.AppNotFound()
    with write_transaction(db):
        withdrawn = _withdrawn_ids(db)
        if template_id == _LOAN_GRID:
            raise TemplateMethodHeld()
        if not isinstance(template_id, str) or template_id not in STARTER_TEMPLATES:
            raise app_store.AppRefused("invalid_request")
        if template_id in withdrawn:
            raise app_store.AppConflict("template_withdrawn")
        template = STARTER_TEMPLATES[template_id]
        catalogue = load_app_catalogue(db, **scope)
        if refusal := _method_refusal(catalogue.methods.get(template.method_id), template):
            raise app_store.AppRefused(refusal)
        definition = _definition(template, catalogue)
        overrides = {
            "title": request.get("title"),
            "purpose": request.get("purpose"),
            "suggestedText": request.get("suggested_text"),
        }
        for key, value in overrides.items():
            if value is None:
                continue
            if type(value) is not str or not value.strip():
                raise app_store.AppRefused("invalid_request")
            definition[key] = value
        # Share the withdrawal lock with the same creation path as create_app.
        write: app_store._Write = {
            **scope,
            "expected_rev": 0,
            "operation_id": request["operation_id"],
        }
        receipt = app_store._create_app_in_tx(db, request["app_id"], definition, write)
    return {"app": receipt, "templateId": template_id, "heldClauses": list(template.held_clauses)}


def set_template_withdrawal(
    db: Connection,
    template_id: str,
    *,
    withdrawn: bool,
    reason: str,
    **scope: Unpack[app_store._Scope],
) -> dict[str, object]:
    try:
        connectors._require_admin(scope["actor"])
    except connectors.ConnectorForbidden as error:
        raise app_store.AppForbidden() from error
    app_store._resolve_authority(scope)
    with write_transaction(db):
        ids = _withdrawn_ids(db)
        if (
            scope["now"].utcoffset() != timedelta(0)
            or type(withdrawn) is not bool
            or not isinstance(reason, str)
            or not reason.strip()
            or len(reason) > 200
            or "\x00" in reason
            or not isinstance(template_id, str)
            or template_id not in STARTER_TEMPLATES
        ):
            raise app_store.AppRefused("invalid_request")
        if withdrawn:
            ids.add(template_id)
        else:
            ids.discard(template_id)
        current = sorted(ids)
        db.execute(
            "INSERT OR REPLACE INTO schema_meta (key, value) VALUES (?, ?)",
            (_META_KEY, app_store._json(current)),
        )
    return {"templateId": template_id, "withdrawn": withdrawn, "withdrawnTemplates": current}
