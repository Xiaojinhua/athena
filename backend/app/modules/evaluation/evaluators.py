"""Deterministic rule evaluators and LLM-as-a-Judge evaluator."""

import json
from dataclasses import dataclass, field
from typing import Any

from app.modules.runtime.model_gateway import ModelGateway, ModelTarget


@dataclass(slots=True)
class EvalContext:
    """Inputs and actual execution output passed to each evaluator."""

    user_input: str
    expected_output: str | None
    expected_tools: list[str]
    actual_output: str
    invoked_tools: list[str]
    latency_ms: int
    error: str | None = None


@dataclass(slots=True)
class EvalScore:
    """Normalized 0.0..1.0 score with pass/fail flag and explanation."""

    score: float
    passed: bool
    reason: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": round(self.score, 4),
            "passed": self.passed,
            "reason": self.reason,
            **({"details": self.details} if self.details else {}),
        }


async def evaluate_rule(
    eval_type: str,
    params: dict[str, Any],
    ctx: EvalContext,
    model_gateway: ModelGateway | None = None,
    judge_targets: list[ModelTarget] | None = None,
) -> EvalScore:
    """Dispatch a configured evaluator by type."""
    if ctx.error:
        return EvalScore(score=0.0, passed=False, reason=f"Execution failed: {ctx.error}")

    if eval_type == "exact_match":
        expected = (ctx.expected_output or "").strip()
        actual = ctx.actual_output.strip()
        ok = bool(expected) and actual == expected
        return EvalScore(score=1.0 if ok else 0.0, passed=ok)

    if eval_type == "contains":
        needle = str(params.get("substring") or ctx.expected_output or "").strip()
        if not needle:
            return EvalScore(score=1.0, passed=True, reason="No expected substring configured.")
        ok = needle.lower() in ctx.actual_output.lower()
        return EvalScore(
            score=1.0 if ok else 0.0,
            passed=ok,
            reason="" if ok else f"Expected output to contain '{needle}'",
        )

    if eval_type == "json_valid":
        try:
            json.loads(ctx.actual_output)
            return EvalScore(score=1.0, passed=True)
        except json.JSONDecodeError as exc:
            return EvalScore(score=0.0, passed=False, reason=f"Invalid JSON: {exc}")

    if eval_type == "tool_hit":
        expected_set = set(ctx.expected_tools)
        if not expected_set:
            return EvalScore(score=1.0, passed=True, reason="No expected tools specified.")
        invoked_set = set(ctx.invoked_tools)
        hits = expected_set & invoked_set
        ratio = len(hits) / len(expected_set)
        return EvalScore(
            score=ratio,
            passed=ratio == 1.0,
            details={"expected": sorted(expected_set), "invoked": sorted(invoked_set)},
        )

    if eval_type == "latency_lt_ms":
        threshold = int(params.get("max_ms", 5000))
        ok = ctx.latency_ms <= threshold
        return EvalScore(
            score=1.0 if ok else 0.0,
            passed=ok,
            reason=f"latency={ctx.latency_ms}ms (threshold={threshold}ms)",
        )

    if eval_type == "llm_judge":
        return await _run_llm_judge(params, ctx, model_gateway, judge_targets)

    return EvalScore(score=0.0, passed=False, reason=f"Unknown evaluator type: {eval_type}")


async def _run_llm_judge(
    params: dict[str, Any],
    ctx: EvalContext,
    model_gateway: ModelGateway | None,
    judge_targets: list[ModelTarget] | None,
) -> EvalScore:
    if model_gateway is None or not judge_targets:
        return EvalScore(score=0.0, passed=False, reason="LLM judge model target not available.")

    rubric = str(
        params.get("rubric")
        or "Score how accurately and helpfully the actual output answers the user input."
    )
    pass_threshold = float(params.get("pass_threshold", 0.7))
    judge_prompt = (
        "You are an impartial AI evaluator. Return ONLY valid JSON with keys "
        '`{"score": <float 0.0 to 1.0>, "reason": "<short explanation>"}`.\n'
        f"Rubric: {rubric}\n"
        f"User Input: {ctx.user_input}\n"
        f"Expected Output: {ctx.expected_output or 'N/A'}\n"
        f"Actual Output: {ctx.actual_output}"
    )

    parts: list[str] = []
    async for chunk in model_gateway.stream_chat(
        targets=judge_targets,
        messages=[{"role": "user", "content": judge_prompt}],
        temperature=0.0,
        max_tokens=256,
    ):
        if chunk.delta_text:
            parts.append(chunk.delta_text)

    raw = "".join(parts).strip()
    try:
        parsed = json.loads(raw)
        score = max(0.0, min(1.0, float(parsed.get("score", 0.0))))
        reason = str(parsed.get("reason", ""))
        return EvalScore(score=score, passed=score >= pass_threshold, reason=reason)
    except (json.JSONDecodeError, ValueError, TypeError):
        return EvalScore(score=0.0, passed=False, reason=f"Unparseable judge response: {raw[:120]}")
