"""Pydantic v2 API contracts for IEX Electricity Price Forecasting & Trader Agent."""

from typing import Literal, List, Optional
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    model_loaded: bool
    model_version: str


class ForecastBlock(BaseModel):
    timestamp: str
    block: int
    p10_inr_mwh: float
    p50_inr_mwh: float
    p90_inr_mwh: float
    actual_mcp_inr_mwh: Optional[float] = None


class TradeRequest(BaseModel):
    timestamp: str = Field(..., examples=["2026-12-27 19:00"])
    block: int = Field(..., ge=1, le=96)
    p10_inr_mwh: float = Field(..., ge=0, le=10000)
    p50_inr_mwh: float = Field(..., ge=0, le=10000)
    p90_inr_mwh: float = Field(..., ge=0, le=10000)
    reference_price_inr_mwh: float = Field(..., ge=0, le=10000)
    requested_volume_mwh: float = Field(default=25.0, gt=0)


class TradeResponse(BaseModel):
    request_id: str
    latency_ms: float
    volatility_regime: Literal["LOW", "MODERATE", "HIGH_SPIKE_RISK"]
    spread_inr_mwh: float
    proposed_action: Literal["BUY", "SELL", "HOLD"]
    final_action: Literal["BUY", "SELL", "HOLD"]
    approved_volume_mwh: float
    proposed_limit_price_inr_mwh: float
    approved_exposure_inr: float
    risk_passed: bool
    risk_flags: List[str]
    reasoning: str
    reasoning_source: str
    trace: List[str]