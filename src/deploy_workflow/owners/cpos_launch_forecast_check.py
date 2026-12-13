"""CP-2G acceptance: a facility states what happens at its maturity (D659, D-A11)."""

from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cpos_forecast

CP2G_FACILITY_TREATMENT_CONTRACT = "CP-2G facility treatment contract v1"


def treatment_issues(task: HandoffTask, inputs: cpos_forecast.ForecastInputs) -> tuple[str, ...]:
    """One issue naming every facility that states no `treatment`, only where the instructions
    carry the contract marker (no marker: nothing is asked, so an older run is not sent back).
    No treatment is assumed for a facility that states none."""
    names = [f.name for f in inputs.facilities or () if f.treatment is None]
    if not names:
        return ()
    head = task.instructions.partition(METHOD_MARK.encode())[0]
    if f"\n\n{CP2G_FACILITY_TREATMENT_CONTRACT}.".encode() not in head:
        return ()
    issue = (
        "Forecast inputs: facilities without a `treatment`: "
        f"{', '.join(names)}. State `repaid`, `refinanced` or `expires` for each, with its "
        "date in `maturity`. Leave out a facility whose maturity date CP-1 does not print: "
        "its debt stays in base debt."
    )
    return (issue,)
