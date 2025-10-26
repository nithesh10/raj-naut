from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import os
import sys

from strategies.ut_bot_alerts_v1 import UTBotAlertsConfig, UTBotAlertsStrategy
#from strategies.ut_bot_alerts import  UTBotAlertsV2Config, UTBotAlertsV2Strategy

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.append(str(SRC))

from configs import BinanceDataConfig, SMACrossConfig, BacktestConfig
from backtests.pipeline import run_backtest
from strategies.sma_crossover import SMACrossoverStrategy


def main() -> None:
    data_config = BinanceDataConfig(
        symbol="BTCUSDT",
        interval="15m",
        start_date="2022-01-01",
        end_date="2025-10-24",
        limit=2500,
    )
    # strategy_config = SMACrossConfig(
    #     instrument_id=f"{data_config.symbol}.BINANCE",
    #     bar_type=data_config.to_nautilus_bar_type(),
    #     fast_period=10,
    #     slow_period=30,
    #     trade_size=Decimal("0.1"),
    # )
    strategy_config = UTBotAlertsConfig(
            instrument_id="BTCUSDT.BINANCE",
            bar_type="BTCUSDT.BINANCE-15-MINUTE-LAST-EXTERNAL",
            strategy_variant="combined",
            trade_direction="both",
            use_ut=True,
            use_bxtrender=True,
            use_overbought_oversold=True,
            combine_min_signals=3,
            risk_percent=0.1,
            take_profit_rr=2.0,
            export_signals=True,
            export_dir="artifacts/signals",
            )
    backtest_config = BacktestConfig(
        starting_balance=100_000.0,
        base_currency="USDT",
        leverage=10,
        margin_init=0.1,
        margin_maint=0.05,
        maker_fee=0.0002,
        taker_fee=0.0004,
    )

    result = run_backtest(
        data_cfg=data_config,
        strategy_cfg=strategy_config,
        backtest_cfg=backtest_config,
        output_base=ROOT / "artifacts",
        strategy_class=UTBotAlertsStrategy,
    )
    print("Artifacts:", result.artifact_dir)
    if result.tearsheet_html:
        print("Tearsheet:", result.tearsheet_html)


if __name__ == "__main__":
    main()


