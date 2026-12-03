"""P05-Q20: the Same-definition gate refuses "ascribed/given/assigned thereto in the <Document>"."""

from types import SimpleNamespace as NS

import pytest

from deploy_workflow.owners import cp4


def _refused(quote: str, *, with_agreement: bool) -> bool:
    sources = [
        NS(
            source_id="sa",
            name="Senior Facility Agreement",
            status="ready",
            spans=[NS(locator="p1", text="x")],
        )
    ]
    if with_agreement:
        sources.append(
            NS(
                source_id="ca",
                name="Credit Agreement",
                status="ready",
                spans=[NS(locator="p1", text="y")],
            )
        )
    cov = NS(
        metric_basis="Same definition", citations=[NS(source_id="sa", locator="p1", quote=quote)]
    )
    return bool(cp4.semantic_issues(pack=NS(sources=sources), submission=NS(covenants=[cov])))


def test_control_to_such_term_refused() -> None:
    q = "Leverage has the meaning ascribed to such term in the Credit Agreement."
    assert _refused(q, with_agreement=False)


@pytest.mark.parametrize("verb", ["ascribed", "given", "assigned"])
def test_thereto_refused_when_document_absent(verb: str) -> None:
    q = f"Leverage has the meaning {verb} thereto in the Credit Agreement."
    assert _refused(q, with_agreement=False)


@pytest.mark.parametrize("verb", ["ascribed", "given", "assigned"])
def test_thereto_accepted_when_document_present(verb: str) -> None:
    q = f"Leverage has the meaning {verb} thereto in the Credit Agreement."
    assert not _refused(q, with_agreement=True)
