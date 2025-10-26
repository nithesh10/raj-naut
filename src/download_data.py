from configs import BinanceDataConfig
from data.binance_fetcher import BinanceDataFetcher


config = BinanceDataConfig(
        symbol="BTCUSDT",
        interval="15m",
        start_date="2022-01-01",
        end_date="2025-10-24",
        limit=2500,
    )
fetcher = BinanceDataFetcher(config)
df = fetcher.fetch_klines()
print(df)
df.to_csv("btc_usdt_15m.csv", index=False)