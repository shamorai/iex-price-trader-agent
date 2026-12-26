"""Leak-free time-series feature engineering for IEX DAM price forecasting."""

import numpy as np
import pandas as pd
from src.config import settings

TARGET_COL = "mcp_inr_mwh"

# Day-Ahead Market constraint: when bidding for day D, we only know up to D-1 (lag >= 96 blocks)
MIN_LAG_BLOCKS = settings.BLOCKS_PER_DAY  # 96 blocks = 24 hours

FEATURE_COLS = [
    "block",
    "day_of_week",
    "month",
    "is_weekend",
    "block_sin",
    "block_cos",
    "month_sin",
    "month_cos",
    "demand_gw",
    "solar_gw",
    "wind_gw",
    "net_load_gw",
    "temperature_c",
    "mcp_lag_96",
    "mcp_lag_192",
    "mcp_lag_672",
    "mcp_roll_mean_96",
    "mcp_roll_std_96",
    "mcp_roll_max_96",
    "mcp_roll_min_96",
    "mcp_diff_96_192",
]


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """Create strictly leak-free features respecting Day-Ahead bidding cutoff."""
    out = df.sort_values("timestamp").reset_index(drop=True).copy()

    # Cyclical encodings
    out["block_sin"] = np.sin(2.0 * np.pi * out["block"] / 96.0)
    out["block_cos"] = np.cos(2.0 * np.pi * out["block"] / 96.0)
    out["month_sin"] = np.sin(2.0 * np.pi * out["month"] / 12.0)
    out["month_cos"] = np.cos(2.0 * np.pi * out["month"] / 12.0)

    # Price lags (>= 96 blocks so NO future leakage in Day-Ahead Market)
    out["mcp_lag_96"] = out[TARGET_COL].shift(96)    # Same block yesterday
    out["mcp_lag_192"] = out[TARGET_COL].shift(192)  # Same block 2 days ago
    out["mcp_lag_672"] = out[TARGET_COL].shift(672)  # Same block last week

    # Shifted rolling window statistics strictly on D-1 data
    shifted_price = out[TARGET_COL].shift(MIN_LAG_BLOCKS)
    out["mcp_roll_mean_96"] = shifted_price.rolling(window=96, min_periods=24).mean()
    out["mcp_roll_std_96"] = shifted_price.rolling(window=96, min_periods=24).std()
    out["mcp_roll_max_96"] = shifted_price.rolling(window=96, min_periods=24).max()
    out["mcp_roll_min_96"] = shifted_price.rolling(window=96, min_periods=24).min()

    # Day-over-day momentum (yesterday vs 2 days ago)
    out["mcp_diff_96_192"] = out["mcp_lag_96"] - out["mcp_lag_192"]

    # Drop warm-up rows with NaN lags
    out = out.dropna(subset=FEATURE_COLS + [TARGET_COL]).reset_index(drop=True)
    return out


def save_features() -> pd.DataFrame:
    raw = pd.read_parquet(settings.RAW_DATA_PATH)
    feats = build_features(raw)
    feats.to_parquet(settings.FEATURES_PATH, index=False)
    print(f"[features] Saved {len(feats):,} feature rows -> {settings.FEATURES_PATH}")
    return feats


if __name__ == "__main__":
    save_features()