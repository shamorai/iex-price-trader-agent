"""Leak-free feature engineering checks for IEX DAM pipeline."""

import pandas as pd
from src.data.features import FEATURE_COLS, TARGET_COL, build_features


def test_no_future_leakage_and_complete_columns():
    # Minimal synthetic timeline (> 672 blocks so lag_672 has valid rows)
    timestamps = pd.date_range("2026-01-01", periods=900, freq="15min")
    df = pd.DataFrame(
        {
            "timestamp": timestamps,
            "block": [(t.hour * 4) + (t.minute // 15) + 1 for t in timestamps],
            "day_of_week": timestamps.day_of_week,
            "month": timestamps.month,
            "is_weekend": (timestamps.day_of_week >= 5).astype(int),
            "demand_gw": 180.0,
            "solar_gw": 20.0,
            "wind_gw": 12.0,
            "net_load_gw": 148.0,
            "temperature_c": 26.0,
            TARGET_COL: range(900),
        }
    )

    feats = build_features(df)
    assert len(feats) > 0
    assert not feats[FEATURE_COLS].isna().any().any()

    # Day-Ahead Market rule: lag_96 at row i must equal target 96 blocks earlier
    sample_idx = feats.index[0]
    expected_lag96 = feats.loc[sample_idx, TARGET_COL] - 96
    assert feats.loc[sample_idx, "mcp_lag_96"] == expected_lag96