"""ENGINE-R-002: characterization of `cp1_workflow._validate_stage` (every return, call order).

The collaborators (contract parsers and the stage validators) are replaced by recorders so the
test pins only the function's own dispatch: which retained text each step reads, the order of the
checks and the exact `StepValidation` it returns.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from deploy_vii import cp1_workflow as cp1
from deploy_vii.readiness import shape_issues

STEPS = ("source_context", "financials", "narrative", "readiness")


class Doc:
    def __init__(self, tag: str, **fields: Any) -> None:
        self.tag = tag
        self.__dict__.update(fields)

    def __repr__(self) -> str:
        return self.tag


def _bad() -> ValidationError:
    try:
        TypeAdapter(int).validate_json('"x"')
    except ValidationError as error:
        return error
    raise AssertionError


def _parser(kind: str, make):
    class Fake:
        @classmethod
        def model_validate_json(cls, text: str) -> Any:
            if text.startswith("BAD"):
                raise _bad()
            return make(text)

    Fake.__name__ = kind
    return Fake


class _Env:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.log: list[tuple[Any, ...]] = []
        self.issues: dict[str, tuple[str, ...]] = {}
        self.kpis: Any = object()
        self.source_status = "ready"
        patch = monkeypatch.setattr

        class Report:
            status = "ready"

            def model_dump_json(report) -> str:
                return "source-report"

        def report() -> Any:
            out = Report()
            out.status = self.source_status
            return out

        patch(cp1, "SourceContextReview", _parser("S", lambda t: Doc(f"context<{t}>")))
        patch(
            cp1,
            "FinancialSubmission",
            _parser("F", lambda t: self._financial(json.loads(t))),
        )
        patch(cp1, "NarrativeReview", _parser("N", lambda t: Doc(f"narrative<{t}>")))
        patch(cp1, "DownstreamReview", _parser("R", lambda t: Doc(f"readiness<{t}>")))
        patch(
            cp1,
            "DownstreamInputs",
            _parser("D", lambda t: Doc(f"prior<{t}>")),
        )
        patch(cp1, "FinancialStage", self._stage_class())
        patch(cp1, "validate_source_context", self._rec("vsc", "source", lambda: ()))
        patch(cp1, "source_context", self._rec("sc", None, report))
        patch(cp1, "validate_financial_context", self._rec("vfc", "financial", lambda: ("f1", "x")))
        patch(cp1, "validate_definition_review", self._rec("vdr", "definition", lambda: ("x", "d")))
        patch(cp1, "narrative_inputs", self._rec("ni", None, self._inputs))
        patch(cp1, "model_report", self._rec("mr", None, lambda: Doc("model-report")))
        patch(cp1, "validate_narrative_review", self._rec("vnr", "narrative", lambda: ()))
        patch(cp1, "downstream_inputs", self._rec("di", None, lambda: Doc("downstream-inputs")))
        patch(cp1, "validate_downstream_review", self._rec("vdw", "readiness", lambda: ()))
        patch(
            cp1,
            "canonical_downstream_readiness",
            self._rec("cdr", None, lambda: Doc("result")),
        )
        patch(cp1, "consumer_entries", lambda pack: ("CP-2",))
        Doc.model_dump_json = lambda doc: f"json:{doc.tag}"  # type: ignore[attr-defined]

    def _inputs(self) -> Any:
        return Doc(
            "narrative-inputs",
            ledger=Doc("ledger", kpis=self.kpis, calculation_issues=("calc",)),
        )

    def _financial(self, data: dict[str, Any]) -> Any:
        return Doc(
            "financial-submission",
            context_step_sha256=data["bind"],
            financial=Doc("financial"),
            definition=Doc("definition", book_id="book"),
            binding=Doc("binding"),
            quarter_ids=data.get("quarters"),
        )

    def _stage_class(self) -> Any:
        log = self.log

        class Stage:
            def __init__(stage, **fields: Any) -> None:
                stage.fields = fields

            def model_dump_json(stage) -> str:
                return "stage:" + repr(sorted((k, repr(v)) for k, v in stage.fields.items()))

            @classmethod
            def model_validate_json(cls, text: str) -> Any:
                log.append(("stage-read", text))
                return Doc("stage", narrative_inputs=Doc("stage-inputs"))

        return Stage

    def _rec(self, name: str, key: str | None, default):
        def call(*args: Any, **kwargs: Any) -> Any:
            self.log.append((name, tuple(repr(a) for a in args), kwargs))
            if key is not None and key in self.issues:
                return self.issues[key]
            return default()

        return call


def _attempt(upto: str, *, no_output: str | None = None) -> tuple[Any, Any, Any]:
    index = STEPS.index(upto)
    steps = [
        SimpleNamespace(
            step_id=step,
            payload_sha256=f"p{i}",
            output_sha256=None if step == no_output else f"o{i}",
            content_hash=lambda i=i: f"H{i}",
        )
        for i, step in enumerate(STEPS[: index + 1])
    ]
    payloads = {
        "p0": "src-text",
        "p1": json.dumps({"bind": "H0", "quarters": ["q1"]}),
        "p2": "narr-text",
        "p3": "ready-text",
    }
    outputs = {"o1": "stage-output", "o2": "downstream-output"}

    def payload(sha: str) -> str:
        log_read.append(("payload", sha))
        return payloads[sha]

    def step_output(sha: str) -> str:
        log_read.append(("output", sha))
        return outputs[sha]

    log_read: list[tuple[str, str]] = []
    store = SimpleNamespace(payload=payload, step_output=step_output, reads=log_read)
    return store, "PACK", SimpleNamespace(steps=tuple(steps))


def _run(env: _Env, upto: str, **kwargs: Any) -> Any:
    store, pack, attempt = _attempt(upto, **kwargs)
    result = cp1._validate_stage(store, pack, attempt)
    return result, store.reads


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> _Env:
    return _Env(monkeypatch)


def _names(env: _Env) -> list[str]:
    return [entry[0] for entry in env.log]


def test_source_context_issues_return_before_the_report(env):
    env.issues["source"] = ("source issue",)
    result, reads = _run(env, "source_context")
    assert (result.output, result.issues) == (None, ("source issue",))
    assert reads == [("payload", "p0")]
    assert _names(env) == ["vsc"]
    assert env.log[0][1] == ("'PACK'", "context<src-text>")


def test_source_context_output_without_issues(env):
    result, _ = _run(env, "source_context")
    assert (result.output, result.issues) == ("source-report", ())
    assert _names(env) == ["vsc", "sc"]


def test_source_context_blocked_report_carries_the_gate_issue(env):
    env.source_status = "blocked"
    result, _ = _run(env, "source_context")
    assert (result.output, result.issues) == (
        "source-report",
        ("CP-1 source gate blocked: no usable assessed financial source",),
    )


def test_source_context_shape_error(env):
    store, pack, attempt = _attempt("source_context")
    store.payload = lambda sha: "BAD"
    result = cp1._validate_stage(store, pack, attempt)
    assert (result.output, result.issues) == (None, shape_issues(_bad()))
    assert _names(env) == []


def test_later_step_context_shape_error_reads_the_first_step(env):
    store, pack, attempt = _attempt("financials")
    store.payload = lambda sha: "BAD" if sha == "p0" else "{}"
    result = cp1._validate_stage(store, pack, attempt)
    assert (result.output, result.issues) == (None, shape_issues(_bad()))


def test_financial_submission_shape_error(env):
    store, pack, attempt = _attempt("financials")
    store.payload = lambda sha: "ctx" if sha == "p0" else "BAD"
    result = cp1._validate_stage(store, pack, attempt)
    assert (result.output, result.issues) == (None, shape_issues(_bad()))


def test_financials_unbound_source_step(env):
    store, pack, attempt = _attempt("financials")
    attempt.steps[0].content_hash = lambda: "other"
    result = cp1._validate_stage(store, pack, attempt)
    assert (result.output, result.issues) == (
        None,
        ("Financial extraction does not bind the retained source step",),
    )
    assert _names(env) == []


def test_financials_issues_are_deduplicated_in_order(env):
    result, reads = _run(env, "financials")
    assert (result.output, result.issues) == (None, ("f1", "x", "d"))
    assert reads == [("payload", "p0"), ("payload", "p1")]
    assert _names(env) == ["vfc", "vdr"]
    assert env.log[0][1] == ("'PACK'", "context<src-text>", "financial", "binding")
    assert env.log[1][1] == ("'PACK'", "financial", "definition")


def test_financials_output_with_a_model(env):
    env.issues["financial"] = ()
    env.issues["definition"] = ()
    result, _ = _run(env, "financials")
    assert result.issues == ()
    assert _names(env) == ["vfc", "vdr", "ni", "mr"]
    assert env.log[2][1] == (
        "'PACK'",
        "context<src-text>",
        "financial",
        "definition",
        "binding",
    )
    assert env.log[3][1] == ("'PACK'", "financial", "'book'")
    assert result.output == (
        "stage:[('model', 'model-report'), ('model_issues', \"('calc',)\"), "
        "('narrative_inputs', 'narrative-inputs')]"
    )


def test_financials_output_without_kpis_has_no_model(env):
    env.issues["financial"] = ()
    env.issues["definition"] = ()
    env.kpis = None
    result, _ = _run(env, "financials")
    assert _names(env) == ["vfc", "vdr", "ni"]
    assert result.output == (
        "stage:[('model', 'None'), ('model_issues', \"('calc',)\"), "
        "('narrative_inputs', 'narrative-inputs')]"
    )


def test_narrative_without_a_retained_stage_output_raises(env):
    with pytest.raises(ValueError, match="Step financials retains no output"):
        _run(env, "narrative", no_output="financials")


def test_narrative_shape_error(env):
    store, pack, attempt = _attempt("narrative")
    original = store.payload
    store.payload = lambda sha: "BAD" if sha == "p2" else original(sha)
    result = cp1._validate_stage(store, pack, attempt)
    assert (result.output, result.issues) == (None, shape_issues(_bad()))
    assert ("stage-read", "stage-output") in env.log


def test_narrative_issues(env):
    env.issues["narrative"] = ("n1",)
    result, reads = _run(env, "narrative")
    assert (result.output, result.issues) == (None, ("n1",))
    assert reads == [("payload", "p0"), ("payload", "p1"), ("output", "o1"), ("payload", "p2")]
    assert env.log[-1][0] == "vnr"
    assert env.log[-1][1] == ("stage-inputs", "narrative<narr-text>")


def test_narrative_output(env):
    result, _ = _run(env, "narrative")
    assert (result.output, result.issues) == ("json:downstream-inputs", ())
    assert env.log[-1][0] == "di"
    assert env.log[-1][1] == (
        "'PACK'",
        "context<src-text>",
        "financial",
        "definition",
        "binding",
        "narrative<narr-text>",
        "('CP-2',)",
    )
    assert env.log[-1][2] == {"quarter_ids": ["q1"]}


def test_readiness_issues(env):
    env.issues["readiness"] = ("r1",)
    result, reads = _run(env, "readiness")
    assert (result.output, result.issues) == (None, ("r1",))
    assert reads[-2:] == [("payload", "p3"), ("output", "o2")] or ("output", "o2") in reads
    assert env.log[-1][0] == "vdw"
    assert env.log[-1][1] == ("prior<downstream-output>", "readiness<ready-text>")


def test_readiness_output(env):
    result, reads = _run(env, "readiness")
    assert (result.output, result.issues) == ("json:result", ())
    assert reads == [
        ("payload", "p0"),
        ("payload", "p1"),
        ("output", "o1"),
        ("payload", "p2"),
        ("payload", "p3"),
        ("output", "o2"),
    ]
    assert env.log[-1][0] == "cdr"
    assert env.log[-1][1] == (
        "'PACK'",
        "context<src-text>",
        "financial",
        "definition",
        "binding",
        "narrative<narr-text>",
        "('CP-2',)",
        "readiness<ready-text>",
    )
    assert env.log[-1][2] == {"quarter_ids": ["q1"]}
