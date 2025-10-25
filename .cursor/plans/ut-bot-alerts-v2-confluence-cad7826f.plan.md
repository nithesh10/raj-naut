<!-- cad7826f-6e4c-425f-9926-20f25f6cae75 453191a8-7185-4df0-96d4-841437d82fc3 -->
# UT Bot Alerts v2 (1m) with multi-signal confluence, 2% risk, 1:2 RR

### Scope

- Add a new `UTBotAlertsV2Config` and `UTBotAlertsV2Strategy` inside `src/strategies/ut_bot_alerts.py`.
- Use 1m bars for UT Bot entry timing; confirm with:
- `signals/signals_bxtrend_puppy.py` (Puppy Therapy) computed on 15m bars (aggregated from 1m)
- `signals/signals_overbought_oversold.py` (OOI) computed on 15m bars (that class internally resamples to 30m as needed)
- Entry only when all three indicate buy on/at the current 1m bar timestamp.
- SL = entry bar low − 1 tick; TP = entry + 2×(entry − SL); risk 2% of account per trade.

### Files and changes

- `src/strategies/ut_bot_alerts.py`
- Add `UTBotAlertsV2Config(StrategyConfig)` with:
  - `instrument_id: str`, `bar_type: str` (use 1m timeframe), `risk_pct: float = 0.02`, `history_bars: int = 1500`, `use_heikin_ashi: bool = False` (same semantics as v1), and UT params (`key_value`, `atr_period`).
- Add `UTBotAlertsV2Strategy(Strategy)`:
  - Reuse UT Bot ATR/stop logic from v1 to produce a boolean `ut_buy_signal` on each 1m bar.
  - Maintain rolling OHLCV buffers for 1m in-memory; build a pandas DataFrame with UTC DatetimeIndex.
  - Aggregate to 15m with `df.resample('15T').agg({open:first, high:max, low:min, close:last, volume:sum})` for the confirmers.
  - Compute confirmers:
  - Instantiate `BXtrendPuppyTherapy(15m_df)` and call `calculate_puppy_therapy_signals()` → treat `signals == 1` as buy.
  - Instantiate `OverboughtOversoldIndicator(15m_df)` and call `calculate_all_signals()` → treat `combined == 1` as buy.
  - Align 15m confirmations to current 1m bar time via forward-fill/reindex; require both to be buy at the current timestamp.
  - On `ut_buy_signal` AND both confirmers == buy AND portfolio is flat:
  - Determine entry price as current bar close (market entry).
  - Compute tick size from `instrument.price_increment`; set `sl_price = entry_bar.low - 1*tick`.
  - Compute risk per trade = `equity * risk_pct` (use portfolio equity); `risk_per_unit = entry - sl_price` in quote ccy; `qty = clamp_to_increment(risk_per_trade / risk_per_unit)`; convert via `instrument.make_qty`.
  - Submit a bracket (or market + OCO):
    - Market Buy now
    - Stop Market Sell at `sl_price`
    - Limit Sell TP at `tp_price = entry + 2*(entry - sl_price)`
  - Mark internal state to avoid duplicate entries on the same bar.
  - On exit (stop or TP), clear state; no shorting.
  - Respect `history_bars` cap and avoid heavy recomputation (only resample and compute signals on new closed 1m bars).

- Optional runner/examples (only if requested later):
- Update `src/ut_bot_alerts_sandbox.py` to show how to instantiate and run `UTBotAlertsV2Strategy` with 1m `bar_type` for target instrument.

### Risk and rounding details

- Use instrument increments for price and quantity rounding.
- If bracket OCO is not available in the current provider, place stop and limit as separate reduce-only orders and cancel the sibling on fill.
- Ensure conversions are correct for quote/base currency and derivatives; default to linear contract assumptions unless instrument metadata dictates otherwise.

### Configuration example

- `UTBotAlertsV2Config(instrument_id="BINANCE:BTC-USDT-PERPETUAL", bar_type="BINANCE:BTC-USDT-PERPETUAL:1m", risk_pct=0.02, key_value=1.0, atr_period=10, use_heikin_ashi=False)`

### Acceptance

- Enters long only when UT(1m) + Puppy(15m) + OOI(15m) are all buy.
- SL at entry bar low − 1 tick; TP at 2× SL distance.
- Position size risks ~2% of account equity per trade.
- Clean start/stop, no dangling orders, and logs key decisions.

### To-dos

- [ ] Add UTBotAlertsV2Config with risk_pct and params
- [ ] Add 1m OHLCV buffers and pandas DataFrame builder
- [ ] Port UT buy-signal calc from v1 (1m)
- [ ] Aggregate 1m DataFrame to 15m for confirmations
- [ ] Compute Puppy and OOI buy signals from 15m data
- [ ] Align 15m confirms to current 1m bar time
- [ ] Implement 2% risk sizing with tick-aware SL/TP
- [ ] Submit market+OCO (stop+limit) and manage lifecycle
- [ ] Add concise logs for signals, entry, SL/TP, qty