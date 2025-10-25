from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from nautilus_trader.indicators.trend import MovingAverageConvergenceDivergence
from nautilus_trader.indicators.averages import SimpleMovingAverage
from nautilus_trader.model.data import Bar
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.trading.strategy import Strategy
from nautilus_trader.config import StrategyConfig


class MACDCrossConfig(StrategyConfig, frozen=True, kw_only=True):  # type: ignore[misc]
    instrument_id: str
    bar_type: str
    fast_period: int = 12
    slow_period: int = 26
    signal_period: int = 9
    trade_size: Decimal | str = Decimal("0.1")


class MACDCrossoverStrategy(Strategy):
    def __init__(self, config: MACDCrossConfig) -> None:  # type: ignore[override]
        super().__init__(config)
        self.instrument_id = InstrumentId.from_str(config.instrument_id)
        from nautilus_trader.model.data import BarType

        self.bar_type = BarType.from_str(config.bar_type)
        self.trade_size = config.trade_size if isinstance(config.trade_size, Decimal) else Decimal(str(config.trade_size))
        self.macd = MovingAverageConvergenceDivergence(config.fast_period, config.slow_period)
        self.signal = SimpleMovingAverage(config.signal_period)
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
        self.macd.handle_bar(bar)
        if self.macd.initialized:
            self.signal.update_raw(self.macd.value)
        if not (self.macd.initialized and self.signal.initialized):
            return
        if self.macd.value > self.signal.value and self.position_side != OrderSide.BUY:
            self._go_long()
        elif self.macd.value < self.signal.value and self.position_side == OrderSide.BUY:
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


