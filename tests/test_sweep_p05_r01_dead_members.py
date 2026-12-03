"""P05-R01: members that nothing reads are gone, and cp3d no longer re-exports `_normalised`."""

import dataclasses

from deploy_workflow.owners import cp3c, cp3d, cp4c


def _names(cls: type) -> set[str]:
    return {f.name for f in dataclasses.fields(cls)}


def test_refinancing_has_no_unread_fields():
    names = _names(cp3c.Refinancing)
    assert "base_resources" not in names
    assert "total_principal" not in names
    assert "total_principal_payable" in names  # read by the cells


def test_restructuring_result_has_no_unread_fields():
    names = _names(cp4c.RestructuringResult)
    assert "waterfalls" not in names
    assert "enterprise_values" not in names
    assert {"cells", "tables", "references", "claims", "own_limitations"} <= names


def test_composer_has_no_terms_refs_property():
    assert not hasattr(cp3d._Composer, "terms_refs")


def test_cp3d_does_not_re_export_normalised():
    assert not hasattr(cp3d, "_normalised")
