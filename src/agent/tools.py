"""Deterministic risk guardrails and market simulation utilities."""

from src.config import settings


def evaluate_risk_guardrails(
    action: str,
    volume_mwh: float,
    limit_price_inr_mwh: float,
    spread_inr_mwh: float,
    p90_inr_mwh: float,
) -> dict:
    """Enforce hard, non-LLM risk limits before any bid can be approved."""
    flags: list[str] = []
    approved_volume = max(0.0, float(volume_mwh))
    final_action = action

    # Rule 1: Volume cap
    if approved_volume > settings.MAX_BID_VOLUME_MWH:
        flags.append(
            f"VOLUME_CAPPED: Requested {approved_volume:.1f} MWh exceeded max {settings.MAX_BID_VOLUME_MWH:.1f} MWh"
        )
        approved_volume = settings.MAX_BID_VOLUME_MWH

    # Rule 2: CERC regulatory price cap check
    if limit_price_inr_mwh > settings.PRICE_CAP_INR_MWH:
        flags.append("PRICE_CAP_VIOLATION: Limit price exceeds CERC cap ₹10,000/MWh")
        limit_price_inr_mwh = settings.PRICE_CAP_INR_MWH

    # Rule 3: Exposure cap (Worst-case using P90 for BUY)
    ref_risk_price = max(limit_price_inr_mwh, p90_inr_mwh) if final_action == "BUY" else limit_price_inr_mwh
    exposure_inr = approved_volume * ref_risk_price
    if final_action != "HOLD" and exposure_inr > settings.MAX_DAILY_EXPOSURE_INR:
        max_safe_vol = settings.MAX_DAILY_EXPOSURE_INR / max(ref_risk_price, 1.0)
        flags.append(
            f"EXPOSURE_CAPPED: Exposure ₹{exposure_inr:,.0f} exceeded ₹{settings.MAX_DAILY_EXPOSURE_INR:,.0f}; scaled volume to {max_safe_vol:.1f} MWh"
        )
        approved_volume = round(max_safe_vol, 2)
        exposure_inr = approved_volume * ref_risk_price

    # Rule 4: Minimum uncertainty/spread filter
    if final_action != "HOLD" and spread_inr_mwh < settings.MIN_SPREAD_THRESHOLD_INR:
        flags.append(
            f"LOW_EDGE_HOLD: Spread ₹{spread_inr_mwh:.0f} below min threshold ₹{settings.MIN_SPREAD_THRESHOLD_INR:.0f}"
        )
        final_action = "HOLD"
        approved_volume = 0.0
        exposure_inr = 0.0

    # If zero volume left, force HOLD
    if approved_volume <= 0.0 and final_action != "HOLD":
        final_action = "HOLD"
        exposure_inr = 0.0

    return {
        "risk_passed": len(flags) == 0,
        "risk_flags": flags,
        "final_action": final_action,
        "approved_volume_mwh": round(approved_volume, 2),
        "approved_exposure_inr": round(exposure_inr, 2),
    }


def simulate_block_pnl(
    action: str,
    volume_mwh: float,
    limit_price_inr_mwh: float,
    actual_mcp_inr_mwh: float,
) -> float:
    """Compute realized PnL (INR) against actual IEX clearing price."""
    if action == "HOLD" or volume_mwh <= 0:
        return 0.0
    if action == "BUY":
        # Gain when actual market clears higher than our entry benchmark
        return round((actual_mcp_inr_mwh - limit_price_inr_mwh) * volume_mwh, 2)
    if action == "SELL":
        # Gain when we lock in a sell price higher than actual clearing price
        return round((limit_price_inr_mwh - actual_mcp_inr_mwh) * volume_mwh, 2)
    return 0.0