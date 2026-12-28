"""E-SG-10 (service side): a new digest form's name is empty and an empty name is refused."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_signal_settings import READER, cookie, digest_body, rows, snapshot_of
from test_signal_settings import svc as svc_fixture

from deploy_workflow.signal import store

svc = svc_fixture  # the service fixture of the settings tests, reused as is


@pytest.fixture
def root(tmp_path: Path) -> Path:
    store.open_db(tmp_path).close()
    return tmp_path


def test_the_new_digest_form_starts_with_an_empty_name(svc):
    form = snapshot_of(svc, READER)["settings"]["digestForm"]
    assert form["name"] == ""


@pytest.mark.parametrize("name", ["", "   "])
def test_an_empty_digest_name_is_refused_with_a_sentence(svc, root, name):
    status, _, reply = svc.call(
        "POST", "/api/digests", body=digest_body(name=name), cookie=cookie(READER)
    )
    assert status == 400
    assert isinstance(reply.get("error"), str) and reply["error"].strip()
    assert "name" in reply["error"]
    assert rows(root, "SELECT COUNT(*) FROM digests") == [(0,)]
