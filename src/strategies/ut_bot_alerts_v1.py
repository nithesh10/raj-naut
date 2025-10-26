from __future__ import annotations

from decimal import Decimal
from typing import Optional
import json
import os
import csv
import datetime as dt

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
    # Variant selection and risk controls
    strategy_variant: str = "ut"  # one of: "ut", "bxtrender", "overbought_oversold"
    trade_direction: str = "both"  # one of: "long_only", "short_only", "both"
    risk_percent: float = 0.1  # percent of account NAV per trade
    take_profit_rr: float = 2.0  # TP multiple of R
    # BXtrender parameters
    short_l1: int = 5
    short_l2: int = 20
    short_l3: int = 15
    long_l1: int = 20
    long_l2: int = 15
    # Overbought/Oversold parameters
    n: int = 5
    # Export controls
    export_signals: bool = False
    export_dir: str | None = None  # default artifacts/signals
    # Combined variant controls
    use_ut: bool = True
    use_bxtrender: bool = False
    use_overbought_oversold: bool = False
    combine_min_signals: int = 1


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

        # Variant helpers
        self._variant = config.strategy_variant.lower()
        self._dir = config.trade_direction.lower()
        self._risk_pct = float(config.risk_percent)
        self._tp_rr = float(config.take_profit_rr)

        # BXtrender state
        self._bx_short_l1 = int(config.short_l1)
        self._bx_short_l2 = int(config.short_l2)
        self._bx_short_l3 = int(config.short_l3)
        self._bx_long_l1 = int(config.long_l1)
        self._bx_long_l2 = int(config.long_l2)
        self._ema_close_s1: Optional[float] = None
        self._ema_close_s2: Optional[float] = None
        self._ema_close_l1: Optional[float] = None
        # T3 EMA chain state (for shortTermXtrender)
        self._t3_len = 5
        self._t3_xe1: Optional[float] = None
        self._t3_xe2: Optional[float] = None
        self._t3_xe3: Optional[float] = None
        self._t3_xe4: Optional[float] = None
        self._t3_xe5: Optional[float] = None
        self._t3_xe6: Optional[float] = None
        self._t3_prev1: Optional[float] = None
        self._t3_prev2: Optional[float] = None

        # Overbought/Oversold state
        self._ooi_n = int(config.n)
        self._ooi_ys1_window: list[float] = []
        self._ooi_rk3: Optional[float] = None
        self._ooi_rk6: Optional[float] = None
        self._ooi_up: Optional[float] = None
        self._ooi_down: Optional[float] = None
        self._ooi_up_prev: Optional[float] = None
        self._ooi_down_prev: Optional[float] = None

        # Export state
        self._export_rows: list[list[str]] = []
        self._export_headers: Optional[list[str]] = None
        self._run_id: str = dt.datetime.utcnow().strftime("%Y%m%dT%H%M%S")

    def on_start(self) -> None:
        self.instrument = self.cache.instrument(self.instrument_id)
        if self.instrument is None:
            self.log.error(f"Could not find instrument for {self.instrument_id}")
            self.stop()
            return
        self.subscribe_bars(self.bar_type)

    def on_bar(self, bar: Bar) -> None:
        if self._variant == "ut":
            self._on_bar_ut(bar)
        elif self._variant == "bxtrender":
            self._on_bar_bxtrender(bar)
        elif self._variant == "overbought_oversold":
            self._on_bar_overbought_oversold(bar)
        elif self._variant == "combined":
            self._on_bar_combined(bar)
        else:
            self.log.warning(f"Unknown strategy_variant '{self._variant}', defaulting to UT.")
            self._on_bar_ut(bar)



    def _calc_src(self, bar: Bar) -> float:
        if self.use_heikin_ashi:
            o = bar.open.as_double()
            h = bar.high.as_double()
            l = bar.low.as_double()
            c = bar.close.as_double()
            # HA close per bar timeframe
            return (o + h + l + c) / 4.0
        return bar.close.as_double()

    def _enter_bracket(self, side: OrderSide, entry_price: float, stop_price: float) -> None:
        if not self.instrument:
            return
        # Prevent overlapping orders/positions (per instrument)
        if not self.portfolio.is_flat(self.instrument_id):
            return
        try:
            active_orders = list(self.cache.orders_open(instrument_id=self.instrument_id))
            if len(active_orders) > 0:
                return
        except Exception:
            # Fallback: if filtering is unsupported, block on any open orders
            if self.cache.orders_open_count() > 0:
                return
        # Risk sizing
        qty = self._calc_risk_qty(entry_price, stop_price)
        if qty <= 0:
            return
        entry_side = side
        exit_side = OrderSide.SELL if side == OrderSide.BUY else OrderSide.BUY
        px_entry = self.instrument.make_price(entry_price)
        px_sl_trig = self.instrument.make_price(stop_price)
        r = abs(entry_price - stop_price)
        tp_price = entry_price + (self._tp_rr * r if side == OrderSide.BUY else -self._tp_rr * r)
        px_tp = self.instrument.make_price(tp_price)
        self.log.info(
            f"Bracket {entry_side.name}: entry={px_entry.to_formatted_str()} sl={px_sl_trig.to_formatted_str()} tp={px_tp.to_formatted_str()}",
            color=LogColor.GREEN,
        )
        bracket = self.order_factory.bracket(
            instrument_id=self.instrument_id,
            order_side=entry_side,
            quantity=self.instrument.make_qty(Decimal(str(qty))),
            tp_price=px_tp,
            sl_trigger_price=px_sl_trig,
        )
        self.submit_order_list(bracket)
        self._position_side = side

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
        # Write export CSV if enabled
        if getattr(self.config, "export_signals", False) and self._export_rows:
            try:
                dest_dir = self.config.export_dir or os.path.join("artifacts", "signals")
                os.makedirs(dest_dir, exist_ok=True)
                inst = str(self.instrument_id).replace("/", "_").replace(".", "_")
                fname = f"signals_{self._variant}_{inst}_{self._run_id}.csv"
                path = os.path.join(dest_dir, fname)
                with open(path, mode="w", newline="") as f:
                    writer = csv.writer(f)
                    if self._export_headers:
                        writer.writerow(self._export_headers)
                    writer.writerows(self._export_rows)
                self.log.info(f"Signals exported -> {path}", color=LogColor.GREEN)
            except Exception as e:
                self.log.error(f"Failed to export signals: {e}")

    # -------------------------------
    # UT variant (original logic)
    # -------------------------------
    def _on_bar_ut(self, bar: Bar) -> None:
        # Update ATR and warmup
        self.atr.handle_bar(bar)
        if not self.atr.initialized:
            self._update_prev(None, self._stop_prev)
            return

        src_now = self._calc_src(bar)
        n_loss = self.key_value * float(self.atr.value)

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

        ema_prev = src_prev
        ema_now = src_now

        above = False
        below = False
        if ema_prev is not None:
            above = (ema_prev <= stop_prev) and (ema_now > stop_now)
            below = (stop_prev <= ema_prev) and (stop_now > ema_now)

        buy = (src_now > stop_now) and above
        sell = (src_now < stop_now) and below

        # Directional filter
        allow_long = self._dir in ("both", "long_only")
        allow_short = self._dir in ("both", "short_only")

        if buy and allow_long:
            sl = bar.low.as_double()
            self._enter_bracket(OrderSide.BUY, entry_price=bar.close.as_double(), stop_price=sl)
        elif sell:
            if allow_short:
                sl = bar.high.as_double()
                self._enter_bracket(OrderSide.SELL, entry_price=bar.close.as_double(), stop_price=sl)
            else:
                # Use sell as exit-only when shorts are disabled
                self._exit_all()

        # Export
        self._export_variant_row(
            bar,
            headers=[
                "variant","timestamp","open","high","low","close","atr","stop","src","buy","sell",
            ],
            values=[
                "ut",
                self._ts_iso(bar),
                f"{bar.open.as_double()}",
                f"{bar.high.as_double()}",
                f"{bar.low.as_double()}",
                f"{bar.close.as_double()}",
                f"{float(self.atr.value)}",
                f"{stop_now}",
                f"{src_now}",
                "1" if buy else "0",
                "1" if sell else "0",
            ],
        )

        # Persist series state
        self._update_prev(src_now, stop_now)

    # -------------------------------
    # BXtrender variant
    # -------------------------------
    def _on_bar_bxtrender(self, bar: Bar) -> None:
        price = bar.close.as_double()
        # EMAs for short/long components
        self._ema_close_s1 = self._ema_update(self._ema_close_s1, price, self._bx_short_l1)
        self._ema_close_s2 = self._ema_update(self._ema_close_s2, price, self._bx_short_l2)
        self._ema_close_l1 = self._ema_update(self._ema_close_l1, price, self._bx_long_l1)

        if self._ema_close_s1 is None or self._ema_close_s2 is None or self._ema_close_l1 is None:
            return

        short_term = self._rsi_update(self._ema_close_s1 - self._ema_close_s2, self._bx_short_l3)
        long_term = self._rsi_update(self._ema_close_l1, self._bx_long_l2)

        if short_term is None or long_term is None:
            return

        short_term -= 50.0
        long_term -= 50.0

        # T3 smoothing of shortTerm
        t3_val = self._t3_update(short_term, self._t3_len)
        if t3_val is None or self._t3_prev1 is None or self._t3_prev2 is None:
            return

        # Signals
        buy = (t3_val > self._t3_prev1 and self._t3_prev1 < self._t3_prev2 and long_term > 0.0)
        sell = (t3_val < self._t3_prev1 and self._t3_prev1 > self._t3_prev2 and long_term < 0.0)

        allow_long = self._dir in ("both", "long_only")
        allow_short = self._dir in ("both", "short_only")

        if buy and allow_long:
            self._enter_bracket(OrderSide.BUY, entry_price=bar.close.as_double(), stop_price=bar.low.as_double())
        elif sell and allow_short:
            self._enter_bracket(OrderSide.SELL, entry_price=bar.close.as_double(), stop_price=bar.high.as_double())

        # Export
        self._export_variant_row(
            bar,
            headers=[
                "variant","timestamp","open","high","low","close","ema_s1","ema_s2","short_term","long_term","t3","buy","sell",
            ],
            values=[
                "bxtrender",
                self._ts_iso(bar),
                f"{bar.open.as_double()}",
                f"{bar.high.as_double()}",
                f"{bar.low.as_double()}",
                f"{bar.close.as_double()}",
                f"{self._ema_close_s1}",
                f"{self._ema_close_s2}",
                f"{short_term}",
                f"{long_term}",
                f"{t3_val}",
                "1" if buy else "0",
                "1" if sell else "0",
            ],
        )

    # -------------------------------
    # Overbought/Oversold variant
    # -------------------------------
    def _on_bar_overbought_oversold(self, bar: Bar) -> None:
        o = bar.open.as_double()
        h = bar.high.as_double()
        l = bar.low.as_double()
        c = bar.close.as_double()
        n = self._ooi_n

        ys1 = (h + l + (2.0 * c)) / 4.0
        self._ooi_ys1_window.append(ys1)
        if len(self._ooi_ys1_window) > n:
            self._ooi_ys1_window.pop(0)

        # EMA of ys1
        self._ooi_rk3 = self._ema_update(self._ooi_rk3, ys1, n)
        if self._ooi_rk3 is None or len(self._ooi_ys1_window) < n:
            return

        # Rolling stdev over last n ys1
        mu = sum(self._ooi_ys1_window) / len(self._ooi_ys1_window)
        var = sum((v - mu) ** 2 for v in self._ooi_ys1_window) / len(self._ooi_ys1_window)
        rk4 = var ** 0.5
        if rk4 == 0:
            return
        rk5 = (ys1 - self._ooi_rk3) * 100.0 / rk4
        self._ooi_rk6 = self._ema_update(self._ooi_rk6, rk5, n)
        if self._ooi_rk6 is None:
            return
        self._ooi_up_prev = self._ooi_up
        self._ooi_down_prev = self._ooi_down
        self._ooi_up = self._ema_update(self._ooi_up, self._ooi_rk6, n)
        self._ooi_down = self._ema_update(self._ooi_down, self._ooi_up if self._ooi_up is not None else rk5, n)

        if self._ooi_up is None or self._ooi_down is None or self._ooi_up_prev is None or self._ooi_down_prev is None:
            return

        buy = (self._ooi_up_prev <= self._ooi_down_prev) and (self._ooi_up > self._ooi_down)
        sell = (self._ooi_up_prev >= self._ooi_down_prev) and (self._ooi_up < self._ooi_down)

        allow_long = self._dir in ("both", "long_only")
        allow_short = self._dir in ("both", "short_only")

        if buy and allow_long:
            self._enter_bracket(OrderSide.BUY, entry_price=c, stop_price=l)
        elif sell and allow_short:
            self._enter_bracket(OrderSide.SELL, entry_price=c, stop_price=h)

        # Export
        self._export_variant_row(
            bar,
            headers=[
                "variant","timestamp","open","high","low","close","ys1","rk3","rk4","rk5","rk6","up","down","buy","sell",
            ],
            values=[
                "overbought_oversold",
                self._ts_iso(bar),
                f"{o}",
                f"{h}",
                f"{l}",
                f"{c}",
                f"{ys1}",
                f"{self._ooi_rk3}",
                f"{rk4}",
                f"{rk5}",
                f"{self._ooi_rk6}",
                f"{self._ooi_up}",
                f"{self._ooi_down}",
                "1" if buy else "0",
                "1" if sell else "0",
            ],
        )

    # -------------------------------
    # Helpers
    # -------------------------------
    def _ema_update(self, prev: Optional[float], value: float, period: int) -> float:
        alpha = 2.0 / (period + 1.0)
        return (value if prev is None else (alpha * value + (1.0 - alpha) * prev))

    def _rsi_update(self, value: float, period: int) -> Optional[float]:
        # Wilder RSI implementation using running averages
        if not hasattr(self, "_rsi_prev_value"):
            self._rsi_prev_value = None  # type: ignore[attr-defined]
            self._rsi_avg_gain = None  # type: ignore[attr-defined]
            self._rsi_avg_loss = None  # type: ignore[attr-defined]
            self._rsi_count = 0  # type: ignore[attr-defined]

        prev = getattr(self, "_rsi_prev_value")
        if prev is None:
            setattr(self, "_rsi_prev_value", value)
            return None
        change = value - prev
        gain = max(change, 0.0)
        loss = max(-change, 0.0)

        if getattr(self, "_rsi_count") < period:
            # Build initial averages
            if getattr(self, "_rsi_avg_gain") is None:
                setattr(self, "_rsi_avg_gain", gain)
                setattr(self, "_rsi_avg_loss", loss)
            else:
                setattr(self, "_rsi_avg_gain", getattr(self, "_rsi_avg_gain") + gain)
                setattr(self, "_rsi_avg_loss", getattr(self, "_rsi_avg_loss") + loss)
            setattr(self, "_rsi_count", getattr(self, "_rsi_count") + 1)
            setattr(self, "_rsi_prev_value", value)
            if getattr(self, "_rsi_count") == period:
                # Convert sums to averages
                setattr(self, "_rsi_avg_gain", getattr(self, "_rsi_avg_gain") / period)
                setattr(self, "_rsi_avg_loss", getattr(self, "_rsi_avg_loss") / period)
            return None

        # Wilder's smoothing
        avg_gain = ((getattr(self, "_rsi_avg_gain") * (period - 1)) + gain) / period
        avg_loss = ((getattr(self, "_rsi_avg_loss") * (period - 1)) + loss) / period
        setattr(self, "_rsi_avg_gain", avg_gain)
        setattr(self, "_rsi_avg_loss", avg_loss)
        setattr(self, "_rsi_prev_value", value)
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        rsi = 100.0 - (100.0 / (1.0 + rs))
        return rsi

    def _t3_update(self, src: float, length: int) -> Optional[float]:
        # Update EMA chain
        self._t3_xe1 = self._ema_update(self._t3_xe1, src, length)
        self._t3_xe2 = self._ema_update(self._t3_xe2, self._t3_xe1, length) if self._t3_xe1 is not None else None
        self._t3_xe3 = self._ema_update(self._t3_xe3, self._t3_xe2, length) if self._t3_xe2 is not None else None
        self._t3_xe4 = self._ema_update(self._t3_xe4, self._t3_xe3, length) if self._t3_xe3 is not None else None
        self._t3_xe5 = self._ema_update(self._t3_xe5, self._t3_xe4, length) if self._t3_xe4 is not None else None
        self._t3_xe6 = self._ema_update(self._t3_xe6, self._t3_xe5, length) if self._t3_xe5 is not None else None
        if self._t3_xe3 is None or self._t3_xe4 is None or self._t3_xe5 is None or self._t3_xe6 is None:
            return None
        b = 0.7
        c1 = -b ** 3
        c2 = 3 * b * b + 3 * b ** 3
        c3 = -6 * b * b - 3 * b - 3 * b ** 3
        c4 = 1 + 3 * b + b ** 3 + 3 * b * b
        t3_now = c1 * self._t3_xe6 + c2 * self._t3_xe5 + c3 * self._t3_xe4 + c4 * self._t3_xe3
        # Track previous two values for cross/turn detection
        self._t3_prev2 = self._t3_prev1
        self._t3_prev1 = t3_now
        return t3_now

    def _calc_risk_qty(self, entry_price: float, stop_price: float) -> float:
        # Compute NAV (sum of total balances if available)
        nav = None
        if self.instrument is not None:
            account = self.cache.account_for_venue(self.instrument.venue)
            if account is not None:
                totals = account.balances_total()
                try:
                    # Sum across currencies (best-effort without FX conversion)
                    nav = sum(m.as_decimal() for m in totals.values())
                except Exception:
                    pass
        if nav is None:
            # Fallback to trade_size as notional hint
            try:
                nav = Decimal(self.trade_size) * Decimal(100)  # rough fallback
            except Exception:
                nav = Decimal(0)
        if nav is None:
            return 0.0
        risk_cash = Decimal(nav) * Decimal(self._risk_pct) / Decimal(100)
        delta = abs(Decimal(entry_price) - Decimal(stop_price))
        if delta <= 0:
            return 0.0
        qty = risk_cash / delta
        # Ensure positive and finite
        if qty <= 0:
            return 0.0
        # Convert to float for make_qty Decimal later
        return float(qty)

    def _export_variant_row(self, bar: Bar, headers: list[str], values: list[str]) -> None:
        if not getattr(self.config, "export_signals", False):
            return
        if self._export_headers is None:
            self._export_headers = headers
        self._export_rows.append(values)

    def _ts_iso(self, bar: Bar) -> str:
        try:
            ts_ns = int(getattr(bar, "ts_event"))
            return dt.datetime.utcfromtimestamp(ts_ns / 1_000_000_000).isoformat() + "Z"
        except Exception:
            return dt.datetime.utcnow().isoformat() + "Z"

    # -------------------------------
    # Compute-only signal helpers
    # -------------------------------
    def _sig_ut(self, bar: Bar) -> tuple[bool, bool, dict]:
        self.atr.handle_bar(bar)
        if not self.atr.initialized:
            self._update_prev(None, self._stop_prev)
            return (False, False, {})
        src_now = self._calc_src(bar)
        n_loss = self.key_value * float(self.atr.value)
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
        ema_prev = src_prev
        ema_now = src_now
        above = False
        below = False
        if ema_prev is not None:
            above = (ema_prev <= stop_prev) and (ema_now > stop_now)
            below = (stop_prev <= ema_prev) and (stop_now > ema_now)
        buy = (src_now > stop_now) and above
        sell = (src_now < stop_now) and below
        # persist state like UT path
        self._update_prev(src_now, stop_now)
        ctx = {
            "ut_src": src_now,
            "ut_stop": stop_now,
            "ut_atr": float(self.atr.value),
        }
        return (buy, sell, ctx)

    def _sig_bx(self, bar: Bar) -> tuple[bool, bool, dict]:
        price = bar.close.as_double()
        self._ema_close_s1 = self._ema_update(self._ema_close_s1, price, self._bx_short_l1)
        self._ema_close_s2 = self._ema_update(self._ema_close_s2, price, self._bx_short_l2)
        self._ema_close_l1 = self._ema_update(self._ema_close_l1, price, self._bx_long_l1)
        if self._ema_close_s1 is None or self._ema_close_s2 is None or self._ema_close_l1 is None:
            return (False, False, {})
        short_term = self._rsi_update(self._ema_close_s1 - self._ema_close_s2, self._bx_short_l3)
        long_term = self._rsi_update(self._ema_close_l1, self._bx_long_l2)
        if short_term is None or long_term is None:
            return (False, False, {})
        short_term -= 50.0
        long_term -= 50.0
        t3_val = self._t3_update(short_term, self._t3_len)
        if t3_val is None or self._t3_prev1 is None or self._t3_prev2 is None:
            return (False, False, {})
        buy = (t3_val > self._t3_prev1 and self._t3_prev1 < self._t3_prev2 and long_term > 0.0)
        sell = (t3_val < self._t3_prev1 and self._t3_prev1 > self._t3_prev2 and long_term < 0.0)
        ctx = {
            "bx_ema_s1": self._ema_close_s1,
            "bx_ema_s2": self._ema_close_s2,
            "bx_short_term": short_term,
            "bx_long_term": long_term,
            "bx_t3": t3_val,
        }
        return (buy, sell, ctx)

    def _sig_ooi(self, bar: Bar) -> tuple[bool, bool, dict]:
        o = bar.open.as_double()
        h = bar.high.as_double()
        l = bar.low.as_double()
        c = bar.close.as_double()
        n = self._ooi_n
        ys1 = (h + l + (2.0 * c)) / 4.0
        self._ooi_ys1_window.append(ys1)
        if len(self._ooi_ys1_window) > n:
            self._ooi_ys1_window.pop(0)
        self._ooi_rk3 = self._ema_update(self._ooi_rk3, ys1, n)
        if self._ooi_rk3 is None or len(self._ooi_ys1_window) < n:
            return (False, False, {})
        mu = sum(self._ooi_ys1_window) / len(self._ooi_ys1_window)
        var = sum((v - mu) ** 2 for v in self._ooi_ys1_window) / len(self._ooi_ys1_window)
        rk4 = var ** 0.5
        if rk4 == 0:
            return (False, False, {})
        rk5 = (ys1 - self._ooi_rk3) * 100.0 / rk4
        self._ooi_rk6 = self._ema_update(self._ooi_rk6, rk5, n)
        if self._ooi_rk6 is None:
            return (False, False, {})
        self._ooi_up_prev = self._ooi_up
        self._ooi_down_prev = self._ooi_down
        self._ooi_up = self._ema_update(self._ooi_up, self._ooi_rk6, n)
        self._ooi_down = self._ema_update(self._ooi_down, self._ooi_up if self._ooi_up is not None else rk5, n)
        if self._ooi_up is None or self._ooi_down is None or self._ooi_up_prev is None or self._ooi_down_prev is None:
            return (False, False, {})
        buy = (self._ooi_up_prev <= self._ooi_down_prev) and (self._ooi_up > self._ooi_down)
        sell = (self._ooi_up_prev >= self._ooi_down_prev) and (self._ooi_up < self._ooi_down)
        ctx = {
            "ooi_ys1": ys1,
            "ooi_rk3": self._ooi_rk3,
            "ooi_rk4": rk4,
            "ooi_rk5": rk5,
            "ooi_rk6": self._ooi_rk6,
            "ooi_up": self._ooi_up,
            "ooi_down": self._ooi_down,
        }
        return (buy, sell, ctx)

    # -------------------------------
    # Combined variant
    # -------------------------------
    def _on_bar_combined(self, bar: Bar) -> None:
        buy_votes = 0
        sell_votes = 0
        ut_buy = ut_sell = bx_buy = bx_sell = oo_buy = oo_sell = False
        ut_ctx: dict = {}
        bx_ctx: dict = {}
        oo_ctx: dict = {}

        if getattr(self.config, "use_ut", False):
            ut_buy, ut_sell, ut_ctx = self._sig_ut(bar)
            buy_votes += 1 if ut_buy else 0
            sell_votes += 1 if ut_sell else 0

        if getattr(self.config, "use_bxtrender", False):
            bx_buy, bx_sell, bx_ctx = self._sig_bx(bar)
            buy_votes += 1 if bx_buy else 0
            sell_votes += 1 if bx_sell else 0

        if getattr(self.config, "use_overbought_oversold", False):
            oo_buy, oo_sell, oo_ctx = self._sig_ooi(bar)
            buy_votes += 1 if oo_buy else 0
            sell_votes += 1 if oo_sell else 0

        min_votes = int(getattr(self.config, "combine_min_signals", 1))
        allow_long = self._dir in ("both", "long_only")
        allow_short = self._dir in ("both", "short_only")
        buy = (buy_votes >= min_votes) and allow_long
        sell = (sell_votes >= min_votes) and allow_short

        if buy:
            self._enter_bracket(OrderSide.BUY, entry_price=bar.close.as_double(), stop_price=bar.low.as_double())
        elif sell:
            self._enter_bracket(OrderSide.SELL, entry_price=bar.close.as_double(), stop_price=bar.high.as_double())

        # Export combined row
        headers = [
            "variant","timestamp","open","high","low","close",
            "ut_buy","ut_sell","ut_src","ut_stop","ut_atr",
            "bx_buy","bx_sell","bx_ema_s1","bx_ema_s2","bx_short_term","bx_long_term","bx_t3",
            "ooi_buy","ooi_sell","ooi_up","ooi_down","ooi_rk3","ooi_rk4","ooi_rk5","ooi_rk6",
            "combined_buy","combined_sell",
        ]
        values = [
            "combined",
            self._ts_iso(bar),
            f"{bar.open.as_double()}", f"{bar.high.as_double()}", f"{bar.low.as_double()}", f"{bar.close.as_double()}",
            "1" if ut_buy else "0", "1" if ut_sell else "0",
            f"{ut_ctx.get('ut_src','')}", f"{ut_ctx.get('ut_stop','')}", f"{ut_ctx.get('ut_atr','')}",
            "1" if bx_buy else "0", "1" if bx_sell else "0",
            f"{bx_ctx.get('bx_ema_s1','')}", f"{bx_ctx.get('bx_ema_s2','')}", f"{bx_ctx.get('bx_short_term','')}", f"{bx_ctx.get('bx_long_term','')}", f"{bx_ctx.get('bx_t3','')}",
            "1" if oo_buy else "0", "1" if oo_sell else "0",
            f"{oo_ctx.get('ooi_up','')}", f"{oo_ctx.get('ooi_down','')}", f"{oo_ctx.get('ooi_rk3','')}", f"{oo_ctx.get('ooi_rk4','')}", f"{oo_ctx.get('ooi_rk5','')}", f"{oo_ctx.get('ooi_rk6','')}",
            "1" if buy else "0", "1" if sell else "0",
        ]
        self._export_variant_row(bar, headers=headers, values=values)


