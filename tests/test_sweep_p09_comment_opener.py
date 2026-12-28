import pytest

from deploy_workflow import handoff_delivery


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("plain text", None),
        ("`<!--` in code", None),
        ("text <!-- note", 5),
        ("`a` <!-- b", 4),
        ("<!--", 0),
        ("", None),
    ],
)
def test_comment_opener_literals(line: str, expected: int | None) -> None:
    assert handoff_delivery.comment_opener(line) == expected


def test_comment_opener_skips_regex_without_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []
    real = handoff_delivery.re.sub

    def counting(*args, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(handoff_delivery.re, "sub", counting)
    for _ in range(100):
        assert handoff_delivery.comment_opener("row `x` 1") is None
    assert calls == []
