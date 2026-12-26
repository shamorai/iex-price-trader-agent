"""Train LightGBM Quantile models (P10, P50, P90) with walk-forward CV."""

import json
from datetime import datetime, timezone
import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.model_selection import TimeSeriesSplit

from src.config import settings
from src.data.features import FEATURE_COLS, TARGET_COL
from src.forecasting.evaluate import compute_metrics

QUANTILES = {"p10": 0.10, "p50": 0.50, "p90": 0.90}
MODEL_PATH = settings.ARTIFACTS_DIR / "iex_quantile_models.joblib"
METRICS_PATH = settings.ARTIFACTS_DIR / "metrics.json"


def _build_lgb_regressor(alpha: float, seed: int = 42) -> lgb.LGBMRegressor:
    return lgb.LGBMRegressor(
        objective="quantile",
        alpha=alpha,
        n_estimators=450,
        learning_rate=0.05,
        num_leaves=31,
        subsample_for_bin=20000,
        colsample_bytree=0.85,
        subsample=0.85,
        min_child_samples=40,
        random_state=seed,
        n_jobs=-1,
        verbose=-1,
    )


def enforce_monotonic_quantiles(
    p10: np.ndarray, p50: np.ndarray, p90: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Prevent quantile crossing: guarantee p10 <= p50 <= p90."""
    stacked = np.sort(np.vstack([p10, p50, p90]), axis=0)
    return stacked[0], stacked[1], stacked[2]


def train_and_evaluate() -> dict:
    df = pd.read_parquet(settings.FEATURES_PATH).sort_values("timestamp").reset_index(drop=True)
    X = df[FEATURE_COLS]
    y = df[TARGET_COL].to_numpy()

    # Hold out final 14 days (1,344 blocks) as strict out-of-sample test set
    test_blocks = 14 * settings.BLOCKS_PER_DAY
    X_train_full, X_test = X.iloc[:-test_blocks], X.iloc[-test_blocks:]
    y_train_full, y_test = y[:-test_blocks], y[-test_blocks:]

    # 3-fold Walk-Forward TimeSeriesSplit check on training history
    tscv = TimeSeriesSplit(n_splits=3, test_size=7 * settings.BLOCKS_PER_DAY)
    cv_scores = []
    for fold, (tr_idx, val_idx) in enumerate(tscv.split(X_train_full), start=1):
        preds = {}
        for name, alpha in QUANTILES.items():
            model = _build_lgb_regressor(alpha, seed=42 + fold)
            model.fit(X_train_full.iloc[tr_idx], y_train_full[tr_idx])
            preds[name] = np.clip(
                model.predict(X_train_full.iloc[val_idx]),
                settings.PRICE_FLOOR_INR_MWH,
                settings.PRICE_CAP_INR_MWH,
            )
        p10, p50, p90 = enforce_monotonic_quantiles(preds["p10"], preds["p50"], preds["p90"])
        fold_m = compute_metrics(y_train_full[val_idx], p10, p50, p90)
        cv_scores.append(fold_m)
        print(f"[cv] Fold {fold} | MAE: {fold_m['mae']} | RMSE: {fold_m['rmse']} | Cov80: {fold_m['coverage_80_pct']}%")

    # Fit final production quantile models on full train window
    models = {}
    test_preds = {}
    for name, alpha in QUANTILES.items():
        model = _build_lgb_regressor(alpha, seed=42)
        model.fit(X_train_full, y_train_full)
        models[name] = model
        test_preds[name] = np.clip(
            model.predict(X_test),
            settings.PRICE_FLOOR_INR_MWH,
            settings.PRICE_CAP_INR_MWH,
        )

    p10_test, p50_test, p90_test = enforce_monotonic_quantiles(
        test_preds["p10"], test_preds["p50"], test_preds["p90"]
    )
    test_metrics = compute_metrics(y_test, p10_test, p50_test, p90_test)

    # Naive baseline comparison: yesterday's same block (mcp_lag_96)
    naive_pred = X_test["mcp_lag_96"].to_numpy()
    naive_mae = round(float(np.mean(np.abs(y_test - naive_pred))), 2)
    naive_rmse = round(float(np.sqrt(np.mean((y_test - naive_pred) ** 2))), 2)
    mae_improvement_pct = round(((naive_mae - test_metrics["mae"]) / naive_mae) * 100.0, 2)

    artifact = {
        "models": models,
        "feature_cols": FEATURE_COLS,
        "quantiles": QUANTILES,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "version": "1.0.0",
    }
    joblib.dump(artifact, MODEL_PATH)

    summary = {
        "version": "1.0.0",
        "trained_at": artifact["trained_at"],
        "train_rows": len(X_train_full),
        "test_rows": len(X_test),
        "test_metrics": test_metrics,
        "baseline_naive_lag96": {"mae": naive_mae, "rmse": naive_rmse},
        "mae_improvement_over_naive_pct": mae_improvement_pct,
        "cv_folds": cv_scores,
    }
    METRICS_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n[train] === Out-of-Sample Test (Final 14 Days) ===")
    print(f"  LightGBM P50 MAE : ₹{test_metrics['mae']}/MWh (vs Naive Lag-96: ₹{naive_mae}/MWh -> {mae_improvement_pct}% better)")
    print(f"  LightGBM P50 RMSE: ₹{test_metrics['rmse']}/MWh (vs Naive Lag-96: ₹{naive_rmse}/MWh)")
    print(f"  Avg Pinball Loss : {test_metrics['avg_pinball']}")
    print(f"  P10-P90 Coverage : {test_metrics['coverage_80_pct']}% (target ~80%)")
    print(f"[train] Saved models  -> {MODEL_PATH}")
    print(f"[train] Saved metrics -> {METRICS_PATH}")
    return summary


if __name__ == "__main__":
    train_and_evaluate()