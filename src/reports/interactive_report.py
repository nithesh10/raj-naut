from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


@dataclass
class SummaryMetrics:
    total_return: float
    cagr: float
    sharpe: float
    sortino: float
    max_drawdown: float
    win_rate: float
    profit_factor: float
    expectancy: float
    avg_trade_duration_hours: float
    best_trade_return: float
    worst_trade_return: float


def _coerce_money_str(value: str | float | int) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if value is None:
        return float("nan")
    s = str(value).strip()
    # Handle lists like "['3.61317400 USDT']" or "[]"
    if s.startswith("[") and s.endswith("]"):
        s = s.strip("[]")
        if not s:
            return 0.0
        s = s.strip("'\"")
    # Drop trailing currency like " USDT"
    parts = s.split()
    try:
        return float(parts[0])
    except Exception:
        try:
            return float(s)
        except Exception:
            return float("nan")


def _read_bars(bars_csv: Path) -> pd.DataFrame:
    bars = pd.read_csv(bars_csv, parse_dates=["timestamp"])  # timestamp, open, high, low, close, volume
    # Ensure UTC (treat naive as UTC)
    if bars["timestamp"].dt.tz is None:
        bars["timestamp"] = bars["timestamp"].dt.tz_localize("UTC")
    else:
        bars["timestamp"] = bars["timestamp"].dt.tz_convert("UTC")
    return bars


def _read_positions(positions_csv: Path) -> pd.DataFrame:
    pos = pd.read_csv(positions_csv)
    # Parse timestamps
    for col in ("ts_opened", "ts_closed"):
        pos[col] = pd.to_datetime(pos[col], errors="coerce")
        if pos[col].dt.tz is None:
            pos[col] = pos[col].dt.tz_localize("UTC")
        else:
            pos[col] = pos[col].dt.tz_convert("UTC")
    # Coerce numerics
    for col in ("avg_px_open", "avg_px_close", "peak_qty"):
        if col in pos.columns:
            pos[col] = pd.to_numeric(pos[col], errors="coerce")
    # Money/return fields
    if "realized_pnl" in pos.columns:
        pos["realized_pnl_num"] = pos["realized_pnl"].apply(_coerce_money_str)
    else:
        pos["realized_pnl_num"] = np.nan
    if "realized_return" in pos.columns:
        pos["realized_return_num"] = pd.to_numeric(pos["realized_return"], errors="coerce")
    else:
        pos["realized_return_num"] = np.nan
    # Direction from "entry" col if present
    if "entry" in pos.columns:
        pos["direction"] = pos["entry"].astype(str)
    elif "side" in pos.columns:
        pos["direction"] = pos["side"].astype(str)
    else:
        pos["direction"] = ""
    return pos


def _read_equity(equity_csv: Path) -> pd.Series:
    eq = pd.read_csv(equity_csv, index_col=0, parse_dates=True)["equity"]
    # Ensure UTC index
    if eq.index.tz is None:
        eq.index = eq.index.tz_localize("UTC")
    else:
        eq.index = eq.index.tz_convert("UTC")
    return eq


def _compute_drawdown(equity: pd.Series) -> pd.Series:
    running_max = equity.cummax()
    dd = equity / running_max - 1.0
    return dd.fillna(0.0)


def _compute_metrics(equity: pd.Series, positions: pd.DataFrame) -> SummaryMetrics:
    eq = equity.dropna()
    total_return = eq.iloc[-1] / eq.iloc[0] - 1.0 if len(eq) > 1 else 0.0
    num_days = (eq.index[-1] - eq.index[0]).days or 1
    cagr = (1.0 + total_return) ** (365.0 / num_days) - 1.0 if num_days > 0 else 0.0

    # Daily returns for risk metrics
    daily = eq.resample("1D").last().dropna()
    daily_rets = daily.pct_change().dropna()
    if len(daily_rets) > 1:
        mean = daily_rets.mean()
        std = daily_rets.std(ddof=1)
        sharpe = (mean / std) * np.sqrt(252) if std > 0 else 0.0
        downside = daily_rets[daily_rets < 0]
        downside_std = downside.std(ddof=1) if len(downside) > 0 else 0.0
        sortino = (mean / downside_std) * np.sqrt(252) if downside_std > 0 else 0.0
    else:
        sharpe = 0.0
        sortino = 0.0

    dd = _compute_drawdown(eq)
    max_drawdown = dd.min()

    # Trade metrics
    p = positions.copy()
    p = p[np.isfinite(p.get("realized_return_num", np.nan))]
    wins = (p["realized_return_num"] > 0).sum()
    losses = (p["realized_return_num"] < 0).sum()
    total = len(p)
    win_rate = (wins / total) if total > 0 else 0.0
    gross_profit = p.loc[p["realized_pnl_num"] > 0, "realized_pnl_num"].sum()
    gross_loss = p.loc[p["realized_pnl_num"] < 0, "realized_pnl_num"].sum()
    profit_factor = (gross_profit / abs(gross_loss)) if gross_loss < 0 else np.inf if gross_profit > 0 else 0.0
    expectancy = p["realized_return_num"].mean() if total > 0 else 0.0

    # Durations
    if "ts_opened" in p.columns and "ts_closed" in p.columns:
        durations = (p["ts_closed"] - p["ts_opened"]).dropna()
        avg_trade_duration_hours = float(durations.mean() / pd.Timedelta(hours=1)) if len(durations) else 0.0
    elif "duration_ns" in p.columns:
        avg_trade_duration_hours = float(pd.to_numeric(p["duration_ns"], errors="coerce").mean() / 1e9 / 3600.0)
    else:
        avg_trade_duration_hours = 0.0

    best_trade_return = p["realized_return_num"].max() if total > 0 else 0.0
    worst_trade_return = p["realized_return_num"].min() if total > 0 else 0.0

    return SummaryMetrics(
        total_return=float(total_return),
        cagr=float(cagr),
        sharpe=float(sharpe),
        sortino=float(sortino),
        max_drawdown=float(max_drawdown),
        win_rate=float(win_rate),
        profit_factor=float(profit_factor),
        expectancy=float(expectancy),
        avg_trade_duration_hours=float(avg_trade_duration_hours),
        best_trade_return=float(best_trade_return),
        worst_trade_return=float(worst_trade_return),
    )


def _format_pct(x: float) -> str:
    if not np.isfinite(x):
        return "—"
    return f"{x*100:.2f}%"


def _build_figure(bars: pd.DataFrame, positions: pd.DataFrame, equity: pd.Series, title: str) -> go.Figure:
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.06, row_heights=[0.65, 0.35])

    # Candlesticks
    fig.add_trace(
        go.Candlestick(
            x=bars["timestamp"],
            open=bars["open"], high=bars["high"], low=bars["low"], close=bars["close"],
            name="Price",
        ),
        row=1, col=1,
    )

    # Entries/Exits and PnL connectors
    pos_ok = positions.dropna(subset=["ts_opened", "ts_closed", "avg_px_open", "avg_px_close"])  # type: ignore
    for _, r in pos_ok.iterrows():
        direction = str(r.get("direction", ""))
        realized_ret = float(r.get("realized_return_num", np.nan))
        color = "#2ca02c" if realized_ret > 0 else "#d62728" if realized_ret < 0 else "#7f7f7f"
        hover = (
            f"Dir: {direction}<br>Qty: {r.get('peak_qty', '')}<br>"
            f"Open: {r.get('avg_px_open', ''):.2f} @ {pd.to_datetime(r['ts_opened']).strftime('%Y-%m-%d %H:%M')}<br>"
            f"Close: {r.get('avg_px_close', ''):.2f} @ {pd.to_datetime(r['ts_closed']).strftime('%Y-%m-%d %H:%M')}<br>"
            f"Ret: {realized_ret:.2%}<br>PnL: {_coerce_money_str(r.get('realized_pnl', np.nan)):.2f}"
        )
        # Connector line
        fig.add_trace(
            go.Scatter(
                x=[r["ts_opened"], r["ts_closed"]],
                y=[r["avg_px_open"], r["avg_px_close"]],
                mode="lines",
                line=dict(color=color, width=2),
                hoverinfo="text",
                text=hover,
                name="Trade",
                showlegend=False,
            ),
            row=1, col=1,
        )
        # Entry marker
        fig.add_trace(
            go.Scatter(
                x=[r["ts_opened"]], y=[r["avg_px_open"]], mode="markers",
                marker=dict(color="#1f77b4", size=8, symbol="triangle-up" if direction == "BUY" else "x"),
                hoverinfo="text", text=hover, name="Entry", showlegend=False,
            ),
            row=1, col=1,
        )
        # Exit marker
        fig.add_trace(
            go.Scatter(
                x=[r["ts_closed"]], y=[r["avg_px_close"]], mode="markers",
                marker=dict(color=color, size=8, symbol="triangle-down" if direction == "SELL" else "circle"),
                hoverinfo="text", text=hover, name="Exit", showlegend=False,
            ),
            row=1, col=1,
        )

    # Equity curve
    eq = equity.dropna()
    fig.add_trace(
        go.Scatter(x=eq.index, y=eq.values, mode="lines", name="Equity", line=dict(color="#636efa", width=2)),
        row=2, col=1,
    )
    # Drawdown as area below zero
    dd = _compute_drawdown(eq)
    fig.add_trace(
        go.Bar(x=dd.index, y=dd.values, name="Drawdown", marker_color="#ef553b", opacity=0.3, showlegend=False),
        row=2, col=1,
    )

    fig.update_layout(
        title=title,
        xaxis_rangeslider_visible=False,
        template="plotly_white",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        margin=dict(l=40, r=20, t=60, b=40),
    )
    return fig


def _metrics_html(metrics: SummaryMetrics) -> str:
    # Simple HTML summary above chart
    items = {
        "Total Return": _format_pct(metrics.total_return),
        "CAGR": _format_pct(metrics.cagr),
        "Sharpe": f"{metrics.sharpe:.2f}",
        "Sortino": f"{metrics.sortino:.2f}",
        "Max Drawdown": _format_pct(metrics.max_drawdown),
        "Win Rate": _format_pct(metrics.win_rate),
        "Profit Factor": ("∞" if not np.isfinite(metrics.profit_factor) else f"{metrics.profit_factor:.2f}"),
        "Expectancy (per trade)": _format_pct(metrics.expectancy),
        "Avg Trade Duration": f"{metrics.avg_trade_duration_hours:.2f} h",
        "Best Trade": _format_pct(metrics.best_trade_return),
        "Worst Trade": _format_pct(metrics.worst_trade_return),
    }
    rows = "".join(
        f"<tr><td style='padding:4px 8px'>{k}</td><td style='padding:4px 8px;text-align:right'><b>{v}</b></td></tr>" for k, v in items.items()
    )
    return (
        "<div style='font-family:Inter,system-ui,Segoe UI,Roboto,Arial,sans-serif;margin-bottom:12px'>"
        "<h2 style='margin:0 0 8px 0;font-weight:600;font-size:18px'>Summary</h2>"
        "<table style='border-collapse:collapse;font-size:13px'>" + rows + "</table>"
        "</div>"
    )


def generate_interactive_report(*, run_dir: Path, title: str) -> Path:
    bars_csv = run_dir / "bars.csv"
    positions_csv = run_dir / "positions.csv"
    equity_csv = run_dir / "equity_curve.csv"

    if not bars_csv.exists():
        raise FileNotFoundError(f"bars.csv not found at {bars_csv}")
    if not positions_csv.exists():
        raise FileNotFoundError(f"positions.csv not found at {positions_csv}")
    if not equity_csv.exists():
        raise FileNotFoundError(f"equity_curve.csv not found at {equity_csv}")

    bars = _read_bars(bars_csv)
    positions = _read_positions(positions_csv)
    equity = _read_equity(equity_csv)

    metrics = _compute_metrics(equity, positions)
    fig = _build_figure(bars, positions, equity, title)

    # Combine metrics + figure into a single HTML file
    html_prefix = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{title}</title></head><body style='margin:12px'>"
        f"<h1 style='margin:0 0 8px 0;font-family:Inter,system-ui,Segoe UI,Roboto,Arial,sans-serif;font-weight:650;font-size:20px'>{title}</h1>"
        f"{_metrics_html(metrics)}"
    )
    html_suffix = "</body></html>"

    out_path = run_dir / "interactive_report.html"
    fig_html = fig.to_html(full_html=False, include_plotlyjs="cdn")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(html_prefix)
        f.write(fig_html)
        f.write(html_suffix)
    return out_path


