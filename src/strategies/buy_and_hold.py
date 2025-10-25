from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from nautilus_trader.model.data import Bar
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.trading.strategy import Strategy
from nautilus_trader.config import StrategyConfig


class BuyAndHoldConfig(StrategyConfig, frozen=True, kw_only=True):  # type: ignore[misc]
    instrument_id: str
    bar_type: str
    trade_size: Decimal | str = Decimal("0.1")


class BuyAndHoldStrategy(Strategy):
    def __init__(self, config: BuyAndHoldConfig) -> None:  # type: ignore[override]
        super().__init__(config)
        self.instrument_id = InstrumentId.from_str(config.instrument_id)
        from nautilus_trader.model.data import BarType

        self.bar_type = BarType.from_str(config.bar_type)
        self.trade_size = config.trade_size if isinstance(config.trade_size, Decimal) else Decimal(str(config.trade_size))
        self.entered = False
        self.instrument = None

    def on_start(self) -> None:
        self.instrument = self.cache.instrument(self.instrument_id)
        if self.instrument is None:
            self.log.error(f"Could not find instrument for {self.instrument_id}")
            self.stop()
            return
        self.subscribe_bars(self.bar_type)

    def on_bar(self, bar: Bar) -> None:
        if not self.entered:
            order = self.order_factory.market(
                instrument_id=self.instrument_id,
                order_side=OrderSide.BUY,
                quantity=self.instrument.make_qty(self.trade_size),
            )
            self.submit_order(order)
            self.entered = True

    def on_stop(self) -> None:
        self.unsubscribe_bars(self.bar_type)


