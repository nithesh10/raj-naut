from __future__ import annotations

import pandas as pd


def validate_dataframe(df: pd.DataFrame) -> None:
    if df.isnull().any().any():
        raise ValueError("Null values found in data")
    if not (df["high"] >= df["low"]).all():
        raise ValueError("High < Low in some bars")
    if not (df["high"] >= df["open"]).all():
        raise ValueError("High < Open in some bars")
    if not (df["high"] >= df["close"]).all():
        raise ValueError("High < Close in some bars")
    if not (df["low"] <= df["open"]).all():
        raise ValueError("Low > Open in some bars")
    if not (df["low"] <= df["close"]).all():
        raise ValueError("Low > Close in some bars")
    if not (df["volume"] >= 0).all():
        raise ValueError("Negative volume found")


def prepare_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out = out.sort_values("timestamp").reset_index(drop=True)
    out = out.drop_duplicates(subset=["timestamp"], keep="last")
    validate_dataframe(out)
    return out


