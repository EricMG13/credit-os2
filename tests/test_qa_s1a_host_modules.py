"""Frozen S1a host-mode answer key for the QA root-cause programme."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
import test_cpos_launch_host as host_tests
from test_cpos_launch import PATHWAY_MODULES, all_instructions, context_file, issuer_folder

from deploy_workflow.model.handoff import HOST_SEARCH_TOOLS, LOOKUP_TOOLS, TOOLS
from deploy_workflow.owners import cpos_launch, cpos_launch_host
from deploy_workflow.owners.cpos_launch import prepare

PATHWAYS = ("deep_credit_assessment", "earnings_update", "covenant_refinancing")
HOST_TOOL_NAMES = {"search_source", "calculate", "read_pages", "web_search"}
REGISTERED_TOOL_NAMES = {tool.name for tool in (*TOOLS, *LOOKUP_TOOLS, *HOST_SEARCH_TOOLS)}
READ_NAMED_FILES = r"\b(?:read|search)\b[^.!?]*\b(?:named|listed|pinned)\b[^.!?]*\bfiles\b"
offline = host_tests.offline


@pytest.fixture(params=PATHWAYS)
def host_instructions(tmp_path, request):
    return build_host_instructions(tmp_path, request.param)


def build_host_instructions(tmp_path, pathway):
    """Exercise host conversion on complete instructions independently of module admission."""
    _, live = all_instructions(tmp_path, pathway)
    assert tuple(live) == PATHWAY_MODULES[pathway]
    return {
        module: cpos_launch_host.for_host(text.encode()).decode() for module, text in live.items()
    }


def pytest_generate_tests(metafunc):
    if "additional_host_tool" not in metafunc.fixturenames:
        return
    with pytest.MonkeyPatch.context() as monkeypatch, TemporaryDirectory() as root:
        # Collection runs before fixtures. Apply the same offline guard as the tests.
        offline.__wrapped__(monkeypatch)
        instructions = {}
        for pathway in PATHWAYS:
            folder = Path(root) / pathway
            folder.mkdir()
            built = build_host_instructions(folder, pathway)
            instructions.update({f"{pathway}/{module}": prompt for module, prompt in built.items()})
    words = set(re.findall(r"\b[a-z][a-z0-9_]*\b", "\n".join(instructions.values())))
    additional = sorted((REGISTERED_TOOL_NAMES & words) - HOST_TOOL_NAMES)
    assert additional, "No additional registered tools found in the three host pathways"
    metafunc.parametrize(
        ("additional_host_tool", "all_host_instructions"),
        [(tool, instructions) for tool in additional],
        ids=additional,
    )


def assert_host_guidance(instructions, tool, *fallbacks):
    reading = cpos_launch_host.HOST_READING
    absent = (
        r"\b(?:no|without|unavailable|not (?:available|offered|provided)|"
        r"(?:cannot|do not) (?:call|use|have)|does not (?:have|offer|provide))\b"
    )
    name = rf"\b{tool}\b"
    assert re.search(rf"{absent}[^.!?]*{name}|{name}[^.!?]*{absent}", reading, re.IGNORECASE), (
        f"HOST_READING does not say {tool} is unavailable"
    )
    for fallback in fallbacks:
        assert re.search(fallback, reading, re.IGNORECASE), (
            f"HOST_READING lacks {tool} fallback: {fallback}"
        )
    missing = [
        module
        for module, text in instructions.items()
        if re.search(name, text) and reading not in text
    ]
    assert not missing, f"{tool} appears without HOST_READING in {missing}"


def test_ak_01_host_requests_cp4s_first_required_module(tmp_path, capsys):
    argv = host_tests.host_argv(tmp_path, "--modules", "CP-4", "--no-library")
    step = host_tests.launch(argv, capsys)
    assert step.code == 3, step.err
    assert "Answer needed: CP-0, attempt 1/3" in step.out.splitlines()
    assert "--config host covers" not in step.err


@pytest.mark.parametrize("option", [("--live",), ("--cap", "5"), ("--ruling", "x")])
def test_ak_02_host_refuses_provider_options(tmp_path, capsys, option):
    step = host_tests.launch(host_tests.host_argv(tmp_path, "--modules", "CP-0", *option), capsys)
    assert step.code == 2
    assert step.err.strip() == f"--config host calls no provider and does not take {option[0]}"
    assert not (tmp_path / "out").exists()


def test_ak_49_search_source_falls_back_to_named_files(host_instructions):
    assert_host_guidance(host_instructions, "search_source", READ_NAMED_FILES)


def test_ak_50_calculate_falls_back_to_showing_arithmetic(host_instructions):
    assert_host_guidance(
        host_instructions,
        "calculate",
        r"\b(?:work|do|perform)\b[^.!?]*\barithmetic\b",
        r"\b(?:write|show|record)\b[^.!?]*## Calculations\b",
    )


def test_ak_51_read_pages_falls_back_to_named_files(host_instructions):
    assert_host_guidance(host_instructions, "read_pages", READ_NAMED_FILES)


def test_ak_52_web_search_falls_back_to_recording_a_gap(host_instructions):
    assert_host_guidance(
        host_instructions,
        "web_search",
        r"\bno (?:open[- ]?)?web (?:lookup|access|search)\b"
        r"|\bweb (?:lookup|access|search)\b[^.!?]*\b(?:off|disabled|unavailable|not available)\b",
        r"\b(?:record|state|report)\b[^.!?]*\bgaps?\b",
    )


def test_ak_53_additional_tools_fall_back_to_recording_a_gap(
    additional_host_tool, all_host_instructions
):
    assert_host_guidance(
        all_host_instructions,
        additional_host_tool,
        r"\bno (?:[\w-]+ ){0,3}(?:lookup|access|search)\b"
        r"|\b(?:lookup|access|search)\b[^.!?]*\b(?:off|disabled|unavailable|not available)\b",
        r"\b(?:record|state|report)\b[^.!?]*\bgaps?\b",
        r"\blive (?:runs?|mode)\b",
    )


def test_ak_53_tool_like_names_are_registered(host_instructions):
    # Match explicit calls, tool labels and search lists, since prompts also name data fields.
    tool_name = r"[a-z](?:[a-z0-9_]*[a-z0-9])?"
    call = re.compile(rf"\bcall\s+`({tool_name})`|`({tool_name})`\s+tools?\b", re.IGNORECASE)
    search_list = re.compile(
        rf"\bsearch\s*\((`{tool_name}`(?:,\s*`{tool_name}`)+)\)", re.IGNORECASE
    )
    for module, prompt in host_instructions.items():
        names = {name for pair in call.findall(prompt) for name in pair if name}
        names.update(
            name
            for listing in search_list.findall(prompt)
            for name in re.findall(tool_name, listing, re.IGNORECASE)
        )
        assert names <= REGISTERED_TOOL_NAMES, f"{module}: {sorted(names - REGISTERED_TOOL_NAMES)}"


@pytest.mark.parametrize(
    ("pathway", "missing_tool"),
    [
        *((pathway, None) for pathway in PATHWAYS),
        ("deep_credit_assessment", "calculate"),
        ("deep_credit_assessment", "list_sources"),
    ],
    ids=[*PATHWAYS, "missing-calculate-guidance", "missing-list-sources-guidance"],
)
def test_ak_s1a_1_prepare_admits_pathways_and_validates_tool_guidance(
    tmp_path, monkeypatch, pathway, missing_tool
):
    context = context_file(tmp_path, pathway)
    sources = issuer_folder(tmp_path)
    out = tmp_path / "out"
    if missing_tool:
        # CP-1 and its CP-0 prerequisite take the normal host instruction path on the base.
        if missing_tool == "list_sources":
            method_text = cpos_launch.method_text

            def method_with_tool(*args, **kwargs):
                text = method_text(*args, **kwargs)
                return text + "\nUse `list_sources` to list the available sources.\n"

            monkeypatch.setattr(cpos_launch, "method_text", method_with_tool)
        reading = re.sub(rf"\b{missing_tool}\b", "", cpos_launch_host.HOST_READING)
        monkeypatch.setattr(cpos_launch_host, "HOST_READING", reading)
        with pytest.raises(ValueError, match=missing_tool):
            prepare(context, sources, out, config="host", cap=None, modules=("CP-1",), prior="none")
        assert not out.exists()
    else:
        prepared = prepare(context, sources, out, config="host", cap=None, prior="none")
        assert prepared.ordered == PATHWAY_MODULES[pathway]
        assert tuple(prepared.plan.instructions) == PATHWAY_MODULES[pathway]
        for module, spec in prepared.plan.instructions.items():
            assert cpos_launch_host.HOST_READING in (out / spec.path).read_text(), module
