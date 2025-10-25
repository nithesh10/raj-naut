from __future__ import annotations

from pathlib import Path
import quantstats as qs
import pandas as pd


def generate_hourly_tearsheet(equity_csv: Path, output_html: Path, title: str) -> None:
    try:
        import quantstats as qs  # type: ignore
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(
            "quantstats is required to generate tear sheets. Please install it."
        ) from exc

    equity = pd.read_csv(equity_csv, index_col=0, parse_dates=True)["equity"]
    hourly = equity.resample("1H").last().dropna()
    returns = hourly.pct_change().dropna()
    output_html.parent.mkdir(parents=True, exist_ok=True)
    qs.reports.html(returns, output=str(output_html), title=title)


