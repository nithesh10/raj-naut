from __future__ import annotations

from decimal import Decimal

from nautilus_trader.model.currencies import Currency
from nautilus_trader.model.identifiers import InstrumentId, Venue
from nautilus_trader.model.instruments import CryptoPerpetual
from nautilus_trader.model.objects import Money, Price, Quantity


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
    from nautilus_trader.model.identifiers import Symbol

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
        price_increment=Price.from_str(f"0.{"0" * (price_precision - 1)}1"),
        size_increment=Quantity.from_str(f"0.{"0" * (size_precision - 1)}1"),
        max_quantity=Quantity.from_str("9000.0"),
        min_quantity=Quantity.from_str(f"0.{"0" * (size_precision - 1)}1"),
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


