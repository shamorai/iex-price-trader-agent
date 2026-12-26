"""Production FastAPI service for IEX DAM forecasting and agentic trading."""

import json
import time
import uuid
from contextlib import asynccontextmanager

import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query

from src.agent.graph import trader_agent
from src.api.schemas import ForecastBlock, HealthResponse, TradeRequest, TradeResponse
from src.config import settings
from src.data.features import FEATURE_COLS, TARGET_COL
from src.forecasting.train import METRICS_PATH, MODEL_PATH, enforce_monotonic_quantiles

STATE = {"artifact": None, "metrics": None}


@asynccontextmanager
async def lifespan(app: FastAPI):
    if MODEL_PATH.exists():
        STATE["artifact"] = joblib.load(MODEL_PATH)
    if METRICS_PATH.exists():
        STATE["metrics"] = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    yield
    STATE.clear()


app = FastAPI(
    title="IEX Electricity Price Forecasting & Trader Agent API",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health", response_model=HealthResponse)
def health_check():
    loaded = STATE.get("artifact") is not None
    version = STATE["artifact"]["version"] if loaded else "none"
    return HealthResponse(
        status="ok" if loaded else "degraded",
        model_loaded=loaded,
        model_version=version,
    )


@app.get("/metrics")
def get_metrics():
    if not STATE.get("metrics"):
        raise HTTPException(status_code=404, detail="Metrics not found. Run training first.")
    return STATE["metrics"]


@app.get("/forecast/latest", response_model=list[ForecastBlock])
def get_latest_forecast(blocks: int = Query(default=96, ge=1, le=672)):
    if not STATE.get("artifact"):
        raise HTTPException(status_code=503, detail="Model artifact not loaded.")

    df = pd.read_parquet(settings.FEATURES_PATH).sort_values("timestamp").tail(blocks)
    X = df[FEATURE_COLS]
    models = STATE["artifact"]["models"]

    p10 = np.clip(models["p10"].predict(X), settings.PRICE_FLOOR_INR_MWH, settings.PRICE_CAP_INR_MWH)
    p50 = np.clip(models["p50"].predict(X), settings.PRICE_FLOOR_INR_MWH, settings.PRICE_CAP_INR_MWH)
    p90 = np.clip(models["p90"].predict(X), settings.PRICE_FLOOR_INR_MWH, settings.PRICE_CAP_INR_MWH)
    p10, p50, p90 = enforce_monotonic_quantiles(p10, p50, p90)

    out = []
    for i, (_, row) in enumerate(df.iterrows()):
        out.append(
            ForecastBlock(
                timestamp=str(row["timestamp"]),
                block=int(row["block"]),
                p10_inr_mwh=round(float(p10[i]), 2),
                p50_inr_mwh=round(float(p50[i]), 2),
                p90_inr_mwh=round(float(p90[i]), 2),
                actual_mcp_inr_mwh=round(float(row[TARGET_COL]), 2),
            )
        )
    return out


@app.post("/trade/simulate", response_model=TradeResponse)
def simulate_trade(req: TradeRequest):
    t0 = time.perf_counter()
    req_id = str(uuid.uuid4())[:8]

    result = trader_agent.invoke(req.model_dump())
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return TradeResponse(
        request_id=req_id,
        latency_ms=latency_ms,
        volatility_regime=result["volatility_regime"],
        spread_inr_mwh=result["spread_inr_mwh"],
        proposed_action=result["proposed_action"],
        final_action=result["final_action"],
        approved_volume_mwh=result["approved_volume_mwh"],
        proposed_limit_price_inr_mwh=result["proposed_limit_price_inr_mwh"],
        approved_exposure_inr=result["approved_exposure_inr"],
        risk_passed=result["risk_passed"],
        risk_flags=result["risk_flags"],
        reasoning=result["reasoning"],
        reasoning_source=result["reasoning_source"],
        trace=result["trace"],
    )