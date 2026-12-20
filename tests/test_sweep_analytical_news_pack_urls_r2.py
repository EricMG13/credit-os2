"""Q-053-r2: bare hosts in any case, host:port, IPv4, IDN and dot variants never reach the model."""

import time
from collections.abc import Callable
from email.message import EmailMessage

import pytest

from deploy_workflow.intel.news_pack import _scrub_urls, parse_run_local_email

SCALE_BOUND = 8.0  # linear code measures ~4x; quadratic code ~16x


def _best(run: Callable[[], object]) -> float:
    best = float("inf")
    for _ in range(3):
        started = time.perf_counter()
        run()
        best = min(best, time.perf_counter() - started)
    return best


def _scaling_ratio(make: Callable[[int], Callable[[], object]], n: int) -> float:
    """t(4n) / t(n), each the best of three runs; inputs are built outside the timed call."""
    small, large = make(n), make(4 * n)
    return _best(large) / _best(small)


@pytest.mark.parametrize(
    "host",
    [
        "FT.COM/content/abc",
        "ft.COM/x",
        "reuters.CO.UK/x",
        "example.com:8080/x",
        "ft\uff0ecom/content/abc",
        "ft\u3002com/content/abc",
        "10.1.2.3/path",
        "lnkd.in/abc",
        "t.me/x",
        "bloom.bg/3xYz",
        "reut.rs/abc",
        "goo.gl/abc",
        "amzn.to/abc",
        "example.us/x",
        "example.finance/x",
        "ft.com./content/abc",
        "ft.com?x=1",
        "dlvr.it/abc",
        "example.markets/x",
        "EXAMPLE.FINANCE/x",
        "Example.Markets/x",
        "example.cloud/x",
        "example.media/x",
        "example.blog/x",
        "ft.com#frag",
        "FT.COM./content",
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


_JA = "トヨタは通期予想を上方修正した。営業利益：4兆円、純利益も増加。"
_ZH = "公司发布业绩。营收/利润均增长，评级维持。"


@pytest.mark.parametrize(
    "text",
    [
        _ZH,
        _JA,
        "売上高は増加した。前年比/計画比ともに上回った。",
        "Rating affirmed. 格付けを据え置いた。見通し：安定的",
        "выручка 10 млрд.руб/год, долг снизился",
        "see Clauses 22.1.2.3/22.1.2.4 of the facility agreement",
        "1.2.3.4/5 ratio",
        "VOD.L/BARC.L spread",
        "SAP.DE/ADS.DE rallied",
        "Pair 7203.T/6758.T tighter",
        "Margin 12.5%/13% on 10.1.2.3 basis",
        "e.g. margins fell",
        "the U.S. economy",
        "U.S./E.U. tariffs",
        "S.A./N.V. entities",
        "AT&T Inc./Verizon",
        "ABC.CO/DEF.CO pair",
        "rated Ba2/BB",
        "approx. 10.1/10.2x",
    ],
)
def test_non_url_prose_is_unchanged(text: str) -> None:
    assert _scrub_urls(text) == text


def test_cjk_email_is_not_rejected() -> None:
    msg = EmailMessage()
    msg["From"] = "desk@example.com"
    msg["To"] = "pm@example.org"
    msg["Date"] = "Mon, 04 Jan 2027 09:00:00 +0000"
    msg["Subject"] = _JA
    msg.set_content(_ZH)
    item = parse_run_local_email(msg.as_bytes(), filename="note.eml")
    assert item.subject == _JA


@pytest.mark.parametrize("unit", ["a.", "A.COM/x "])
def test_scrub_is_linear(unit: str) -> None:
    def make(n: int) -> Callable[[], object]:
        text = unit * n
        return lambda: _scrub_urls(text)

    ratio = _scaling_ratio(make, 25000 if unit == "a." else 20000)
    assert ratio < SCALE_BOUND, f"t(4n)/t(n) = {ratio:.1f}"


@pytest.mark.parametrize(
    "host",
    [
        "\uff46\uff54\uff0e\uff43\uff4f\uff4d\uff0f\uff43\uff4f\uff4e\uff54\uff45\uff4e\uff54",
        (
            "\uff57\uff57\uff57\uff0e\uff54\uff4f\uff59\uff4f\uff54\uff41\uff0e\uff43\uff4f"
            "\uff0e\uff4a\uff50\uff0f\uff49\uff52"
        ),
    ],
)
def test_fullwidth_hosts_are_removed(host: str) -> None:
    assert _scrub_urls(f"x {host} y") == "x y"


@pytest.mark.parametrize(
    "text",
    [
        "raised $3.2bn of notes",
        "$2.5bn/$3bn tap",
        "Net debt 3.5x/4.0x",
        "i.e./e.g. usage",
    ],
)
def test_money_and_ratio_prose_is_unchanged(text: str) -> None:
    assert _scrub_urls(text) == text


def test_dotted_clause_references_with_a_trailing_paren_are_unchanged() -> None:
    text = "Clauses 22.1.2.3/22.1.2.4(a) apply"
    assert _scrub_urls(text) == text


@pytest.mark.parametrize(("unit", "n"), [("1.1.1.1/!", 2500), ("a_b.", 2500)])
def test_scrub_of_ipv4_and_underscore_runs_is_linear(unit: str, n: int) -> None:
    def make(size: int) -> Callable[[], object]:
        text = unit * size
        return lambda: _scrub_urls(text)

    ratio = _scaling_ratio(make, n)
    assert ratio < SCALE_BOUND, f"t(4n)/t(n) = {ratio:.1f}"
