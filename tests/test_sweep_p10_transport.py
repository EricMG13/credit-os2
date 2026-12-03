"""P10 Q-01: a JSON number overflowing to infinity is refused before any tool runs."""

import io
import json

import pytest
from test_financial_workflow import start

from deploy_workflow.financial_workflow import serve_json_lines


@pytest.mark.parametrize("literal", ["1e999", "-1e999"])
def test_overflowing_float_is_refused_and_records_no_call(tmp_path, literal):
    workflow, _ = start(tmp_path)
    line = f'{{"operation":"invoke","tool":"read_pages","arguments":{{"v":{literal}}}}}\n'
    writer = io.StringIO()
    serve_json_lines(
        workflow, io.StringIO(line), writer, destination=tmp_path / "r.json", participant="p"
    )
    assert json.loads(writer.getvalue()) == {"status": "refused", "error_code": "bad_arguments"}
    assert not workflow._calls
    key = (workflow._binding.ticket_id, workflow._binding.step_id, "invoke")
    assert workflow._limits[key] == 0
