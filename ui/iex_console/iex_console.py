"""Reflex Trading Console for IEX DAM Price Forecasting & Agentic Trading."""

import json
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import reflex as rx

# Add project root so we can import src.* directly
ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.agent.graph import trader_agent
from src.agent.tools import evaluate_risk_guardrails, simulate_block_pnl
from src.config import settings
from src.data.features import FEATURE_COLS, TARGET_COL
from src.forecasting.train import METRICS_PATH, MODEL_PATH, enforce_monotonic_quantiles


def _load_forecast_bundle(blocks: int = 96):
    artifact = joblib.load(MODEL_PATH)
    metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    df = pd.read_parquet(settings.FEATURES_PATH).sort_values("timestamp").tail(blocks).copy()

    X = df[FEATURE_COLS]
    models = artifact["models"]
    p10 = np.clip(models["p10"].predict(X), settings.PRICE_FLOOR_INR_MWH, settings.PRICE_CAP_INR_MWH)
    p50 = np.clip(models["p50"].predict(X), settings.PRICE_FLOOR_INR_MWH, settings.PRICE_CAP_INR_MWH)
    p90 = np.clip(models["p90"].predict(X), settings.PRICE_FLOOR_INR_MWH, settings.PRICE_CAP_INR_MWH)
    p10, p50, p90 = enforce_monotonic_quantiles(p10, p50, p90)

    df["p10"], df["p50"], df["p90"] = p10, p50, p90
    return df.reset_index(drop=True), metrics


def _build_fan_chart(df: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=df["timestamp"],
            y=df["p90"],
            line=dict(width=0),
            showlegend=False,
            hoverinfo="skip",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=df["timestamp"],
            y=df["p10"],
            fill="tonexty",
            fillcolor="rgba(56, 189, 248, 0.16)",
            line=dict(width=0),
            name="P10–P90 Band",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=df["timestamp"],
            y=df["p50"],
            line=dict(color="#38BDF8", width=2.4),
            name="Forecast P50",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=df["timestamp"],
            y=df[TARGET_COL],
            line=dict(color="#FB923C", width=1.6, dash="dot"),
            name="Actual MCP",
        )
    )
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(15,23,42,0.5)",
        margin=dict(l=20, r=20, t=20, b=20),
        height=390,
        yaxis_title="Price (INR/MWh)",
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig

def _run_backtest_pnl(df: pd.DataFrame, benchmark_ratio: float = 0.96, vol_mwh: float = 35.0):
    """Run deterministic policy + risk guardrails across the horizon and compute cumulative PnL."""
    records = []
    cum_pnl = 0.0

    for _, row in df.iterrows():
        p10 = float(row["p10"])
        p50 = float(row["p50"])
        p90 = float(row["p90"])
        actual = float(row[TARGET_COL])
        ref = float(row["mcp_lag_96"]) * benchmark_ratio
        spread = p90 - p10

        # Policy
        if p50 < ref - 250:
            action = "BUY"
            limit_price = round(p50 * 1.02, 2)
        elif p50 > ref + 250:
            action = "SELL"
            limit_price = round(p50 * 0.98, 2)
        else:
            action = "HOLD"
            limit_price = round(p50, 2)

        # Enforce hard deterministic risk guardrails
        risk = evaluate_risk_guardrails(
            action=action,
            volume_mwh=vol_mwh if action != "HOLD" else 0.0,
            limit_price_inr_mwh=limit_price,
            spread_inr_mwh=spread,
            p90_inr_mwh=p90,
        )

        final_action = risk["final_action"]
        approved_vol = risk["approved_volume_mwh"]
        block_pnl = simulate_block_pnl(final_action, approved_vol, limit_price, actual)
        cum_pnl += block_pnl

        records.append(
            {
                "timestamp": str(row["timestamp"]),
                "block": int(row["block"]),
                "p10_inr_mwh": round(p10, 2),
                "p50_inr_mwh": round(p50, 2),
                "p90_inr_mwh": round(p90, 2),
                "actual_mcp_inr_mwh": round(actual, 2),
                "benchmark_inr_mwh": round(ref, 2),
                "action": final_action,
                "approved_volume_mwh": approved_vol,
                "limit_price_inr_mwh": limit_price,
                "block_pnl_inr": round(block_pnl, 2),
                "cumulative_pnl_inr": round(cum_pnl, 2),
                "risk_flags": "; ".join(risk["risk_flags"]),
            }
        )

    bt_df = pd.DataFrame(records)
    trades = bt_df[bt_df["action"] != "HOLD"]
    total_trades = len(trades)
    win_rate = float((trades["block_pnl_inr"] > 0).mean() * 100.0) if total_trades > 0 else 0.0

    # Max drawdown on cumulative PnL curve
    running_max = bt_df["cumulative_pnl_inr"].cummax()
    drawdown = bt_df["cumulative_pnl_inr"] - running_max
    max_dd = float(drawdown.min()) if len(drawdown) > 0 else 0.0

    summary = {
        "total_pnl": round(cum_pnl, 2),
        "total_trades": total_trades,
        "win_rate": round(win_rate, 1),
        "max_drawdown": round(max_dd, 2),
    }
    return bt_df, summary


def _build_pnl_chart(bt_df: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    color = "#22C55E" if (len(bt_df) > 0 and bt_df["cumulative_pnl_inr"].iloc[-1] >= 0) else "#EF4444"
    fig.add_trace(
        go.Scatter(
            x=bt_df["timestamp"],
            y=bt_df["cumulative_pnl_inr"],
            mode="lines",
            fill="tozeroy",
            fillcolor="rgba(34, 197, 94, 0.14)" if color == "#22C55E" else "rgba(239, 68, 68, 0.14)",
            line=dict(color=color, width=2.4),
            name="Cumulative PnL (INR)",
        )
    )
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(15,23,42,0.5)",
        margin=dict(l=20, r=20, t=20, b=20),
        height=300,
        yaxis_title="Cumulative PnL (INR)",
        hovermode="x unified",
    )
    return fig


class TraderStateUI(rx.State):
    horizon_blocks: int = 96

    # KPI values
    mae_text: str = "--"
    improvement_text: str = "--"
    rmse_text: str = "--"
    coverage_text: str = "--"
    pinball_text: str = "--"

    # Chart
    chart_fig: go.Figure = go.Figure()

    # Simulator inputs
    selected_block_idx: str = "95"
    benchmark_price: str = "4300"
    requested_volume: str = "65"

    # Agent outputs
    has_result: bool = False
    final_action: str = "HOLD"
    approved_volume: str = "0.0"
    approved_exposure: str = "₹0"
    volatility_regime: str = "--"
    reasoning: str = ""
    reasoning_source: str = ""
    risk_flags: list[str] = []
    trace_lines: list[str] = []

    # Backtest PnL & CSV Export
    pnl_fig: go.Figure = go.Figure()
    total_pnl_text: str = "₹0"
    win_rate_text: str = "0.0%"
    total_trades_text: str = "0"
    max_dd_text: str = "₹0"
    csv_cache: str = ""

    def on_load(self):
        self.refresh_data()

    def set_horizon(self, value: list[int | float]):
        self.horizon_blocks = int(value[0])
        self.refresh_data()

    def set_selected_block_idx(self, value: str):
        self.selected_block_idx = value

    def set_benchmark_price(self, value: str):
        self.benchmark_price = value

    def set_requested_volume(self, value: str):
        self.requested_volume = value    

    def refresh_data(self):
        df, metrics = _load_forecast_bundle(self.horizon_blocks)
        tm = metrics["test_metrics"]
        self.mae_text = f"₹{tm['mae']:.2f}"
        self.improvement_text = f"-{metrics['mae_improvement_over_naive_pct']}% vs naive"
        self.rmse_text = f"₹{tm['rmse']:.2f}"
        self.coverage_text = f"{tm['coverage_80_pct']:.1f}%"
        self.pinball_text = f"{tm['avg_pinball']:.2f}"
        self.chart_fig = _build_fan_chart(df)
        self.selected_block_idx = str(len(df) - 1)
        last_p50 = float(df.iloc[-1]["p50"])
        self.benchmark_price = f"{round(last_p50 * 0.92, 0):.0f}"
        bt_df, bt_summary = _run_backtest_pnl(df, benchmark_ratio=0.96, vol_mwh=float(self.requested_volume or 35.0))
        self.pnl_fig = _build_pnl_chart(bt_df)
        self.total_pnl_text = f"₹{bt_summary['total_pnl']:,.0f}"
        self.win_rate_text = f"{bt_summary['win_rate']:.1f}%"
        self.total_trades_text = str(bt_summary["total_trades"])
        self.max_dd_text = f"₹{bt_summary['max_drawdown']:,.0f}"
        self.csv_cache = bt_df.to_csv(index=False)

    def run_agent(self):
        df, _ = _load_forecast_bundle(self.horizon_blocks)
        idx = max(0, min(len(df) - 1, int(float(self.selected_block_idx or len(df) - 1))))
        row = df.iloc[idx]

        res = trader_agent.invoke(
            {
                "timestamp": str(row["timestamp"]),
                "block": int(row["block"]),
                "p10_inr_mwh": float(row["p10"]),
                "p50_inr_mwh": float(row["p50"]),
                "p90_inr_mwh": float(row["p90"]),
                "reference_price_inr_mwh": float(self.benchmark_price or row["p50"]),
                "requested_volume_mwh": float(self.requested_volume or 25.0),
            }
        )

        self.has_result = True
        self.final_action = res["final_action"]
        self.approved_volume = f"{res['approved_volume_mwh']:.1f} MWh"
        self.approved_exposure = f"₹{res['approved_exposure_inr']:,.0f}"
        self.volatility_regime = res["volatility_regime"]
        self.reasoning = res["reasoning"]
        self.reasoning_source = res["reasoning_source"]
        self.risk_flags = res["risk_flags"]
        self.trace_lines = res["trace"]

    def download_csv(self):
        return rx.download(
            data=self.csv_cache,
            filename=f"iex_backtest_{self.horizon_blocks}_blocks.csv",
        )

def kpi_card(label: str, value: str, sub: str = "") -> rx.Component:
    return rx.box(
        rx.text(label, font_size="0.78rem", color="#94A3B8", font_weight="500"),
        rx.text(value, font_size="1.55rem", color="#F8FAFC", font_weight="700", margin_top="4px"),
        rx.cond(
            sub != "",
            rx.text(sub, font_size="0.75rem", color="#38BDF8", margin_top="2px"),
            rx.fragment(),
        ),
        padding="16px 20px",
        border_radius="12px",
        background="rgba(30, 41, 59, 0.7)",
        border="1px solid rgba(148, 163, 184, 0.18)",
        width="100%",
    )


def index() -> rx.Component:
    return rx.box(
        rx.vstack(
            # Header
            rx.hstack(
                rx.vstack(
                    rx.heading("⚡ IEX Day-Ahead Price Trader Terminal", size="7", color="#F8FAFC"),
                    rx.text(
                        "LightGBM Quantile Forecasting (P10 / P50 / P90) + LangGraph Agent with Deterministic Risk Guardrails",
                        color="#94A3B8",
                        font_size="0.92rem",
                    ),
                    spacing="1",
                    align="start",
                ),
                rx.spacer(),
                rx.badge("MODEL v1.0.0 LIVE", color_scheme="cyan", variant="soft", size="2"),
                width="100%",
                align="center",
            ),
            # KPI Strip
            rx.grid(
                kpi_card("P50 MAE (14-Day Test)", TraderStateUI.mae_text, TraderStateUI.improvement_text),
                kpi_card("P50 RMSE", TraderStateUI.rmse_text, "INR / MWh"),
                kpi_card("P10–P90 Coverage", TraderStateUI.coverage_text, "Target ~80%"),
                kpi_card("Avg Pinball Loss", TraderStateUI.pinball_text, "Quantile Calibration"),
                columns="4",
                spacing="4",
                width="100%",
            ),
            # Fan Chart Card
            rx.box(
                rx.hstack(
                    rx.text("Probabilistic DAM Clearing Price Forecast", font_weight="600", color="#E2E8F0"),
                    rx.spacer(),
                    rx.text(f"Horizon: {TraderStateUI.horizon_blocks} blocks", color="#94A3B8", font_size="0.82rem"),
                    rx.slider(
                        default_value=[96],
                        min=48,
                        max=384,
                        step=48,
                        width="180px",
                        on_value_commit=TraderStateUI.set_horizon,
                    ),
                    width="100%",
                    align="center",
                    margin_bottom="10px",
                ),
                rx.plotly(data=TraderStateUI.chart_fig, width="100%"),
                padding="20px",
                border_radius="14px",
                background="rgba(15, 23, 42, 0.85)",
                border="1px solid rgba(148, 163, 184, 0.16)",
                width="100%",
            ),
            # PnL Simulator & CSV Export Card
            rx.box(
                rx.hstack(
                    rx.vstack(
                        rx.heading("Backtest PnL Simulator", size="4", color="#F8FAFC"),
                        rx.text(
                            "Simulated Cumulative Profit/Loss using P50 strategy & hard risk guardrails",
                            color="#94A3B8",
                            font_size="0.82rem",
                        ),
                        spacing="1",
                        align="start",
                    ),
                    rx.spacer(),
                    rx.button(
                        "Export Backtest CSV",
                        on_click=TraderStateUI.download_csv,
                        color_scheme="cyan",
                        variant="soft",
                        size="2",
                    ),
                    width="100%",
                    align="center",
                    margin_bottom="12px",
                ),
                rx.grid(
                    kpi_card("Cumulative PnL", TraderStateUI.total_pnl_text, f"{TraderStateUI.horizon_blocks} blocks"),
                    kpi_card("Win Rate", TraderStateUI.win_rate_text, "Profitable trades"),
                    kpi_card("Executed Trades", TraderStateUI.total_trades_text, "Non-HOLD signals"),
                    kpi_card("Max Drawdown", TraderStateUI.max_dd_text, "Worst peak-to-trough"),
                    columns="4",
                    spacing="3",
                    width="100%",
                    margin_bottom="12px",
                ),
                rx.plotly(data=TraderStateUI.pnl_fig, width="100%"),
                padding="20px",
                border_radius="14px",
                background="rgba(15, 23, 42, 0.85)",
                border="1px solid rgba(148, 163, 184, 0.16)",
                width="100%",
            ),
           
            # Agent Simulator
            rx.grid(
                rx.box(
                    rx.heading("Trader Agent Controls", size="4", color="#F8FAFC", margin_bottom="12px"),
                    rx.vstack(
                        rx.text("Block Index (0 to Horizon-1)", font_size="0.82rem", color="#94A3B8"),
                        rx.input(
                            value=TraderStateUI.selected_block_idx,
                            on_change=TraderStateUI.set_selected_block_idx,
                            width="100%",
                        ),
                        rx.text("Bilateral Benchmark Price (INR/MWh)", font_size="0.82rem", color="#94A3B8"),
                        rx.input(
                            value=TraderStateUI.benchmark_price,
                            on_change=TraderStateUI.set_benchmark_price,
                            width="100%",
                        ),
                        rx.text("Requested Bid Volume (MWh)", font_size="0.82rem", color="#94A3B8"),
                        rx.input(
                            value=TraderStateUI.requested_volume,
                            on_change=TraderStateUI.set_requested_volume,
                            width="100%",
                        ),
                        rx.button(
                            "Run LangGraph Trader Agent",
                            on_click=TraderStateUI.run_agent,
                            color_scheme="cyan",
                            width="100%",
                            size="3",
                            margin_top="8px",
                        ),
                        spacing="2",
                        width="100%",
                    ),
                    padding="20px",
                    border_radius="14px",
                    background="rgba(15, 23, 42, 0.85)",
                    border="1px solid rgba(148, 163, 184, 0.16)",
                ),
                rx.box(
                    rx.heading("Decision & Risk Guardrail Output", size="4", color="#F8FAFC", margin_bottom="12px"),
                    rx.cond(
                        TraderStateUI.has_result,
                        rx.vstack(
                            rx.hstack(
                                rx.badge(TraderStateUI.final_action, color_scheme="green", size="3"),
                                rx.text(TraderStateUI.approved_volume, color="#F8FAFC", font_weight="700"),
                                rx.text(f"Exposure: {TraderStateUI.approved_exposure}", color="#38BDF8"),
                                rx.badge(TraderStateUI.volatility_regime, color_scheme="amber", variant="soft"),
                                spacing="3",
                                align="center",
                            ),
                            rx.text(TraderStateUI.reasoning, color="#CBD5E1", font_size="0.9rem"),
                            rx.text(
                                f"Source: {TraderStateUI.reasoning_source}",
                                color="#64748B",
                                font_size="0.78rem",
                            ),
                            rx.foreach(
                                TraderStateUI.risk_flags,
                                lambda flag: rx.callout(flag, icon="triangle_alert", color_scheme="amber", width="100%"),
                            ),
                            rx.box(
                                rx.text("Execution Trace", font_size="0.78rem", color="#94A3B8", margin_bottom="4px"),
                                rx.foreach(
                                    TraderStateUI.trace_lines,
                                    lambda line: rx.code(line, display="block", font_size="0.76rem", margin_y="2px"),
                                ),
                                padding="10px",
                                border_radius="8px",
                                background="rgba(2, 6, 23, 0.7)",
                                width="100%",
                            ),
                            spacing="3",
                            width="100%",
                            align="start",
                        ),
                        rx.text(
                            "Parameters set karke 'Run LangGraph Trader Agent' par click karein.",
                            color="#64748B",
                        ),
                    ),
                    padding="20px",
                    border_radius="14px",
                    background="rgba(15, 23, 42, 0.85)",
                    border="1px solid rgba(148, 163, 184, 0.16)",
                ),
                columns="2",
                spacing="4",
                width="100%",
            ),
            spacing="5",
            max_width="1360px",
            margin="0 auto",
            padding="28px 24px",
        ),
        min_height="100vh",
        background="linear-gradient(135deg, #020617 0%, #0F172A 55%, #082F49 100%)",
    )


app = rx.App()
app.add_page(index, on_load=TraderStateUI.on_load, title="IEX Price Trader Terminal")