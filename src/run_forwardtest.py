from decimal import Decimal
from nautilus_trader.adapters.binance.config import BinanceDataClientConfig
from nautilus_trader.config import ImportableStrategyConfig, TradingNodeConfig
from nautilus_trader.live.node import TradingNode

# Your strategy
from strategies.ut_bot_alerts import UTBotAlertsConfig, UTBotAlertsStrategy

# Configure live Binance data feed
data_config = BinanceDataClientConfig(
    api_key="L8CWKI6Ff7jmonFR2dHQ5ZRI8waADlOdCvqOF6tnME3mtyH0q8imqj6OAAVxjDmW",  # Not needed for public data
    api_secret="ejIzKsxsOIF12dV5UJ5d6ju6npVUTfys4nMOC31z6EAxh8V74O6UMBEXI3SB5fLr",
    account_type="spot",
    testnet=False,
)

config = TradingNodeConfig(
    data_clients={
        "BINANCE": data_config,
    },
    exec_clients={},  # paper trading
    strategies=[
        ImportableStrategyConfig(
            strategy_path="strategies.ut_bot_alerts.UTBotAlertsStrategy",
            config=UTBotAlertsConfig(
                instrument_id="BTCUSDT.BINANCE",
                bar_type="BTCUSDT.BINANCE-1-MINUTE-LAST-EXTERNAL",
                key_value=1.0,
                atr_period=10,
                use_heikin_ashi=False,
                trade_size=Decimal("0.01"),
            ),
        )
    ],
    timeout_connection=30.0,
    timeout_reconciliation=10.0,
)

# Run
node = TradingNode(config=config)

try:
    node.build()
    node.start()
    node.run()
except KeyboardInterrupt:
    print("\nStopping...")
finally:
    node.stop()
    node.dispose()