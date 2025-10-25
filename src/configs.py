from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal


@dataclass
class BinanceDataConfig:
    symbol: str = "BTCUSDT"
    interval: str = "1h"
    start_date: str = "2024-01-01"
    end_date: str = "2024-06-01"
    limit: int = 1000

    def to_nautilus_bar_type(self, venue: str = "BINANCE") -> str:
        interval_map = {
            "1m": "1-MINUTE",
            "3m": "3-MINUTE",
            "5m": "5-MINUTE",
            "15m": "15-MINUTE",
            "30m": "30-MINUTE",
            "1h": "1-HOUR",
            "2h": "2-HOUR",
            "4h": "4-HOUR",
            "6h": "6-HOUR",
            "8h": "8-HOUR",
            "12h": "12-HOUR",
            "1d": "1-DAY",
            "3d": "3-DAY",
            "1w": "1-WEEK",
            "1M": "1-MONTH",
        }
        nautilus_interval = interval_map.get(self.interval, "1-HOUR")
        return f"{self.symbol}.{venue}-{nautilus_interval}-LAST-EXTERNAL"


# Strategy configs are defined per-strategy. Provide a common base to avoid import cycles.
try:
    # Import the real base from Nautilus
    from nautilus_trader.config import StrategyConfig as _NTStrategyConfig
except Exception:  # pragma: no cover - safeguard
    class _NTStrategyConfig:  # type: ignore
        pass


class SMACrossConfig(_NTStrategyConfig, frozen=True, kw_only=True):  # type: ignore[misc]
    instrument_id: str = "BTCUSDT.BINANCE"
    bar_type: str = "BTCUSDT.BINANCE-1-HOUR-LAST-EXTERNAL"
    fast_period: int = 10
    slow_period: int = 20
    trade_size: Decimal | str = Decimal("0.01")
    order_id_tag: str = "001"


@dataclass
class BacktestConfig:
    starting_balance: float = 100_000.0
    base_currency: str = "USDT"
    leverage: int = 10
    margin_init: float = 0.1
    margin_maint: float = 0.05
    maker_fee: float = 0.0002
    taker_fee: float = 0.0004


