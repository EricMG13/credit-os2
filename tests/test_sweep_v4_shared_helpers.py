"""V4-R-05: one copy of the composer text, staleness and bound-module helpers."""

from types import SimpleNamespace

import pytest

from deploy_vii import (
    business_context,
    cp2_synthesis,
    cp3_relative_value,
    cp4_legal,
    cp6_committee,
)


@pytest.mark.parametrize("module", [cp2_synthesis, cp3_relative_value, cp4_legal, cp6_committee])
def test_composer_text_is_the_shared_method(module: object) -> None:
    assert module._Composer.text is business_context.ComposerText.text  # type: ignore[attr-defined]
    assert business_context._Composer.text is business_context.ComposerText.text


@pytest.mark.parametrize("module", [cp2_synthesis, cp3_relative_value, cp6_committee])
def test_stale_issues_is_shared(module: object) -> None:
    assert module.stale_issues is business_context.stale_issues  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("module", "label"),
    [(cp2_synthesis, "CP-2"), (cp3_relative_value, "CP-3"), (cp6_committee, "CP-6")],
)
def test_bound_module_message_names_its_module(module: object, label: str) -> None:
    attempt = SimpleNamespace(inputs=())
    with pytest.raises(ValueError, match="binds no CP-9 input") as error:
        module._bound_module(None, attempt, "CP-9")  # type: ignore[attr-defined]
    assert str(error.value) == f"The {label} attempt binds no CP-9 input"
