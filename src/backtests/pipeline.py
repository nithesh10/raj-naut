from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Type

from nautilus_trader.model.identifiers import InstrumentId

from configs import BinanceDataConfig, BacktestConfig
from data.binance_fetcher import BinanceDataFetcher
from data.preparation import prepare_dataframe
from data.instruments import create_instrument
from data.bars import convert_to_bars
from backtests.engine import setup_engine
from reports.exporter import export_reports
from reports.interactive_report import generate_interactive_report
from reports.quantstats_report import generate_hourly_tearsheet
from utils.io import new_run_dir


@dataclass
class RunResult:
    artifact_dir: Path
    account_csv: Path
    orders_filled_csv: Path
    fills_csv: Path
    positions_csv: Path
    equity_csv: Path
    bars_csv: Path
    tearsheet_html: Path | None
    interactive_html: Path | None


def run_backtest(
    *,
    data_cfg: BinanceDataConfig,
    strategy_cfg: Any,
    backtest_cfg: BacktestConfig,
    output_base: Path,
    strategy_class: Type,
) -> RunResult:
    # Data
    fetcher = BinanceDataFetcher(data_cfg)
    df = fetcher.fetch_klines()
    df = prepare_dataframe(df)

    # Instrument and bars
    instrument = create_instrument(
        symbol=data_cfg.symbol,
        margin_init=backtest_cfg.margin_init,
        margin_maint=backtest_cfg.margin_maint,
        maker_fee=backtest_cfg.maker_fee,
        taker_fee=backtest_cfg.taker_fee,
    )
    bar_type_str = data_cfg.to_nautilus_bar_type()
    bars = convert_to_bars(df, instrument, bar_type_str)

    # Engine
    eng = setup_engine(
        instrument=instrument,
        bars=bars,
        trader_id="BACKTESTER-001",
        base_currency=backtest_cfg.base_currency,
        starting_balance=backtest_cfg.starting_balance,
    ).engine

    # Strategy
    strategy = strategy_class(config=strategy_cfg)
    eng.add_strategy(strategy)

    # Run
    eng.run()

    # Artifacts
    run_dir = new_run_dir(
        output_base,
        symbol=data_cfg.symbol,
        interval=data_cfg.interval,
        strategy_name=strategy_class.__name__,
    )

    # Export the exact bars dataset used for the backtest
    bars_csv_path = run_dir / "bars.csv"
    df[["timestamp", "open", "high", "low", "close", "volume"]].to_csv(bars_csv_path, index=False)
    paths = export_reports(
        trader=eng.trader,
        venue=InstrumentId.from_str(strategy_cfg.instrument_id).venue,
        base_currency=backtest_cfg.base_currency,
        out_dir=run_dir,
    )

    tearsheet_path = run_dir / "tearsheet.html"
    try:
        generate_hourly_tearsheet(paths.equity_curve, tearsheet_path, title=f"{strategy_class.__name__} - {data_cfg.symbol} {data_cfg.interval}")
        ts_out = tearsheet_path
    except Exception as e:
        print("Error generating tearsheet")
        print(e)
        ts_out = None
        pass

    # Interactive report (candles, trades, equity + metrics)
    try:
        interactive_path = generate_interactive_report(
            run_dir=run_dir,
            title=f"{strategy_class.__name__} - {data_cfg.symbol} {data_cfg.interval}",
        )
    except Exception as e:
        print("Error generating interactive report")
        print(e)
        interactive_path = None

    return RunResult(
        artifact_dir=run_dir,
        account_csv=paths.account,
        orders_filled_csv=paths.orders_filled,
        fills_csv=paths.fills,
        positions_csv=paths.positions,
        equity_csv=paths.equity_curve,
        bars_csv=bars_csv_path,
        tearsheet_html=ts_out,
        interactive_html=interactive_path,
    )


