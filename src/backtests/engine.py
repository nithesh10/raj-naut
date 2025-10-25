from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import Currency
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.objects import Money


@dataclass
class EngineSetup:
    engine: BacktestEngine


def setup_engine(
    *,
    instrument,
    bars,
    trader_id: str,
    base_currency: str,
    starting_balance: float,
) -> EngineSetup:
    config = BacktestEngineConfig(
        trader_id=trader_id,
        logging=LoggingConfig(log_level="INFO"),
    )
    engine = BacktestEngine(config=config)

    venue = instrument.id.venue
    base_ccy = Currency.from_str(base_currency)

    engine.add_venue(
        venue=venue,
        oms_type=OmsType.NETTING,
        account_type=AccountType.MARGIN,
        base_currency=base_ccy,
        starting_balances=[Money(starting_balance, base_ccy)],
    )
    engine.add_instrument(instrument)
    engine.add_data(bars)
    return EngineSetup(engine=engine)


