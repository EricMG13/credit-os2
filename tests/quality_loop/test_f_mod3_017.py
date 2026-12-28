"""D-MOD3-004 / T-MOD3-017-E02: an issuer's press release is not a press-reported precedent."""

from deploy_workflow import method_scripts as ms
from tests.test_method_scripts_cp1c import _by_figure, _doc, _t49_basic

FIGURE = "Tier-2 precedent source disclosure"


def test_company_press_release() -> None:
    # SYNTHETIC T4.9 of tests/test_method_scripts_cp1c.py; no tier-2 words and no CP-DR upstream.
    # Control: a press-agency source with no disclosure is contradicted, so the table is read.
    assert _by_figure(_doc(_t49_basic(source="Reuters")))[FIGURE].status == "contradicted"
    text = _doc(_t49_basic(source="Acquirer annual report and press release"))
    found = _by_figure(text)
    assert FIGURE not in found, (found[FIGURE].status, found[FIGURE].reason)
    assert not [issue for issue in ms.issues("CP-1C", text) if "Tier-2" in issue]


def test_issuer_releases_are_not_press_reporting() -> None:
    for source in ("Company press releases", "Issuer news release", "Press-release dated 2024"):
        assert FIGURE not in _by_figure(_doc(_t49_basic(source=source))), source


def test_press_reporting_still_needs_the_disclosure() -> None:
    for source in (
        "Press reports",
        "Reuters press release summary",
        "Company press release and press reports",
        "News article",
        "Media coverage",
    ):
        found = _by_figure(_doc(_t49_basic(source=source)))
        assert found[FIGURE].status == "contradicted", source
