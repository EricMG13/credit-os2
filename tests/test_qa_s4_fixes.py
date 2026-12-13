"""S4 fix round 2: check 7's Blocked-status exemption matches a producer's plain name (check 2
forbids a module code in a reader sentence), and only for a producer whose handoff is Blocked."""

from deploy_workflow.prose_checks import prose_issues

BLOCKED_FRONT = "---\nmodule_id: CP-4\nmodule_status: Blocked\n---\n\n"
OPEN = "---\nmodule_id: CP-6\n---\n\n## Findings\n\n### Bottom line\n\nA finding is stated.\n\n"


def limitation(line: str) -> str:
    return f"{OPEN}### Limitations\n\n- {line}\n"


def repeats(text: str, accepted: dict[str, str]) -> list[str]:
    return [i for i in prose_issues(text, accepted) if "check 7" in i]


def test_a_plain_name_blocked_line_repeated_by_a_second_consumer_is_no_repeat() -> None:
    line = "Legal & covenants is Blocked, so the covenant work is restricted."
    accepted = {"CP-4": BLOCKED_FRONT + limitation(line), "CP-5": limitation(line)}
    assert repeats(limitation(line), accepted) == []


def test_a_plain_name_line_naming_a_producer_that_is_not_blocked_still_repeats() -> None:
    line = "Legal & covenants is Blocked, so the covenant work is restricted."
    accepted = {"CP-4": "---\nmodule_id: CP-4\n---\n\n" + limitation(line)}
    assert len(repeats(limitation(line), accepted)) == 1
