import inspect

from deploy_workflow import credit_os_chips


def test_upstream_chips_takes_only_the_row() -> None:
    params = list(inspect.signature(credit_os_chips.upstream_chips).parameters)
    assert params == ["row"]
