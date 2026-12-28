"""Exercise Coverage's validation and internal failure contracts over HTTP."""

import json
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock

import pytest
from signal_app import PAGE, short_folder
from test_react_frontend_signal import call, react

from react_frontend import Server
from react_frontend.coverage_engine.service import CoverageService


@pytest.fixture
def preview(tmp_path: Path) -> Iterator[Server]:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    with short_folder() as root, react(Path(root), tmp_path, read_only=True) as server:
        yield server


@pytest.mark.parametrize(
    ("endpoint_and_method", "payload"),
    (
        (("query", "_query_impl"), {}),
        (("export", "export_csv"), {"columns": ["issuer.name"]}),
    ),
)
def test_coverage_internal_failure_uses_the_logged_server_error(
    preview: Server,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    endpoint_and_method: tuple[str, str],
    payload: dict[str, object],
) -> None:
    endpoint, method = endpoint_and_method
    path = f"/connected/coverage/{endpoint}"
    body = json.dumps(payload)
    assert call(preview, path, "POST", body=body)[0] == 200
    detail = "Synthetic internal Coverage failure"
    fail = Mock(side_effect=ValueError(detail))
    monkeypatch.setattr(CoverageService, method, fail)

    status, answer, _ = call(preview, path, "POST", body=body)

    fail.assert_called_once()
    assert (status, json.loads(answer)) == (500, {"error": "the service failed; see its log"})
    assert detail in caplog.text


@pytest.mark.parametrize(
    ("verb", "endpoint", "payload", "message"),
    (
        ("POST", "query", {"page": {"limit": 0}}, "invalid_page"),
        ("POST", "query", {"snapshotRevision": 1}, "invalid snapshotRevision"),
        ("POST", "query", {"mode": "unsupported"}, "invalid mode"),
        ("POST", "export", {"columns": []}, "export: at least one permitted column is required"),
        ("POST", "series", {"transform": "unsupported"}, "unsupported mode: 'unsupported'"),
        ("GET", "trace/example", None, "snapshotRevision is required for trace requests."),
    ),
)
def test_coverage_client_validation_keeps_the_existing_error(
    preview: Server, verb: str, endpoint: str, payload: object, message: str
) -> None:
    body = json.dumps(payload) if payload is not None else None
    status, answer, _ = call(preview, f"/connected/coverage/{endpoint}", verb, body=body)

    assert (status, json.loads(answer)) == (400, {"error": "invalid_request", "message": message})
