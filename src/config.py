from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Project paths
    BASE_DIR: Path = Path(__file__).resolve().parent.parent
    DATA_DIR: Path = BASE_DIR / "data"
    ARTIFACTS_DIR: Path = BASE_DIR / "artifacts"

    RAW_DATA_PATH: Path = DATA_DIR / "iex_dam_raw.parquet"
    FEATURES_PATH: Path = DATA_DIR / "iex_dam_features.parquet"

    # Market & simulation defaults (IEX DAM rules)
    BLOCKS_PER_DAY: int = 96  # 15-min intervals
    HISTORY_DAYS: int = 365
    PRICE_FLOOR_INR_MWH: float = 0.0
    PRICE_CAP_INR_MWH: float = 10000.0  # CERC regulatory cap (₹10/kWh)

    # Deterministic Trader Risk Guardrails
    MAX_BID_VOLUME_MWH: float = 50.0
    MAX_DAILY_EXPOSURE_INR: float = 250000.0
    MIN_SPREAD_THRESHOLD_INR: float = 400.0

    # LLM settings (Groq)
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-20b"


settings = Settings()
settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
settings.ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
