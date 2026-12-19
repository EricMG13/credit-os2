"""TESTS-Q-026: any positive peer size weights the coverage size-weighted mean."""

from decimal import Decimal as D

import pytest

from react_frontend.coverage_engine.analytics import BenchmarkTranche, dynamic_benchmark


def _tranche(issuer: str, value: str, size: str) -> BenchmarkTranche:
    return BenchmarkTranche(issuer, "t", "sr", "5y", "BBB", "USD", "oas", D(value), D(size))


def _mean(sizes: tuple[str, str, str]) -> D | None:
    peers = [
        _tranche(name, value, size)
        for name, value, size in zip("ABC", ("100", "200", "400"), sizes, strict=True)
    ]
    return dynamic_benchmark(_tranche("T", "300", "1"), peers).size_weighted_mean


def test_unit_sizes_weight_equally() -> None:
    # (1*100 + 1*200 + 1*400) / (1+1+1) = 700 / 3 = 233.333... -> 233.33
    assert _mean(("1", "1", "1")) == D("233.33")


def test_fractional_positive_sizes_weight() -> None:
    # weights 0.5, 1, 2 -> sum 3.5; numerator 0.5*100 + 1*200 + 2*400 = 1050
    # 1050 / 3.5 = 300.00
    assert _mean(("0.5", "1", "2")) == D("300.00")


@pytest.mark.parametrize("sizes", [("0", "1", "1"), ("1", "1", "0"), ("0", "0", "0")])
def test_zero_size_peer_blocks_weighted_mean(sizes: tuple[str, str, str]) -> None:
    # A zero size is not a positive weight, so not every peer is weighted -> no mean.
    assert _mean(sizes) is None
