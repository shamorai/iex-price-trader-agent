"""LangGraph state schema for the IEX Day-Ahead Trader Agent."""

from typing import TypedDict, Literal, List


class TraderState(TypedDict, total=False):
    # Input context
    timestamp: str
    block: int
    p10_inr_mwh: float
    p50_inr_mwh: float
    p90_inr_mwh: float
    reference_price_inr_mwh: float  # Current expected / bilateral benchmark price
    requested_volume_mwh: float

    # Computed analytics
    spread_inr_mwh: float
    upside_potential_inr_mwh: float
    downside_risk_inr_mwh: float
    volatility_regime: Literal["LOW", "MODERATE", "HIGH_SPIKE_RISK"]

    # Proposed action (LLM or deterministic policy)
    proposed_action: Literal["BUY", "SELL", "HOLD"]
    proposed_volume_mwh: float
    proposed_limit_price_inr_mwh: float
    reasoning: str
    reasoning_source: str  # "groq_llm" or "deterministic_policy"

    # Deterministic risk guardrail output
    risk_passed: bool
    risk_flags: List[str]
    final_action: Literal["BUY", "SELL", "HOLD"]
    approved_volume_mwh: float
    approved_exposure_inr: float

    # Audit trail
    trace: List[str]