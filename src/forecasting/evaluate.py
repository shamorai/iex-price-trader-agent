"""Evaluation metrics for probabilistic and point electricity price forecasts."""

import numpy as np


def pinball_loss(y_true: np.ndarray, y_pred: np.ndarray, quantile: float) -> float:
    """Compute pinball (quantile) loss for a given quantile alpha in (0, 1)."""
    diff = y_true - y_pred
    return float(np.mean(np.maximum(quantile * diff, (quantile - 1.0) * diff)))


def compute_metrics(
    y_true: np.ndarray,
    p10: np.ndarray,
    p50: np.ndarray,
    p90: np.ndarray,
) -> dict[str, float]:
    """Return point, probabilistic, and calibration metrics."""
    y_true = np.asarray(y_true, dtype=float)
    p10 = np.asarray(p10, dtype=float)
    p50 = np.asarray(p50, dtype=float)
    p90 = np.asarray(p90, dtype=float)

    mae = float(np.mean(np.abs(y_true - p50)))
    rmse = float(np.sqrt(np.mean((y_true - p50) ** 2)))
    eps = 1e-6
    mape = float(np.mean(np.abs((y_true - p50) / np.maximum(np.abs(y_true), eps))) * 100.0)

    pb10 = pinball_loss(y_true, p10, 0.10)
    pb50 = pinball_loss(y_true, p50, 0.50)
    pb90 = pinball_loss(y_true, p90, 0.90)

    # Ideal P10-P90 interval should cover ~80% of actuals
    coverage_80 = float(np.mean((y_true >= p10) & (y_true <= p90)) * 100.0)
    avg_spread = float(np.mean(p90 - p10))

    return {
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "mape_pct": round(mape, 2),
        "pinball_p10": round(pb10, 2),
        "pinball_p50": round(pb50, 2),
        "pinball_p90": round(pb90, 2),
        "avg_pinball": round((pb10 + pb50 + pb90) / 3.0, 2),
        "coverage_80_pct": round(coverage_80, 2),
        "avg_spread_inr": round(avg_spread, 2),
    }