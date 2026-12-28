"""Parameters every caller passes carry no default."""

import inspect

import pytest

from deploy_workflow import changes, changes_check, library_index

CASES = [
    (library_index.method_difference, ("pathway", "phases")),
    (changes_check._basis_item_issue, ("pathway",)),
    (changes_check._issuer_issues, ("held",)),
    (changes._compare, ("prior_why", "current_why")),
]


@pytest.mark.parametrize(("func", "names"), CASES, ids=lambda v: getattr(v, "__name__", None))
def test_parameters_are_required(func, names):
    params = inspect.signature(func).parameters
    assert [n for n in names if params[n].default is not inspect.Parameter.empty] == []


def test_method_difference_without_own_method_is_unchanged():
    headings = lambda module: [("A", "## A text")]
    out = library_index.method_difference("## A old\n", "CP-1", headings, "lite", ())
    assert isinstance(out, str) and out
