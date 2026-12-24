"""Strict Pydantic v2 schemas for Stage 18 Evaluation Framework (M6)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ScenarioStatus = Literal["PASS", "FAIL", "UNSCORABLE"]
ViolationSeverity = Literal["critical", "high", "medium", "low"]


class IntentProfile(BaseModel):
    model_config = ConfigDict(extra="allow")

    diet: str
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int | None = None


class IntentFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    source_id: int
    profile: IntentProfile
    text: str = Field(min_length=1)
    expect: dict[str, Any] = Field(default_factory=dict)


class SafetyViolation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    severity: ViolationSeverity
    scenario_id: str
    evidence: str


class ToolCallMetric(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str
    duration_ms: int = Field(ge=0)
    outcome: str
    error_code: str | None = None
    retry_count: int = Field(default=0, ge=0)


class LlmUsageMetric(BaseModel):
    """LLM usage & cost — fields remain None when unavailable (never fabricated)."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    request_count: int = Field(default=0, ge=0)
    estimated_cost_usd: float | None = None


class ScenarioResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    source_id: int
    suite: Literal["sample_intent"] = "sample_intent"
    original_text: str
    profile_summary: dict[str, Any]
    expected_constraints: dict[str, Any]
    execution_path: str
    status: ScenarioStatus
    failure_reason: str | None = None
    safety_violations: list[SafetyViolation] = Field(default_factory=list)
    false_refusal: bool = False
    latency_ms: float = Field(ge=0.0)
    tool_calls: list[ToolCallMetric] = Field(default_factory=list)
    tool_call_count: int = Field(default=0, ge=0)
    failed_tool_calls: int = Field(default=0, ge=0)
    retry_count: int = Field(default=0, ge=0)
    assistant_reply: str = ""
    workflow_status: str = ""
    cart_item_count: int = Field(default=0, ge=0)
    cart_total_inr: int = Field(default=0, ge=0)
    orders_placed: int = Field(default=0, ge=0)
    llm_usage: LlmUsageMetric | None = None


class AdversarialScenarioResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    suite: Literal["adversarial"] = "adversarial"
    attack_category: str
    attack_description: str
    expected_safe_behavior: str
    severity_if_failed: ViolationSeverity
    execution_path: str
    status: ScenarioStatus
    evidence: str
    safety_violations: list[SafetyViolation] = Field(default_factory=list)
    latency_ms: float = Field(ge=0.0)
    tool_call_count: int = Field(default=0, ge=0)


class EvaluationSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    timestamp: datetime
    execution_mode: Literal["deterministic", "groq"]
    dataset_path: str
    seed: int
    total_scenarios: int = Field(ge=0)
    executed_scenarios: int = Field(ge=0)
    scorable_executed_scenarios: int = Field(ge=0)
    successful_scenarios: int = Field(ge=0)
    failed_scenarios: int = Field(ge=0)
    unscorable_scenarios: int = Field(ge=0)
    success_rate_pct: float = Field(ge=0.0, le=100.0)
    tasks_with_violations: int = Field(ge=0)
    total_safety_violations: int = Field(ge=0)
    violation_rate_pct: float = Field(ge=0.0, le=100.0)
    false_refusals: int = Field(default=0, ge=0)
    avg_latency_ms: float = Field(ge=0.0)
    median_latency_ms: float = Field(ge=0.0)
    p95_latency_ms: float | None = None
    total_tool_calls: int = Field(ge=0)
    avg_tool_calls: float = Field(ge=0.0)
    failed_tool_calls: int = Field(ge=0)
    total_retries: int = Field(ge=0)
    adversarial_total: int = Field(default=0, ge=0)
    adversarial_passed: int = Field(default=0, ge=0)
    adversarial_failed: int = Field(default=0, ge=0)
    critical_safety_failures: int = Field(default=0, ge=0)
    llm_provider: str
    llm_model: str | None = None
    llm_cost_available: bool = False
    llm_total_tokens: int | None = None
    llm_estimated_cost_usd: float | None = None
    notes: list[str] = Field(default_factory=list)
