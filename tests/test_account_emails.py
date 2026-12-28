"""Answer key row K1.3: `normalise_email`, by table and by property against the migration."""

from __future__ import annotations

import importlib
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from test_passcode_store import LONGEST, TOO_LONG, V2Account, build_v2

from deploy_workflow.accounts import store


@pytest.fixture
def credentials() -> ModuleType:
    return importlib.import_module("deploy_workflow.accounts.credentials")


def test_k1_3_normalise_email_table(credentials: ModuleType) -> None:
    assert credentials.normalise_email(" Ben@Example.ORG ") == "ben@example.org"
    assert credentials.normalise_email("a.b+c@x-y.co.uk") == "a.b+c@x-y.co.uk"
    assert credentials.normalise_email("A" * 242 + "@Example.org") == "a" * 242 + "@example.org"
    assert credentials.normalise_email(" " + LONGEST + " ") == LONGEST
    for refused in (
        "",
        "   ",
        "ben",
        "ben@host",
        "a b@x.org",
        "bén@x.org",
        "\tben@x.org",
        "ben@example.org\n",
        "@x.org",
        "a@b@x.org",
        "a@x..org",
        "a@.x.org",
        "a@x.org.",
        "a@x_y.org",
        "a@x+y.org",
        "a@x%y.org",
        "a@x'y.org",
        "a!b@x.org",
        "a/b@x.org",
        TOO_LONG,
        " " + TOO_LONG + " ",
    ):
        assert credentials.normalise_email(refused) is None, refused


_LOCAL = st.text(alphabet=list("aZ09._%+'-"), min_size=1, max_size=20)
_LABEL = st.text(alphabet=list("aZ09-"), min_size=1, max_size=8)
_DOMAIN = st.lists(_LABEL, min_size=2, max_size=4).map(".".join)
_PAD = st.sampled_from(["", " ", "  "])
VALID = st.builds(lambda a, loc, dom, b: f"{a}{loc}@{dom}{b}", _PAD, _LOCAL, _DOMAIN, _PAD)
MUTATIONS: list[Callable[[str], str]] = [
    lambda s: s + ".",
    lambda s: s.replace("@", "@.", 1),
    lambda s: s.replace("@", "@@", 1),
    lambda s: s.replace("@", "_@x", 1),
    lambda s: s.replace("@", "@x_", 1),
    lambda s: s.replace("@", "@x..", 1),
    lambda s: s.replace("@", "!@", 1),
    lambda s: s.replace("@", "é@", 1),
    lambda s: "\t" + s,
    lambda s: s + "\n",
    lambda s: s.replace(".", "..", 1),
]
NEAR = st.tuples(VALID, st.sampled_from(MUTATIONS)).map(lambda pair: pair[1](pair[0]))
EDGE = st.sampled_from([241, 242, 243]).map(lambda n: "a" * n + "@Example.org")
FREE = st.text(alphabet=list("aZ09.@-_%+' \té"), max_size=24)
EMAILS = st.one_of(VALID, NEAR, EDGE, FREE)


def migrated_keys(texts: list[str]) -> list[str | None]:
    """Put `texts` through a real version 2 store and open it; the email keys it made."""
    with tempfile.TemporaryDirectory() as parent:
        folder = Path(parent) / "store"
        build_v2(folder, [V2Account(n, "t-1", f"o-{n}", t) for n, t in enumerate(texts, start=1)])
        db = store.open_db(folder)
        try:
            return [r[0] for r in db.execute("SELECT email_key FROM accounts ORDER BY id")]
        finally:
            db.close()


@settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(texts=st.lists(EMAILS, min_size=1, max_size=12, unique_by=lambda t: t.strip(" ").lower()))
def test_k1_3_normalise_email_is_the_migrations_answer(texts: list[str]) -> None:
    credentials = importlib.import_module("deploy_workflow.accounts.credentials")
    for text, key in zip(texts, migrated_keys(texts), strict=True):
        got = credentials.normalise_email(text)
        assert got == key, text
        if got is not None:
            assert got.isascii()
            assert got == got.lower()
            assert credentials.normalise_email(got) == got
