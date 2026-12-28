"""Audit S5.1: the synthetic walkthrough's default date and its refusal text (E-ST-06, E-ST-11).

The expectations come from the SPEC targets and the canned handoffs' own dates, not from the
code under test."""

import json
import threading
from collections.abc import Iterator
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from deploy_workflow.run_start import submissions
from proof.launcher import AGREEMENT, FILING, HANDOFFS
from proof.test_launcher import open_offline_scheduler, upload_case
from react_frontend import make_server

PROJECT = Path(__file__).resolve().parents[1]
SUPPORTED = {"2025-03-31", "2025-04-30"}


def _answers(
    *,
    pathway: str,
    as_of: str,
    modules: list[str],
    issuer: str = "Example Synthetic Group",
    legal: str = "none",
) -> submissions.Answers:
    data = json.loads((PROJECT / "cases/context/research-minimal.json").read_text())
    data["run"].update(pathway=pathway, as_of=as_of, cutoff="", case_kind="synthetic")
    data["identity"].update(issuer_name=issuer, issuer_id=issuer.lower().replace(" ", "-"))
    data["attachments"]["legal_documents"] = legal
    return submissions.validated(
        {
            "context": data,
            "modules": modules,
            "max_turns": 32,
            "level": "advanced",
            "model": "gpt",
            "effort": "balanced",
            "submitted_by": "Proof T",
        }
    )


def test_canned_handoffs_support_only_the_two_documented_dates() -> None:
    """The oracle for SUPPORTED: the Period cells of the canned CP-3 handoff."""
    periods = {
        cell.strip()
        for line in (HANDOFFS / "CP-3.md").read_text().splitlines()
        for cell in line.split("|")
        if cell.strip().startswith("2025-")
    }
    assert SUPPORTED <= periods


@pytest.mark.parametrize("as_of", ["2026-10-31", "2025-05-31", "2024-12-31"])
def test_full_synthetic_review_blocks_an_unsupported_as_of(as_of: str) -> None:
    with open_offline_scheduler() as scheduler:
        sid = upload_case(scheduler, FILING)
        summary = scheduler.issue_summary(
            sid, _answers(pathway="credit_snapshot", as_of=as_of, modules=[])
        )
        blocker = summary["synthetic_blocker"]
        assert "2025-03-31" in blocker
        assert "2025-04-30" in blocker


@pytest.mark.parametrize("as_of", ["2025-03-31", "2025-04-30"])
def test_full_synthetic_review_admits_a_supported_as_of(as_of: str) -> None:
    with open_offline_scheduler() as scheduler:
        sid = upload_case(scheduler, FILING, AGREEMENT)
        summary = scheduler.issue_summary(
            sid,
            _answers(
                pathway="credit_snapshot",
                as_of=as_of,
                modules=[],
                issuer="Northbridge Synthetic Group",
                legal="executed",
            ),
        )
        assert not summary["error"], summary["error"]
        assert "synthetic_blocker" not in summary


@pytest.fixture
def synthetic_form() -> Iterator[dict[str, object]]:
    with TemporaryDirectory(dir="/tmp") as name, TemporaryDirectory() as site:
        web = Path(site)
        (web / "assets").mkdir()
        (web / "index.html").write_text(
            '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
            '<script src="./assets/app.js"></script></head><body></body></html>'
        )
        (web / "assets" / "app.js").write_text("void 0")
        with make_server(Path(name), web=web, launcher=("unused",), synthetic=True) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
                connection.request("GET", "/connected/context")
                yield json.loads(connection.getresponse().read())
                connection.close()
            finally:
                server.shutdown()
                thread.join()


def test_synthetic_start_form_opens_on_a_supported_date(
    synthetic_form: dict[str, dict[str, str]],
) -> None:
    assert synthetic_form["run"]["as_of"] in SUPPORTED
    assert synthetic_form["run"]["case_kind"] == "synthetic"


CASES = ("Structural priority", "Ratings & triggers", "Market-implied risk", "Recovery & fulcrum")


def test_custom_refusal_lists_the_four_documented_cases_with_their_inputs() -> None:
    with open_offline_scheduler() as scheduler:
        sid = upload_case(scheduler, FILING, AGREEMENT)
        # Covenant Capacity: the whole Legal & covenants module, no phase scope.
        summary = scheduler.issue_summary(
            sid,
            _answers(
                pathway="custom",
                as_of="2025-03-31",
                modules=["CP-4"],
                issuer="Northbridge Synthetic Group",
                legal="executed",
            ),
        )
    blocker = summary["synthetic_blocker"]
    for case in CASES:
        assert case in blocker
    for needed in (
        "Northbridge Synthetic Group",
        "Example Synthetic Group",
        "2025-03-31",
        "2025-04-30",
        "northbridge-filing.txt",
        "northbridge-credit-agreement.txt",
        "northbridge-restructuring-notice.txt",
    ):
        assert needed in blocker
    assert "choose the Structural priority scope" in blocker
