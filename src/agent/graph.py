"""Stateful LangGraph Trader Agent for IEX DAM bidding decisions."""

import json
from langgraph.graph import StateGraph, END
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage

from src.config import settings
from src.agent.state import TraderState
from src.agent.tools import evaluate_risk_guardrails


def analyze_forecast(state: TraderState) -> TraderState:
    p10 = float(state["p10_inr_mwh"])
    p50 = float(state["p50_inr_mwh"])
    p90 = float(state["p90_inr_mwh"])
    ref = float(state["reference_price_inr_mwh"])

    spread = round(p90 - p10, 2)
    upside = round(p50 - ref, 2)
    downside = round(ref - p10, 2)

    if spread >= 1800 or p90 >= 7000:
        regime = "HIGH_SPIKE_RISK"
    elif spread >= 900:
        regime = "MODERATE"
    else:
        regime = "LOW"

    trace = list(state.get("trace", []))
    trace.append(
        f"[analyze] Block {state['block']} | P10={p10:.0f}, P50={p50:.0f}, P90={p90:.0f} | Spread={spread:.0f} | Regime={regime}"
    )
    return {
        **state,
        "spread_inr_mwh": spread,
        "upside_potential_inr_mwh": upside,
        "downside_risk_inr_mwh": downside,
        "volatility_regime": regime,
        "trace": trace,
    }


def _deterministic_policy(state: TraderState) -> dict:
    p50 = state["p50_inr_mwh"]
    ref = state["reference_price_inr_mwh"]
    req_vol = state["requested_volume_mwh"]
    regime = state["volatility_regime"]

    # Conservative rule: BUY if forecast is notably below bilateral benchmark; SELL if above
    if p50 < ref - 250:
        action = "BUY"
        limit_price = round(p50 * 1.02, 2)
        reasoning = (
            f"Forecast P50 (₹{p50:.0f}) is below benchmark (₹{ref:.0f}) with {regime} volatility; "
            f"buying on IEX DAM captures expected discount."
        )
    elif p50 > ref + 250:
        action = "SELL"
        limit_price = round(p50 * 0.98, 2)
        reasoning = (
            f"Forecast P50 (₹{p50:.0f}) exceeds benchmark (₹{ref:.0f}) with {regime} volatility; "
            f"selling into the higher expected clearing price locks in margin."
        )
    else:
        action = "HOLD"
        limit_price = round(p50, 2)
        reasoning = (
            f"Forecast P50 (₹{p50:.0f}) is close to benchmark (₹{ref:.0f}); insufficient edge to trade."
        )

    return {
        "proposed_action": action,
        "proposed_volume_mwh": req_vol if action != "HOLD" else 0.0,
        "proposed_limit_price_inr_mwh": limit_price,
        "reasoning": reasoning,
        "reasoning_source": "deterministic_policy",
    }


def propose_trade(state: TraderState) -> TraderState:
    trace = list(state.get("trace", []))
    proposal = None

    if settings.GROQ_API_KEY:
        try:
            llm = ChatGroq(
                api_key=settings.GROQ_API_KEY,
                model=settings.GROQ_MODEL,
                temperature=0.1,
                max_tokens=220,
            )
            sys_msg = SystemMessage(
                content=(
                    "You are an IEX Day-Ahead electricity market trader. "
                    "Respond ONLY with valid JSON containing keys: "
                    "action (BUY|SELL|HOLD), limit_price_inr_mwh (float), reasoning (1 concise sentence)."
                )
            )
            user_msg = HumanMessage(
                content=(
                    f"Block: {state['block']}, P10: {state['p10_inr_mwh']}, P50: {state['p50_inr_mwh']}, "
                    f"P90: {state['p90_inr_mwh']}, Benchmark: {state['reference_price_inr_mwh']}, "
                    f"Volatility: {state['volatility_regime']}. Recommend a trade."
                )
            )
            resp = llm.invoke([sys_msg, user_msg])
            parsed = json.loads(resp.content.strip().strip("```json").strip("```"))
            action = str(parsed.get("action", "HOLD")).upper()
            if action not in {"BUY", "SELL", "HOLD"}:
                action = "HOLD"
            proposal = {
                "proposed_action": action,
                "proposed_volume_mwh": state["requested_volume_mwh"] if action != "HOLD" else 0.0,
                "proposed_limit_price_inr_mwh": float(parsed.get("limit_price_inr_mwh", state["p50_inr_mwh"])),
                "reasoning": str(parsed.get("reasoning", "LLM recommendation based on quantile forecast.")),
                "reasoning_source": "groq_llm",
            }
        except Exception as exc:
            trace.append(f"[propose] Groq fallback triggered: {type(exc).__name__}")

    if proposal is None:
        proposal = _deterministic_policy(state)

    trace.append(
        f"[propose] Source={proposal['reasoning_source']} | Action={proposal['proposed_action']} | Limit=₹{proposal['proposed_limit_price_inr_mwh']:.0f}"
    )
    return {**state, **proposal, "trace": trace}


def enforce_risk_guardrails(state: TraderState) -> TraderState:
    risk = evaluate_risk_guardrails(
        action=state["proposed_action"],
        volume_mwh=state["proposed_volume_mwh"],
        limit_price_inr_mwh=state["proposed_limit_price_inr_mwh"],
        spread_inr_mwh=state["spread_inr_mwh"],
        p90_inr_mwh=state["p90_inr_mwh"],
    )
    trace = list(state.get("trace", []))
    trace.append(
        f"[risk] Passed={risk['risk_passed']} | Final={risk['final_action']} | Vol={risk['approved_volume_mwh']} MWh | Flags={len(risk['risk_flags'])}"
    )
    return {**state, **risk, "trace": trace}


def build_trader_graph():
    graph = StateGraph(TraderState)
    graph.add_node("analyze_forecast", analyze_forecast)
    graph.add_node("propose_trade", propose_trade)
    graph.add_node("enforce_risk_guardrails", enforce_risk_guardrails)

    graph.set_entry_point("analyze_forecast")
    graph.add_edge("analyze_forecast", "propose_trade")
    graph.add_edge("propose_trade", "enforce_risk_guardrails")
    graph.add_edge("enforce_risk_guardrails", END)
    return graph.compile()


trader_agent = build_trader_graph()