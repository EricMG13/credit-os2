"""P10 Q-10: a model directory that contains the run store is refused at setup."""

import pytest
from test_financial_workflow import make_pack

from deploy_workflow.financial_workflow import FinancialWorkflow, WorkflowError


def test_model_directory_containing_the_store_is_refused_and_nothing_is_created(tmp_path):
    model = tmp_path / "model"
    store = model / "store"
    with pytest.raises(WorkflowError) as refused:
        FinancialWorkflow.create(store, make_pack(), model_directory=model)
    assert refused.value.code == "not_permitted"
    assert not model.exists() and not store.exists()
