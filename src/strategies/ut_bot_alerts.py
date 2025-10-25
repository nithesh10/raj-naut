from __future__ import annotations

from decimal import Decimal
import json

from nautilus_trader.common.enums import LogColor
from nautilus_trader.config import StrategyConfig
from nautilus_trader.indicators.volatility import AverageTrueRange
from nautilus_trader.indicators.averages import MovingAverageType
from nautilus_trader.model.data import Bar
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.trading.strategy import Strategy


class UTBotAlertsConfig(StrategyConfig, frozen=True, kw_only=True):  # type: ignore[misc]
    instrument_id: str
    bar_type: str
    key_value: float = 1.0           # Pine `a` (sensitivity)
    atr_period: int = 10             # Pine `c` (ATR Period)
    use_heikin_ashi: bool = False    # Pine `h` (use HA close as src)
    trade_size: Decimal | str = Decimal("0.1")


class UTBotAlertsStrategy(Strategy):
    """UT Bot Alerts translated 1:1 from the provided PineScript (v4).

    Signals:
      - buy:  src > stop AND crossover(ema(src,1), stop)
      - sell: src < stop AND crossover(stop, ema(src,1))

    Notes:
      - ema(src, 1) == src (used as-is to match Pine behavior)
      - ATR uses Wilder smoothing to match Pine's `atr()`
      - Heikin Ashi `src` uses HA close = (O+H+L+C)/4 for the current bar timeframe
    """

    def __init__(self, config: UTBotAlertsConfig) -> None:  # type: ignore[override]
        super().__init__(config)
        self.instrument_id = InstrumentId.from_str(config.instrument_id)
        from nautilus_trader.model.data import BarType

        self.bar_type = BarType.from_str(config.bar_type)
        self.trade_size = (
            config.trade_size if isinstance(config.trade_size, Decimal) else Decimal(str(config.trade_size))
        )

        # Pine: xATR = atr(c) with Wilder smoothing
        self.atr = AverageTrueRange(config.atr_period, ma_type=MovingAverageType.WILDER, use_previous=True)
        self.key_value = float(config.key_value)
        self.use_heikin_ashi = bool(config.use_heikin_ashi)

        # Stateful series values (previous bar)
        self._stop_prev: float = 0.0  # Pine nz(xATRTrailingStop[1], 0)
        self._src_prev: float | None = None  # Pine src[1]

        self._position_side = None
        self.instrument = None

    def on_start(self) -> None:
        self.instrument = self.cache.instrument(self.instrument_id)
        if self.instrument is None:
            self.log.error(f"Could not find instrument for {self.instrument_id}")
            self.stop()
            return
        self.subscribe_bars(self.bar_type)

    def on_bar(self, bar: Bar) -> None:
        print(bar)
        

        # Update ATR
        self.atr.handle_bar(bar)
        if not self.atr.initialized:
            # Need ATR warmup for valid nLoss
            self._update_prev(None, self._stop_prev)
            return

        # Compute src (HA close or regular close) as Pine `src`
        src_now = self._calc_src(bar)

        # Pine: nLoss = a * xATR
        n_loss = self.key_value * float(self.atr.value)

        # Pine recursive trailing stop update (exact branching)
        stop_prev = float(self._stop_prev)
        src_prev = self._src_prev

        if src_prev is not None and (src_now > stop_prev and src_prev > stop_prev):
            stop_now = max(stop_prev, src_now - n_loss)
        elif src_prev is not None and (src_now < stop_prev and src_prev < stop_prev):
            stop_now = min(stop_prev, src_now + n_loss)
        elif src_now > stop_prev:
            stop_now = src_now - n_loss
        else:
            stop_now = src_now + n_loss

        # Pine: ema = ema(src, 1) -> equals src
        ema_prev = src_prev
        ema_now = src_now

        # crossover(ema, stop) and crossover(stop, ema)
        above = False
        below = False
        if ema_prev is not None:
            # TradingView crossover uses prev <= and curr > semantics generally
            above = (ema_prev <= stop_prev) and (ema_now > stop_now)
            below = (stop_prev <= ema_prev) and (stop_now > ema_now)

        # Pine: buy = src > stop and above; sell = src < stop and below
        buy = (src_now > stop_now) and above
        sell = (src_now < stop_now) and below

        if buy:
            print("buy signal triggered")
            self._enter_long()
        elif sell:
            print("short signal triggered")
            # No short entries in supplied Pine; only exit/flip
            self._exit_all()
        active_orders = self.cache.orders_open(instrument_id=self.instrument_id)
        if active_orders:
            self.log.info(f"Active orders: {active_orders}")
        
        open_positions = self.cache.positions_open(instrument_id=self.instrument_id)
        if open_positions:
            self.log.info(f"Open positions: {open_positions}")
        # Persist series state
        self._update_prev(src_now, stop_now)



    def _calc_src(self, bar: Bar) -> float:
        if self.use_heikin_ashi:
            o = bar.open.as_double()
            h = bar.high.as_double()
            l = bar.low.as_double()
            c = bar.close.as_double()
            # HA close per bar timeframe
            return (o + h + l + c) / 4.0
        return bar.close.as_double()

    def _enter_long(self) -> None:
        if not self.portfolio.is_flat(self.instrument_id):
            self._exit_all()
        order = self.order_factory.market(
            instrument_id=self.instrument_id,
            order_side=OrderSide.BUY,
            quantity=self.instrument.make_qty(self.trade_size),
        )
        self.submit_order(order)
        self._position_side = OrderSide.BUY

    def _exit_all(self) -> None:
        if not self.portfolio.is_flat(self.instrument_id):
            self.close_all_positions(self.instrument_id)
        self._position_side = None

    def _update_prev(self, src_now: float | None, stop_now: float) -> None:
        self._src_prev = src_now
        self._stop_prev = stop_now

    def on_stop(self) -> None:
        self._exit_all()
        self.unsubscribe_bars(self.bar_type)


