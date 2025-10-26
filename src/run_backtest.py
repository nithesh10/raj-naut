from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path
import pandas as pd
import pandas as pd

from nautilus_trader.adapters.binance import BINANCE
from nautilus_trader.adapters.binance import BinanceAccountType
from nautilus_trader.adapters.binance import BinanceDataClientConfig
from nautilus_trader.adapters.binance.factories import BinanceLiveDataClientFactory
from nautilus_trader.backtest.node import BacktestNode
from nautilus_trader.config import BacktestDataConfig
from nautilus_trader.config import BacktestEngineConfig
from nautilus_trader.config import BacktestRunConfig
from nautilus_trader.config import BacktestVenueConfig
from nautilus_trader.config import ImportableStrategyConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.config import InstrumentProviderConfig
from nautilus_trader.model.currencies import USDT
from nautilus_trader.model.data import BarType
from nautilus_trader.model.enums import AccountType, BookType, OmsType
from nautilus_trader.model.identifiers import InstrumentId, TraderId
from nautilus_trader.model.objects import Money
from nautilus_trader.persistence.config import DataCatalogConfig
from nautilus_trader.persistence.catalog.parquet import ParquetDataCatalog
from nautilus_trader.test_kit.providers import TestInstrumentProvider

from dotenv import load_dotenv

# Ensure local project imports (e.g., strategies, signals) resolve
ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.append(str(SRC))

load_dotenv()


def main() -> None:
    # 1) Download historical bars into a local Parquet catalog using Binance data client
    # Use a unique catalog subfolder per run to avoid interval collisions
    ts_folder = pd.Timestamp.utcnow().strftime("%Y%m%dT%H%M%S")
    catalog_dir = Path("artifacts/catalog") / ts_folder
    catalog_dir.mkdir(parents=True, exist_ok=True)
    catalog = DataCatalogConfig(path=str(catalog_dir))

    # Configure a BacktestNode with a download engine
    node = BacktestNode(configs=[])
    # Register data client factory for downloads
    node.add_data_client_factory(BINANCE, BinanceLiveDataClientFactory)

    node.setup_download_engine(
        catalog_config=catalog,
        data_clients={
            BINANCE: BinanceDataClientConfig(
                account_type=BinanceAccountType.SPOT,
                us=False,
                testnet=False,
                instrument_provider=InstrumentProviderConfig(load_all=True),
            )
        },
    )

    instrument_id = InstrumentId.from_str(f"BTCUSDT.{BINANCE}")
    bar_type = BarType.from_str(f"{instrument_id}-15-MINUTE-LAST-EXTERNAL")

    # Download a date range of bars (adjust as needed)

    # Download a date range (adjust as needed)
    start = pd.Timestamp("2024-08-01", tz="UTC")
    end = pd.Timestamp("2025-10-25", tz="UTC")
    node.download_data(
        request_function="request_bars",
        bar_type=bar_type,
        start=start,
        end=end,
        limit=0,
    )

    # Post-download: ensure the instrument exists in the catalog; if missing, write a fallback
    catalog_obj = ParquetDataCatalog(path=str(catalog_dir))
    instruments = catalog_obj.instruments()
    has_btcusdt = any(getattr(inst, "id", None) and inst.id.to_str() == instrument_id.value for inst in (instruments or []))
    if not has_btcusdt:
        fallback_instrument = TestInstrumentProvider.btcusdt_binance()
        catalog_obj.write_data([fallback_instrument])

    # 2) Build a backtest run which reads bars from the catalog and runs our strategy
    venues = [
        BacktestVenueConfig(
            name="BINANCE",
            oms_type="NETTING",
            account_type="CASH",
            starting_balances=[str(Money(100_000.0, USDT))],
            base_currency="USDT",
            book_type="L1_MBP",
            trade_execution=False,
            bar_execution=True,
        )
    ]

    data = [
        BacktestDataConfig(
            catalog_path=str(catalog_dir),
            data_cls="nautilus_trader.model.data:Bar",
            bar_types=[str(bar_type)],
        )
    ]

    engine = BacktestEngineConfig(
        trader_id=TraderId("BACKTESTER-UTV2"),
        logging=LoggingConfig(log_level="INFO"),
        strategies=[
            ImportableStrategyConfig(
                strategy_path="strategies.ut_bot_alerts:UTBotAlertsStrategy",
                config_path="strategies.ut_bot_alerts:UTBotAlertsConfig",
                config={
                    "instrument_id": instrument_id.value,
                    "bar_type": str(bar_type),
                    "key_value": 1.0,
                    "atr_period": 10,
                    "use_heikin_ashi": False,
                },
            )
        ],
    )

    run = BacktestRunConfig(
        venues=venues,
        data=data,
        engine=engine,
        start=str(start),
        end=str(end),
        data_clients=None,
    )

    node = BacktestNode(configs=[run])
    node.run()


if __name__ == "__main__":
    main()


