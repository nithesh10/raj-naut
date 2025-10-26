<!-- 49a6ee82-1c06-4dfd-bc36-c9921fd8d57c ab38d41d-d748-4f65-89fd-53e126527923 -->
# Add B‑Xtrender and Overbought/Oversold to utbotalerts_v1.py

### Scope

- Keep a single strategy file `src/strategies/ut_bot_alerts_v1.py` exporting one Strategy class with a config switch to select variant:
  - UT (existing), BXtrender, OverboughtOversold
- Add trade direction filters (long-only, short-only, both)
- Add 1% equity risk sizing with SL/TP brackets (TP=2R)

### Config changes in `UTBotAlertsConfig`

- Add fields:
  - `strategy_variant: Literal["ut","bxtrender","overbought_oversold"] = "ut"`
  - `trade_direction: Literal["long_only","short_only","both"] = "both"`
  - `risk_percent: float = 1.0`  (percent of account equity per trade)
  - `take_profit_rr: float = 2.0`
  - BXtrender params: `short_l1:int=5, short_l2:int=20, short_l3:int=15, long_l1:int=20, long_l2:int=15`
  - Overbought/Oversold params: `n:int=5`

### Strategy wiring in `UTBotAlertsStrategy.on_bar`

- Branch by `strategy_variant` to compute signals and stops:
  - UT: keep current stop logic; set SL at alert candle low (long) or high (short)
  - BXtrender:
    - Compute: `ema_s1 = EMA(close, short_l1)`, `ema_s2 = EMA(close, short_l2)`
    - `shortTerm = RSI(ema_s1 - ema_s2, short_l3) - 50`
    - `longTerm = RSI(EMA(close, long_l1), long_l2) - 50`
    - `t3_short = T3(shortTerm, 5)` (implement per Pine t3 function)
    - Buy signal: `t3_short[t] > t3_short[t-1] and t3_short[t-1] < t3_short[t-2] and longTerm > 0`
    - Sell signal: `t3_short[t] < t3_short[t-1] and t3_short[t-1] > t3_short[t-2] and longTerm < 0`
    - SL: use signal bar low/high respectively
  - Overbought/Oversold:
    - `ys1=(H+L+2*C)/4`; `rk3=EMA(ys1,n)`; `rk4=stdev(ys1,n)`; `rk5=(ys1-rk3)*100/rk4`; `rk6=EMA(rk5,n)`; `up=EMA(rk6,n)`; `down=EMA(up,n)`
    - Buy: crossover(up, down); Sell: crossunder(up, down)
    - SL: signal bar low/high respectively
- Apply `trade_direction` to filter signals

### Risk sizing and bracket orders

- Compute risk per unit: `risk_per_unit = abs(entry_price - stop_price) * instrument.contract_multiplier` (or pip value)
- Query equity: venue account NAV; `risk_cash = NAV * (risk_percent/100)`
- Quantity: `qty = floor(risk_cash / risk_per_unit)` → convert via `instrument.make_qty`
- Submit bracket:
  - Market entry
  - Stop-loss at `stop_price`
  - Take-profit at `tp_price = entry_price + take_profit_rr*(entry_price - stop_price)` (mirror for shorts)
  - Reuse bracket/OCO pattern from EMA cross examples; tie child orders to parent

### State and utilities

- Maintain rolling series needed for EMA/RSI/T3; warm-up handling akin to existing ATR warmup
- Helper methods:
  - `_should_long()/_should_short()` per `trade_direction`
  - `_submit_bracket(entry_side, entry_price, stop_price, rr)`
  - `_account_nav()` abstraction to fetch equity

### Validation

- Log signals and computed SL/TP for first 50 events (INFO)
- Backtest quickly via existing `src/run_backtest.py` by setting config to each variant

### Minimal code edits (illustrative snippets)

- Config add:
```startLine:endLine:src/strategies/ut_bot_alerts_v1.py
class UTBotAlertsConfig(StrategyConfig, frozen=True, kw_only=True):
    # ... existing fields ...
    strategy_variant: str = "ut"
    trade_direction: str = "both"
    risk_percent: float = 1.0
    take_profit_rr: float = 2.0
    short_l1: int = 5
    short_l2: int = 20
    short_l3: int = 15
    long_l1: int = 20
    long_l2: int = 15
    n: int = 5
```

- Variant dispatch:
```startLine:endLine:src/strategies/ut_bot_alerts_v1.py
def on_bar(self, bar: Bar) -> None:
    if self.config.strategy_variant == "ut":
        return self._on_bar_ut(bar)
    elif self.config.strategy_variant == "bxtrender":
        return self._on_bar_bxtrender(bar)
    else:
        return self._on_bar_overbought_oversold(bar)
```

- Bracket submit (conceptual):
```startLine:endLine:src/strategies/ut_bot_alerts_v1.py
qty = self._calc_risk_qty(entry_price, stop_price)
parent = self.order_factory.market(self.instrument_id, side, self.instrument.make_qty(qty))
sl = self.order_factory.stop(self.instrument_id, opposite_side, stop_price, parent_id=parent.id)
tp = self.order_factory.limit(self.instrument_id, opposite_side, tp_price, parent_id=parent.id, oco_with=sl.id)
self.submit_order(parent); self.submit_order(sl); self.submit_order(tp)
```

### To-dos

- [ ] Extend UTBotAlertsConfig with variant, direction, risk and indicator params
- [ ] Refactor on_bar into UT/BXtrender/O-O handlers with direction filter
- [ ] Implement BXtrender indicators (EMA/RSI/T3) and signals
- [ ] Implement Overbought/Oversold (up/down) and signals
- [ ] Implement 1% equity risk sizing and qty calc
- [ ] Submit bracket orders with SL at signal bar and TP 2R
- [ ] Adapt UT path to use bracket and direction filter
- [ ] Add signal/SL/TP logging and run quick backtests per variant