"""Q-053-r2: bare hosts in any case, host:port, IPv4, IDN and dot variants never reach the model."""

import pytest

from deploy_workflow.intel.news_pack import _scrub_urls


@pytest.mark.parametrize(
    "host",
    [
        "FT.COM/content/abc",
        "ft.COM/x",
        "reuters.CO.UK/x",
        "example.com:8080/x",
        "ft\uff0ecom/content/abc",
        "ft\u3002com/content/abc",
        "\u043f\u0440\u0438\u043c\u0435\u0440.\u0440\u0444/\u043f\u0443\u0442\u044c",
        "10.1.2.3/path",
        "lnkd.in/abc",
        "t.me/x",
    ],
)
def test_bare_host_is_removed(host: str) -> None:
    assert _scrub_urls(f"x {host} y") == "x y"


def test_probe() -> None:
    assert _scrub_urls("x FT.COM/a/b y") == "x y"


@pytest.mark.parametrize(
    "text",
    [
        "VOD.L rallied",
        "BARC.L and 7203.T moved",
        "VOD.L/BARC.L spread",
        "SAP.DE/ADS.DE rallied",
        "Pair 7203.T/6758.T tighter",
        "Net debt 3.5x; version 1.2.3 shipped",
        "Margin 12.5%/13% on 10.1.2.3 basis",
        "Ratio RDS.AS:5 noted",
    ],
)
def test_ric_and_figures_untouched(text: str) -> None:
    assert _scrub_urls(text) == text
