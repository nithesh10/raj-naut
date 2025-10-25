from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from nautilus_trader.indicators.momentum import RelativeStrengthIndex
from nautilus_trader.model.data import Bar
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.trading.strategy import Strategy
from nautilus_trader.config import StrategyConfig


class RSIMeanRevConfig(StrategyConfig, frozen=True, kw_only=True):  # type: ignore[misc]
    instrument_id: str
    bar_type: str
    period: int = 14
    oversold: float = 30.0
    exit_level: float = 50.0
    trade_size: Decimal | str = Decimal("0.1")


class RSIMeanReversionStrategy(Strategy):
    def __init__(self, config: RSIMeanRevConfig) -> None:  # type: ignore[override]
        super().__init__(config)
        self.instrument_id = InstrumentId.from_str(config.instrument_id)
        from nautilus_trader.model.data import BarType

        self.bar_type = BarType.from_str(config.bar_type)
        self.trade_size = config.trade_size if isinstance(config.trade_size, Decimal) else Decimal(str(config.trade_size))
        self.rsi = RelativeStrengthIndex(config.period)
        self.oversold = config.oversold
        self.exit_level = config.exit_level
        self.position_side = None
        self.instrument = None

    def on_start(self) -> None:
        self.instrument = self.cache.instrument(self.instrument_id)
        if self.instrument is None:
            self.log.error(f"Could not find instrument for {self.instrument_id}")
            self.stop()
            return
        self.subscribe_bars(self.bar_type)

    def on_bar(self, bar: Bar) -> None:
        self.rsi.handle_bar(bar)
        if not self.rsi.initialized:
            return
        value = self.rsi.value * 100.0  # RSI is 0..1 scale in this impl
        if value < self.oversold and self.position_side != OrderSide.BUY:
            self._go_long()
        elif value > self.exit_level and self.position_side == OrderSide.BUY:
            self._close_position()

    def _go_long(self) -> None:
        if not self.portfolio.is_flat(self.instrument_id):
            self._close_position()
        order = self.order_factory.market(
            instrument_id=self.instrument_id,
            order_side=OrderSide.BUY,
            quantity=self.instrument.make_qty(self.trade_size),
        )
        self.submit_order(order)
        self.position_side = OrderSide.BUY

    def _close_position(self) -> None:
        if not self.portfolio.is_flat(self.instrument_id):
            self.close_all_positions(self.instrument_id)
            self.position_side = None

    def on_stop(self) -> None:
        self._close_position()
        self.unsubscribe_bars(self.bar_type)


