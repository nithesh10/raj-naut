from __future__ import annotations

from decimal import Decimal

from nautilus_trader.indicators.averages import SimpleMovingAverage
from nautilus_trader.model.data import Bar
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.trading.strategy import Strategy

from configs import SMACrossConfig


class SMACrossoverStrategy(Strategy):
    def __init__(self, config: SMACrossConfig) -> None:  # type: ignore[override]
        super().__init__(config)
        self.instrument_id = InstrumentId.from_str(config.instrument_id)
        from nautilus_trader.model.data import BarType

        self.bar_type = (
            BarType.from_str(config.bar_type)
            if isinstance(config.bar_type, str)
            else config.bar_type
        )
        self.trade_size = config.trade_size if isinstance(config.trade_size, Decimal) else Decimal(str(config.trade_size))

        self.fast_sma = SimpleMovingAverage(config.fast_period)
        self.slow_sma = SimpleMovingAverage(config.slow_period)

        self.instrument = None
        self.position_side = None
        self.total_signals = 0
        self.buy_signals = 0
        self.sell_signals = 0

    def on_start(self) -> None:
        self.instrument = self.cache.instrument(self.instrument_id)
        if self.instrument is None:
            self.log.error(f"Could not find instrument for {self.instrument_id}")
            self.stop()
            return
        self.subscribe_bars(self.bar_type)
        self.log.info(
            f"Strategy started - {self.instrument_id} | Fast: {self.fast_sma.period}, Slow: {self.slow_sma.period}"
        )

    def on_bar(self, bar: Bar) -> None:
        self.fast_sma.handle_bar(bar)
        self.slow_sma.handle_bar(bar)
        if not self.fast_sma.initialized or not self.slow_sma.initialized:
            return
        fast = self.fast_sma.value
        slow = self.slow_sma.value
        if fast > slow and self.position_side != OrderSide.BUY:
            self._go_long()
        elif fast < slow and self.position_side == OrderSide.BUY:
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
        self.total_signals += 1
        self.buy_signals += 1
        self.log.info(f"LONG signal #{self.total_signals}")

    def _close_position(self) -> None:
        if not self.portfolio.is_flat(self.instrument_id):
            self.close_all_positions(self.instrument_id)
            self.position_side = None
            self.total_signals += 1
            self.sell_signals += 1
            self.log.info(f"EXIT signal #{self.total_signals}")

    def on_stop(self) -> None:
        self._close_position()
        self.unsubscribe_bars(self.bar_type)
        self.log.info("Strategy stopped")
        self.log.info(f"Total signals: {self.total_signals} | Buys: {self.buy_signals} | Sells: {self.sell_signals}")

    def on_reset(self) -> None:
        self.fast_sma.reset()
        self.slow_sma.reset()
        self.position_side = None
        self.total_signals = 0
        self.buy_signals = 0
        self.sell_signals = 0


