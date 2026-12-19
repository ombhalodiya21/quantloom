"""Canonical 8-asset-class instrument registry for QuantLoom v3.0.

The catalog is intentionally in-memory and read-mostly. Each :class:`Instrument`
uses the frozen API contract, while provider-specific symbol mappings live
in a parallel ``provider_map`` keyed by canonical id so the shared contract does
not grow provider-specific fields.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import lru_cache

from core.contracts import AssetClass, Instrument

ProviderMap = dict[str, dict[str, str]]


def _build_default_catalog() -> list[tuple[Instrument, dict[str, str]]]:
    """Return the built-in QuantLoom multi-asset catalog."""

    catalog: list[tuple[Instrument, dict[str, str]]] = []

    def add(
        canonical_id: str,
        *,
        symbol: str,
        venue: str,
        asset_class: AssetClass,
        name: str,
        providers: dict[str, str],
        currency: str | None = None,
        timezone: str | None = None,
        sector: str | None = None,
        peers: Iterable[str] = (),
    ) -> None:
        catalog.append(
            (
                Instrument(
                    canonical_id=canonical_id,
                    symbol=symbol,
                    venue=venue,
                    asset_class=asset_class,
                    name=name,
                    currency=currency,
                    timezone=timezone,
                    sector=sector,
                    peers=list(peers),
                ),
                providers,
            )
        )

    def add_equity_group(
        venue: str,
        asset_class: AssetClass,
        sector: str,
        members: Iterable[tuple[str, str, str]],
        *,
        kotak: bool = False,
        currency: str | None = None,
        timezone: str | None = None,
    ) -> None:
        entries = list(members)
        canonical_ids = [f"{venue}:{symbol}" for symbol, _, _ in entries]
        for symbol, name, yf_symbol in entries:
            canonical_id = f"{venue}:{symbol}"
            providers = {"yfinance": yf_symbol}
            if kotak:
                providers["kotak"] = symbol
            add(
                canonical_id,
                symbol=symbol,
                venue=venue,
                asset_class=asset_class,
                name=name,
                providers=providers,
                currency=currency,
                timezone=timezone,
                sector=sector,
                peers=[peer for peer in canonical_ids if peer != canonical_id],
            )

    # India equities (NSE), grouped so peer comparisons work out of the box.
    add_equity_group(
        "NSE",
        AssetClass.INDIA_EQUITY,
        "India Energy",
        (
            ("RELIANCE", "Reliance Industries Limited", "RELIANCE.NS"),
            ("ONGC", "Oil and Natural Gas Corporation Limited", "ONGC.NS"),
            ("IOC", "Indian Oil Corporation Limited", "IOC.NS"),
        ),
        kotak=True,
        currency="INR",
        timezone="Asia/Kolkata",
    )
    add_equity_group(
        "NSE",
        AssetClass.INDIA_EQUITY,
        "India IT",
        (
            ("TCS", "Tata Consultancy Services Limited", "TCS.NS"),
            ("INFY", "Infosys Limited", "INFY.NS"),
            ("WIPRO", "Wipro Limited", "WIPRO.NS"),
        ),
        kotak=True,
        currency="INR",
        timezone="Asia/Kolkata",
    )
    add_equity_group(
        "NSE",
        AssetClass.INDIA_EQUITY,
        "India Banking",
        (
            ("HDFCBANK", "HDFC Bank Limited", "HDFCBANK.NS"),
            ("ICICIBANK", "ICICI Bank Limited", "ICICIBANK.NS"),
            ("SBIN", "State Bank of India", "SBIN.NS"),
        ),
        kotak=True,
        currency="INR",
        timezone="Asia/Kolkata",
    )

    # India F&O underlyings (index derivatives)
    for symbol, name, yf_symbol in (
        ("NIFTY", "NIFTY 50 Index", "^NSEI"),
        ("BANKNIFTY", "NIFTY Bank Index", "^NSEBANK"),
        ("SENSEX", "BSE SENSEX Index", "^BSESN"),
    ):
        add(
            f"NFO:{symbol}",
            symbol=symbol,
            venue="NFO",
            asset_class=AssetClass.INDIA_FNO,
            name=name,
            providers={"yfinance": yf_symbol, "kotak": symbol},
            currency="INR",
            timezone="Asia/Kolkata",
        )

    # Global indices
    for symbol, name, yf_symbol, currency, timezone in (
        ("SPX", "S&P 500 Index", "^GSPC", "USD", "America/New_York"),
        ("NDX", "Nasdaq-100 Index", "^NDX", "USD", "America/New_York"),
        ("DJI", "Dow Jones Industrial Average", "^DJI", "USD", "America/New_York"),
        ("DAX", "DAX Index", "^GDAXI", "EUR", "Europe/Berlin"),
        ("N225", "Nikkei 225", "^N225", "JPY", "Asia/Tokyo"),
        ("HSI", "Hang Seng Index", "^HSI", "HKD", "Asia/Hong_Kong"),
        ("VIX", "CBOE Volatility Index", "^VIX", "USD", "America/New_York"),
        ("INDIAVIX", "India VIX", "^INDIAVIX", "INR", "Asia/Kolkata"),
        ("DXY", "US Dollar Index", "DX-Y.NYB", "USD", "America/New_York"),
    ):
        add(
            f"IDX:{symbol}",
            symbol=symbol,
            venue="IDX",
            asset_class=AssetClass.GLOBAL_INDEX,
            name=name,
            providers={"yfinance": yf_symbol},
            currency=currency,
            timezone=timezone,
        )

    # Commodities (COMEX futures + MCX gold with free-mode COMEX fallback)
    for symbol, name, yf_symbol in (
        ("GC", "Gold Futures", "GC=F"),
        ("SI", "Silver Futures", "SI=F"),
        ("CL", "Crude Oil WTI Futures", "CL=F"),
        ("BZ", "Brent Crude Oil Futures", "BZ=F"),
        ("NG", "Natural Gas Futures", "NG=F"),
    ):
        add(
            f"COMEX:{symbol}",
            symbol=symbol,
            venue="COMEX",
            asset_class=AssetClass.COMMODITY,
            name=name,
            providers={"yfinance": yf_symbol},
            currency="USD",
            timezone="America/New_York",
        )
    add(
        "MCX:GOLD",
        symbol="GOLD",
        venue="MCX",
        asset_class=AssetClass.COMMODITY,
        name="MCX Gold (free-mode COMEX fallback)",
        providers={"yfinance": "GC=F"},
        currency="INR",
        timezone="Asia/Kolkata",
    )

    # Forex
    for symbol, name, yf_symbol, currency, timezone in (
        ("USDINR", "US Dollar / Indian Rupee", "USDINR=X", "INR", "Asia/Kolkata"),
        ("EURUSD", "Euro / US Dollar", "EURUSD=X", "USD", "Europe/London"),
        ("GBPUSD", "British Pound / US Dollar", "GBPUSD=X", "USD", "Europe/London"),
        ("USDJPY", "US Dollar / Japanese Yen", "USDJPY=X", "JPY", "Asia/Tokyo"),
    ):
        add(
            f"FX:{symbol}",
            symbol=symbol,
            venue="FX",
            asset_class=AssetClass.FOREX,
            name=name,
            providers={"yfinance": yf_symbol},
            currency=currency,
            timezone=timezone,
        )

    # US markets, grouped by sector for peer comparison tables.
    add_equity_group(
        "US",
        AssetClass.US_EQUITY,
        "US Tech",
        (
            ("NVDA", "NVIDIA Corporation", "NVDA"),
            ("AMD", "Advanced Micro Devices, Inc.", "AMD"),
            ("AVGO", "Broadcom Inc.", "AVGO"),
        ),
        currency="USD",
        timezone="America/New_York",
    )
    add_equity_group(
        "US",
        AssetClass.US_EQUITY,
        "US Tech",
        (
            ("AAPL", "Apple Inc.", "AAPL"),
            ("MSFT", "Microsoft Corporation", "MSFT"),
            ("GOOGL", "Alphabet Inc.", "GOOGL"),
        ),
        currency="USD",
        timezone="America/New_York",
    )
    add_equity_group(
        "US",
        AssetClass.US_EQUITY,
        "US Index ETF",
        (
            ("SPY", "SPDR S&P 500 ETF Trust", "SPY"),
            ("QQQ", "Invesco QQQ Trust", "QQQ"),
            ("DIA", "SPDR Dow Jones Industrial Average ETF Trust", "DIA"),
        ),
        currency="USD",
        timezone="America/New_York",
    )

    # Crypto (public Binance spot pairs)
    for symbol, base, name in (
        ("BTCUSDT", "BTC", "Bitcoin / TetherUS"),
        ("ETHUSDT", "ETH", "Ethereum / TetherUS"),
        ("SOLUSDT", "SOL", "Solana / TetherUS"),
    ):
        add(
            f"CRYPTO:{symbol}",
            symbol=symbol,
            venue="CRYPTO",
            asset_class=AssetClass.CRYPTO,
            name=name,
            providers={"binance": f"{base}/USDT"},
            currency="USD",
            timezone="UTC",
        )

    return catalog


class InstrumentRegistry:
    """In-memory catalog of canonical instruments and provider symbol mappings."""

    def __init__(
        self,
        instruments: Iterable[Instrument] | None = None,
        provider_map: Mapping[str, Mapping[str, str]] | None = None,
    ) -> None:
        self._instruments: dict[str, Instrument] = {}
        self.provider_map: ProviderMap = {}
        supplied_map = provider_map or {}

        if instruments is None:
            entries: Iterable[tuple[Instrument, Mapping[str, str]]] = _build_default_catalog()
        else:
            entries = (
                (instrument, supplied_map.get(instrument.canonical_id, {}))
                for instrument in instruments
            )

        for instrument, providers in entries:
            self.register(instrument, providers)

    def register(
        self,
        instrument: Instrument,
        providers: Mapping[str, str] | None = None,
    ) -> None:
        """Add or replace an instrument and its optional provider mapping."""
        self._instruments[instrument.canonical_id] = instrument
        if providers is not None:
            self.provider_map[instrument.canonical_id] = dict(providers)
        else:
            self.provider_map.setdefault(instrument.canonical_id, {})

    def get(self, canonical_id: str) -> Instrument | None:
        """Return the instrument for ``canonical_id``, or ``None`` if unknown."""
        return self._instruments.get(canonical_id)

    def list_by_asset_class(
        self, asset_class: AssetClass | None = None
    ) -> list[Instrument]:
        """List instruments, optionally filtered to a single asset class."""
        instruments = list(self._instruments.values())
        if asset_class is None:
            return instruments
        return [item for item in instruments if item.asset_class == asset_class]

    def list_all(self) -> list[Instrument]:
        """Return every registered instrument in catalog order."""
        return list(self._instruments.values())

    def search(self, query: str, limit: int = 20) -> list[Instrument]:
        """Case-insensitive substring search on canonical id, symbol, or venue."""
        if limit <= 0:
            return []
        needle = query.strip().casefold()
        if not needle:
            return self.list_all()[:limit]
        matches = [
            instrument
            for instrument in self._instruments.values()
            if needle in instrument.canonical_id.casefold()
            or needle in instrument.symbol.casefold()
            or needle in instrument.venue.casefold()
        ]
        return matches[:limit]

    def provider_symbol(self, canonical_id: str, provider: str) -> str | None:
        """Return the provider-native symbol for a canonical instrument id."""
        return self.provider_map.get(canonical_id, {}).get(provider)

    # Friendly alias for callers that prefer a getter name.
    get_provider_symbol = provider_symbol

    def get_sector(self, canonical_id: str) -> str | None:
        """Return the sector tag for a canonical instrument id, if any."""
        instrument = self._instruments.get(canonical_id)
        return instrument.sector if instrument is not None else None

    # Friendly alias matching ``provider_symbol``-style callers.
    sector = get_sector

    def peer_ids(self, canonical_id: str) -> list[str]:
        """Return registered peer canonical ids for an instrument."""
        instrument = self._instruments.get(canonical_id)
        if instrument is None:
            return []
        return [
            peer_id
            for peer_id in instrument.peers
            if peer_id in self._instruments and peer_id != canonical_id
        ]

    def get_peers(self, canonical_id: str) -> list[Instrument]:
        """Return resolved peer instruments for a canonical instrument id."""
        return [
            self._instruments[peer_id] for peer_id in self.peer_ids(canonical_id)
        ]

    def list_peers(self, canonical_id: str) -> list[Instrument]:
        """Return registered peers, falling back to same-sector instruments.

        Sector comparisons use this helper so instruments declared
        without an explicit ``peers`` array still compare against their sector
        cohort.
        """
        resolved = self.get_peers(canonical_id)
        if resolved:
            return resolved
        instrument = self._instruments.get(canonical_id)
        if instrument is None or not instrument.sector:
            return []
        return [
            item
            for item in self._instruments.values()
            if item.canonical_id != canonical_id and item.sector == instrument.sector
        ]

    def list_by_sector(self, sector: str) -> list[Instrument]:
        """Return instruments matching a sector tag (case-insensitive)."""
        needle = sector.strip().casefold()
        if not needle:
            return []
        return [
            instrument
            for instrument in self._instruments.values()
            if instrument.sector is not None
            and instrument.sector.casefold() == needle
        ]


@lru_cache(maxsize=1)
def get_default_registry() -> InstrumentRegistry:
    """Return a shared read-only-by-convention registry for provider mapping."""
    return InstrumentRegistry()


__all__ = [
    "InstrumentRegistry",
    "ProviderMap",
    "get_default_registry",
]
