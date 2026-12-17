"""Slice 3 acceptance key for the Library reply's representative assessment."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from test_library_calendar_payload_answer_key import section
from test_library_db_routes import _publish, _write

from deploy_workflow.credit_os.library_store import RunWrite
from deploy_workflow.inbox.layout import Layout
from react_frontend.library import library_index_reply


def _published_run(
    folder: str,
    date: str,
    pathway: str,
    modules: dict[str, str],
) -> RunWrite:
    key = f"{folder}-key"
    outputs = {}
    handoffs = {}
    record: dict[str, Any] = {
        "folder": folder,
        "issuerKey": "alder",
        "issuerName": "Alder",
        "asOf": date,
        "pathway": pathway,
        "publicationVerified": True,
        "assessmentScope": "standard",
        "publishedAt": f"{date}T14:00:00Z",
        "modules": {},
    }
    for module, text in modules.items():
        output = f"{folder}/{module}.md"
        sha = hashlib.sha256(output.encode()).hexdigest()
        record["modules"][module] = {"outputs": [output], "default": output}
        outputs[output] = {"id": output, "module": module, "run": key, "sha256": sha}
        handoffs[sha] = [
            section("Findings", 2, 1),
            section("Bottom line", 3, 2, {"type": "text", "line": 3, "end": 3, "text": text}),
        ]
    entry = {"id": folder, "name": "Alder", "date": date}
    return _write(key, record, entry, {"outputs": outputs, "handoffs": handoffs})


def test_library_reply_completeness_uses_september_assessment(tmp_path: Path) -> None:
    layout = Layout(tmp_path)
    september = _published_run(
        "alder-september",
        "2025-09-30",
        "credit_snapshot",
        {"CP-2": "Cash flow covers debt service.", "CP-4": "Maintenance headroom is adequate."},
    )
    december = _published_run(
        "alder-december",
        "2025-12-31",
        "earnings_update",
        {"CP-1B": "Revenue grew in the latest quarter."},
    )
    _publish(
        layout,
        december,
        september,
        models_json='[{"sources":[{"run":"alder-september","module":"CP-2G"}]}]',
    )

    reply = library_index_reply(layout)
    assert reply.status == 200
    assert {entry["id"] for entry in reply.body["catalogue"]["real"]} == {
        "alder-september",
        "alder-december",
    }
    records = reply.body["workspace"]["runs"]
    assert records["alder-december-key"]["publicationVerified"] is True
    assert records["alder-december-key"]["pathway"] == "earnings_update"
    chips = reply.body["completeness"]["alder"]
    assert chips["R"]["state"] == "Delivered"
    assert chips["R"]["pathway"] == "credit_snapshot"
    assert chips["F"]["available"] is True
    assert chips["F"]["withheld"] is False
    assert chips["C"]["available"] is True
