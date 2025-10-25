"""
Complete Binance OHLC Backtesting System
Downloads data from Binance, converts to Nautilus format, and backtests SMA strategy.
"""

import pandas as pd
import requests
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.backtest.engine import BacktestEngineConfig
from nautilus_trader.config import StrategyConfig
from nautilus_trader.core.message import Event
from nautilus_trader.indicators.averages import SimpleMovingAverage
from nautilus_trader.model.currencies import Currency
from nautilus_trader.model.data import Bar
from nautilus_trader.model.data import BarType
from nautilus_trader.model.enums import AccountType, OrderSide, OmsType
from nautilus_trader.model.identifiers import InstrumentId, Venue
from nautilus_trader.model.instruments import CryptoPerpetual
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.persistence.wranglers import BarDataWrangler
from nautilus_trader.trading.strategy import Strategy


# =====================================================================
# CONFIGURATION CLASSES
# =====================================================================

# =====================================================================
# CONFIGURATION CLASSES
# =====================================================================

@dataclass
class BinanceDataConfig:
    """Configuration for Binance data download."""
    
    symbol: str = "BTCUSDT"  # Trading pair
    interval: str = "1h"  # Timeframe: 1m, 3m, 5m, 15m, 30m, 1h, 2h, 4h, 6h, 8h, 12h, 1d, 3d, 1w, 1M
    start_date: str = "2024-01-01"  # Start date (YYYY-MM-DD)
    end_date: str = "2024-06-01"  # End date (YYYY-MM-DD)
    limit: int = 1000  # Max bars per request (Binance limit is 1000)
    
    def to_nautilus_bar_type(self, venue: str = "BINANCE") -> str:
        """Convert config to Nautilus bar type string."""
        # Map Binance intervals to Nautilus format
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


class SMACrossConfig(StrategyConfig, frozen=True, kw_only=True):
    """Configuration for SMA Crossover Strategy."""
    
    instrument_id: str = "BTCUSDT.BINANCE"
    bar_type: str = "BTCUSDT.BINANCE-1-HOUR-LAST-EXTERNAL"
    fast_period: int = 10
    slow_period: int = 20
    trade_size: str = "0.01"  # Use string for Decimal serialization
    order_id_tag: str = "001"


@dataclass
class BacktestConfig:
    """Configuration for backtest setup."""
    
    starting_balance: float = 100_000.0
    base_currency: str = "USDT"
    leverage: int = 10
    margin_init: float = 0.1  # 10x leverage
    margin_maint: float = 0.05
    maker_fee: float = 0.0002
    taker_fee: float = 0.0004

# =====================================================================
# BINANCE DATA FETCHER
# =====================================================================

class BinanceDataFetcher:
    """Fetch OHLCV data from Binance public API."""
    
    BASE_URL = "https://api.binance.com"
    
    def __init__(self, config: BinanceDataConfig):
        self.config = config
    
    def fetch_klines(self) -> pd.DataFrame:
        """
        Fetch klines (candlestick data) from Binance.
        
        Returns
        -------
        pd.DataFrame
            DataFrame with columns: timestamp, open, high, low, close, volume
        """
        print(f"Fetching {self.config.symbol} {self.config.interval} data from Binance...")
        
        start_time = self._date_to_milliseconds(self.config.start_date)
        end_time = self._date_to_milliseconds(self.config.end_date)
        
        all_data = []
        current_start = start_time
        
        while current_start < end_time:
            # Construct API endpoint
            endpoint = f"{self.BASE_URL}/api/v3/klines"
            params = {
                "symbol": self.config.symbol,
                "interval": self.config.interval,
                "startTime": current_start,
                "endTime": end_time,
                "limit": self.config.limit,
            }
            
            # Make request
            response = requests.get(endpoint, params=params)
            response.raise_for_status()
            
            data = response.json()
            
            if not data:
                break
            
            all_data.extend(data)
            
            # Update start time for next batch
            current_start = data[-1][0] + 1  # Last timestamp + 1ms
            
            print(f"Fetched {len(data)} bars (Total: {len(all_data)})")
        
        # Convert to DataFrame
        df = pd.DataFrame(all_data, columns=[
            'timestamp', 'open', 'high', 'low', 'close', 'volume',
            'close_time', 'quote_volume', 'trades', 'taker_buy_base',
            'taker_buy_quote', 'ignore'
        ])
        
        # Keep only needed columns
        df = df[['timestamp', 'open', 'high', 'low', 'close', 'volume']]
        
        # Convert types
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        df['open'] = df['open'].astype(float)
        df['high'] = df['high'].astype(float)
        df['low'] = df['low'].astype(float)
        df['close'] = df['close'].astype(float)
        df['volume'] = df['volume'].astype(float)
        
        print(f"OK Successfully fetched {len(df)} bars")
        print(f"  Date range: {df['timestamp'].min()} to {df['timestamp'].max()}")
        
        return df
    
    @staticmethod
    def _date_to_milliseconds(date_str: str) -> int:
        """Convert date string to milliseconds timestamp."""
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return int(dt.timestamp() * 1000)


# =====================================================================
# DATA PREPARATION
# =====================================================================

class DataPreparator:
    """Prepare Binance data for NautilusTrader backtesting."""
    
    @staticmethod
    def validate_dataframe(df: pd.DataFrame) -> None:
        """Validate OHLCV data integrity."""
        print("Validating data...")
        
        # Check for nulls
        if df.isnull().any().any():
            raise ValueError("Null values found in data")
        
        # OHLC logic validation
        if not (df['high'] >= df['low']).all():
            raise ValueError("High < Low in some bars")
        
        if not (df['high'] >= df['open']).all():
            raise ValueError("High < Open in some bars")
        
        if not (df['high'] >= df['close']).all():
            raise ValueError("High < Close in some bars")
        
        if not (df['low'] <= df['open']).all():
            raise ValueError("Low > Open in some bars")
        
        if not (df['low'] <= df['close']).all():
            raise ValueError("Low > Close in some bars")
        
        if not (df['volume'] >= 0).all():
            raise ValueError("Negative volume found")
        
        print("OK Data validation passed")
    
    @staticmethod
    def prepare_dataframe(df: pd.DataFrame) -> pd.DataFrame:
        """Prepare and clean DataFrame."""
        df = df.copy()
        
        # Sort by timestamp
        df = df.sort_values('timestamp').reset_index(drop=True)
        
        # Remove duplicates
        df = df.drop_duplicates(subset=['timestamp'], keep='last')
        
        # Validate
        DataPreparator.validate_dataframe(df)
        
        return df
    
    @staticmethod
    def create_instrument(
        symbol: str,
        venue: str = "BINANCE",
        price_precision: int = 2,
        size_precision: int = 6,
        margin_init: float = 0.1,
        margin_maint: float = 0.05,
        maker_fee: float = 0.0002,
        taker_fee: float = 0.0004,
    ):
        """Create a crypto perpetual instrument."""
        from nautilus_trader.model.identifiers import Symbol
        
        # Parse base and quote currencies
        if "USDT" in symbol:
            base = symbol.replace("USDT", "")
            quote = "USDT"
        elif "USD" in symbol:
            base = symbol.replace("USD", "")
            quote = "USD"
        else:
            raise ValueError(f"Cannot parse currencies from symbol: {symbol}")
        
        base_currency = Currency.from_str(base)
        quote_currency = Currency.from_str(quote)
        
        instrument = CryptoPerpetual(
            instrument_id=InstrumentId(
                symbol=Symbol(symbol),
                venue=Venue(venue),
            ),
            raw_symbol=Symbol(symbol),
            base_currency=base_currency,
            quote_currency=quote_currency,
            settlement_currency=quote_currency,
            is_inverse=False,
            price_precision=price_precision,
            size_precision=size_precision,
            price_increment=Price.from_str(f"0.{'0' * (price_precision - 1)}1"),
            size_increment=Quantity.from_str(f"0.{'0' * (size_precision - 1)}1"),
            max_quantity=Quantity.from_str("9000.0"),
            min_quantity=Quantity.from_str(f"0.{'0' * (size_precision - 1)}1"),
            max_notional=None,
            min_notional=Money(10.00, quote_currency),
            max_price=Price.from_str("1000000.0"),
            min_price=Price.from_str("0.01"),
            margin_init=Decimal(str(margin_init)),
            margin_maint=Decimal(str(margin_maint)),
            maker_fee=Decimal(str(maker_fee)),
            taker_fee=Decimal(str(taker_fee)),
            ts_event=0,
            ts_init=0,
        )
        
        return instrument
    
    @staticmethod
    def convert_to_bars(
        df: pd.DataFrame,
        instrument,
        bar_type_str: str,
    ) -> list:
        """Convert DataFrame to Nautilus Bar objects."""
        from nautilus_trader.model.data import BarType
        from nautilus_trader.model.enums import BarAggregation
        
        print(f"Converting to Nautilus bars (bar_type: {bar_type_str})...")
        
        bar_type = BarType.from_str(bar_type_str)
        
        # Calculate period in nanoseconds based on aggregation
        bar_spec = bar_type.spec
        aggregation = bar_spec.aggregation
        step = bar_spec.step
        
        # Map aggregation to nanoseconds
        if aggregation == BarAggregation.SECOND:
            period_ns = step * 1_000_000_000
        elif aggregation == BarAggregation.MINUTE:
            period_ns = step * 60_000_000_000
        elif aggregation == BarAggregation.HOUR:
            period_ns = step * 3_600_000_000_000
        elif aggregation == BarAggregation.DAY:
            period_ns = step * 86_400_000_000_000
        elif aggregation == BarAggregation.WEEK:
            period_ns = step * 604_800_000_000_000
        elif aggregation == BarAggregation.MONTH:
            period_ns = step * 2_592_000_000_000_000  # Approximate 30 days
        else:
            period_ns = 0
        
        # Prepare DataFrame - set timestamp as index
        df_indexed = df.copy()
        df_indexed = df_indexed.set_index('timestamp')
        
        # Ensure timezone awareness (UTC)
        if df_indexed.index.tzinfo is None:
            df_indexed.index = df_indexed.index.tz_localize('UTC')
        else:
            df_indexed.index = df_indexed.index.tz_convert('UTC')
        
        # Create wrangler
        wrangler = BarDataWrangler(
            bar_type=bar_type,
            instrument=instrument,
        )
        
        # Process
        bars = wrangler.process(
            data=df_indexed,
            ts_init_delta=period_ns,
        )
        
        print(f"OK Converted {len(bars)} bars")
        
        return bars

# =====================================================================
# SMA CROSSOVER STRATEGY
# =====================================================================

class SMACrossoverStrategy(Strategy):
    """
    Simple Moving Average Crossover Strategy.
    
    Buy when fast SMA crosses above slow SMA.
    Sell when fast SMA crosses below slow SMA.
    """
    
    def __init__(self, config: SMACrossConfig) -> None:
        super().__init__(config)
        
        # Configuration
        self.instrument_id = InstrumentId.from_str(config.instrument_id)
        # Ensure bar_type is a BarType instance
        self.bar_type = (
            BarType.from_str(config.bar_type)
            if isinstance(config.bar_type, str)
            else config.bar_type
        )
        self.trade_size = config.trade_size
        
        # Indicators
        self.fast_sma = SimpleMovingAverage(config.fast_period)
        self.slow_sma = SimpleMovingAverage(config.slow_period)
        
        # State
        self.instrument = None
        self.position_side = None
        
        # Statistics
        self.total_signals = 0
        self.buy_signals = 0
        self.sell_signals = 0
    
    def on_start(self) -> None:
        """Actions to perform on strategy start."""
        self.instrument = self.cache.instrument(self.instrument_id)
        if self.instrument is None:
            self.log.error(f"Could not find instrument for {self.instrument_id}")
            self.stop()
            return
        
        # Subscribe to bar data
        self.subscribe_bars(self.bar_type)
        
        self.log.info(f"Strategy started - {self.instrument_id}")
        self.log.info(f"Fast SMA: {self.fast_sma.period}, Slow SMA: {self.slow_sma.period}")
    
    def on_bar(self, bar: Bar) -> None:
        """Handle bar updates."""
        # Update indicators
        self.fast_sma.handle_bar(bar)
        self.slow_sma.handle_bar(bar)
        
        # Wait for warmup
        if not self.fast_sma.initialized or not self.slow_sma.initialized:
            return
        
        # Get values
        fast = self.fast_sma.value
        slow = self.slow_sma.value
        
        # Log every 100 bars
        if self.fast_sma.count % 100 == 0:
            self.log.info(
                f"Bar {self.fast_sma.count}: "
                f"Price={bar.close}, Fast={fast:.2f}, Slow={slow:.2f}"
            )
        
        # Trading logic
        if fast > slow and self.position_side != OrderSide.BUY:
            self._go_long()
        elif fast < slow and self.position_side == OrderSide.BUY:
            self._close_position()
    
    def _go_long(self) -> None:
        """Enter long position."""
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
        """Close all positions."""
        if not self.portfolio.is_flat(self.instrument_id):
            self.close_all_positions(self.instrument_id)
            self.position_side = None
            self.total_signals += 1
            self.sell_signals += 1
            
            self.log.info(f"EXIT signal #{self.total_signals}")
    
    def on_stop(self) -> None:
        """Actions to perform when strategy stops."""
        self._close_position()
        self.unsubscribe_bars(self.bar_type)
        
        self.log.info("Strategy stopped")
        self.log.info(f"Total signals: {self.total_signals}")
        self.log.info(f"Buy signals: {self.buy_signals}")
        self.log.info(f"Sell signals: {self.sell_signals}")
    
    def on_reset(self) -> None:
        """Reset strategy state."""
        self.fast_sma.reset()
        self.slow_sma.reset()
        self.position_side = None
        self.total_signals = 0
        self.buy_signals = 0
        self.sell_signals = 0


# =====================================================================
# BACKTEST ENGINE
# =====================================================================

class BacktestRunner:
    """Run backtest with configurable parameters."""
    
    def __init__(
        self,
        data_config: BinanceDataConfig,
        strategy_config: SMACrossConfig,
        backtest_config: BacktestConfig,
    ):
        self.data_config = data_config
        self.strategy_config = strategy_config
        self.backtest_config = backtest_config
        self.engine = None
    
    def run(self) -> BacktestEngine:
        """Execute complete backtest workflow."""
        
        print("\n" + "=" * 80)
        print("NAUTILUS TRADER - BINANCE BACKTEST")
        print("=" * 80)
        
        # Step 1: Fetch data
        fetcher = BinanceDataFetcher(self.data_config)
        df = fetcher.fetch_klines()
        
        # Step 2: Prepare data
        df = DataPreparator.prepare_dataframe(df)
        
        # Step 3: Create instrument
        instrument = DataPreparator.create_instrument(
            symbol=self.data_config.symbol,
            margin_init=self.backtest_config.margin_init,
            margin_maint=self.backtest_config.margin_maint,
            maker_fee=self.backtest_config.maker_fee,
            taker_fee=self.backtest_config.taker_fee,
        )
        
        # Step 4: Convert to bars
        bar_type_str = self.data_config.to_nautilus_bar_type()
        bars = DataPreparator.convert_to_bars(df, instrument, bar_type_str)
        
        # Step 5: Setup engine
        self.engine = self._setup_engine(instrument, bars)
        
        # Step 6: Add strategy
        strategy = SMACrossoverStrategy(config=self.strategy_config)
        self.engine.add_strategy(strategy)
        
        # Step 7: Run backtest
        print("\n" + "=" * 80)
        print("RUNNING BACKTEST")
        print("=" * 80)
        
        self.engine.run()
        
        # Step 8: Display results
        self._display_results()
        
        return self.engine
    
    def _setup_engine(self, instrument, bars) -> BacktestEngine:
        """Setup and configure backtest engine."""
        from nautilus_trader.config import LoggingConfig
        
        print("\nSetting up backtest engine...")
        
        # Create engine with proper config
        config = BacktestEngineConfig(
            trader_id="BACKTESTER-001",
            logging=LoggingConfig(log_level="INFO"),
        )
        engine = BacktestEngine(config=config)
        
        # Add venue
        venue = instrument.id.venue
        base_currency = Currency.from_str(self.backtest_config.base_currency)
        
        engine.add_venue(
            venue=venue,
            oms_type=OmsType.NETTING,
            account_type=AccountType.MARGIN,
            base_currency=base_currency,
            starting_balances=[
                Money(self.backtest_config.starting_balance, base_currency)
            ],
        )
        
        # Add instrument and data
        engine.add_instrument(instrument)
        engine.add_data(bars)
        
        print("OK Engine configured")
        
        return engine
    
    def _display_results(self) -> None:
        """Display backtest results."""
        print("\n" + "=" * 80)
        print("BACKTEST RESULTS")
        print("=" * 80)
        
        # Get instrument venue
        instrument_id = InstrumentId.from_str(self.strategy_config.instrument_id)
        venue = instrument_id.venue
        
        # Account report
        print("\n--- ACCOUNT SUMMARY ---")
        account_report = self.engine.trader.generate_account_report(venue)
        print(account_report)
        
        # Order fills report
        print("\n--- ORDER FILLS ---")
        fills_report = self.engine.trader.generate_order_fills_report()
        print(fills_report)
        
        # Positions report
        print("\n--- POSITIONS ---")
        positions_report = self.engine.trader.generate_positions_report()
        print(positions_report)


# =====================================================================
# MAIN EXECUTION
# =====================================================================

def main():
    """Main execution function with configurable parameters."""
    
    # ===== CONFIGURATION =====
    # Modify these parameters as needed
    
    # Data configuration
    data_config = BinanceDataConfig(
        symbol="BTCUSDT",           # Trading pair
        interval="1h",              # Timeframe: 1m, 5m, 15m, 1h, 4h, 1d, etc.
        start_date="2024-01-01",    # Start date
        end_date="2024-06-01",      # End date
        limit=1000,                 # Bars per request
    )
    
    # Strategy configuration
    strategy_config = SMACrossConfig(
        instrument_id=f"{data_config.symbol}.BINANCE",
        bar_type=data_config.to_nautilus_bar_type(),
        fast_period=10,             # Fast SMA period
        slow_period=30,             # Slow SMA period
        trade_size=Decimal("0.1"),  # Position size
    )
    
    # Backtest configuration
    backtest_config = BacktestConfig(
        starting_balance=100_000.0,  # Starting capital
        base_currency="USDT",        # Base currency
        leverage=10,                 # Leverage
        margin_init=0.1,             # Initial margin (10x = 0.1)
        margin_maint=0.05,           # Maintenance margin
        maker_fee=0.0002,            # 0.02%
        taker_fee=0.0004,            # 0.04%
    )
    
    # ===== RUN BACKTEST =====
    runner = BacktestRunner(
        data_config=data_config,
        strategy_config=strategy_config,
        backtest_config=backtest_config,
    )
    
    engine = runner.run()
    
    return engine


if __name__ == "__main__":
    engine = main()