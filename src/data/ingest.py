"""Generate and persist realistic 15-minute IEX Day-Ahead Market (DAM) data."""

import numpy as np
import pandas as pd
from src.config import settings


def generate_iex_dam_data(
    days: int = settings.HISTORY_DAYS,
    seed: int = 42,
) -> pd.DataFrame:
    """Simulate IEX DAM 15-min block clearing prices (INR/MWh) & fundamentals.

    Captures key Indian power market dynamics:
    - Morning & evening peak demand ramps
    - Midday solar depression (duck curve)
    - Seasonal summer cooling load & monsoon softening
    - Weekend commercial load drop
    - Rare supply-shortage price spikes capped at CERC ceiling (INR 10,000/MWh)
    """
    rng = np.random.default_rng(seed)
    n_blocks = days * settings.BLOCKS_PER_DAY

    timestamps = pd.date_range(
        end=pd.Timestamp.now().normalize(),
        periods=n_blocks,
        freq="15min",
    )

    df = pd.DataFrame({"timestamp": timestamps})
    df["block"] = (df["timestamp"].dt.hour * 4) + (df["timestamp"].dt.minute // 15) + 1
    df["day_of_week"] = df["timestamp"].dt.dayofweek
    df["month"] = df["timestamp"].dt.month
    df["is_weekend"] = (df["day_of_week"] >= 5).astype(int)

    # Intraday demand shape (GW) with morning ramp and evening peak
    hour = df["timestamp"].dt.hour + df["timestamp"].dt.minute / 60.0
    intraday_demand = (
        180.0
        + 25.0 * np.sin(np.pi * (hour - 6.0) / 12.0)
        + 18.0 * np.exp(-0.5 * ((hour - 20.0) / 2.2) ** 2)
        - 15.0 * df["is_weekend"]
    )

    # Seasonal multiplier (higher in Apr-Jun summer)
    seasonal = 1.0 + 0.14 * np.sin(2.0 * np.pi * (df["month"] - 2) / 12.0)
    df["demand_gw"] = np.clip(
        intraday_demand * seasonal + rng.normal(0, 4.5, n_blocks),
        120.0,
        280.0,
    )

    # Solar generation (GW): bell curve between 06:00 and 18:00
    solar_curve = np.maximum(0.0, np.sin(np.pi * (hour - 6.0) / 12.0))
    cloud_noise = rng.normal(1.0, 0.08, n_blocks)
    df["solar_gw"] = np.clip(52.0 * solar_curve * cloud_noise, 0.0, 65.0)

    # Wind generation (GW): stronger in monsoon & late night
    wind_seasonal = 1.0 + 0.45 * np.exp(-0.5 * ((df["month"] - 7.0) / 1.8) ** 2)
    df["wind_gw"] = np.clip(
        18.0 * wind_seasonal + 4.0 * np.cos(2.0 * np.pi * hour / 24.0) + rng.normal(0, 3.0, n_blocks),
        2.0,
        45.0,
    )

    # Net load = Total Demand - (Solar + Wind)
    df["net_load_gw"] = df["demand_gw"] - (df["solar_gw"] + df["wind_gw"])

    # Temperature proxy (°C)
    df["temperature_c"] = (
        28.0
        + 10.0 * np.sin(2.0 * np.pi * (df["month"] - 2.5) / 12.0)
        + 5.0 * np.sin(np.pi * (hour - 8.0) / 12.0)
        + rng.normal(0, 1.5, n_blocks)
    )

    # Base clearing price driven by net load & nonlinear scarcity curve
    base_price = 1800.0 + 20.5 * (df["net_load_gw"] - 110.0)
    scarcity_premium = np.where(
        df["net_load_gw"] > 175.0,
        0.95 * (df["net_load_gw"] - 175.0) ** 2,
        0.0,
    )

    # AR(1)-style correlated shock for realistic market persistence
    noise = np.zeros(n_blocks)
    eps = rng.normal(0, 220.0, n_blocks)
    for i in range(1, n_blocks):
        noise[i] = 0.65 * noise[i - 1] + eps[i]

    # Rare supply-shortage spikes (1.2% of evening/peak blocks)
    spike_prob = np.where((hour >= 18) & (hour <= 22), 0.025, 0.004)
    spikes = (rng.random(n_blocks) < spike_prob) * rng.uniform(1800.0, 4200.0, n_blocks)

    raw_mcp = base_price + scarcity_premium + noise + spikes
    df["mcp_inr_mwh"] = np.round(
        np.clip(raw_mcp, settings.PRICE_FLOOR_INR_MWH, settings.PRICE_CAP_INR_MWH),
        2,
    )

    # Cleared volume in MWh (15-min block scaled)
    df["cleared_volume_mwh"] = np.round(
        np.clip(df["demand_gw"] * 22.0 + rng.normal(0, 180.0, n_blocks), 1500.0, 9000.0),
        1,
    )

    return df


def save_raw_data() -> pd.DataFrame:
    df = generate_iex_dam_data()
    df.to_parquet(settings.RAW_DATA_PATH, index=False)
    print(f"[ingest] Saved {len(df):,} 15-min IEX DAM blocks -> {settings.RAW_DATA_PATH}")
    return df


if __name__ == "__main__":
    save_raw_data()