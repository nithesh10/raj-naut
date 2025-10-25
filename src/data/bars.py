from __future__ import annotations

import pandas as pd

from nautilus_trader.model.data import BarType
from nautilus_trader.persistence.wranglers import BarDataWrangler


def convert_to_bars(
    df: pd.DataFrame,
    instrument,
    bar_type_str: str,
):
    bar_type = BarType.from_str(bar_type_str)

    df_indexed = df.copy().set_index("timestamp")
    if df_indexed.index.tzinfo is None:
        df_indexed.index = df_indexed.index.tz_localize("UTC")
    else:
        df_indexed.index = df_indexed.index.tz_convert("UTC")

    wrangler = BarDataWrangler(
        bar_type=bar_type,
        instrument=instrument,
    )

    # ts_init_delta governs the initial timestamp offset; use 0 to let wrangler infer
    bars = wrangler.process(
        data=df_indexed,
        ts_init_delta=0,
    )
    return bars


