"""D-MOD3-300 / T-MOD3-019-B80: the period token `12m` in a column header is not a scale."""

from deploy_workflow import method_scripts as ms
from tests.test_method_scripts import cp2e

HEADER = "Estimated Cash Impact (EUR, next 12m)"


def test_a_12m_period_token_is_not_a_scale() -> None:
    assert (ms.scale_of("EUR m"), ms.scale_of("EUR 1,250m")) == ("m", "m")
    # SYNTHETIC CP-2E handoff of tests/test_method_scripts.py in EUR, its T2F.5 impact a bare
    # figure under a header that states a currency and a 12-month period but no scale.
    text = (
        cp2e(impact="5,000")
        .replace("USD", "EUR")
        .replace("| Estimated Cash Impact |", f"| {HEADER} |")
    )
    shock = next(o for o in ms.run("CP-2E", text) if o.figure == ms.method_scripts_cp2e.SHOCK)
    seen = (ms.scale_of(HEADER), shock.status, shock.stated, shock.unit, shock.recomputed)
    assert seen[:2] == (None, "not checked"), (seen, ms.issues("CP-2E", text))
