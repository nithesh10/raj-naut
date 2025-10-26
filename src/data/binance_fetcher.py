from __future__ import annotations

import pandas as pd
import requests
from datetime import datetime

from configs import BinanceDataConfig


class BinanceDataFetcher:
    BASE_URL = "https://api.binance.com"

    def __init__(self, config: BinanceDataConfig):
        self.config = config

    def fetch_klines(self) -> pd.DataFrame:
        start_time = self._date_to_milliseconds(self.config.start_date)
        end_time = self._date_to_milliseconds(self.config.end_date)

        all_data: list[list] = []
        current_start = start_time

        while current_start < end_time:
            endpoint = f"{self.BASE_URL}/api/v3/klines"
            params = {
                "symbol": self.config.symbol,
                "interval": self.config.interval,
                "startTime": current_start,
                "endTime": end_time,
                "limit": self.config.limit,
            }
            response = requests.get(endpoint, params=params, timeout=30)
            response.raise_for_status()
            data = response.json()
            if not data:
                break
            all_data.extend(data)
            current_start = data[-1][0] + 1

        df = pd.DataFrame(
            all_data,
            columns=[
                "timestamp",
                "open",
                "high",
                "low",
                "close",
                "volume",
                "close_time",
                "quote_volume",
                "trades",
                "taker_buy_base",
                "taker_buy_quote",
                "ignore",
            ],
        )
        df = df[["timestamp", "open", "high", "low", "close", "volume"]]
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
        for col in ("open", "high", "low", "close", "volume"):
            df[col] = df[col].astype(float)
        return df

    @staticmethod
    def _date_to_milliseconds(date_str: str) -> int:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return int(dt.timestamp() * 1000)


if __name__ == "__main__":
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