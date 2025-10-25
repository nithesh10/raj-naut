from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd


@dataclass
class ExportPaths:
    root: Path
    account: Path
    orders_filled: Path
    fills: Path
    positions: Path
    equity_curve: Path


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def export_reports(
    *,
    trader,
    venue,
    base_currency: str,
    out_dir: Path,
) -> ExportPaths:
    _ensure_dir(out_dir)

    # Account report
    account_df = trader.generate_account_report(venue)
    # Cast numeric strings to float for total/free/locked
    for col in ("total", "free", "locked"):
        if col in account_df.columns:
            account_df[col] = pd.to_numeric(account_df[col], errors="coerce")
    # Filter by base currency if present
    if "currency" in account_df.columns:
        account_df = account_df[account_df["currency"] == base_currency]

    account_path = out_dir / "account.csv"
    account_df.to_csv(account_path)

    # Orders filled (one row per order)
    orders_filled_df = trader.generate_order_fills_report()
    orders_filled_path = out_dir / "orders_filled.csv"
    orders_filled_df.to_csv(orders_filled_path)

    # Individual fills
    fills_df = trader.generate_fills_report()
    fills_path = out_dir / "fills.csv"
    fills_df.to_csv(fills_path)

    # Positions
    positions_df = trader.generate_positions_report()
    positions_path = out_dir / "positions.csv"
    positions_df.to_csv(positions_path)

    # Equity curve from account total (base currency)
    equity = account_df[["total"]].rename(columns={"total": "equity"})
    equity_path = out_dir / "equity_curve.csv"
    equity.to_csv(equity_path)

    return ExportPaths(
        root=out_dir,
        account=account_path,
        orders_filled=orders_filled_path,
        fills=fills_path,
        positions=positions_path,
        equity_curve=equity_path,
    )


