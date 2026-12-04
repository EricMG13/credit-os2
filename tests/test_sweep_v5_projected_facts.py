"""V5-O04: canonical_tables must not keep the un-relabelled Facts alive beside their copies."""

import gc
import hashlib

import pytest
import test_financial_workflow as t

import deploy_vii.canonical_tables as ct
import deploy_vii.cp1_workflow as w
from deploy_vii.contracts import Fact

# Hand-written bound: only a few helper Facts of sub-views may live outside the Module's facts.
STRAY_BOUND = 100
# sha256 of canonical_tables(...).model_dump_json() on the unmodified tree (HEAD before V5-O04).
BEFORE_SHA256 = "548ed194023ae95d78a2041f85a10403e6c3f2df1027cd4a8c29ef544d4a210e"


@pytest.fixture(scope="module")
def captured(tmp_path_factory):
    cap = {}
    real = w.canonical_tables

    def grab(*a, **k):
        cap.setdefault("args", (a, k))
        return real(*a, **k)

    w.canonical_tables = grab
    try:
        t.quality_ready_case(tmp_path_factory.mktemp("o04"))
    finally:
        w.canonical_tables = real
    return cap["args"]


def test_no_stray_facts_at_module_construction(captured, monkeypatch):
    a, k = captured
    seen = {}
    real_module = ct.Module
    # Facts that earlier tests in this process keep alive are not canonical_tables' doing.
    gc.collect()
    # Hold references so a freed id cannot be reused by a new stray Fact.
    pinned = [o for o in gc.get_objects() if type(o) is Fact]
    preexisting = {id(o) for o in pinned}

    def spy(*args, **kw):
        held = {id(f) for f in kw["facts"]} | preexisting
        seen["stray"] = sum(1 for o in gc.get_objects() if type(o) is Fact and id(o) not in held)
        seen["facts"] = len(kw["facts"])
        return real_module(*args, **kw)

    monkeypatch.setattr(ct, "Module", spy)
    ct.canonical_tables(*a, **k)
    assert seen["facts"] > 1000
    assert seen["stray"] <= STRAY_BOUND, seen


def test_output_identity(captured):
    a, k = captured
    digest = hashlib.sha256(ct.canonical_tables(*a, **k).model_dump_json().encode()).hexdigest()
    assert digest == BEFORE_SHA256
