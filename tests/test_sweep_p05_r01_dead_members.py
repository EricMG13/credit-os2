from deploy_workflow.owners import cp3d


def test_terms_refs_removed() -> None:
    assert not hasattr(cp3d._Composer, "terms_refs")


def test_normalised_reexport_removed() -> None:
    assert not hasattr(cp3d, "_normalised")
