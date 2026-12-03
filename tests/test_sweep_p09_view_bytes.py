"""The delivered view JSON is serialised straight to bytes (P09-O04), bytes unchanged."""

import hashlib

import pytest
from test_sweep_p09_receipt import GOLDEN

from deploy_vii.contracts import View
from deploy_vii.report_view import ReportView


@pytest.fixture
def no_indented_str(monkeypatch):
    """Fail any `model_dump_json(indent=...)` on the two view classes; the rest delegates."""
    calls = []
    for cls in (View, ReportView):
        original = cls.model_dump_json

        def guard(self, *args, _original=original, **kwargs):
            if "indent" in kwargs:
                calls.append(type(self).__name__)
                raise AssertionError("indented view JSON built as str, then copied to bytes")
            return _original(self, *args, **kwargs)

        monkeypatch.setattr(cls, "model_dump_json", guard)
    return calls


@pytest.mark.parametrize("kind", GOLDEN)
def test_receipt_bytes_hold_without_the_str_copy(kind, tmp_path, no_indented_str):
    build, digest, _ = GOLDEN[kind]
    assert hashlib.sha256(build(tmp_path)["delivery.json"]).hexdigest() == digest
    assert no_indented_str == []


@pytest.mark.parametrize("name", ["view.json", "report-view.json"])
def test_direct_bytes_equal_the_str_encoded_bytes(name, tmp_path):
    (
        """The premise of the change, on the real receipt files. No fixture reaches build_model's
    success path (model-view.json) or delivery_files: those sites are covered by construction."""
        ""
    )
    cls = View if name == "view.json" else ReportView
    obj = cls.model_validate_json(GOLDEN["markdown"][0](tmp_path)[name])
    assert (
        obj.__pydantic_serializer__.to_json(obj, indent=2) == obj.model_dump_json(indent=2).encode()
    )
