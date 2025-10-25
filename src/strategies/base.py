from __future__ import annotations

from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.trading.strategy import Strategy


class BaseStrategy(Strategy):
    def _init_instrument_and_bar_type(self, instrument_id_str: str, bar_type_str: str):
        from nautilus_trader.model.data import BarType

        self.instrument_id = InstrumentId.from_str(instrument_id_str)
        self.bar_type = (
            BarType.from_str(bar_type_str)
            if isinstance(bar_type_str, str)
            else bar_type_str
        )


